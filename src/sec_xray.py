"""SEC EDGAR tabanlı ABD hissesi '5 Saniyelik Röntgen' motoru (saf veri/parser, Tk yok).

Ücretsiz ve API anahtarsız resmi SEC EDGAR JSON uçlarını kullanır:
  - company_tickers.json (ticker -> 10 haneli CIK, 24 saat önbellekli)
  - data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json (nakit, borç, nakit yakımı, seyreltme)
  - data.sec.gov/submissions/CIK{cik}.json (son 180 gün S-3/424B/Form 4/144/8-K/10-Q)
"""

from __future__ import annotations

import datetime
import json
import logging
import os
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET
from typing import Any

import requests

from config_store import _atomic_write_json

log = logging.getLogger("stockwidget")

SEC_USER_AGENT = (
    (os.environ.get("SW_SEC_USER_AGENT") or "").strip()
    or "StockWidgetDesktop arif162003@gmail.com"
)
SEC_HEADERS = {
    "User-Agent": SEC_USER_AGENT,
    "Accept": "application/json",
    "Accept-Encoding": "gzip, deflate",
}
SEC_XML_HEADERS = {
    "User-Agent": SEC_USER_AGENT,
    "Accept": "application/xml, text/xml, */*",
    "Accept-Encoding": "gzip, deflate",
}
FORM4_SAMPLE_LIMIT = 4
FORM4_BUDGET_SEC = 3.5
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"

XRAY_TTL = 24 * 60 * 60
XRAY_FAIL_TTL = 10 * 60
TICKERS_TTL = 24 * 60 * 60
XRAY_CACHE_MAX = 32

DILUTION_FORMS = frozenset(
    {"S-3", "S-3ASR", "S-3/A", "S-1", "S-1/A", "F-3", "F-3ASR", "424B3", "424B4", "424B5", "424B7"}
)
INSIDER_FORMS = frozenset({"4", "4/A"})
RULE144_FORMS = frozenset({"144", "144/A"})
PERIODIC_FORMS = frozenset({"10-Q", "10-K", "20-F", "6-K", "8-K", "8-K/A"})

ITEM_8K_LABELS: dict[str, str] = {
    "1.01": "Kritik anlaşma",
    "1.02": "Anlaşma feshi",
    "1.03": "İflas/konkordato",
    "2.02": "Bilanço/sonuç",
    "2.06": "Değer düşüklüğü",
    "3.01": "Kotasyon uyarısı",
    "3.02": "Özel hisse satışı",
    "4.02": "Tablo düzeltme",
    "5.02": "Yönetici değişikliği",
}
CRITICAL_8K_ITEMS = frozenset({"1.03", "2.06", "3.01", "3.02", "4.02"})

_US_SIMPLE_RE = re.compile(r"^[A-Z]{1,5}(?:[.-][A-Z])?$")

_LOCK = threading.Lock()
_TICKERS_FETCH_LOCK = threading.Lock()
_DISK_WRITE_LOCK = threading.Lock()
_SEC_SESSION_LOCK = threading.Lock()
_SEC_SESSION: requests.Session | None = None

_TICKER_MAP: dict[str, tuple[str, str]] = {}
_TICKER_TS: float = 0.0
_XRAY_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_XRAY_FAIL_CACHE: dict[str, float] = {}
_XRAY_INFLIGHT: dict[str, tuple[threading.Event, dict[str, Any]]] = {}

_XRAY_DISK_LOADED = False
_XRAY_DISK_DIR: str | None = None
_TICKERS_DISK_LOADED = False
_TICKERS_DISK_DIR: str | None = None

XRAY_CACHE_FILENAME = "sec-xray-cache.json"
TICKERS_CACHE_FILENAME = "sec-tickers-cache.json"


class _LockedSecSession:
    """Modül düzeyi tek SEC requests.Session'ını thread-safe biçimde paylaşır."""

    def get(self, url: str, **kwargs: Any) -> requests.Response:
        global _SEC_SESSION
        with _SEC_SESSION_LOCK:
            if _SEC_SESSION is None:
                _SEC_SESSION = requests.Session()
            return _SEC_SESSION.get(url, **kwargs)


_SHARED_SEC_HTTP = _LockedSecSession()


def close_sec_session() -> None:
    """Paylaşılan SEC HTTP oturumunu kapatır (test/kapanış için)."""
    global _SEC_SESSION
    with _SEC_SESSION_LOCK:
        if _SEC_SESSION is not None:
            try:
                _SEC_SESSION.close()
            except Exception:
                pass
            _SEC_SESSION = None


def _cache_dir() -> str:
    """SEC disk önbelleği dizini: SW_DATA_DIR -> stock_widget.DATA_DIR -> %APPDATA%\\StockWidget."""
    override = (os.environ.get("SW_DATA_DIR") or "").strip()
    if override:
        return override
    sw = sys.modules.get("stock_widget")
    if sw is not None:
        data_dir = getattr(sw, "DATA_DIR", "")
        if isinstance(data_dir, str) and data_dir:
            return data_dir
    return os.path.join(
        os.environ.get("APPDATA") or os.path.expanduser("~"),
        "StockWidget",
    )


def _xray_cache_path() -> str:
    return os.path.join(_cache_dir(), XRAY_CACHE_FILENAME)


def _tickers_cache_path() -> str:
    return os.path.join(_cache_dir(), TICKERS_CACHE_FILENAME)


def _lru_put_xray(sym: str, ts: float, payload: dict[str, Any]) -> None:
    """_LOCK altında dict-sıralı LRU yazımı (maks XRAY_CACHE_MAX)."""
    if sym in _XRAY_CACHE:
        _XRAY_CACHE.pop(sym)
    else:
        while len(_XRAY_CACHE) >= XRAY_CACHE_MAX:
            _XRAY_CACHE.pop(next(iter(_XRAY_CACHE)))
    _XRAY_CACHE[sym] = (ts, payload)


def _load_xray_disk_locked(now: float) -> None:
    """_LOCK altında sec-xray-cache.json dosyasını tembel yükler (TTL 24 saat)."""
    global _XRAY_DISK_LOADED, _XRAY_DISK_DIR
    cur_dir = _cache_dir()
    if _XRAY_DISK_LOADED and _XRAY_DISK_DIR == cur_dir:
        return
    _XRAY_DISK_LOADED = True
    _XRAY_DISK_DIR = cur_dir
    path = os.path.join(cur_dir, XRAY_CACHE_FILENAME)
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return
    entries = raw.get("entries") if isinstance(raw, dict) else None
    if not isinstance(entries, dict):
        return
    for sym, rec in entries.items():
        if not isinstance(sym, str) or not isinstance(rec, dict):
            continue
        ts_raw = rec.get("ts")
        data = rec.get("data")
        if not isinstance(ts_raw, (int, float)) or not isinstance(data, dict):
            continue
        ts = float(ts_raw)
        if now - ts >= XRAY_TTL or data.get("status") != "ok":
            continue
        _lru_put_xray(sym.upper(), ts, data)


def _save_xray_disk() -> None:
    """_XRAY_CACHE anlık görüntüsünü diske atomik olarak yazar."""
    cur_dir = _cache_dir()
    path = os.path.join(cur_dir, XRAY_CACHE_FILENAME)
    with _LOCK:
        snapshot = list(_XRAY_CACHE.items())[-XRAY_CACHE_MAX:]
    entries: dict[str, Any] = {}
    for sym, (ts, data) in snapshot:
        if isinstance(data, dict) and data.get("status") == "ok":
            entries[sym] = {"ts": ts, "data": data}
    try:
        os.makedirs(cur_dir, exist_ok=True)
        with _DISK_WRITE_LOCK:
            _atomic_write_json(path, {"entries": entries})
    except OSError:
        pass


def _load_tickers_disk_locked(now: float) -> None:
    """_LOCK altında sec-tickers-cache.json dosyasını tembel yükler (TTL 24 saat)."""
    global _TICKER_MAP, _TICKER_TS, _TICKERS_DISK_LOADED, _TICKERS_DISK_DIR
    cur_dir = _cache_dir()
    if _TICKERS_DISK_LOADED and _TICKERS_DISK_DIR == cur_dir:
        return
    _TICKERS_DISK_LOADED = True
    _TICKERS_DISK_DIR = cur_dir
    path = os.path.join(cur_dir, TICKERS_CACHE_FILENAME)
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return
    if not isinstance(raw, dict):
        return
    ts_raw = raw.get("ts")
    raw_map = raw.get("map")
    if not isinstance(ts_raw, (int, float)) or not isinstance(raw_map, dict):
        return
    ts = float(ts_raw)
    if now - ts >= TICKERS_TTL:
        return
    parsed: dict[str, tuple[str, str]] = {}
    for sym, val in raw_map.items():
        if isinstance(sym, str) and isinstance(val, (list, tuple)) and len(val) == 2:
            parsed[sym.upper()] = (str(val[0]), str(val[1]))
    if parsed:
        _TICKER_MAP = parsed
        _TICKER_TS = ts


def _save_tickers_disk() -> None:
    """_TICKER_MAP anlık görüntüsünü diske atomik olarak yazar."""
    cur_dir = _cache_dir()
    path = os.path.join(cur_dir, TICKERS_CACHE_FILENAME)
    with _LOCK:
        ts = _TICKER_TS
        payload = {sym: [cik, title] for sym, (cik, title) in _TICKER_MAP.items()}
    if not payload:
        return
    try:
        os.makedirs(cur_dir, exist_ok=True)
        with _DISK_WRITE_LOCK:
            _atomic_write_json(path, {"ts": ts, "map": payload})
    except OSError:
        pass


def is_sec_eligible_symbol(symbol: str) -> bool:
    """SEC EDGAR yalnızca ABD hisseleri için geçerlidir (BIST/kripto/endeks değil)."""
    sym = (symbol or "").strip().upper()
    if not sym or sym.startswith("^") or "=" in sym or sym.endswith(".IS") or "-USD" in sym:
        return False
    return bool(_US_SIMPLE_RE.fullmatch(sym))


def _parse_date(s: Any) -> datetime.date | None:
    if not isinstance(s, str) or len(s) < 10:
        return None
    try:
        return datetime.date.fromisoformat(s[:10])
    except ValueError:
        return None


def _latest_instant(
    section: dict[str, Any],
    tags: tuple[str, ...],
    unit_key: str = "USD",
) -> tuple[float | None, datetime.date | None]:
    """Verilen XBRL etiketleri arasında en güncel (10-Q/10-K/20-F) anlık değeri bulur."""
    best_val: float | None = None
    best_end: datetime.date | None = None
    best_filed: datetime.date | None = None
    for tag in tags:
        node = section.get(tag)
        if not isinstance(node, dict):
            continue
        rows = (node.get("units") or {}).get(unit_key)
        if not isinstance(rows, list):
            continue
        for r in rows:
            if not isinstance(r, dict):
                continue
            val = r.get("val")
            end = _parse_date(r.get("end"))
            if not isinstance(val, (int, float)) or end is None:
                continue
            filed = _parse_date(r.get("filed")) or end
            if (
                best_end is None
                or end > best_end
                or (end == best_end and (best_filed is None or filed > best_filed))
            ):
                best_end = end
                best_filed = filed
                best_val = float(val)
    return best_val, best_end


def _collect_share_series(facts: dict[str, Any]) -> list[tuple[datetime.date, float]]:
    """Hisse adedi zaman serisini (tarih, adet) artan sırada döndürür."""
    gaap = (facts.get("facts") or {}).get("us-gaap") or {}
    dei = (facts.get("facts") or {}).get("dei") or {}
    by_date: dict[datetime.date, tuple[datetime.date, float]] = {}

    sources = (
        (gaap, "CommonStockSharesOutstanding"),
        (dei, "EntityCommonStockSharesOutstanding"),
        (gaap, "WeightedAverageNumberOfSharesOutstandingBasic"),
    )
    for sec, tag in sources:
        node = sec.get(tag)
        if not isinstance(node, dict):
            continue
        rows = (node.get("units") or {}).get("shares")
        if not isinstance(rows, list):
            continue
        for r in rows:
            if not isinstance(r, dict):
                continue
            val = r.get("val")
            end = _parse_date(r.get("end"))
            if not isinstance(val, (int, float)) or val <= 0 or end is None:
                continue
            filed = _parse_date(r.get("filed")) or end
            prev = by_date.get(end)
            if prev is None or filed >= prev[0]:
                by_date[end] = (filed, float(val))
        if len(by_date) >= 2:
            break

    return sorted((d, v[1]) for d, v in by_date.items())


def _latest_ocf_monthly(gaap: dict[str, Any]) -> tuple[float | None, int | None, datetime.date | None]:
    """En güncel işletme nakit akışından aylık hızı hesaplar (3/6/9/12 aylık döneme göre)."""
    node = gaap.get("NetCashProvidedByUsedInOperatingActivities")
    if not isinstance(node, dict):
        return None, None, None
    rows = (node.get("units") or {}).get("USD")
    if not isinstance(rows, list):
        return None, None, None

    best_end: datetime.date | None = None
    best_filed: datetime.date | None = None
    best_span: int = 0
    best_val: float | None = None

    for r in rows:
        if not isinstance(r, dict):
            continue
        val = r.get("val")
        start = _parse_date(r.get("start"))
        end = _parse_date(r.get("end"))
        if not isinstance(val, (int, float)) or start is None or end is None:
            continue
        days = (end - start).days
        if days < 60 or days > 400:
            continue
        filed = _parse_date(r.get("filed")) or end
        # En güncel bitiş tarihini seç; aynı bitişte daha kısa (çeyreklik) değilse en taze dosyayı al
        if (
            best_end is None
            or end > best_end
            or (end == best_end and (best_filed is None or filed > best_filed))
            or (end == best_end and filed == best_filed and days < best_span)
        ):
            best_end = end
            best_filed = filed
            best_span = days
            best_val = float(val)

    if best_val is None or best_span <= 0:
        return None, None, None
    months = max(1.0, best_span / 30.4375)
    return best_val / months, int(round(months)), best_end


def _collect_instant_series(
    section: dict[str, Any],
    tags: tuple[str, ...],
    unit_key: str = "USD",
) -> dict[datetime.date, float]:
    """Verilen anlık XBRL etiketlerinden tarih bazlı en taze değer haritası çıkarır."""
    by_date: dict[datetime.date, tuple[datetime.date, float]] = {}
    for tag in tags:
        node = section.get(tag)
        if not isinstance(node, dict):
            continue
        rows = (node.get("units") or {}).get(unit_key)
        if not isinstance(rows, list):
            continue
        for r in rows:
            if not isinstance(r, dict):
                continue
            val = r.get("val")
            end = _parse_date(r.get("end"))
            if not isinstance(val, (int, float)) or end is None:
                continue
            filed = _parse_date(r.get("filed")) or end
            prev = by_date.get(end)
            if prev is None or filed > prev[0]:
                by_date[end] = (filed, float(val))
    return {d: v[1] for d, v in by_date.items()}


def _quarterly_tail(
    series: list[tuple[datetime.date, float]],
    limit: int = 4,
    min_gap_days: int = 45,
) -> list[dict[str, Any]]:
    """Artan seriden en güncel `limit` belirgin rapor dönemini kronolojik döndürür."""
    picked: list[tuple[datetime.date, float]] = []
    for dt, val in reversed(series):
        if picked and (picked[-1][0] - dt).days < min_gap_days:
            continue
        picked.append((dt, val))
        if len(picked) >= limit:
            break
    picked.reverse()
    return [{"date": d.isoformat(), "value": v} for d, v in picked]


def _collect_cash_history(gaap: dict[str, Any], limit: int = 4) -> list[dict[str, Any]]:
    """Son 4 rapor dönemi için Nakit + Kısa Vadeli Yatırım trendini çıkarır."""
    cash_map = _collect_instant_series(
        gaap,
        (
            "CashAndCashEquivalentsAtCarryingValue",
            "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        ),
    )
    if not cash_map:
        return []
    sti_map = _collect_instant_series(
        gaap, ("ShortTermInvestments", "MarketableSecuritiesCurrent")
    )
    sti_dates = sorted(sti_map.keys())
    combined: list[tuple[datetime.date, float]] = []
    for dt in sorted(cash_map.keys()):
        total = cash_map[dt]
        for s_dt in sti_dates:
            if abs((dt - s_dt).days) <= 10:
                total += sti_map[s_dt]
                break
        combined.append((dt, total))
    return _quarterly_tail(combined, limit=limit)


def parse_company_facts(facts: dict[str, Any]) -> dict[str, Any]:
    """SEC companyfacts JSON'undan nakit, borç, runway, 1Y seyreltme ve 4Ç trend çıkarır."""
    gaap = (facts.get("facts") or {}).get("us-gaap") or {}

    cash, cash_end = _latest_instant(
        gaap,
        (
            "CashAndCashEquivalentsAtCarryingValue",
            "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        ),
    )
    sti, sti_end = _latest_instant(
        gaap, ("ShortTermInvestments", "MarketableSecuritiesCurrent")
    )
    total_cash = cash
    if cash is not None and sti is not None and cash_end is not None and sti_end is not None:
        if abs((cash_end - sti_end).days) <= 10:
            total_cash = cash + sti

    lt_debt, lt_end = _latest_instant(
        gaap, ("LongTermDebtNoncurrent", "LongTermDebt")
    )
    st_debt, st_end = _latest_instant(
        gaap, ("LongTermDebtCurrent", "ShortTermBorrowings", "DebtCurrent")
    )
    total_debt: float | None = None
    ref_end = cash_end
    for dval, dend in ((lt_debt, lt_end), (st_debt, st_end)):
        if dval is None or dend is None:
            continue
        if ref_end is not None and (ref_end - dend).days > 420:
            continue
        total_debt = (total_debt or 0.0) + dval

    monthly_ocf, ocf_months, ocf_end = _latest_ocf_monthly(gaap)
    runway_months: float | None = None
    cash_positive = False
    if monthly_ocf is not None:
        if monthly_ocf >= 0:
            cash_positive = True
        elif total_cash is not None and total_cash > 0:
            runway_months = total_cash / abs(monthly_ocf)

    shares_series = _collect_share_series(facts)
    shares_latest: float | None = None
    dilution_1y_pct: float | None = None
    if shares_series:
        latest_d, shares_latest = shares_series[-1]
        target_d = latest_d - datetime.timedelta(days=365)
        candidates = [
            (abs((d - target_d).days), v)
            for d, v in shares_series[:-1]
            if 180 <= (latest_d - d).days <= 500
        ]
        if candidates:
            candidates.sort(key=lambda x: x[0])
            prev_shares = candidates[0][1]
            if prev_shares > 0:
                dilution_1y_pct = (shares_latest / prev_shares - 1.0) * 100.0

    cash_history = _collect_cash_history(gaap, limit=4)
    shares_history = _quarterly_tail(shares_series, limit=4) if shares_series else []

    return {
        "cash": total_cash,
        "cash_date": cash_end.isoformat() if cash_end else None,
        "debt": total_debt,
        "monthly_ocf": monthly_ocf,
        "ocf_months": ocf_months,
        "ocf_date": ocf_end.isoformat() if ocf_end else None,
        "runway_months": runway_months,
        "cash_positive": cash_positive,
        "shares": shares_latest,
        "dilution_1y_pct": dilution_1y_pct,
        "cash_history": cash_history,
        "shares_history": shares_history,
    }


def _format_8k_items(raw_items: Any) -> tuple[str, bool]:
    """8-K items listesinden okunabilir etiket ve kritik uyarı bayrağı üretir."""
    if isinstance(raw_items, str):
        codes = [c.strip() for c in raw_items.split(",") if c.strip()]
    elif isinstance(raw_items, list):
        codes = [str(c).strip() for c in raw_items if str(c).strip()]
    else:
        return "", False
    critical = any(c in CRITICAL_8K_ITEMS for c in codes)
    # Önce kritik/bilinen kodları öne al, 9.01 (ekler) gibi genel kodları gizle
    labeled = [f"{c} {ITEM_8K_LABELS[c]}" for c in codes if c in ITEM_8K_LABELS]
    if labeled:
        return " · ".join(labeled[:2]), critical
    non_exhibit = [c for c in codes if c != "9.01"]
    return (", ".join(non_exhibit[:2]) if non_exhibit else ""), critical


def parse_submissions(
    subs: dict[str, Any],
    cik: str,
    today: datetime.date | None = None,
) -> dict[str, Any]:
    """SEC submissions JSON'undan son 180 gün seyreltme, kritik 8-K, insider ve bildirimleri çıkarır."""
    now_d = today or datetime.date.today()
    recent = (subs.get("filings") or {}).get("recent") or {}
    forms = recent.get("form") or []
    dates = recent.get("filingDate") or []
    accns = recent.get("accessionNumber") or []
    docs = recent.get("primaryDocument") or []
    items_list = recent.get("items") or []
    cik_num = str(int(cik)) if cik.isdigit() else cik.lstrip("0")

    dilution_hits: list[dict[str, str]] = []
    critical_8k_hits: list[dict[str, str]] = []
    form4_90d = 0
    form4_xml_urls: list[str] = []
    rule144_90d = 0
    recent_filings: list[dict[str, Any]] = []

    n = min(len(forms), len(dates))
    for i in range(n):
        form = str(forms[i] or "").strip().upper()
        fdate = _parse_date(dates[i])
        if not form or fdate is None:
            continue
        age = (now_d - fdate).days
        if age > 365:
            break
        accn = str(accns[i]) if i < len(accns) else ""
        doc = str(docs[i]) if i < len(docs) else ""
        url = (
            f"https://www.sec.gov/Archives/edgar/data/{cik_num}/{accn.replace('-', '')}/{doc}"
            if accn and doc
            else f"https://www.sec.gov/edgar/browse/?CIK={cik}"
        )
        items_label = ""
        is_crit_8k = False
        if form in ("8-K", "8-K/A") and i < len(items_list):
            items_label, is_crit_8k = _format_8k_items(items_list[i])
        if age <= 180 and form in DILUTION_FORMS:
            dilution_hits.append({"form": form, "date": fdate.isoformat(), "url": url})
        if age <= 90 and is_crit_8k:
            critical_8k_hits.append(
                {
                    "form": form,
                    "date": fdate.isoformat(),
                    "items_label": items_label,
                    "url": url,
                }
            )
        if age <= 90 and form in INSIDER_FORMS:
            form4_90d += 1
            if len(form4_xml_urls) < FORM4_SAMPLE_LIMIT and accn and doc:
                raw_doc = doc.rsplit("/", 1)[-1]
                if raw_doc.lower().endswith(".xml"):
                    form4_xml_urls.append(
                        f"https://www.sec.gov/Archives/edgar/data/{cik_num}/{accn.replace('-', '')}/{raw_doc}"
                    )
        if age <= 90 and form in RULE144_FORMS:
            rule144_90d += 1
        if len(recent_filings) < 6 and (form in PERIODIC_FORMS or form in DILUTION_FORMS):
            rec_item: dict[str, Any] = {
                "form": form,
                "date": fdate.isoformat(),
                "url": url,
            }
            if items_label:
                rec_item["items_label"] = items_label
            if is_crit_8k:
                rec_item["critical"] = True
            recent_filings.append(rec_item)

    tickers_raw = subs.get("tickers")
    tickers_count = len(tickers_raw) if isinstance(tickers_raw, list) else 0

    return {
        "company_name": str(subs.get("name") or ""),
        "cik": cik,
        "sic": str(subs.get("sic") or "").strip(),
        "sic_desc": str(subs.get("sicDescription") or "").strip(),
        "entity_type": str(subs.get("entityType") or "").strip(),
        "tickers_count": tickers_count,
        "dilution_filings": dilution_hits[:5],
        "dilution_count_180d": len(dilution_hits),
        "critical_8k_90d": critical_8k_hits[:5],
        "critical_8k_count_90d": len(critical_8k_hits),
        "form4_90d": form4_90d,
        "form4_xml_urls": form4_xml_urls,
        "rule144_90d": rule144_90d,
        "recent_filings": recent_filings,
        "edgar_url": f"https://www.sec.gov/edgar/browse/?CIK={cik}",
    }


def _xml_child_text(elem: ET.Element, *names: str) -> str:
    cur: ET.Element | None = elem
    for name in names:
        if cur is None:
            return ""
        nxt: ET.Element | None = None
        for ch in cur:
            local = ch.tag.rsplit("}", 1)[-1]
            if local == name:
                nxt = ch
                break
        cur = nxt
    return (cur.text or "").strip() if cur is not None else ""


def parse_form4_xml(xml_text: str) -> tuple[float, float, int, int]:
    """Form 4 XML içindeki açık piyasa alım (`P`) ve satım (`S`) toplamlarını döndürür.

    RSU/opsiyon tahsisleri (`A`, `M`, `F`, `G`) gürültü yaratmaması için dışlanır.
    Dönüş: `(buy_usd, sell_usd, buy_count, sell_count)`.
    """
    if not xml_text or "<" not in xml_text:
        return 0.0, 0.0, 0, 0
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return 0.0, 0.0, 0, 0

    buy_usd = sell_usd = 0.0
    buy_cnt = sell_cnt = 0
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1] != "nonDerivativeTransaction":
            continue
        code = _xml_child_text(node, "transactionCoding", "transactionCode").upper()
        if code not in ("P", "S"):
            continue
        sh_s = _xml_child_text(node, "transactionAmounts", "transactionShares", "value")
        pr_s = _xml_child_text(node, "transactionAmounts", "transactionPricePerShare", "value")
        try:
            shares = float(sh_s)
            price = float(pr_s)
        except ValueError:
            continue
        if shares <= 0 or price <= 0:
            continue
        usd = shares * price
        if code == "P":
            buy_usd += usd
            buy_cnt += 1
        else:
            sell_usd += usd
            sell_cnt += 1
    return buy_usd, sell_usd, buy_cnt, sell_cnt


def _fetch_form4_net_summary(
    xml_urls: list[str],
    session: Any = None,
    timeout: int = 8,
    throttle: bool = True,
) -> dict[str, Any]:
    """Son 90 gün içinden en güncel birkaç Form 4 XML'ini özetler (hata halinde sessiz düşer)."""
    buy_usd = sell_usd = 0.0
    buy_cnt = sell_cnt = sampled = 0
    if not xml_urls:
        return {
            "insider_buy_usd_90d": 0.0,
            "insider_sell_usd_90d": 0.0,
            "insider_buy_count_90d": 0,
            "insider_sell_count_90d": 0,
            "insider_sampled_90d": 0,
        }
    http = session if session is not None else _SHARED_SEC_HTTP
    req_timeout = min(timeout, 4)
    deadline = time.monotonic() + FORM4_BUDGET_SEC
    for idx, url in enumerate(xml_urls[:FORM4_SAMPLE_LIMIT]):
        if time.monotonic() >= deadline:
            break
        if throttle and idx > 0:
            time.sleep(0.11)  # SEC 10 req/s sınırına saygı
        try:
            resp = http.get(url, headers=SEC_XML_HEADERS, timeout=req_timeout)
            resp.raise_for_status()
            b_u, s_u, b_c, s_c = parse_form4_xml(getattr(resp, "text", "") or "")
            buy_usd += b_u
            sell_usd += s_u
            buy_cnt += b_c
            sell_cnt += s_c
            sampled += 1
        except (requests.exceptions.RequestException, ValueError):
            continue
    return {
        "insider_buy_usd_90d": buy_usd,
        "insider_sell_usd_90d": sell_usd,
        "insider_buy_count_90d": buy_cnt,
        "insider_sell_count_90d": sell_cnt,
        "insider_sampled_90d": sampled,
    }


def detect_non_operating_warning(
    facts_data: dict[str, Any],
    subs_data: dict[str, Any],
    instrument_type: str = "",
) -> str:
    """ETF/ETN, çoklu ETN ihraççısı banka veya XBRL bilançosu olmayan kaydı tespit eder."""
    itype = (instrument_type or "").strip().upper()
    sic = str(subs_data.get("sic") or "").strip()
    sic_desc = str(subs_data.get("sic_desc") or "").lower()
    tickers_count = int(subs_data.get("tickers_count") or 0)

    if itype in ("ETF", "MUTUALFUND", "INDEX") or sic in ("6722", "6726") or any(
        kw in sic_desc for kw in ("investment office", "management investment", "etf", "etn")
    ):
        return "etf_etn"
    if sic.startswith("60") and tickers_count >= 5:
        return "etn_issuer"
    if (
        facts_data.get("cash") is None
        and facts_data.get("monthly_ocf") is None
        and facts_data.get("shares") is None
    ):
        return "no_xbrl"
    return ""


def _compact_num(val: float | None, prefix: str = "$") -> str:
    """Saf özet metni için kısa sayı biçimi (UI bağımsız)."""
    if val is None:
        return "—"
    neg = val < 0
    a = abs(float(val))
    if a >= 1e12:
        txt = "%.2fT" % (a / 1e12)
    elif a >= 1e9:
        txt = "%.2fB" % (a / 1e9)
    elif a >= 1e6:
        txt = "%.1fM" % (a / 1e6)
    elif a >= 1e3:
        txt = "%.1fK" % (a / 1e3)
    else:
        txt = "%.0f" % a
    return ("%s%s%s" % ("-" if neg else "", prefix, txt))


def format_xray_summary(data: dict[str, Any]) -> str:
    """SEC Röntgen sonucunu panoya kopyalanabilir temiz Markdown özetine çevirir."""
    if not isinstance(data, dict) or data.get("status") != "ok":
        return ""
    sym = str(data.get("symbol") or "").upper()
    cname = str(data.get("company_name") or sym)
    lines = [f"### SEC Röntgen · {sym} ({cname})"]
    cash_s = _compact_num(data.get("cash"))
    debt_s = _compact_num(data.get("debt"))
    cdate = data.get("cash_date") or "—"
    lines.append(f"- **Nakit / Borç ({cdate}):** {cash_s} / {debt_s}")

    if data.get("cash_positive"):
        runway_s = "Nakit üretiyor"
    elif data.get("runway_months") is not None:
        runway_s = "%.1f ay" % float(data["runway_months"])
    else:
        runway_s = "—"
    mocf = data.get("monthly_ocf")
    ocf_s = (
        ("+" if mocf >= 0 else "-") + _compact_num(abs(mocf)) + "/ay"
        if mocf is not None
        else "—"
    )
    lines.append(f"- **Runway / Aylık OCF:** {runway_s} ({ocf_s})")

    dil = data.get("dilution_1y_pct")
    dil_s = ("%+.1f%%" % float(dil)) if dil is not None else "—"
    lines.append(f"- **1Y Seyreltme:** {dil_s}")

    ch = data.get("cash_history") or []
    if len(ch) >= 2:
        trend = " → ".join(_compact_num(p.get("value")) for p in ch)
        lines.append(f"- **Nakit Trendi (4Ç):** {trend}")
    sh = data.get("shares_history") or []
    if len(sh) >= 2:
        trend = " → ".join(_compact_num(p.get("value"), prefix="") for p in sh)
        lines.append(f"- **Hisse Trendi (4Ç):** {trend}")

    d_cnt = int(data.get("dilution_count_180d") or 0)
    d_list = data.get("dilution_filings") or []
    if d_cnt > 0 and d_list:
        s3_s = f"{d_cnt} başvuru ({d_list[0]['form']} · {d_list[0]['date']})"
    else:
        s3_s = "Temiz (0)"
    lines.append(f"- **S-3 / 424B (180g):** {s3_s}")

    c8k = int(data.get("critical_8k_count_90d") or 0)
    c8k_list = data.get("critical_8k_90d") or []
    if c8k > 0 and c8k_list:
        c8k_s = f"{c8k} kayıt ({c8k_list[0].get('items_label') or c8k_list[0]['form']} · {c8k_list[0]['date']})"
    else:
        c8k_s = "Temiz (0)"
    lines.append(f"- **Kritik 8-K (90g):** {c8k_s}")

    f4 = int(data.get("form4_90d") or 0)
    r144 = int(data.get("rule144_90d") or 0)
    buy_usd = float(data.get("insider_buy_usd_90d") or 0.0)
    sell_usd = float(data.get("insider_sell_usd_90d") or 0.0)
    if buy_usd > 0 or sell_usd > 0:
        parts = []
        if buy_usd > 0:
            parts.append(f"+{_compact_num(buy_usd)} alım")
        if sell_usd > 0:
            parts.append(f"-{_compact_num(sell_usd)} satım")
        lines.append(f"- **Insider (90g):** {f4} Form 4 ({' / '.join(parts)}) · {r144} Rule 144")
    else:
        lines.append(f"- **Insider (90g):** {f4} Form 4 · {r144} Rule 144")

    if data.get("non_operating_warning"):
        lines.append(
            "- **Not:** Bu kayıt ETF/ETN ihraççısı veya XBRL bilançosu sunmayan bir kuruluş olabilir."
        )

    edgar_url = str(data.get("edgar_url") or "")
    if edgar_url:
        lines.append(f"- **EDGAR:** {edgar_url}")
    return "\n".join(lines)


def _load_ticker_map(session: Any = None, timeout: int = 10) -> dict[str, tuple[str, str]]:
    global _TICKER_MAP, _TICKER_TS
    now = time.time()
    with _LOCK:
        _load_tickers_disk_locked(now)
        if _TICKER_MAP and now - _TICKER_TS < TICKERS_TTL:
            return _TICKER_MAP
    with _TICKERS_FETCH_LOCK:
        now = time.time()
        with _LOCK:
            _load_tickers_disk_locked(now)
            if _TICKER_MAP and now - _TICKER_TS < TICKERS_TTL:
                return _TICKER_MAP
        http = session if session is not None else _SHARED_SEC_HTTP
        resp = http.get(TICKERS_URL, headers=SEC_HEADERS, timeout=timeout)
        resp.raise_for_status()
        raw = resp.json() or {}
        mapping: dict[str, tuple[str, str]] = {}
        if isinstance(raw, dict):
            for rec in raw.values():
                if not isinstance(rec, dict):
                    continue
                tk_sym = str(rec.get("ticker") or "").strip().upper()
                cik_raw = rec.get("cik_str")
                title = str(rec.get("title") or "").strip()
                if tk_sym and cik_raw is not None:
                    try:
                        mapping[tk_sym] = (f"{int(cik_raw):010d}", title)
                    except (TypeError, ValueError):
                        continue
        with _LOCK:
            _TICKER_MAP = mapping
            _TICKER_TS = now
        _save_tickers_disk()
        return mapping


def fetch_sec_xray(
    symbol: str,
    force: bool = False,
    session: Any = None,
    timeout: int = 12,
    instrument_type: str = "",
) -> dict[str, Any]:
    """Sembol için 5 kritik SEC röntgen sinyalini döner (24 saat bellek + disk önbellekli)."""
    sym = (symbol or "").strip().upper()
    if not is_sec_eligible_symbol(sym):
        return {"status": "unsupported", "symbol": sym}

    now = time.time()
    with _LOCK:
        _load_xray_disk_locked(now)
        if not force:
            hit = _XRAY_CACHE.get(sym)
            if hit and now - hit[0] < XRAY_TTL:
                _XRAY_CACHE.pop(sym)
                _XRAY_CACHE[sym] = hit
                return hit[1]
            fail_ts = _XRAY_FAIL_CACHE.get(sym)
            if fail_ts and now - fail_ts < XRAY_FAIL_TTL:
                return {"status": "error", "symbol": sym, "message": "SEC geçici olarak yanıt vermedi."}
        inflight = _XRAY_INFLIGHT.get(sym)
        if inflight is None:
            ev = threading.Event()
            box: dict[str, Any] = {}
            _XRAY_INFLIGHT[sym] = (ev, box)
            is_leader = True
        else:
            ev, box = inflight
            is_leader = False

    if not is_leader:
        ev.wait()
        res = box.get("result")
        if isinstance(res, dict):
            return res
        return {"status": "error", "symbol": sym, "message": "SEC isteği tamamlanamadı."}

    out: dict[str, Any] = {"status": "error", "symbol": sym, "message": "SEC yanıt vermedi."}
    try:
        http: Any = session if session is not None else _SHARED_SEC_HTTP
        tmap = _load_ticker_map(session=http, timeout=timeout)
        entry = tmap.get(sym) or tmap.get(sym.replace(".", "-"))
        if not entry:
            out = {"status": "not_found", "symbol": sym}
            return out
        cik, title = entry
        r_facts = http.get(FACTS_URL.format(cik=cik), headers=SEC_HEADERS, timeout=timeout)
        r_facts.raise_for_status()
        r_subs = http.get(SUBMISSIONS_URL.format(cik=cik), headers=SEC_HEADERS, timeout=timeout)
        r_subs.raise_for_status()
        facts_data = parse_company_facts(r_facts.json() or {})
        subs_data = parse_submissions(r_subs.json() or {}, cik)
        warning = detect_non_operating_warning(
            facts_data, subs_data, instrument_type=instrument_type
        )
        form4_urls = subs_data.pop("form4_xml_urls", [])
        insider_net = (
            _fetch_form4_net_summary(
                form4_urls,
                session=http,
                timeout=timeout,
                throttle=session is None,
            )
            if form4_urls and not warning
            else _fetch_form4_net_summary([], session=http, timeout=timeout, throttle=False)
        )
        out = {
            "status": "ok",
            "symbol": sym,
            "company_name": subs_data.get("company_name") or title,
            "cik": cik,
            "non_operating_warning": warning,
            **facts_data,
            **subs_data,
            **insider_net,
        }
        with _LOCK:
            _lru_put_xray(sym, now, out)
            _XRAY_FAIL_CACHE.pop(sym, None)
        _save_xray_disk()
        return out
    except (requests.exceptions.RequestException, ValueError) as exc:
        log.warning("SEC X-Ray %s hatası: %s", sym, exc)
        with _LOCK:
            _XRAY_FAIL_CACHE[sym] = now
        out = {"status": "error", "symbol": sym, "message": str(exc)}
        return out
    finally:
        box["result"] = out
        with _LOCK:
            if _XRAY_INFLIGHT.get(sym) == (ev, box):
                _XRAY_INFLIGHT.pop(sym, None)
        ev.set()
