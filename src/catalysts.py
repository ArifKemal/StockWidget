"""Yaklaşan bilanço (earnings) ve temettü (Ex-Div) takvimi motoru (saf, Tk yok).

Ana fiyat yenileme döngüsüne hiçbir ek istek eklemez. Yalnızca kullanıcı
"Yaklaşan olaylar" penceresini açtığında (veya temel veriler açıldığında
`calendarEvents` modülüyle birlikte) çalışır; 12 saatlik disk önbelleği
kullanır, eksikler arasında yumuşak bekleme yapar ve HTTP 429 gelirse
kalan sembolleri sorgulamadan anında durur.
"""

from __future__ import annotations

import datetime
import json
import logging
import math
import os
import sys
import threading
import time
from typing import Any, Callable, Iterable, Mapping

import requests

from config_store import _atomic_write_json
from data_parse import _to_float
import market_data

log = logging.getLogger("stockwidget")

CATALYSTS_CACHE_TTL: float = 12 * 60 * 60.0  # 12 saat
CATALYSTS_CACHE_FILENAME: str = "catalysts-cache.json"
CATALYSTS_FETCH_PACE: float = 0.35

_CACHE_WRITE_LOCK = threading.Lock()

# Kripto çifti uzantıları (ör. BTC-USD, ETH-TRY); hisse sınıfları (BRK-B, BF-A) hariç.
_CRYPTO_QUOTE_SUFFIXES: frozenset[str] = frozenset({
    "USD", "USDT", "USDC", "TRY", "EUR", "GBP", "JPY", "CAD", "AUD",
    "CHF", "CNY", "HKD", "KRW", "INR", "BRL", "BTC", "ETH", "BNB", "BUSD",
})


def is_catalyst_eligible(symbol: Any) -> bool:
    """Sembolün bilanço/temettü takvimine uygun olup olmadığını döner.

    Endeksler (`^...`), döviz/vadeli (`=X`, `=F`) ve kripto çiftleri
    (`BTC-USD`, `ETH-TRY` vb.) atlanır.
    """
    if not isinstance(symbol, str):
        return False
    sym = symbol.strip().upper()
    if not sym:
        return False
    if sym.startswith("^"):
        return False
    if "=" in sym:
        return False
    if "-" in sym:
        head, _, tail = sym.rpartition("-")
        if head and tail in _CRYPTO_QUOTE_SUFFIXES:
            return False
    return True


def parse_date_ts(value: Any) -> float | None:
    """Epoch saniye/ms, Yahoo `{raw, fmt}` dict'i veya ISO tarihini UTC epoch'a çevirir."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Mapping):
        raw = value.get("raw")
        if raw is not None and not isinstance(raw, bool):
            ts = parse_date_ts(raw)
            if ts is not None:
                return ts
        fmt = value.get("fmt")
        if fmt is not None:
            return parse_date_ts(fmt)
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
        # ISO tarih (YYYY-MM-DD veya YYYY-MM-DDTHH:MM:SS...)
        if len(text) >= 10 and text[4] == "-" and text[7] == "-":
            try:
                day = datetime.date.fromisoformat(text[:10])
                dt = datetime.datetime(
                    day.year, day.month, day.day, tzinfo=datetime.timezone.utc
                )
                return dt.timestamp()
            except ValueError:
                pass
        num_val = _to_float(text)
        if num_val is not None and math.isfinite(num_val) and num_val > 0:
            if num_val > 1e11:
                num_val /= 1000.0
            return float(num_val)
    return None


def format_date_iso(date_ts: Any) -> str:
    """UTC epoch zaman damgasını `YYYY-MM-DD` metnine çevirir."""
    ts = parse_date_ts(date_ts)
    if ts is None:
        return ""
    return datetime.datetime.fromtimestamp(
        ts, tz=datetime.timezone.utc
    ).date().isoformat()


def format_countdown(days_away: int, english: bool = False) -> str:
    """Gün farkını kısa geri sayım etiketine çevirir (`Bugün`/`Today`, `Yarın`/`Tomorrow`, `4g`/`4d`)."""
    days = int(days_away)
    if days == 0:
        return "Today" if english else "Bugün"
    if days == 1:
        return "Tomorrow" if english else "Yarın"
    if days == -1:
        return "Yesterday" if english else "Dün"
    return ("%dd" if english else "%dg") % days


def extract_symbol_catalysts(
    symbol: str,
    fund_data: Mapping[str, Any] | None,
    now_ts: float | None = None,
) -> list[dict[str, Any]]:
    """Temel veri/takvim kaydından yaklaşan bilanço ve Ex-Div olaylarını çıkarır.

    Geçmiş tarihler (`days_away < -1`) filtrelenir.
    """
    if not isinstance(fund_data, Mapping):
        return []
    sym = str(symbol or fund_data.get("symbol") or "").strip().upper()
    if not sym:
        return []
    now_val = time.time() if now_ts is None else float(now_ts)
    today = datetime.datetime.fromtimestamp(
        now_val, tz=datetime.timezone.utc
    ).date()

    items: list[dict[str, Any]] = []

    earnings_ts = parse_date_ts(fund_data.get("earnings_date"))
    if earnings_ts is not None:
        ev_day = datetime.datetime.fromtimestamp(
            earnings_ts, tz=datetime.timezone.utc
        ).date()
        days_away = (ev_day - today).days
        if days_away >= -1:
            eps_val = _to_float(fund_data.get("earnings_eps"))
            if eps_val is not None and not math.isfinite(eps_val):
                eps_val = None
            items.append({
                "kind": "earnings",
                "symbol": sym,
                "date_ts": float(earnings_ts),
                "date_str": ev_day.isoformat(),
                "days_away": days_away,
                "eps_est": eps_val,
                "label": "Bilanço",
            })

    ex_div_ts = parse_date_ts(fund_data.get("ex_dividend_date"))
    if ex_div_ts is not None:
        ev_day = datetime.datetime.fromtimestamp(
            ex_div_ts, tz=datetime.timezone.utc
        ).date()
        days_away = (ev_day - today).days
        if days_away >= -1:
            items.append({
                "kind": "ex_div",
                "symbol": sym,
                "date_ts": float(ex_div_ts),
                "date_str": ev_day.isoformat(),
                "days_away": days_away,
                "eps_est": None,
                "label": "Temettü (Ex-Div)",
            })

    items.sort(key=lambda it: (it["days_away"], it["date_ts"], it["symbol"], it["kind"]))
    return items


def group_catalysts(
    items: Iterable[Mapping[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Yaklaşan olayları sıralayıp `week` (<=7g), `month` (<=30g), `later` (>30g) kovalarına ayırır."""
    clean_items = [dict(it) for it in (items or ()) if isinstance(it, Mapping)]
    clean_items.sort(
        key=lambda it: (
            int(it.get("days_away", 0)),
            float(it.get("date_ts", 0.0)),
            str(it.get("symbol", "")),
            str(it.get("kind", "")),
        )
    )
    grouped: dict[str, list[dict[str, Any]]] = {
        "week": [],
        "month": [],
        "later": [],
    }
    for it in clean_items:
        days = int(it.get("days_away", 0))
        if days <= 7:
            grouped["week"].append(it)
        elif days <= 30:
            grouped["month"].append(it)
        else:
            grouped["later"].append(it)
    return grouped


def default_catalysts_cache_path() -> str | None:
    """Aktif `DATA_DIR` / `SW_DATA_DIR` altında `catalysts-cache.json` yolunu döner."""
    sw = sys.modules.get("stock_widget") or sys.modules.get("__main__")
    data_dir = getattr(sw, "DATA_DIR", None) if sw is not None else None
    if not data_dir:
        data_dir = os.environ.get("SW_DATA_DIR")
    if not data_dir:
        return None
    return os.path.join(str(data_dir), CATALYSTS_CACHE_FILENAME)


def _clean_cache_record(symbol: str, data: Mapping[str, Any] | None) -> dict[str, Any]:
    """Disk önbelleğinde saklanacak minimal takvim alanlarını süzüp temizler."""
    sym = str(symbol or "").strip().upper()
    out: dict[str, Any] = {
        "symbol": sym,
        "earnings_date": None,
        "earnings_eps": None,
        "ex_dividend_date": None,
    }
    if not isinstance(data, Mapping):
        return out
    e_ts = parse_date_ts(data.get("earnings_date"))
    if e_ts is not None:
        out["earnings_date"] = e_ts
    eps = _to_float(data.get("earnings_eps"))
    if eps is not None and math.isfinite(eps):
        out["earnings_eps"] = eps
    ex_ts = parse_date_ts(data.get("ex_dividend_date"))
    if ex_ts is not None:
        out["ex_dividend_date"] = ex_ts
    return out


def load_catalysts_cache(
    path: str | None = None,
    ttl: float = CATALYSTS_CACHE_TTL,
    now: float | None = None,
) -> dict[str, tuple[float, dict[str, Any]]]:
    """Diskteki `catalysts-cache.json` önbelleğini TTL denetimiyle okur."""
    cache_path = default_catalysts_cache_path() if path is None else path
    if not cache_path:
        return {}
    try:
        with open(cache_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return {}
    entries = raw.get("entries") if isinstance(raw, dict) else None
    if not isinstance(entries, dict):
        return {}
    current = time.time() if now is None else float(now)
    out: dict[str, tuple[float, dict[str, Any]]] = {}
    for raw_sym, rec in entries.items():
        if not isinstance(raw_sym, str) or not isinstance(rec, dict):
            continue
        sym = raw_sym.strip().upper()
        if not sym:
            continue
        ts = _to_float(rec.get("ts"))
        if ts is None or ts <= 0 or current - ts >= ttl or ts > current + 300.0:
            continue
        data = rec.get("data")
        if not isinstance(data, dict):
            continue
        out[sym] = (float(ts), _clean_cache_record(sym, data))
    return out


def save_catalysts_cache(
    entries: Mapping[str, tuple[float, Mapping[str, Any]]],
    path: str | None = None,
) -> bool:
    """Katalizör önbelleğini `config_store._atomic_write_json` ile atomik yazar."""
    cache_path = default_catalysts_cache_path() if path is None else path
    if not cache_path:
        return False
    payload_entries: dict[str, dict[str, Any]] = {}
    for raw_sym, pair in entries.items():
        if not isinstance(raw_sym, str) or not isinstance(pair, (tuple, list)) or len(pair) != 2:
            continue
        sym = raw_sym.strip().upper()
        ts = _to_float(pair[0])
        data = pair[1]
        if not sym or ts is None or ts <= 0 or not isinstance(data, Mapping):
            continue
        payload_entries[sym] = {
            "ts": float(ts),
            "data": _clean_cache_record(sym, data),
        }
    with _CACHE_WRITE_LOCK:
        return _atomic_write_json(cache_path, {"entries": payload_entries})


def _memory_fundamentals_entry(
    symbol: str,
    now_val: float,
) -> tuple[float, dict[str, Any]] | None:
    """`market_data._FUNDAMENTALS_CACHE` içinde taze temel veri varsa sıfır istekle döner."""
    with market_data._FUNDAMENTALS_LOCK:
        hit = market_data._FUNDAMENTALS_CACHE.get(symbol)
    if not hit:
        return None
    ts, data = hit
    if now_val - float(ts) >= market_data.FUNDAMENTALS_TTL or not isinstance(data, Mapping):
        return None
    return float(ts), _clean_cache_record(symbol, data)


def get_cached_catalysts(
    symbols: Iterable[str],
    cache_path: str | None = None,
    ttl: float = CATALYSTS_CACHE_TTL,
    now_ts: float | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Ağa çıkmadan önbellekteki olayları ve eksik/bayat uygun sembolleri döner."""
    now_val = time.time() if now_ts is None else float(now_ts)
    eligible: list[str] = []
    seen: set[str] = set()
    for raw in symbols or ():
        if not isinstance(raw, str):
            continue
        sym = raw.strip().upper()
        if sym and sym not in seen and is_catalyst_eligible(sym):
            seen.add(sym)
            eligible.append(sym)

    disk_entries = load_catalysts_cache(path=cache_path, ttl=ttl, now=now_val)
    items: list[dict[str, Any]] = []
    missing: list[str] = []
    for sym in eligible:
        entry = disk_entries.get(sym)
        if entry is None:
            entry = _memory_fundamentals_entry(sym, now_val)
        if entry is None:
            missing.append(sym)
        else:
            items.extend(extract_symbol_catalysts(sym, entry[1], now_ts=now_val))
    items.sort(key=lambda it: (it["days_away"], it["date_ts"], it["symbol"], it["kind"]))
    return items, missing


def _is_rate_limited(exc: BaseException) -> bool:
    if isinstance(exc, requests.exceptions.HTTPError):
        resp = getattr(exc, "response", None)
        if getattr(resp, "status_code", None) == 429:
            return True
    if getattr(exc, "status_code", None) == 429:
        return True
    resp = getattr(exc, "response", None)
    if getattr(resp, "status_code", None) == 429:
        return True
    return "429" in str(exc)


def fetch_catalysts_for_symbols(
    symbols: Iterable[str],
    *,
    force: bool = False,
    cache_path: str | None = None,
    fetcher: Callable[[str], Any] | None = None,
    ttl: float = CATALYSTS_CACHE_TTL,
    pace: float = CATALYSTS_FETCH_PACE,
    now_ts: float | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    stop_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Uygun semboller için katalizörleri önbellekten okur, eksikleri `fetch_fundamentals` ile çeker.

    - Önbellekteki semboller için 0 HTTP isteği atar.
    - Eksik semboller arasında `pace` saniye bekler.
    - HTTP 429 yanıtı alınırsa kalan sembolleri sorgulamadan anında durur.
    """
    now_val = time.time() if now_ts is None else float(now_ts)
    eligible: list[str] = []
    seen: set[str] = set()
    for raw in symbols or ():
        if not isinstance(raw, str):
            continue
        sym = raw.strip().upper()
        if sym and sym not in seen and is_catalyst_eligible(sym):
            seen.add(sym)
            eligible.append(sym)

    disk_entries = load_catalysts_cache(path=cache_path, ttl=ttl, now=now_val)
    to_fetch: list[str] = []
    cached_count = 0
    cache_dirty = False

    for sym in eligible:
        if not force and sym in disk_entries:
            cached_count += 1
            continue
        if not force and fetcher is None:
            mem_entry = _memory_fundamentals_entry(sym, now_val)
            if mem_entry is not None:
                disk_entries[sym] = mem_entry
                cached_count += 1
                cache_dirty = True
                continue
        to_fetch.append(sym)

    fetch_fn = fetcher if fetcher is not None else market_data.fetch_fundamentals
    fetched_count = 0
    rate_limited = False
    errors: dict[str, str] = {}

    for sym in to_fetch:
        if stop_event is not None and stop_event.is_set():
            break
        if fetched_count > 0 and pace > 0:
            sleep_fn(pace)
            if stop_event is not None and stop_event.is_set():
                break
        if force and fetcher is None:
            with market_data._FUNDAMENTALS_LOCK:
                market_data._FUNDAMENTALS_CACHE.pop(sym, None)
                market_data._FUNDAMENTALS_FAIL_CACHE.pop(sym, None)
        fetched_count += 1
        try:
            data = fetch_fn(sym)
        except Exception as exc:
            if _is_rate_limited(exc):
                rate_limited = True
                log.warning(
                    "katalizör sorgusu HTTP 429 ile sınırlandı (%s); kalan semboller atlandı",
                    sym,
                )
                break
            errors[sym] = str(exc)
            continue
        if isinstance(data, Mapping):
            disk_entries[sym] = (now_val, _clean_cache_record(sym, data))
            cache_dirty = True

    if cache_dirty:
        save_catalysts_cache(disk_entries, path=cache_path)

    items: list[dict[str, Any]] = []
    for sym in eligible:
        entry = disk_entries.get(sym)
        if entry is not None:
            items.extend(extract_symbol_catalysts(sym, entry[1], now_ts=now_val))
    items.sort(key=lambda it: (it["days_away"], it["date_ts"], it["symbol"], it["kind"]))
    return {
        "items": items,
        "grouped": group_catalysts(items),
        "fetched": fetched_count,
        "cached": cached_count,
        "rate_limited": rate_limited,
        "errors": errors,
        "ts": now_val,
    }
