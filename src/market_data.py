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
from net import (
    _borrow_session as _net_borrow_session,
    _http_get as _net_http_get,
    _record_http as _net_record_http,
)
from sw_types import QuoteDict

JsonDict = dict[str, Any]


def _swm() -> Any:
    return sys.modules.get("stock_widget")


def _get(url: str, **kwargs: Any) -> Any:
    sw = _swm()
    fn = getattr(sw, "_http_get", _net_http_get)
    return fn(url, **kwargs)


def _is_default_http() -> bool:
    sw = _swm()
    fn = getattr(sw, "_http_get", _net_http_get)
    return fn is _net_http_get


def _session_get(sess: Any, url: str, **kwargs: Any) -> Any:
    try:
        resp = sess.get(url, **kwargs)
    except Exception:
        _net_record_http(url, None)
        raise
    _net_record_http(url, getattr(resp, "status_code", None))
    return resp


def _lru_put(cache: dict[Any, Any], key: Any, value: Any, max_size: int) -> None:
    """Dict-sıralı LRU ekleme: doluysa en eski (en az kullanılan) kaydı çıkarır."""
    if key in cache:
        cache.pop(key)
    else:
        while len(cache) >= max_size:
            cache.pop(next(iter(cache)))
    cache[key] = value


def _extract_cookies(
    jar: Any,
) -> tuple[dict[str, str], dict[str, tuple[str, str]]]:
    """CookieJar veya dict içinden Yahoo çerezlerini ve alan/yol bilgisini çıkarır."""
    out: dict[str, str] = {}
    meta: dict[str, tuple[str, str]] = {}
    if jar is None:
        return out, meta
    if isinstance(jar, requests.cookies.RequestsCookieJar):
        for cookie in jar:
            dom = (cookie.domain or "").lower()
            if dom and "yahoo" not in dom:
                continue
            if cookie.name and cookie.value is not None:
                out[cookie.name] = cookie.value
                meta[cookie.name] = (
                    cookie.domain or ".yahoo.com",
                    cookie.path or "/",
                )
        return out, meta
    if isinstance(jar, dict):
        for k, v in jar.items():
            if isinstance(k, str) and v is not None:
                out[k] = str(v)
        return out, meta
    try:
        for k, v in jar.items():
            if isinstance(k, str) and v is not None:
                out[k] = str(v)
    except Exception:
        pass
    return out, meta


def _apply_yahoo_cookies(
    sess: Any,
    cookies: dict[str, str],
    meta: dict[str, tuple[str, str]] | None = None,
) -> None:
    """Önbellekteki Yahoo çerezlerini havuzdan ödünç alınan oturuma uygular."""
    if not cookies:
        return
    jar = getattr(sess, "cookies", None)
    if jar is None:
        return
    meta = meta or {}
    if isinstance(jar, requests.cookies.RequestsCookieJar):
        for name, val in cookies.items():
            dom, path = meta.get(name, (".yahoo.com", "/"))
            jar.set(name, val, domain=dom, path=path)
    elif isinstance(jar, dict):
        jar.update(cookies)
    else:
        try:
            jar.update(cookies)
        except Exception:
            pass


def _clear_yahoo_cookies(sess: Any, old_names: set[str]) -> None:
    jar = getattr(sess, "cookies", None)
    if jar is None:
        return
    if isinstance(jar, requests.cookies.RequestsCookieJar):
        to_clear = [
            (cookie.domain, cookie.path, cookie.name)
            for cookie in jar
            if "yahoo" in (cookie.domain or "").lower() or cookie.name in old_names
        ]
        for dom, path, name in to_clear:
            try:
                jar.clear(domain=dom, path=path, name=name)
            except KeyError:
                pass
    elif isinstance(jar, dict):
        for name in old_names:
            jar.pop(name, None)


SERIES_URL = ("https://query1.finance.yahoo.com/v8/finance/chart/"
              "{s}?range={r}&interval={i}&events=div%2Csplits")

TF_RANGE = {"1D": ("1d", "5m"), "1H": ("5d", "15m"), "1A": ("1mo", "1d"), "1Y": ("1y", "1d")}
TF_TTL = {"1D": 5 * 60, "1H": 15 * 60, "1A": 60 * 60, "1Y": 60 * 60}
TF_LABEL = {"1D": "1G", "1H": "1H", "1A": "1A", "1Y": "1Y"}
TF_TABS = ("1D", "1H", "1A", "1Y")

_SERIES_CACHE: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
_SERIES_LOCK = threading.Lock()
_SERIES_DISK_WRITE_LOCK = threading.Lock()
_SERIES_INFLIGHT: dict[tuple[str, str], tuple[threading.Event, dict[str, Any]]] = {}
SERIES_CACHE_MAX = 32
_SERIES_DISK_LOADED = False

FUNDAMENTALS_URL = "https://query1.finance.yahoo.com/v10/finance/quoteSummary/{s}"
FUNDAMENTALS_MODULES = "price,summaryDetail,defaultKeyStatistics,assetProfile,financialData,calendarEvents"
FUNDAMENTALS_TTL = 6 * 60 * 60
FUNDAMENTALS_FAIL_TTL = 10 * 60
_FUNDAMENTALS_CACHE: dict[str, tuple[float, JsonDict]] = {}
_FUNDAMENTALS_FAIL_CACHE: dict[str, float] = {}
_FUNDAMENTALS_LOCK = threading.Lock()
FUNDAMENTALS_CACHE_MAX = 32

_YAHOO_CRUMB: dict[str, Any] = {
    "value": "",
    "ts": 0.0,
    "cookies": {},
    "cookie_meta": {},
}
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
    with _SERIES_LOCK:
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
        now_ts = time.time() if now is None else now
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
            if ts is None or now_ts - ts >= TF_TTL[tf]:
                continue
            data = _series_data_clean(rec.get("data"))
            if data:
                _lru_put(cache, (symbol, tf), (ts, data), SERIES_CACHE_MAX)


def save_series_disk() -> None:
    sw = _swm()
    cache_file = getattr(sw, "SERIES_CACHE_FILE", "")
    if not cache_file:
        return
    cache = getattr(sw, "_SERIES_CACHE", _SERIES_CACHE)
    with _SERIES_LOCK:
        snapshot = list(cache.items())[-SERIES_CACHE_MAX:]
    entries = {}
    for (symbol, tf), (ts, data) in snapshot:
        clean = _series_data_clean(data)
        if clean:
            entries["%s|%s" % (symbol, tf)] = {"ts": ts, "data": clean}
    with _SERIES_DISK_WRITE_LOCK:
        _atomic_write_json(cache_file, {"entries": entries})


def fetch_series(symbol: str, tf: str) -> Any:
    """Seçilen zaman aralığı için kapanış serisi (tembel + önbellekli + single-flight)."""
    sw = _swm()
    load_series_disk()
    cache = getattr(sw, "_SERIES_CACHE", _SERIES_CACHE)
    key = (symbol, tf)
    while True:
        now = time.time()
        with _SERIES_LOCK:
            hit = cache.get(key)
            if hit and now - hit[0] < TF_TTL[tf]:
                cache.pop(key)
                cache[key] = hit
                return hit[1]
            inflight = _SERIES_INFLIGHT.get(key)
            if inflight is None:
                ev = threading.Event()
                box: dict[str, Any] = {}
                _SERIES_INFLIGHT[key] = (ev, box)
                is_leader = True
            else:
                ev, box = inflight
                is_leader = False
        if not is_leader:
            ev.wait()
            if "data" in box:
                return box["data"]
            if "error" in box:
                raise box["error"]
            continue
        try:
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
            with _SERIES_LOCK:
                _lru_put(cache, key, (now, data), SERIES_CACHE_MAX)
            save_series_disk()
            box["data"] = data
            return data
        except BaseException as exc:
            box["error"] = exc
            raise
        finally:
            with _SERIES_LOCK:
                if _SERIES_INFLIGHT.get(key) == (ev, box):
                    _SERIES_INFLIGHT.pop(key, None)
            ev.set()


def yahoo_crumb(force: bool = False) -> str:
    """Yahoo quote endpoint'i için cookie+crumb alır; 30 dk bellekte tutar.

    İlk çağrıda en fazla iki ek istek doğar (`fc.yahoo.com` cookie ve
    `getcrumb`). Alınan çerezler `_YAHOO_CRUMB` yanında saklanır ve havuzdaki
    diğer oturumlara uygulanır; böylece farklı thread'lerde 401/403 yeniden
    denemesi gerekmez.
    """
    now = time.time()
    with _YAHOO_CRUMB_LOCK:
        cached = str(_YAHOO_CRUMB.get("value") or "")
        if not force and cached and now - float(_YAHOO_CRUMB.get("ts") or 0) < YAHOO_CRUMB_TTL:
            return cached
        old_names = set((_YAHOO_CRUMB.get("cookies") or {}).keys())
        cookies: dict[str, str] = {}
        cookie_meta: dict[str, tuple[str, str]] = {}
        if _is_default_http():
            with _net_borrow_session() as sess:
                if force:
                    _clear_yahoo_cookies(sess, old_names)
                fc_resp = None
                try:
                    fc_resp = _session_get(sess, "https://fc.yahoo.com", timeout=8)
                except Exception:
                    pass
                if fc_resp is not None:
                    fc_c, fc_m = _extract_cookies(getattr(fc_resp, "cookies", None))
                    if fc_c:
                        _apply_yahoo_cookies(sess, fc_c, fc_m)
                        cookies.update(fc_c)
                        cookie_meta.update(fc_m)
                resp = _session_get(
                    sess, "https://query1.finance.yahoo.com/v1/test/getcrumb", timeout=8
                )
                resp.raise_for_status()
                crumb = resp.text.strip()
                if not crumb or len(crumb) > 80 or "<" in crumb:
                    raise ValueError("yahoo crumb unavailable")
                s_c, s_m = _extract_cookies(getattr(sess, "cookies", None))
                r_c, r_m = _extract_cookies(getattr(resp, "cookies", None))
                cookies.update(s_c)
                cookie_meta.update(s_m)
                cookies.update(r_c)
                cookie_meta.update(r_m)
        else:
            fc_resp = None
            try:
                fc_resp = _get("https://fc.yahoo.com", timeout=8)
            except Exception:
                pass
            if fc_resp is not None:
                fc_c, fc_m = _extract_cookies(getattr(fc_resp, "cookies", None))
                cookies.update(fc_c)
                cookie_meta.update(fc_m)
            resp = _get("https://query1.finance.yahoo.com/v1/test/getcrumb",
                        timeout=8)
            resp.raise_for_status()
            crumb = resp.text.strip()
            if not crumb or len(crumb) > 80 or "<" in crumb:
                raise ValueError("yahoo crumb unavailable")
            r_c, r_m = _extract_cookies(getattr(resp, "cookies", None))
            cookies.update(r_c)
            cookie_meta.update(r_m)
        _YAHOO_CRUMB["value"] = crumb
        _YAHOO_CRUMB["ts"] = now
        _YAHOO_CRUMB["cookies"] = cookies
        _YAHOO_CRUMB["cookie_meta"] = cookie_meta
        return crumb


def fetch_fundamentals(symbol: str) -> Any:
    """Kullanıcı aksiyonuyla temel verileri getirir; 6 saat bellek önbelleği.

    Ana yenileme döngüsü bu fonksiyonu çağırmaz. Böylece sembol başına ek
    periyodik istek oluşmaz; istek yalnızca detay panelindeki temel veri
    aksiyonundan doğar. Yahoo quoteSummary endpoint'i crumb + çerez ister;
    401/403'te crumb bir kez yenilenir.
    """
    sw = _swm()
    crumb_fn = getattr(sw, "yahoo_crumb", yahoo_crumb)
    now = time.time()
    with _FUNDAMENTALS_LOCK:
        hit = _FUNDAMENTALS_CACHE.get(symbol)
        if hit and now - hit[0] < FUNDAMENTALS_TTL:
            _FUNDAMENTALS_CACHE.pop(symbol)
            _FUNDAMENTALS_CACHE[symbol] = hit
            return hit[1]
        failed_at = _FUNDAMENTALS_FAIL_CACHE.get(symbol)
    if failed_at and now - failed_at < FUNDAMENTALS_FAIL_TTL:
        raise ValueError("fundamentals recently failed")
    data = None
    last_exc: Exception | None = None
    quoted_symbol = urllib.parse.quote(str(symbol), safe="")
    for attempt in range(2):
        try:
            crumb = crumb_fn(force=attempt > 0)
            with _YAHOO_CRUMB_LOCK:
                cookies = dict(_YAHOO_CRUMB.get("cookies") or {})
                cookie_meta = dict(_YAHOO_CRUMB.get("cookie_meta") or {})
            query = urllib.parse.urlencode({
                "modules": FUNDAMENTALS_MODULES,
                "crumb": crumb,
            })
            url = FUNDAMENTALS_URL.format(s=quoted_symbol) + "?" + query
            if _is_default_http():
                with _net_borrow_session() as sess:
                    _apply_yahoo_cookies(sess, cookies, cookie_meta)
                    resp = _session_get(sess, url, timeout=10)
            else:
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
        _lru_put(_FUNDAMENTALS_CACHE, symbol, (now, data), FUNDAMENTALS_CACHE_MAX)
    return data
