"""Haber akışı yardımcıları.

Bu modül ağ erişimi yapmaz; yalnız URL üretir, RSS/Atom XML'ini ayrıştırır
ve başlıkları temizler. Böylece haber mantığı Tk ve requests'ten bağımsız
olarak test edilebilir.
"""
from __future__ import annotations

import datetime as _dt
import email.utils
import hashlib
import html
import re
import urllib.parse
import xml.etree.ElementTree as ET

NEWS_TTL = 30 * 60
NEWS_REFRESH_COOLDOWN = 5 * 60
NEWS_MAX = 5
NEWS_MAX_PER_SOURCE = 2

GOOGLE_NEWS_URL = "https://news.google.com/rss/search"
YAHOO_NEWS_URL = "https://feeds.finance.yahoo.com/rss/2.0/headline"

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_WORD_RE = re.compile(r"[0-9A-Za-zÇĞİÖŞÜçğıöşü]{3,}")
_TITLE_KEY_RE = re.compile(r"[^\w]+", re.UNICODE)
_TICKER_RE = re.compile(r"\b[A-Z]{2,5}\b")
_STOP = {
    "the", "and", "for", "with", "from", "inc", "corp", "corporation",
    "company", "limited", "ltd", "plc", "holding", "holdings", "group",
    "hisse", "stock", "stocks", "news", "son", "dakika", "güncel",
}
_TICKER_IGNORE = {
    "AI", "CEO", "CFO", "COO", "CTO", "IPO", "ETF", "GDP", "CPI", "SEC",
    "FDA", "FED", "EV", "USA", "US", "UK", "EU", "ABD", "TL", "TRY",
    "USD", "EUR", "GBP", "Q1", "Q2", "Q3", "Q4", "YTD", "EPS", "ROI",
    "ESG", "SPAC", "NFT", "API", "CPU", "GPU", "RAM", "SSD", "CEO",
}
# Genel piyasa bültenleri / çoklu hisse özetleri şirket haber rayına girmesin.
_NOISE_RE = re.compile(
    r"\b("
    r"hisse hareketleri|piyasa(?:lar)?(?:da)? (?:özet|bülten|kapanış)|"
    r"borsa(?:da)? (?:özet|bülten|kapanış)|günün özeti|günlük bülten|"
    r"mesai sonrası|piyasa kapanışı|öne çıkan hisseler|"
    r"market wrap|markets? wrap|market roundup|stocks? to watch|"
    r"what to watch|top gainers|top losers|premarket|after[- ]hours|"
    r"earnings calendar|week ahead|futures? (?:rise|fall|slip|gain)|"
    r"lead(?:s|ing)? (?:gains|losses)|shares? (?:rise|fall|gain|slip)"
    r")\b",
    re.IGNORECASE,
)
_SOURCE_COLORS = ("#5B8DEF", "#E07A5F", "#3D9970", "#B48EAD",
                  "#D4A017", "#4C9F70", "#9B6BD6", "#D35D8A")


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


def _clean_company(name: str) -> str:
    text = _clean_text(name)
    text = re.sub(
        r"\b(inc|incorporated|corp|corporation|co|company|ltd|limited|plc|"
        r"holding|holdings|group|s\.?a\.?|a\.?ş\.?)\b\.?",
        " ", text, flags=re.IGNORECASE)
    text = _WS_RE.sub(" ", text).strip(" ,.-")
    return text[:60]


def build_feed_urls(symbol: str, name: str = "", profile: str = "us",
                    language: str = "tr") -> list[tuple[str, str]]:
    """Google News birincil, Yahoo Finance yedek RSS adreslerini döndürür."""
    base = _base_symbol(symbol)
    if not base:
        return []
    lang = _effective_language(profile, language)
    word = _market_word(profile, lang)
    terms = ['"%s"' % base]
    company = _clean_company(name)
    if company and company.casefold() != base.casefold():
        terms.append('"%s"' % company)
    q = " OR ".join(terms) + " " + word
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


def _title_key(title: str) -> str:
    return _WS_RE.sub(" ", _TITLE_KEY_RE.sub(
        " ", (title or "").casefold())).strip()


def _is_noise(title: str) -> bool:
    text = title or ""
    if _NOISE_RE.search(text):
        return True
    tickers = {t for t in _TICKER_RE.findall(text)
               if t not in _TICKER_IGNORE}
    return len(tickers) >= 3


def _diversify(items: list[dict], limit: int,
               max_per_source: int) -> list[dict]:
    """Aynı kaynaktan en fazla ``max_per_source`` haber alır."""
    if limit <= 0:
        return []
    if len({(item.get("source") or "") for item in items}) <= 1:
        return items[:limit]
    picked: list[dict] = []
    counts: dict[str, int] = {}
    for item in items:
        source = item.get("source") or ""
        if counts.get(source, 0) < max_per_source:
            picked.append(item)
            counts[source] = counts.get(source, 0) + 1
            if len(picked) >= limit:
                return picked
    return picked


def parse_rss(xml_text: str, symbol: str = "", name: str = "",
              limit: int = NEWS_MAX, default_source: str = "Google News",
              company_only: bool = False,
              max_per_source: int = NEWS_MAX_PER_SOURCE) -> list[dict]:
    """RSS/Atom içeriğinden en fazla ``limit`` haber üretir.

    Başlıkta sembol/şirket adı geçenler öne alınır. ``company_only`` açıksa
    yalnız eşleşenler döner; kapalıyken eşleşme yoksa sorguya güvenilir.
    Genel piyasa bültenleri ve çoklu ticker özetleri her zaman elenir.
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
        if not title or _is_noise(title):
            continue
        key = _title_key(title)
        if not key or key in seen:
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
    if company_only:
        items = relevant
    elif len(relevant) >= 2:
        items = relevant
    return _diversify(items, limit, max_per_source)


def source_color(source: str) -> str:
    """Kaynak adına göre deterministik, yumuşak bir vurgu rengi."""
    text = (source or "?").strip().casefold()
    digest = hashlib.sha1(text.encode("utf-8")).digest()
    return _SOURCE_COLORS[digest[0] % len(_SOURCE_COLORS)]


def source_initial(source: str) -> str:
    text = (source or "").strip()
    return text[:1].upper() if text else "?"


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
    """Haber saatini kısa, göreli bir metne çevirir."""
    if not ts:
        return ""
    try:
        stamp = _dt.datetime.fromtimestamp(float(ts))
    except (OSError, OverflowError, ValueError):
        return ""
    current = _dt.datetime.fromtimestamp(time_now(now))
    delta = max(0.0, current.timestamp() - float(ts))
    if delta < 60:
        return "az önce"
    if delta < 3600:
        return "%d dk önce" % max(1, int(round(delta / 60.0)))
    if delta < 86400:
        return "%d sa önce" % max(1, int(round(delta / 3600.0)))
    if stamp.date() == (current.date() - _dt.timedelta(days=1)):
        return "dün %s" % stamp.strftime("%H:%M")
    return stamp.strftime("%d.%m")
