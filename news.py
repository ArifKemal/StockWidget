"""Haber akışı yardımcıları.

Bu modül ağ erişimi yapmaz; yalnız URL üretir, RSS/Atom XML'ini ayrıştırır
ve başlıkları temizler. Böylece haber mantığı Tk ve requests'ten bağımsız
olarak test edilebilir.
"""
from __future__ import annotations

import datetime as _dt
import email.utils
import html
import re
import urllib.parse
import xml.etree.ElementTree as ET

NEWS_TTL = 30 * 60
NEWS_REFRESH_COOLDOWN = 5 * 60
NEWS_MAX = 5

GOOGLE_NEWS_URL = "https://news.google.com/rss/search"
YAHOO_NEWS_URL = "https://feeds.finance.yahoo.com/rss/2.0/headline"

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_WORD_RE = re.compile(r"[0-9A-Za-zÇĞİÖŞÜçğıöşü]{3,}")
_STOP = {
    "the", "and", "for", "with", "from", "inc", "corp", "corporation",
    "company", "limited", "ltd", "plc", "holding", "holdings", "group",
    "hisse", "stock", "stocks", "news", "son", "dakika", "güncel",
}


def _base_symbol(symbol: str) -> str:
    return (symbol or "").strip().upper().split(".")[0]


def _market_word(profile: str, language: str) -> str:
    if profile == "tr" or language == "tr":
        return "hisse"
    if profile == "crypto":
        return "crypto"
    return "stock"


def _effective_language(profile: str, language: str) -> str:
    # BIST haberleri için Türkçe kaynak daha anlamlı; diğerlerinde uygulama
    # dili geçerli.
    if profile == "tr":
        return "tr"
    return "en" if language != "tr" else "tr"


def build_feed_urls(symbol: str, name: str = "", profile: str = "us",
                    language: str = "tr") -> list[tuple[str, str]]:
    """Google News birincil, Yahoo Finance yedek RSS adreslerini döndürür."""
    del name  # sorguya şimdilik şirket adı eklenmiyor; sembol daha kesin
    base = _base_symbol(symbol)
    if not base:
        return []
    lang = _effective_language(profile, language)
    word = _market_word(profile, lang)
    q = '"%s" %s' % (base, word)
    if lang == "tr":
        params = {"q": q, "hl": "tr", "gl": "TR", "ceid": "TR:tr"}
    else:
        params = {"q": q, "hl": "en-US", "gl": "US", "ceid": "US:en"}
    google = GOOGLE_NEWS_URL + "?" + urllib.parse.urlencode(params)
    yahoo_params = {
        "s": symbol,
        "region": "TR" if lang == "tr" else "US",
        "lang": "tr-TR" if lang == "tr" else "en-US",
    }
    yahoo = YAHOO_NEWS_URL + "?" + urllib.parse.urlencode(yahoo_params)
    return [(google, "Google News"), (yahoo, "Yahoo Finance")]


def _clean_text(value: str | None) -> str:
    text = html.unescape(value or "")
    text = _TAG_RE.sub(" ", text)
    return _WS_RE.sub(" ", text).strip()


def clean_title(title: str, source: str = "") -> str:
    text = _clean_text(title)
    for suffix in (source, "Google News", "Yahoo Finance"):
        if suffix:
            tail = " - " + suffix
            if text.lower().endswith(tail.lower()):
                text = text[:-len(tail)].rstrip()
                break
    return text


def _parse_timestamp(value: str | None) -> float:
    if not value:
        return 0.0
    try:
        parsed = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    if parsed is None:
        return 0.0
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_dt.timezone.utc)
    try:
        return parsed.timestamp()
    except (OSError, OverflowError, ValueError):
        return 0.0


def _words(value: str) -> list[str]:
    return [w.lower() for w in _WORD_RE.findall(value or "")
            if w.lower() not in _STOP]


def _relevant(title: str, symbol: str, name: str) -> bool:
    text = title or ""
    base = _base_symbol(symbol)
    if base and re.search(
            r"(?<![0-9A-Za-z])%s(?![0-9A-Za-z])" % re.escape(base),
            text, re.IGNORECASE):
        return True
    for word in _words(name):
        if re.search(r"(?<![0-9A-Za-z])%s(?![0-9A-Za-z])"
                     % re.escape(word), text, re.IGNORECASE):
            return True
    return False


def parse_rss(xml_text: str, symbol: str = "", name: str = "",
              limit: int = NEWS_MAX, default_source: str = "Google News") -> list[dict]:
    """RSS/Atom içeriğinden en fazla ``limit`` haber üretir.

    Başlıkta sembol/şirket adı geçenler öne alınır. Hiçbiri eşleşmezse sorgu
    zaten sembole özel olduğu için ilk öğeler korunur.
    """
    if not xml_text or limit <= 0:
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    items: list[dict] = []
    seen: set[str] = set()
    for node in root.iter("item"):
        title_node = node.find("title")
        link_node = node.find("link")
        title = _clean_text(title_node.text if title_node is not None else "")
        url = _clean_text(link_node.text if link_node is not None else "")
        if not title or not url:
            continue
        source_node = node.find("source")
        source = _clean_text(
            source_node.text if source_node is not None else "") or default_source
        title = clean_title(title, source)
        key = title.casefold()
        if not title or key in seen:
            continue
        seen.add(key)
        pub_node = node.find("pubDate")
        ts = _parse_timestamp(
            pub_node.text if pub_node is not None else "")
        items.append({
            "title": title,
            "url": url,
            "source": source,
            "ts": ts,
        })
    if not items:
        return []
    relevant = [it for it in items if _relevant(it["title"], symbol, name)]
    if len(relevant) >= 2:
        items = relevant
    return items[:limit]


def feed_is_fresh(ts: float, now: float | None = None,
                  ttl: int = NEWS_TTL) -> bool:
    now = time_now(now)
    return bool(ts) and now - float(ts) < ttl


def manual_refresh_allowed(ts: float, now: float | None = None,
                           cooldown: int = NEWS_REFRESH_COOLDOWN) -> bool:
    now = time_now(now)
    return not ts or now - float(ts) >= cooldown


def time_now(now: float | None = None) -> float:
    return _dt.datetime.now().timestamp() if now is None else float(now)


def format_item_time(ts: float, now: float | None = None) -> str:
    if not ts:
        return ""
    try:
        stamp = _dt.datetime.fromtimestamp(float(ts))
    except (OSError, OverflowError, ValueError):
        return ""
    today = _dt.datetime.fromtimestamp(time_now(now)).date()
    if stamp.date() == today:
        return stamp.strftime("%H:%M")
    return stamp.strftime("%d.%m")
