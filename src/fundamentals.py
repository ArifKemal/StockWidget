"""Temel veri (fundamentals) yanıtlarını güvenli iç şemaya çevirir (saf, Tk yok)."""
import datetime
import math
from typing import Any

import i18n

JsonDict = dict[str, Any]


def _num(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, dict):
        value = value.get("raw")
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(float(value)) else None
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _text(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("fmt") or value.get("raw")
    return str(value or "").strip()[:80]


def _first_dict(*values: Any) -> JsonDict:
    for value in values:
        if isinstance(value, dict) and value:
            return value
    return {}


def _date_ts(value: Any) -> float | None:
    """Yahoo tarih alanından (`{raw, fmt}`, epoch veya ISO `YYYY-MM-DD`) UTC epoch üretir."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, dict):
        raw = value.get("raw")
        if raw is not None and not isinstance(raw, bool):
            ts = _date_ts(raw)
            if ts is not None:
                return ts
        fmt = value.get("fmt")
        if fmt is not None:
            return _date_ts(fmt)
        return None
    if isinstance(value, (int, float)):
        num = float(value)
        if not math.isfinite(num) or num <= 0:
            return None
        if num > 1e11:
            num /= 1000.0
        return num
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if len(text) >= 10 and text[4] == "-" and text[7] == "-":
            try:
                day = datetime.date.fromisoformat(text[:10])
                dt = datetime.datetime(
                    day.year, day.month, day.day, tzinfo=datetime.timezone.utc
                )
                return dt.timestamp()
            except ValueError:
                pass
        num_val = _num(text)
        if num_val is not None and num_val > 0:
            if num_val > 1e11:
                num_val /= 1000.0
            return num_val
    return None


def _next_earnings_date(value: Any) -> float | None:
    """Tek veya aralık biçimindeki `earningsDate` alanından sonraki tarihi çıkarır."""
    if isinstance(value, (list, tuple)):
        dates = [ts for ts in (_date_ts(item) for item in value) if ts is not None]
        return min(dates) if dates else None
    return _date_ts(value)


def parse_fundamentals(payload: Any, symbol: str = "") -> JsonDict | None:
    """Yahoo quote/quoteSummary benzeri payload'dan temel verileri çıkarır.

    Hem `quoteResponse.result[0]` düz şekli hem `quoteSummary.result[0]`
    modülleri kabul edilir. Alanların bir kısmı eksik olabilir; anlamlı hiçbir
    temel alan yoksa None döner.
    """
    if not isinstance(payload, dict):
        return None
    row: JsonDict = {}
    earnings_date: float | None = None
    earnings_eps: float | None = None
    ex_dividend_date: float | None = None

    result = ((payload.get("quoteResponse") or {}).get("result")
              if isinstance(payload.get("quoteResponse"), dict) else None)
    if isinstance(result, list) and result and isinstance(result[0], dict):
        row = result[0]
        earnings_date = _next_earnings_date(
            row.get("earningsTimestampStart") or row.get("earningsTimestamp")
        )
        earnings_eps = _num(row.get("earningsAverage"))
        ex_dividend_date = _date_ts(row.get("exDividendDate"))
    else:
        result = ((payload.get("quoteSummary") or {}).get("result")
                  if isinstance(payload.get("quoteSummary"), dict) else None)
        if isinstance(result, list) and result and isinstance(result[0], dict):
            root = result[0]
            summary = _first_dict(root.get("summaryDetail"), root.get("price"))
            stats = _first_dict(root.get("defaultKeyStatistics"))
            fin = _first_dict(root.get("financialData"))
            profile = _first_dict(root.get("assetProfile"))
            price = _first_dict(root.get("price"))
            cal = _first_dict(root.get("calendarEvents"))
            cal_earnings = _first_dict(cal.get("earnings"))
            earnings_date = _next_earnings_date(cal_earnings.get("earningsDate"))
            earnings_eps = _num(
                cal_earnings.get("earningsAverage")
                or cal_earnings.get("epsEstimate")
            )
            ex_dividend_date = _date_ts(
                cal.get("exDividendDate") or summary.get("exDividendDate")
            )
            row = {
                "trailingPE": summary.get("trailingPE"),
                "forwardPE": summary.get("forwardPE"),
                "marketCap": (summary.get("marketCap") or stats.get("marketCap")
                        or price.get("marketCap")),
                "dividendYield": summary.get("dividendYield"),
                "beta": summary.get("beta") or stats.get("beta"),
                "currency": price.get("currency"),
                "longName": price.get("longName"),
                "sector": profile.get("sector"),
                "industry": profile.get("industry"),
                "currentPrice": fin.get("currentPrice"),
            }
    if not row:
        return None
    dividend_yield = _num(row.get("trailingAnnualDividendYield"))
    if dividend_yield is None:
        dividend_yield = _num(row.get("dividendYield"))
        # v7 quote endpoint yüzde puanı verir (0.31 = %0,31); quoteSummary raw
        # alanı ise oran verir (0.0031). Alanın endpoint anlamını kullan;
        # büyüklük heuristic'i düşük yield'leri 100x hatalı gösterebilir.
        if dividend_yield is not None and "quoteResponse" in payload:
            dividend_yield /= 100.0
    out: JsonDict = {
        "symbol": str(row.get("symbol") or symbol or "").upper(),
        "name": _text(row.get("longName") or row.get("shortName")),
        "currency": _text(row.get("currency")).upper(),
        "pe": _num(row.get("trailingPE")),
        "forward_pe": _num(row.get("forwardPE")),
        "market_cap": _num(row.get("marketCap")),
        "dividend_yield": dividend_yield,
        "beta": _num(row.get("beta")),
        "sector": _text(row.get("sector")),
        "industry": _text(row.get("industry")),
        "earnings_date": earnings_date,
        "earnings_eps": earnings_eps,
        "ex_dividend_date": ex_dividend_date,
    }
    meaningful = any(
        out.get(key) is not None
        for key in (
            "pe",
            "forward_pe",
            "market_cap",
            "dividend_yield",
            "beta",
            "earnings_date",
            "ex_dividend_date",
        )
    )
    return out if meaningful else None


def compact_number(value: float | None, currency: str = "") -> str:
    """Piyasa değeri için kısa gösterim (TR: 3,4Mr, EN: $3.4B)."""
    if value is None:
        return "—"
    absval = abs(value)
    if i18n.get_language() == "en":
        sym = "$" if currency == "USD" else (currency + " " if currency else "")
        sign = "-" if value < 0 else ""
        for limit, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
            if absval >= limit:
                return "%s%s%.1f%s" % (sign, sym, absval / limit, suffix)
        return "%s%s%.0f" % (sign, sym, absval)
    for limit, suffix in ((1e12, "Tn"), (1e9, "Mr"), (1e6, "Mn")):
        if absval >= limit:
            text = ("%.1f" % (value / limit)).replace(".", ",") + suffix
            return (currency + " " + text).strip()
    return (currency + " " + "%.0f" % value).strip()
