"""Yahoo/Nasdaq fiyat indirme ve normalize etme (saf, Tk yok)."""
import datetime
import logging
from typing import Any, Callable
from zoneinfo import ZoneInfo

import requests

from data_parse import _to_float, parse_dividends, parse_splits
from data_sources import (NASDAQ_ASSET_CLASSES, NASDAQ_HEADERS,
                          is_nasdaq_symbol, nasdaq_chart_url,
                          nasdaq_info_url, parse_nasdaq_chart,
                          parse_nasdaq_info)
from market_calendar import exchange_profile
from market_time import bar_session, session_epoch_range
from net import _http_get as _net_http_get
from sw_types import QuoteDict

JsonDict = dict[str, Any]
log = logging.getLogger("stockwidget")
NASDAQ_TZ = ZoneInfo("America/New_York")

API_URL = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           "{s}?interval=5m")


def quote_url(symbol: str, include_prepost: bool = True, et: Any = None) -> str:
    """Yahoo grafik URL'i: son/aktif işlem gününün 04:00–20:00 ET penceresi.

    `range=1d` piyasa öncesi saatlerde önceki seansa düşebiliyor; bu yüzden
    pencere açıkça `period1`/`period2` ile verilir. Ek istek yapılmaz.
    """
    url = API_URL.format(s=symbol)
    start, end = session_epoch_range(et)
    url += "&period1=%d&period2=%d" % (start, end)
    url += "&events=div%2Csplits"
    if include_prepost:
        url += "&includePrePost=true"
    return url


def is_us_exchange(meta: JsonDict | None, symbol: str = "") -> bool:
    """PÖ/PS rozetinin anlamlı olduğu ABD hisse piyasası mı?

    `exchange_profile` ile aynı kuralları kullanır: borsa kodu, New York saat
    dilimi veya tam borsa adı. Meta tamamen boşsa eski davranış korunur.
    """
    meta = meta or {}
    profile = exchange_profile(meta, symbol)
    if profile == "us":
        return True
    if profile in ("tr", "crypto"):
        return False
    has_info = any(meta.get(key) for key in
                   ("exchange_code", "exchangeName", "exchange",
                    "timezone", "exchangeTimezoneName", "fullExchangeName"))
    return not has_info


def _str_or_empty(value: Any) -> str:
    return value if isinstance(value, str) else ""


def fetch_quote(symbol: str, include_prepost: bool = True,
                http_get: Callable[..., Any] | None = None) -> QuoteDict:
    if http_get is None:
        http_get = _net_http_get
    url = quote_url(symbol, include_prepost)
    resp = http_get(url, timeout=10)
    resp.raise_for_status()
    data = resp.json()
    chart = (data or {}).get("chart") or {}
    result = chart.get("result") or []
    if not result or not isinstance(result[0], dict):
        raise ValueError("no data")
    meta = result[0].get("meta") or {}
    events = result[0].get("events") or {}
    dividends = parse_dividends(events)
    splits = parse_splits(events)
    price = _to_float(meta.get("regularMarketPrice"))
    prev = (_to_float(meta.get("chartPreviousClose"))
            or _to_float(meta.get("previousClose")))
    if price is None or price <= 0 or prev is None or prev <= 0:
        raise ValueError("missing fields")
    # Aynı yanıttan detay alanları — ekstra istek yok
    try:
        quote = result[0]["indicators"]["quote"][0]
    except (KeyError, IndexError, TypeError):
        quote = {}
    raw_stamps = result[0].get("timestamp")
    if not isinstance(raw_stamps, list):
        raw_stamps = []
    arr = {
        "close": quote.get("close") or [],
        "open": quote.get("open") or [],
        "high": quote.get("high") or [],
        "low": quote.get("low") or [],
        "volume": quote.get("volume") or [],
    }
    n_raw = len(arr["close"])
    stamps = (raw_stamps + [None] * n_raw)[:n_raw]

    def _at(key, i):
        a = arr[key]
        return a[i] if i < len(a) else None

    rows = []
    for i in range(n_raw):
        c = _to_float(arr["close"][i])
        if c is None:
            continue
        o = _to_float(_at("open", i))
        o = c if o is None else o
        h = _to_float(_at("high", i))
        lo_ = _to_float(_at("low", i))
        h = max(o, c, h if h is not None else o)
        lo_ = min(o, c, lo_ if lo_ is not None else o)
        rows.append((_to_float(stamps[i]), c, o, h, lo_,
                     _to_float(_at("volume", i))))

    us_exchange = is_us_exchange(meta, symbol)
    if not include_prepost and us_exchange:
        # Seans dışı kapalıyken yalnız ABD PÖ/PS barları grafiğe karışmasın.
        # BIST/kripto barları NYSE takvimine göre filtrelenemez.
        rows = [r for r in rows if r[0] is None or bar_session(r[0]) is None]

    # Seans dışı (piyasa öncesi/sonrası) fiyat: grafiği besleyen son bar.
    # Böylece kart ve detaydaki fiyat, grafiğin bittiği noktayla birebir aynı
    # olur; piyasa kapandıktan sonra da "kapanışta takılı" görünmez.
    ext_session = None
    ext_price = ext_pct = ext_abs = None
    last_bar_ts = _to_float(rows[-1][0]) if rows else None
    if include_prepost and rows and us_exchange:
        ext_session = bar_session(rows[-1][0])
        if ext_session:
            ext_price = float(rows[-1][1])
            # Seans dışı değişim, sitelerde olduğu gibi son normal seans
            # kapanışına (`price`) göre. `prev` bir önceki günün kapanışıdır;
            # PÖ/PS'de taban olarak kullanılırsa yüzde yanlış çıkar.
            ext_pct = (ext_price / float(price) - 1.0) * 100.0
            ext_abs = ext_price - float(price)
    if len(rows) > 60:
        step = (len(rows) - 1) / 59.0
        idx = list(dict.fromkeys(int(round(i * step)) for i in range(60)))
        rows = [rows[i] for i in idx]
    closes = [r[1] for r in rows]
    spark_times = ([r[0] for r in rows] if stamps and stamps[0] is not None
                   else [])
    spark_volumes = [r[5] or 0 for r in rows]
    spark_ohlc = [(r[2], r[3], r[4], r[1]) for r in rows]
    highs = [h for h in quote.get("high") or [] if h is not None]
    lows = [lo for lo in quote.get("low") or [] if lo is not None]
    opens = [o for o in quote.get("open") or [] if o is not None]
    volumes = [v for v in quote.get("volume") or [] if v]
    day_high = meta.get("regularMarketDayHigh") or (max(highs) if highs else None)
    day_low = meta.get("regularMarketDayLow") or (min(lows) if lows else None)
    volume = meta.get("regularMarketVolume") or (sum(volumes) if volumes else None)

    return {
        "symbol": symbol,
        "name": meta.get("shortName") or meta.get("longName") or symbol,
        "currency": meta.get("currency") or "USD",
        "exchange": meta.get("fullExchangeName") or meta.get("exchangeName") or "",
        "exchange_code": _str_or_empty(meta.get("exchangeName")),
        "market_state": _str_or_empty(meta.get("marketState")),
        "timezone": _str_or_empty(meta.get("exchangeTimezoneName")),
        "instrument_type": _str_or_empty(meta.get("instrumentType")),
        "quote_ts": _to_float(meta.get("regularMarketTime")),
        "bar_ts": last_bar_ts,
        "price": float(price),
        "prev_close": float(prev),
        "change_pct": (float(price) / float(prev) - 1.0) * 100.0,
        "change_abs": float(price) - float(prev),
        "ext_session": ext_session,
        "ext_price": ext_price,
        "ext_change_pct": ext_pct,
        "ext_change_abs": ext_abs,
        "open": _to_float(opens[0]) if opens else None,
        "day_high": _to_float(day_high),
        "day_low": _to_float(day_low),
        "high_52w": _to_float(meta.get("fiftyTwoWeekHigh")),
        "low_52w": _to_float(meta.get("fiftyTwoWeekLow")),
        "volume": _to_float(volume),
        "spark": closes,
        "spark_times": spark_times,
        "spark_volumes": spark_volumes,
        "spark_ohlc": spark_ohlc,
        "dividends": dividends,
        "splits": splits,
        "source": "yahoo",
        "source_label": "Yahoo Finance",
        "delayed": False,
    }


def fetch_fallback_quote(symbol: str, include_prepost: bool = True,
                         http_get: Callable[..., Any] | None = None) -> QuoteDict | None:
    """Yahoo başarısız olursa Nasdaq'ın anahtarsız verisini dene.

    Fiyat ve timestamp güncel ``/info`` endpoint'inden alınır; sparkline
    ``/chart`` endpoint'inden eklenir. Yalnız sade ABD sembolleri için
    çalışır; hisse endpoint'i boş dönerse ETF endpoint'i denenir. Ağ/parse
    hataları yutulur; çağıran taraf sonucu ``None`` olarak görür ve normal
    hata yoluna döner.
    """
    if http_get is None:
        http_get = _net_http_get
    if not is_nasdaq_symbol(symbol):
        return None
    try:
        today = datetime.datetime.now(NASDAQ_TZ).date()
        for assetclass in NASDAQ_ASSET_CLASSES:
            url = nasdaq_info_url(symbol, assetclass)
            try:
                resp = http_get(url, timeout=10, headers=NASDAQ_HEADERS)
                resp.raise_for_status()
                quote = parse_nasdaq_info(resp.json(), symbol)
            except requests.exceptions.HTTPError as exc:
                status = getattr(getattr(exc, "response", None), "status_code", 0)
                if status == 429:
                    log.warning("%s: Nasdaq 429; yedek denemesi durdu", symbol)
                    return None
                log.debug("%s: Nasdaq info hatası (%s): %s",
                          symbol, assetclass, exc)
                continue
            except (requests.exceptions.RequestException,
                    TypeError, ValueError, KeyError) as exc:
                log.debug("%s: Nasdaq info ayrıştırma/ağ hatası (%s): %s",
                          symbol, assetclass, exc)
                continue
            if not include_prepost:
                # Seans dışı kapalıysa kart yalnız normal kapanışı gösterir;
                # Yahoo yolundaki `include_prepost` davranışıyla aynı.
                for key in ("ext_session", "ext_price", "ext_change_pct",
                            "ext_change_abs"):
                    quote[key] = None
            try:
                chart_url = nasdaq_chart_url(
                    symbol, assetclass, today=today)
                chart_resp = http_get(
                    chart_url, timeout=10, headers=NASDAQ_HEADERS)
                chart_resp.raise_for_status()
                chart = parse_nasdaq_chart(chart_resp.json(), symbol)
                for key in ("spark", "spark_times", "spark_volumes",
                            "spark_ohlc", "open", "day_high", "day_low"):
                    quote[key] = chart[key]
            except (requests.exceptions.RequestException,
                    TypeError, ValueError, KeyError) as exc:
                log.debug("%s: Nasdaq chart alınamadı (%s): %s",
                          symbol, assetclass, exc)
            return quote
    except Exception as exc:
        log.warning("%s: Nasdaq yedeği beklenmeyen hata: %s", symbol, exc)
        return None
    return None
