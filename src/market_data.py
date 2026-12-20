"""Zaman serisi (1H/1A/1Y), temel veriler (quoteSummary) ve sembol çözümleme.

Ağ çağrıları ve disk/bellek önbelleği burada toplanır; `stock_widget` modülü
geriye dönük uyumluluk için aynı isimleri yeniden dışa aktarır.
"""
from __future__ import annotations

import json
import sys
import threading
import time
from typing import Any, Callable
import urllib.parse

import requests

from config_store import _atomic_write_json, symbol_candidates
from data_parse import (
    _to_float, parse_dividends, parse_splits,
    series_data_clean as _series_data_clean)
from fundamentals import parse_fundamentals
from net import _http_get as _net_http_get
from sw_types import QuoteDict

JsonDict = dict[str, Any]


def _swm() -> Any:
    return sys.modules.get("stock_widget")


def _get(url: str, **kwargs: Any) -> Any:
    sw = _swm()
    fn = getattr(sw, "_http_get", _net_http_get)
    return fn(url, **kwargs)


SERIES_URL = ("https://query1.finance.yahoo.com/v8/finance/chart/"
              "{s}?range={r}&interval={i}&events=div%2Csplits")

TF_RANGE = {"1D": ("1d", "5m"), "1H": ("5d", "15m"), "1A": ("1mo", "1d"), "1Y": ("1y", "1d")}
TF_TTL = {"1D": 5 * 60, "1H": 15 * 60, "1A": 60 * 60, "1Y": 60 * 60}
TF_LABEL = {"1D": "1G", "1H": "1H", "1A": "1A", "1Y": "1Y"}
TF_TABS = ("1D", "1H", "1A", "1Y")

_SERIES_CACHE: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
SERIES_CACHE_MAX = 32
_SERIES_DISK_LOADED = False

FUNDAMENTALS_URL = "https://query1.finance.yahoo.com/v10/finance/quoteSummary/{s}"
FUNDAMENTALS_MODULES = "price,summaryDetail,defaultKeyStatistics,assetProfile,financialData"
FUNDAMENTALS_TTL = 6 * 60 * 60
FUNDAMENTALS_FAIL_TTL = 10 * 60
_FUNDAMENTALS_CACHE: dict[str, tuple[float, JsonDict]] = {}
_FUNDAMENTALS_FAIL_CACHE: dict[str, float] = {}
_FUNDAMENTALS_LOCK = threading.Lock()
FUNDAMENTALS_CACHE_MAX = 32

_YAHOO_CRUMB: dict[str, Any] = {"value": "", "ts": 0.0}
_YAHOO_CRUMB_LOCK = threading.Lock()
YAHOO_CRUMB_TTL = 30 * 60


def resolve_symbol(
    value: object, fetcher: Callable[..., QuoteDict] | None = None
) -> tuple[str | None, QuoteDict | None, str | None]:
    """Girilen metni Yahoo sembolüne çözer.

    Dönüş: (sembol, quote, hata); hata None | "format" | "notfound" | "network".
    """
    sw = _swm()
    fetch = fetcher or getattr(sw, "fetch_quote")
    candidates = symbol_candidates(value)
    if not candidates:
        return None, None, "format"
    network_error: Exception | None = None
    for cand in candidates:
        try:
            return cand, fetch(cand), None
        except ValueError:
            continue          # Yahoo 200 + boş sonuç: bu biçim yok
        except requests.exceptions.HTTPError as exc:
            status = getattr(getattr(exc, "response", None), "status_code",
                             None)
            if status == 404:
                continue      # sıradaki biçimi dene
            network_error = exc
            break
        except requests.exceptions.RequestException as exc:
            network_error = exc
            break
        except Exception as exc:  # beklenmeyen ayrıştırma hatası
            network_error = exc
            break
    if network_error is not None:
        return None, None, "network"
    return None, None, "notfound"


def load_series_disk(now: Any = None) -> None:
    """Disk önbelleğini TTL içindeki kayıtlarla belleğe yükler (bir kez)."""
    global _SERIES_DISK_LOADED
    sw = _swm()
    if sw is not None and getattr(sw, "_SERIES_DISK_LOADED", False):
        return
    if _SERIES_DISK_LOADED and sw is None:
        return
    _SERIES_DISK_LOADED = True
    if sw is not None:
        sw._SERIES_DISK_LOADED = True
    cache_file = getattr(sw, "SERIES_CACHE_FILE", "")
    if not cache_file:
        return
    try:
        with open(cache_file, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return
    entries = raw.get("entries") if isinstance(raw, dict) else None
    if not isinstance(entries, dict):
        return
    now = time.time() if now is None else now
    cache = getattr(sw, "_SERIES_CACHE", _SERIES_CACHE)
    for key, rec in entries.items():
        if not isinstance(key, str) or not isinstance(rec, dict):
            continue
        try:
            symbol, tf = key.split("|", 1)
        except ValueError:
            continue
        if tf not in TF_TTL:
            continue
        ts = _to_float(rec.get("ts"))
        if ts is None or now - ts >= TF_TTL[tf]:
            continue
        data = _series_data_clean(rec.get("data"))
        if data:
            cache[(symbol, tf)] = (ts, data)


def save_series_disk() -> None:
    sw = _swm()
    cache_file = getattr(sw, "SERIES_CACHE_FILE", "")
    if not cache_file:
        return
    cache = getattr(sw, "_SERIES_CACHE", _SERIES_CACHE)
    entries = {}
    for (symbol, tf), (ts, data) in list(cache.items())[-SERIES_CACHE_MAX:]:
        clean = _series_data_clean(data)
        if clean:
            entries["%s|%s" % (symbol, tf)] = {"ts": ts, "data": clean}
    _atomic_write_json(cache_file, {"entries": entries})


def fetch_series(symbol: str, tf: str) -> Any:
    """Seçilen zaman aralığı için kapanış serisi (tembel + önbellekli)."""
    sw = _swm()
    load_series_disk()
    cache = getattr(sw, "_SERIES_CACHE", _SERIES_CACHE)
    key = (symbol, tf)
    now = time.time()
    hit = cache.get(key)
    if hit and now - hit[0] < TF_TTL[tf]:
        return hit[1]
    rng, interval = TF_RANGE[tf]
    resp = _get(SERIES_URL.format(s=symbol, r=rng, i=interval), timeout=10)
    resp.raise_for_status()
    result = ((resp.json() or {}).get("chart") or {}).get("result") or []
    if not result or not isinstance(result[0], dict):
        raise ValueError("empty series")
    res = result[0]
    events = res.get("events") or {}
    stamps = res.get("timestamp") or []
    quote = (res.get("indicators") or {}).get("quote") or [{}]
    q = quote[0] if isinstance(quote[0], dict) else {}
    raw = {
        "close": q.get("close") or [],
        "open": q.get("open") or [],
        "high": q.get("high") or [],
        "low": q.get("low") or [],
        "volume": q.get("volume") or [],
    }
    n_raw = len(raw["close"])
    stamps = (stamps[:n_raw] if stamps else [None] * n_raw)

    def _at(col: str, i: Any) -> Any:
        a = raw[col]
        return a[i] if i < len(a) else None

    pts = []
    for i in range(n_raw):
        c = _to_float(raw["close"][i])
        if c is None:
            continue
        o = _to_float(_at("open", i))
        o = c if o is None else o
        h = _to_float(_at("high", i))
        lo_ = _to_float(_at("low", i))
        h = max(o, c, h if h is not None else o)
        lo_ = min(o, c, lo_ if lo_ is not None else o)
        pts.append((stamps[i], c, o, h, lo_, _to_float(_at("volume", i))))
    if len(pts) < 2:
        raise ValueError("empty series")
    if len(pts) > 150:
        step = (len(pts) - 1) / 149.0
        idx = [int(round(i * step)) for i in range(150)]
        pts = [pts[i] for i in dict.fromkeys(idx)]
    data = {
        "closes": [p[1] for p in pts],
        "times": [p[0] for p in pts],
        "volumes": [p[5] or 0 for p in pts],
        "ohlc": [(p[2], p[3], p[4], p[1]) for p in pts],
        "dividends": parse_dividends(events),
        "splits": parse_splits(events),
    }
    if len(cache) >= SERIES_CACHE_MAX:
        cache.clear()
    cache[key] = (now, data)
    save_series_disk()
    return data


def yahoo_crumb(force: bool = False) -> str:
    """Yahoo quote endpoint'i için cookie+crumb alır; 30 dk bellekte tutar.

    İlk çağrıda en fazla iki ek istek doğar (`fc.yahoo.com` cookie ve
    `getcrumb`). Bu yalnız kullanıcının temel veri panelini açtığı iş parçacığında
    yapılır; ana fiyat döngüsüne eklenmez.
    """
    now = time.time()
    with _YAHOO_CRUMB_LOCK:
        cached = str(_YAHOO_CRUMB.get("value") or "")
        if not force and cached and now - float(_YAHOO_CRUMB.get("ts") or 0) < YAHOO_CRUMB_TTL:
            return cached
        try:
            _get("https://fc.yahoo.com", timeout=8)
        except Exception:
            pass
        resp = _get("https://query1.finance.yahoo.com/v1/test/getcrumb",
                    timeout=8)
        resp.raise_for_status()
        crumb = resp.text.strip()
        if not crumb or len(crumb) > 80 or "<" in crumb:
            raise ValueError("yahoo crumb unavailable")
        _YAHOO_CRUMB["value"] = crumb
        _YAHOO_CRUMB["ts"] = now
        return crumb


def fetch_fundamentals(symbol: str) -> Any:
    """Kullanıcı aksiyonuyla temel verileri getirir; 6 saat bellek önbelleği.

    Ana yenileme döngüsü bu fonksiyonu çağırmaz. Böylece sembol başına ek
    periyodik istek oluşmaz; istek yalnızca detay panelindeki temel veri
    aksiyonundan doğar. Yahoo quoteSummary endpoint'i crumb ister; 401/403'te
    crumb bir kez yenilenir.
    """
    sw = _swm()
    crumb_fn = getattr(sw, "yahoo_crumb", yahoo_crumb)
    now = time.time()
    with _FUNDAMENTALS_LOCK:
        hit = _FUNDAMENTALS_CACHE.get(symbol)
        failed_at = _FUNDAMENTALS_FAIL_CACHE.get(symbol)
    if hit and now - hit[0] < FUNDAMENTALS_TTL:
        return hit[1]
    if failed_at and now - failed_at < FUNDAMENTALS_FAIL_TTL:
        raise ValueError("fundamentals recently failed")
    data = None
    last_exc: Exception | None = None
    quoted_symbol = urllib.parse.quote(str(symbol), safe="")
    for attempt in range(2):
        try:
            crumb = crumb_fn(force=attempt > 0)
            query = urllib.parse.urlencode({
                "modules": FUNDAMENTALS_MODULES,
                "crumb": crumb,
            })
            url = FUNDAMENTALS_URL.format(s=quoted_symbol) + "?" + query
            resp = _get(url, timeout=10)
            if resp.status_code in (401, 403) and attempt == 0:
                continue
            resp.raise_for_status()
            data = parse_fundamentals(resp.json(), symbol)
            break
        except Exception as exc:
            last_exc = exc
            if attempt:
                break
    if data is None:
        with _FUNDAMENTALS_LOCK:
            _FUNDAMENTALS_FAIL_CACHE[symbol] = now
        if last_exc is not None:
            raise last_exc
        raise ValueError("empty fundamentals")
    with _FUNDAMENTALS_LOCK:
        _FUNDAMENTALS_FAIL_CACHE.pop(symbol, None)
        if len(_FUNDAMENTALS_CACHE) >= FUNDAMENTALS_CACHE_MAX:
            _FUNDAMENTALS_CACHE.clear()
        _FUNDAMENTALS_CACHE[symbol] = (now, data)
    return data
