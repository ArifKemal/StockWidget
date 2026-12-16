"""Yahoo dışı, anahtarsız yedek fiyat kaynağı (Nasdaq public API).

Bu modül yalnız veri dönüşümünü yapar; ağ çağrısı `stock_widget._http_get`
üzerinden yapılır. Kaynak gecikmeli olabilir; dönen sözlükte
`source="nasdaq"` ve `delayed` işareti bulunur.
"""

from __future__ import annotations

import datetime as _dt
import re
import time
from zoneinfo import ZoneInfo

NASDAQ_CHART_URL = (
    "https://api.nasdaq.com/api/quote/{symbol}/chart"
    "?assetclass={assetclass}&fromdate={start}&todate={end}"
)
NASDAQ_INFO_URL = (
    "https://api.nasdaq.com/api/quote/{symbol}/info"
    "?assetclass={assetclass}"
)
NASDAQ_ASSET_CLASSES = ("stocks", "etf")
NASDAQ_HEADERS = {"Accept": "application/json, text/plain, */*"}
NASDAQ_TZ = ZoneInfo("America/New_York")

_SYMBOL_RE = re.compile(r"^[A-Z]{1,5}$")


def is_nasdaq_symbol(symbol):
    """Nasdaq yedeğinin anlamlı olduğu sade ABD sembolü mü?

    BIST (``.IS``), kripto (``-USD``) ve noktalı sınıf sembolleri (``BRK.B``)
    bu yedeğin kapsamı dışında bırakılır.
    """
    return bool(_SYMBOL_RE.match(str(symbol or "").strip().upper()))


def nasdaq_chart_url(symbol, assetclass, days=120, today=None):
    """Nasdaq chart endpoint'i için tarih aralıklı URL üretir."""
    end = today or _dt.date.today()
    start = end - _dt.timedelta(days=max(1, int(days)))
    return NASDAQ_CHART_URL.format(
        symbol=str(symbol).strip().upper(),
        assetclass=assetclass,
        start=start.isoformat(),
        end=end.isoformat(),
    )


def nasdaq_info_url(symbol, assetclass):
    """Nasdaq anlık/güncel quote endpoint'i için URL üretir."""
    return NASDAQ_INFO_URL.format(
        symbol=str(symbol).strip().upper(),
        assetclass=assetclass,
    )


def _parse_et_timestamp(value):
    """``Dec 2, 2026 1:53 PM ET`` biçimini epoch saniyesine çevirir."""
    text = str(value or "").strip()
    if text.endswith(" ET"):
        text = text[:-3]
    for fmt in ("%b %d, %Y %I:%M %p", "%b %d, %Y %H:%M"):
        try:
            parsed = _dt.datetime.strptime(text, fmt)
        except ValueError:
            continue
        return parsed.replace(tzinfo=NASDAQ_TZ).timestamp()
    return None


def _to_float(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "").replace("$", "").replace("%", "")
    if text in ("", "N/A", "--", "None"):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _downsample(rows, limit=60):
    if len(rows) <= limit:
        return rows
    step = (len(rows) - 1) / float(limit - 1)
    idx = list(dict.fromkeys(int(round(i * step)) for i in range(limit)))
    return [rows[i] for i in idx]


def _quote_fields(node):
    """Nasdaq quote düğümünden fiyat/önceki kapanış/değişim üretir."""
    if not isinstance(node, dict):
        return None
    price = _to_float(node.get("lastSalePrice"))
    if price is None or price <= 0:
        return None
    net = _to_float(node.get("netChange"))
    prev = price - net if net is not None else price
    if prev <= 0:
        prev = price
    pct = _to_float(node.get("percentageChange"))
    if pct is None:
        pct = (price / prev - 1.0) * 100.0 if prev else 0.0
    return {
        "price": float(price),
        "prev": float(prev),
        "change_pct": float(pct),
        "change_abs": float(price) - float(prev),
        "net": net,
    }


def parse_nasdaq_info(payload, symbol):
    """Nasdaq ``/info`` JSON'unu güncel quote sözlüğüne çevirir.

    Chart endpoint'i günlük kapanışları döndürdüğü için fiyat/timestamp
    bayatlayabiliyor. ``/info`` endpoint'i ise ``lastSalePrice`` ile birlikte
    ``lastTradeTimestamp`` ve ``isRealTime`` veriyor; bu yüzden fiyat ve
    tazelik buradan alınır. Sparkline ayrı chart çağrısıyla eklenir.

    PÖ/PS sırasında Nasdaq ``primaryData`` seans dışı fiyatı, ``secondaryData``
    ise son normal kapanışı taşır. Kart normal kapanışı ``price``, seans dışı
    fiyatı ``ext_price`` olarak alır; böylece PÖ/PS rozeti doğru hesaplanır.
    """
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        raise ValueError("Nasdaq verisi yok")
    primary = data.get("primaryData")
    if not isinstance(primary, dict):
        raise ValueError("Nasdaq quote verisi yok")
    current = _quote_fields(primary)
    if current is None:
        raise ValueError("Nasdaq fiyatı yok")

    status = str(data.get("marketStatus") or "").strip()
    upper = status.upper()
    extended = "PRE" in upper or "AFTER" in upper or "POST" in upper
    regular = current
    ext = None
    ext_session = None
    if extended:
        secondary = _quote_fields(data.get("secondaryData"))
        if secondary is not None:
            regular = secondary
            ext = current
            ext_session = "pre" if "PRE" in upper else "post"

    quote_ts = _parse_et_timestamp(primary.get("lastTradeTimestamp"))
    if quote_ts is None:
        quote_ts = time.time()
    is_real_time = bool(primary.get("isRealTime"))
    exchange = str(data.get("exchange") or "NASDAQ").strip().upper()
    return {
        "symbol": str(symbol).strip().upper(),
        "name": data.get("companyName") or symbol,
        "currency": "USD",
        "exchange": exchange,
        "exchange_code": exchange,
        "market_state": status,
        "timezone": "America/New_York",
        "instrument_type": "",
        "quote_ts": quote_ts,
        "bar_ts": quote_ts,
        "price": regular["price"],
        "prev_close": regular["prev"],
        "change_pct": regular["change_pct"],
        "change_abs": regular["change_abs"],
        "ext_session": ext_session,
        "ext_price": ext["price"] if ext else None,
        "ext_change_pct": ext["change_pct"] if ext else None,
        "ext_change_abs": ext["change_abs"] if ext else None,
        "open": None,
        "day_high": None,
        "day_low": None,
        "high_52w": None,
        "low_52w": None,
        "volume": _to_float(primary.get("volume")),
        "spark": [],
        "spark_times": [],
        "spark_volumes": [],
        "spark_ohlc": [],
        "dividends": [],
        "splits": [],
        "source": "nasdaq",
        "source_label": "Nasdaq",
        "delayed": not is_real_time,
    }


def parse_nasdaq_chart(payload, symbol):
    """Nasdaq chart JSON'unu uygulamanın quote sözlüğüne çevirir.

    Geçersiz/boş yanıtta ``ValueError`` yükseltir. Fiyat ve önceki kapanış
    yoksa son iki günlük kapanıştan türetilir; bu yüzden en az bir geçerli
    kapanış satırı gerekir.
    """
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        raise ValueError("Nasdaq verisi yok")
    raw_rows = data.get("chart")
    if not isinstance(raw_rows, list):
        raise ValueError("Nasdaq grafiği yok")

    rows = []
    for item in raw_rows:
        if not isinstance(item, dict):
            continue
        z = item.get("z") or {}
        if not isinstance(z, dict):
            continue
        close = _to_float(z.get("close"))
        if close is None or close <= 0:
            continue
        open_ = _to_float(z.get("open"))
        open_ = close if open_ is None else open_
        high = _to_float(z.get("high"))
        low = _to_float(z.get("low"))
        high = max(open_, close, high if high is not None else open_)
        low = min(open_, close, low if low is not None else open_)
        ts = _to_float(item.get("x"))
        ts = ts / 1000.0 if ts is not None else None
        rows.append((ts, close, open_, high, low,
                     _to_float(z.get("volume"))))

    if not rows:
        raise ValueError("Nasdaq fiyat satırı yok")
    rows.sort(key=lambda row: row[0] if row[0] is not None else 0.0)
    rows = _downsample(rows, 60)

    price = _to_float(data.get("lastSalePrice"))
    if price is None or price <= 0:
        price = rows[-1][1]
    prev = _to_float(data.get("previousClose"))
    if prev is None or prev <= 0:
        prev = rows[-2][1] if len(rows) > 1 else price
    if prev <= 0:
        prev = price

    last_ts = rows[-1][0]
    if last_ts is None:
        last_ts = time.time()
    spark_times = ([row[0] for row in rows] if rows[0][0] is not None
                   else [])
    return {
        "symbol": str(symbol).strip().upper(),
        "name": data.get("company") or data.get("symbol") or symbol,
        "currency": "USD",
        "exchange": "NASDAQ",
        "exchange_code": "NASDAQ",
        "market_state": "",
        "timezone": "America/New_York",
        "instrument_type": "",
        "quote_ts": last_ts,
        "bar_ts": last_ts,
        "price": float(price),
        "prev_close": float(prev),
        "change_pct": (float(price) / float(prev) - 1.0) * 100.0,
        "change_abs": float(price) - float(prev),
        "ext_session": None,
        "ext_price": None,
        "ext_change_pct": None,
        "ext_change_abs": None,
        "open": rows[-1][2],
        "day_high": rows[-1][3],
        "day_low": rows[-1][4],
        "high_52w": None,
        "low_52w": None,
        "volume": rows[-1][5],
        "spark": [row[1] for row in rows],
        "spark_times": spark_times,
        "spark_volumes": [row[5] or 0 for row in rows],
        "spark_ohlc": [(row[2], row[3], row[4], row[1])
                       for row in rows],
        "dividends": [],
        "splits": [],
        "source": "nasdaq",
        "source_label": "Nasdaq",
        "delayed": True,
    }
