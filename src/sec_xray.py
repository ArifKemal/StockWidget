"""SEC EDGAR tabanlı ABD hissesi '5 Saniyelik Röntgen' motoru (saf veri/parser, Tk yok).

Ücretsiz ve API anahtarsız resmi SEC EDGAR JSON uçlarını kullanır:
  - company_tickers.json (ticker -> 10 haneli CIK, 24 saat önbellekli)
  - data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json (nakit, borç, nakit yakımı, seyreltme)
  - data.sec.gov/submissions/CIK{cik}.json (son 180 gün S-3/424B/Form 4/144/8-K/10-Q)
"""

from __future__ import annotations

import datetime
import re
import threading
import time
from typing import Any

import requests

SEC_USER_AGENT = "StockWidgetDesktop admin@stockwidget-app.org"
SEC_HEADERS = {
    "User-Agent": SEC_USER_AGENT,
    "Accept": "application/json",
    "Accept-Encoding": "gzip, deflate",
}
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
PERIODIC_FORMS = frozenset({"10-Q", "10-K", "20-F", "6-K", "8-K"})

_US_SIMPLE_RE = re.compile(r"^[A-Z]{1,5}(?:[.-][A-Z])?$")

_LOCK = threading.Lock()
_TICKER_MAP: dict[str, tuple[str, str]] = {}
_TICKER_TS: float = 0.0
_XRAY_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_XRAY_FAIL_CACHE: dict[str, float] = {}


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


def parse_company_facts(facts: dict[str, Any]) -> dict[str, Any]:
    """SEC companyfacts JSON'undan nakit, borç, runway ve 1Y seyreltme çıkarır."""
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
    }


def parse_submissions(
    subs: dict[str, Any],
    cik: str,
    today: datetime.date | None = None,
) -> dict[str, Any]:
    """SEC submissions JSON'undan son 180 gün seyreltme, insider ve önemli bildirimleri çıkarır."""
    now_d = today or datetime.date.today()
    recent = (subs.get("filings") or {}).get("recent") or {}
    forms = recent.get("form") or []
    dates = recent.get("filingDate") or []
    accns = recent.get("accessionNumber") or []
    docs = recent.get("primaryDocument") or []
    cik_num = str(int(cik)) if cik.isdigit() else cik.lstrip("0")

    dilution_hits: list[dict[str, str]] = []
    form4_90d = 0
    rule144_90d = 0
    recent_filings: list[dict[str, str]] = []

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
        if age <= 180 and form in DILUTION_FORMS:
            dilution_hits.append({"form": form, "date": fdate.isoformat(), "url": url})
        if age <= 90 and form in INSIDER_FORMS:
            form4_90d += 1
        if age <= 90 and form in RULE144_FORMS:
            rule144_90d += 1
        if len(recent_filings) < 6 and (form in PERIODIC_FORMS or form in DILUTION_FORMS):
            recent_filings.append({"form": form, "date": fdate.isoformat(), "url": url})

    return {
        "company_name": str(subs.get("name") or ""),
        "cik": cik,
        "dilution_filings": dilution_hits[:5],
        "dilution_count_180d": len(dilution_hits),
        "form4_90d": form4_90d,
        "rule144_90d": rule144_90d,
        "recent_filings": recent_filings,
        "edgar_url": f"https://www.sec.gov/edgar/browse/?CIK={cik}",
    }


def _load_ticker_map(session: Any = None, timeout: int = 10) -> dict[str, tuple[str, str]]:
    global _TICKER_MAP, _TICKER_TS
    now = time.time()
    with _LOCK:
        if _TICKER_MAP and now - _TICKER_TS < TICKERS_TTL:
            return _TICKER_MAP
    http = session if session is not None else requests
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
    return mapping


def fetch_sec_xray(
    symbol: str,
    force: bool = False,
    session: Any = None,
    timeout: int = 12,
) -> dict[str, Any]:
    """Sembol için 5 kritik SEC röntgen sinyalini döner (24 saat önbellekli)."""
    sym = (symbol or "").strip().upper()
    if not is_sec_eligible_symbol(sym):
        return {"status": "unsupported", "symbol": sym}

    now = time.time()
    with _LOCK:
        if not force:
            hit = _XRAY_CACHE.get(sym)
            if hit and now - hit[0] < XRAY_TTL:
                return hit[1]
            fail_ts = _XRAY_FAIL_CACHE.get(sym)
            if fail_ts and now - fail_ts < XRAY_FAIL_TTL:
                return {"status": "error", "symbol": sym, "message": "SEC geçici olarak yanıt vermedi."}

    try:
        tmap = _load_ticker_map(session=session, timeout=timeout)
        entry = tmap.get(sym) or tmap.get(sym.replace(".", "-"))
        if not entry:
            return {"status": "not_found", "symbol": sym}
        cik, title = entry
        http = session if session is not None else requests
        r_facts = http.get(FACTS_URL.format(cik=cik), headers=SEC_HEADERS, timeout=timeout)
        r_facts.raise_for_status()
        r_subs = http.get(SUBMISSIONS_URL.format(cik=cik), headers=SEC_HEADERS, timeout=timeout)
        r_subs.raise_for_status()
        facts_data = parse_company_facts(r_facts.json() or {})
        subs_data = parse_submissions(r_subs.json() or {}, cik)
        out: dict[str, Any] = {
            "status": "ok",
            "symbol": sym,
            "company_name": subs_data.get("company_name") or title,
            "cik": cik,
            **facts_data,
            **subs_data,
        }
        with _LOCK:
            if len(_XRAY_CACHE) >= XRAY_CACHE_MAX:
                _XRAY_CACHE.clear()
            _XRAY_CACHE[sym] = (now, out)
            _XRAY_FAIL_CACHE.pop(sym, None)
        return out
    except (requests.exceptions.RequestException, ValueError) as exc:
        with _LOCK:
            _XRAY_FAIL_CACHE[sym] = now
        return {"status": "error", "symbol": sym, "message": str(exc)}
