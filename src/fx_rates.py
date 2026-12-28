"""Anahtarsız canlı döviz kuru modülü (Yahoo Finance v8 chart, Tk yok).

Çok para birimli portföyleri isteğe bağlı tek bir baz para birimine
(`USD`, `TRY`, `EUR`) çevirmek için kullanılır. Varsayılan baz `""` iken
(ayrı para birimleri) ağ isteği yapılmaz.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import sys
import threading
import time
from typing import Any, Callable, Iterable, Mapping

import requests

from data_parse import _to_float
from net import _http_get as _net_http_get

log = logging.getLogger("stockwidget")

SUPPORTED_BASE_CURRENCIES: tuple[str, ...] = ("", "USD", "TRY", "EUR")
FX_CACHE_TTL: float = 30 * 60.0  # 30 dakika
FX_CHART_URL = (
    "https://query1.finance.yahoo.com/v8/finance/chart/{s}?range=1d&interval=5m"
)

# Kanonik Yahoo Finance döviz çifti eşlemesi: (baz, karşıt) -> Yahoo sembolü.
FX_PAIR_MAP: dict[tuple[str, str], str] = {
    ("USD", "TRY"): "USDTRY=X",
    ("EUR", "USD"): "EURUSD=X",
    ("GBP", "USD"): "GBPUSD=X",
    ("USD", "JPY"): "USDJPY=X",
    ("USD", "CHF"): "USDCHF=X",
    ("USD", "CAD"): "USDCAD=X",
    ("AUD", "USD"): "AUDUSD=X",
    ("USD", "HKD"): "USDHKD=X",
    ("USD", "CNY"): "USDCNY=X",
    ("USD", "SEK"): "USDSEK=X",
    ("USD", "NOK"): "USDNOK=X",
    ("USD", "DKK"): "USDDKK=X",
    ("USD", "PLN"): "USDPLN=X",
    ("USD", "KRW"): "USDKRW=X",
    ("USD", "INR"): "USDINR=X",
    ("USD", "BRL"): "USDBRL=X",
}

_CUR_RE = re.compile(r"^[A-Z]{3}$")
_PAIR_KEY_RE = re.compile(r"^[A-Z]{6}$")


def clean_base_currency(value: Any) -> str:
    """Baz para birimi kodunu doğrular; desteklenmiyorsa `""` (ayrı) döner."""
    if not isinstance(value, str):
        return ""
    code = value.strip().upper()
    return code if code in SUPPORTED_BASE_CURRENCIES else ""


def _clean_cur(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    code = value.strip().upper()
    return code if _CUR_RE.match(code) else ""


def pair_key(symbol: str) -> str:
    """Yahoo FX sembolünü veya çift adını normalize 6 harfli anahtara çevirir."""
    raw = str(symbol or "").strip().upper()
    if raw.endswith("=X"):
        raw = raw[:-2]
    raw = raw.replace("/", "").replace("-", "")
    return raw if _PAIR_KEY_RE.match(raw) else ""


def _valid_rate(value: Any) -> float | None:
    num = _to_float(value)
    if num is None or not math.isfinite(num) or num <= 0.0:
        return None
    return float(num)


def normalize_fx_rates(rates: Mapping[str, Any] | None) -> dict[str, float]:
    """Kur sözlüğündeki geçerli (>0, sonlu) çiftleri normalize anahtarlarla döner."""
    out: dict[str, float] = {}
    if not isinstance(rates, Mapping):
        return out
    for raw_key, raw_val in rates.items():
        key = pair_key(str(raw_key))
        val = _valid_rate(raw_val)
        if key and val is not None:
            out[key] = val
    return out


def _direct_or_inverse(from_cur: str, to_cur: str, norm_rates: dict[str, float]) -> float | None:
    if from_cur == to_cur:
        return 1.0
    direct = norm_rates.get(from_cur + to_cur)
    if direct is not None and direct > 0.0:
        return direct
    inverse = norm_rates.get(to_cur + from_cur)
    if inverse is not None and inverse > 0.0:
        return 1.0 / inverse
    return None


def get_fx_rate(
    from_cur: Any,
    to_cur: Any,
    rates: Mapping[str, Any] | None,
) -> float | None:
    """İki para birimi arası kuru çözer (doğrudan, ters veya USD pivot)."""
    src = _clean_cur(from_cur)
    dst = _clean_cur(to_cur)
    if not src or not dst:
        return None
    if src == dst:
        return 1.0
    norm = normalize_fx_rates(rates)
    if not norm:
        return None
    direct = _direct_or_inverse(src, dst, norm)
    if direct is not None:
        return direct
    if src != "USD" and dst != "USD":
        to_usd = _direct_or_inverse(src, "USD", norm)
        usd_to_dst = _direct_or_inverse("USD", dst, norm)
        if to_usd is not None and usd_to_dst is not None:
            rate = to_usd * usd_to_dst
            if math.isfinite(rate) and rate > 0.0:
                return rate
    return None


def convert_amount(
    amount: Any,
    from_cur: Any,
    to_cur: Any,
    rates: Mapping[str, Any] | None,
) -> float | None:
    """Tutarı `from_cur` -> `to_cur` dönüştürür; doğrudan, ters ve USD pivot destekler.

    `amount` None/NaN/sonsuz ise veya geçerli kur (sonlu ve > 0) bulunamazsa
    `None` döner. Negatif tutarlar (ör. günlük değişim veya zarar) ve `0.0`,
    geçerli kur varsa işaretini koruyarak dönüştürülür.
    """
    val = _to_float(amount)
    if val is None or not math.isfinite(val):
        return None
    rate = get_fx_rate(from_cur, to_cur, rates)
    if rate is None:
        return None
    result = float(val) * rate
    return result if math.isfinite(result) else None


def _usd_pair_symbol(cur: str) -> str | None:
    """Verilen 3 harfli para birimi için USD eksenli Yahoo FX sembolünü döner."""
    code = _clean_cur(cur)
    if not code or code == "USD":
        return None
    sym = FX_PAIR_MAP.get(("USD", code)) or FX_PAIR_MAP.get((code, "USD"))
    if sym:
        return sym
    return f"USD{code}=X"


def needed_fx_pairs(
    currencies: Iterable[Any],
    base_currency: Any,
    existing_rates: Mapping[str, Any] | None = None,
) -> list[str]:
    """`currencies` kümesini `base_currency`'ye çevirmek için eksik Yahoo FX sembollerini döner."""
    base = _clean_cur(base_currency)
    if not base:
        return []
    norm = normalize_fx_rates(existing_rates)
    pairs: list[str] = []
    seen_pairs: set[str] = set()

    def _add(sym: str | None) -> None:
        if sym and sym not in seen_pairs:
            seen_pairs.add(sym)
            pairs.append(sym)

    for raw_cur in currencies or ():
        cur = _clean_cur(raw_cur)
        if not cur or cur == base:
            continue
        if get_fx_rate(cur, base, norm) is not None:
            continue
        direct_sym = FX_PAIR_MAP.get((cur, base)) or FX_PAIR_MAP.get((base, cur))
        if direct_sym:
            _add(direct_sym)
            continue
        if cur == "USD":
            _add(_usd_pair_symbol(base))
        elif base == "USD":
            _add(_usd_pair_symbol(cur))
        else:
            if _direct_or_inverse(cur, "USD", norm) is None:
                _add(_usd_pair_symbol(cur))
            if _direct_or_inverse("USD", base, norm) is None:
                _add(_usd_pair_symbol(base))
    return pairs


def _atomic_write_json(path: str, payload: Any) -> bool:
    """Thread-safe geçici dosya + atomik yer değiştirme ile JSON yazar."""
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, separators=(",", ":"))
        os.replace(tmp, path)
        return True
    except OSError as exc:
        log.warning("FX önbelleği yazılamadı (%s): %s", path, exc)
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return False


def load_fx_cache(
    path: str | None,
    ttl: float = FX_CACHE_TTL,
    now: float | None = None,
) -> tuple[dict[str, float], float | None]:
    """Diskteki FX önbelleğini TTL denetimiyle okur -> (rates, ts)."""
    if not path:
        return {}, None
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return {}, None
    if not isinstance(raw, dict):
        return {}, None
    ts = _to_float(raw.get("ts"))
    if ts is None or ts <= 0:
        return {}, None
    current = time.time() if now is None else float(now)
    if current - ts >= ttl or ts > current + 300.0:
        return {}, None
    rates = normalize_fx_rates(raw.get("rates"))
    if not rates:
        return {}, None
    return rates, float(ts)


def save_fx_cache(
    path: str | None,
    rates: Mapping[str, Any],
    ts: float | None = None,
) -> bool:
    """Normalize FX kurlarını atomik JSON olarak diske kaydeder."""
    if not path:
        return False
    clean = normalize_fx_rates(rates)
    if not clean:
        return False
    stamp = time.time() if ts is None else float(ts)
    if not math.isfinite(stamp) or stamp <= 0:
        stamp = time.time()
    return _atomic_write_json(path, {"ts": stamp, "rates": clean})


def _extract_chart_rate(payload: Any) -> float | None:
    """Yahoo `/v8/finance/chart` yanıtından son FX kurunu çıkarır."""
    if not isinstance(payload, dict):
        return None
    chart = payload.get("chart")
    if not isinstance(chart, dict):
        return None
    result = chart.get("result")
    if not isinstance(result, list) or not result or not isinstance(result[0], dict):
        return None
    node = result[0]
    meta = node.get("meta")
    if isinstance(meta, dict):
        for field in ("regularMarketPrice", "previousClose", "chartPreviousClose"):
            rate = _valid_rate(meta.get(field))
            if rate is not None:
                return rate
    try:
        closes = node["indicators"]["quote"][0].get("close") or []
    except (KeyError, IndexError, TypeError, AttributeError):
        closes = []
    for raw in reversed(closes):
        rate = _valid_rate(raw)
        if rate is not None:
            return rate
    return None


def fetch_fx_rates(
    currencies: Iterable[Any],
    base_currency: Any,
    existing_rates: Mapping[str, Any] | None = None,
    cache_path: str | None = None,
    http_get: Callable[..., Any] | None = None,
    ttl: float = FX_CACHE_TTL,
    now: float | None = None,
) -> dict[str, float]:
    """Eksik FX kurlarını Yahoo Finance v8 chart üzerinden indirir.

    - 30 dakikalık disk önbelleğine (`cache_path`) saygı duyar.
    - Mevcut `existing_rates` ile önbellekteki taze kurları birleştirir.
    - HTTP 429 geldiğinde kalan çiftleri sorgulamadan anında durur.
    """
    merged: dict[str, float] = {}
    if cache_path:
        cached_rates, _cached_ts = load_fx_cache(cache_path, ttl=ttl, now=now)
        merged.update(cached_rates)
    merged.update(normalize_fx_rates(existing_rates))

    base = _clean_cur(base_currency)
    if not base:
        return merged

    missing = needed_fx_pairs(currencies, base, merged)
    if not missing:
        return merged

    getter = http_get or _net_http_get
    fetched_any = False
    for sym in missing:
        url = FX_CHART_URL.format(s=sym)
        try:
            resp = getter(url, timeout=8)
            status = getattr(resp, "status_code", 200)
            if status == 429:
                log.warning("FX kur isteği HTTP 429 ile sınırlandı; kalan çiftler atlandı")
                break
            if hasattr(resp, "raise_for_status"):
                resp.raise_for_status()
            payload = resp.json()
        except requests.exceptions.HTTPError as exc:
            resp_obj = getattr(exc, "response", None)
            if getattr(resp_obj, "status_code", None) == 429:
                log.warning("FX kur isteği HTTP 429 ile sınırlandı; kalan çiftler atlandı")
                break
            continue
        except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
            continue
        rate = _extract_chart_rate(payload)
        key = pair_key(sym)
        if key and rate is not None:
            merged[key] = rate
            fetched_any = True

    if fetched_any and cache_path:
        save_fx_cache(cache_path, merged, ts=now if now is not None else time.time())
    return merged


def seed_rates_from_quotes(
    quotes: Mapping[str, Any] | None = None,
    macro_quotes: Mapping[str, Any] | None = None,
) -> dict[str, float]:
    """Mevcut quote veya makro şerit verilerindeki `*=X` kurlarını sıfır istekle toplar."""
    out: dict[str, float] = {}
    for source in (macro_quotes, quotes):
        if not isinstance(source, Mapping):
            continue
        for sym, info in source.items():
            if not isinstance(sym, str) or not sym.upper().endswith("=X"):
                continue
            key = pair_key(sym)
            if not key or not isinstance(info, Mapping):
                continue
            rate = _valid_rate(info.get("price"))
            if rate is not None:
                out[key] = rate
    return out


def default_fx_cache_path() -> str | None:
    """Aktif `DATA_DIR` / `SW_DATA_DIR` altında `fx-cache.json` yolunu döner."""
    sw = sys.modules.get("stock_widget") or sys.modules.get("__main__")
    data_dir = getattr(sw, "DATA_DIR", None) if sw is not None else None
    if not data_dir:
        data_dir = os.environ.get("SW_DATA_DIR")
    if not data_dir:
        return None
    return os.path.join(str(data_dir), "fx-cache.json")


def fx_rate_badge(
    currencies: Iterable[Any],
    base_currency: Any,
    rates: Mapping[str, Any] | None,
) -> str:
    """Başlık rozeti için kısa kur metni (`Kur 38.42`, `Kur USD/TRY 38.42` veya `kur yok`)."""
    base = _clean_cur(base_currency)
    if not base:
        return ""
    foreign = sorted({c for c in (_clean_cur(x) for x in (currencies or ())) if c and c != base})
    if not foreign:
        return base
    resolved: list[tuple[str, float]] = []
    for cur in foreign:
        rate = get_fx_rate(cur, base, rates)
        if rate is None:
            return "kur yok"
        resolved.append((cur, rate))
    primary_cur, primary_rate = resolved[0]
    if "USD" in foreign:
        for cur, rate in resolved:
            if cur == "USD":
                primary_cur, primary_rate = cur, rate
                break
    fmt = "%.2f" if primary_rate >= 10.0 else "%.4f"
    if len(resolved) == 1:
        return "Kur %s/%s %s" % (primary_cur, base, fmt % primary_rate)
    return "Kur %s/%s %s +%d" % (primary_cur, base, fmt % primary_rate, len(resolved) - 1)
