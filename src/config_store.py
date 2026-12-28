"""Config şeması, doğrulama, geçmiş ve snapshot depolama (Tk yok)."""
import datetime
import json
import logging
import math
import os
import re
import shutil
import threading
import time
from typing import Any

from chart_levels import clean_chart_levels
from data_parse import (_dividend_list, _ohlc_list, _split_list,
                        _to_float)
from theme_engine import LAYOUT_DEFAULTS, clean_custom_themes
from watchlist_tabs import TAB_STRIP_MODES

log = logging.getLogger("stockwidget")
JsonDict = dict[str, Any]

SETTINGS_DEFAULTS: dict[str, Any] = {
    "theme": "gece",
    "opacity": 0.97,
    "density": "normal",
    "always_on_top": True,
    "refresh_open": 15,
    "refresh_closed": 60,
    "pause_when_closed": False,
    "night_pause": True,
    "extended_hours": True,
    "close_to_tray": True,
    "sort_mode": "manual",
    "portfolio_show_cost": False,
    "portfolio_base_currency": "",
    "cash": {},
    "dividends": [],
    "realized": [],
    "hide_portfolio_amount": False,
    "alarms": {},
    "chart_levels": {},
    "quiet_enabled": False,
    "quiet_start": 23,
    "quiet_end": 8,
    "focus_mode": False,
    "focus_symbol": "",
    "symbol_groups": {},
    "symbol_colors": {},
    "group_filter": "",
    "language": "tr",
    "news_enabled": True,
    "news_side": "right",
    "news_company_only": False,
    "news_density": "comfortable",
    "alloc_chart": "bar",
    "alloc_palette": "categorical",
    "treemap_color_mode": "daily",
    "pf_chart_range": "30",
    "pf_chart_mode": "value",
    "pf_chart_fill": True,
    "pf_chart_cost": False,
    "watchlists": {},
    "alarm_sound": False,
    "refresh_profile": "normal",
    "heatmap_mode": False,
    "macro_strip": False,
    "ticker_mode": False,
    "dock_snap": True,
    "accessibility_large": False,
    "chart_log": False,
    "chart_sma": False,
    "chart_vwap": False,
    "chart_session_bands": False,
    "chart_osc_rsi": False,
    "chart_osc_macd": False,
    "last_seen_version": "",
    "custom_themes": {},
    **LAYOUT_DEFAULTS,
}

DEFAULT_SYMBOLS = ["AAPL", "MSFT", "NVDA", "GOOGL", "AMZN"]
MAX_SYMBOLS = 20
# Yahoo sembolleri: AAPL, BRK-B, ^GSPC, ES=F, BTC-USD
SYMBOL_RE = re.compile(r"^[A-Z0-9^][A-Z0-9.\-^=]{0,11}$")

def _cfg_bool(cfg: JsonDict, key: str, default: bool) -> bool:
    """config.json'daki gevşek yazılmış doğru/yanlış değerlerini normalize eder."""
    value = cfg.get(key, default)
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return default
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("1", "true", "yes", "on", "evet", "acik", "açık"):
            return True
        if text in ("0", "false", "no", "off", "hayir", "hayır", "kapali",
                    "kapalı"):
            return False
    return default

def _to_int(value: Any, default: int | None = None) -> int | None:
    """Gevşek sayı -> int; geçersiz değerde `default`."""
    if isinstance(value, bool):
        return default
    if isinstance(value, float) and not math.isfinite(value):
        return default
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default

# Borsa öneki yazan kullanıcılar için: "NASDAQ:AAPL", "BIST:ASELS" gibi
# TradingView biçimleri kabul edilir. BIST öneki Yahoo'nun ".IS" ekine çevrilir.
EXCHANGE_PREFIXES = {
    "NASDAQ": "", "NYSE": "", "AMEX": "", "ARCA": "", "NYSEARCA": "",
    "BATS": "", "CBOE": "", "OTC": "", "US": "",
    "BIST": ".IS", "IST": ".IS", "IMKB": ".IS",
}


def clean_symbol(value: object) -> str | None:
    """Tek sembolü doğrular: büyük harf, boşluksuz; geçersizse None.

    - "aapl" / " Aapl " → "AAPL"
    - "NASDAQ:AAPL" → "AAPL", "BIST:ASELS" → "ASELS.IS"
    - "BRK.B" (sınıf hissesi) → "BRK-B"; "THYAO.IS" borsa eki korunur.
    """
    if not isinstance(value, str):
        return None
    sym = " ".join(value.split()).upper()
    prefix, sep, rest = sym.partition(":")
    if sep:
        if prefix not in EXCHANGE_PREFIXES or not rest:
            return None
        suffix = EXCHANGE_PREFIXES[prefix]
        sym = rest if (not suffix or rest.endswith(suffix)) else rest + suffix
    head, dot, tail = sym.rpartition(".")
    if dot and head and len(tail) == 1:
        # BRK.B → BRK-B: Yahoo sınıf hisselerinde nokta değil tire kullanır.
        sym = head + "-" + tail
    if not sym or not SYMBOL_RE.match(sym):
        return None
    return sym

def symbol_candidates(value: object) -> list[str]:
    """Ekleme sırasında sırayla denenecek Yahoo biçimleri.

    Yalnızca kullanıcı sembol eklerken kullanılır; periyodik yenilemede
    ek istek üretmez. İlk biçim tutarsa ikinci istek atılmaz.
    """
    sym = clean_symbol(value)
    if not sym:
        return []
    out = [sym]
    bare = ("." not in sym and "-" not in sym and "=" not in sym
            and not sym.startswith("^"))
    if bare:
        # "ASELS" yazan kullanıcı BIST'i kastediyor olabilir; Yahoo ".IS" ister.
        out.append(sym + ".IS")
    return out

def clean_symbols(value: object) -> list[str]:
    """Sembol listesini doğrular: string, büyük harf, tekrarsız, sınırlı.

    Liste türü doğruysa bilinçli boşaltılmış liste korunur; yalnız eksik veya
    geçersiz config değeri varsayılan sembollere düşer.
    """
    if not isinstance(value, (list, tuple)):
        return list(DEFAULT_SYMBOLS)
    out = []
    for item in value:
        sym = clean_symbol(item)
        if sym and sym not in out:
            out.append(sym)
    return out[:MAX_SYMBOLS]

def clean_positions(value: object) -> dict[str, JsonDict]:
    """Portföy kayıtlarını doğrular; geçersiz satırlar sessizce atılır."""
    out: dict[str, dict[str, Any]] = {}
    if not isinstance(value, dict):
        return out
    for key, rec in value.items():
        sym = clean_symbol(key)
        if not sym or not isinstance(rec, dict):
            continue
        qty = _to_float(rec.get("qty"))
        avg = _to_float(rec.get("avg"))
        if (qty is None or avg is None or qty <= 0 or avg < 0
                or qty > 1e12 or avg > 1e12):
            continue
        clean = {"qty": qty, "avg": avg}
        target = _to_float(rec.get("target"))
        if target is not None and 0 < target <= 1e12:
            clean["target"] = target
        currency = clean_currency(rec.get("currency"))
        if currency:
            clean["currency"] = currency
        note = rec.get("note")
        if isinstance(note, str) and note.strip():
            clean["note"] = note.strip()[:120]
        out[sym] = clean
    return out

CURRENCY_RE = re.compile(r"^[A-Z0-9]{2,8}$")
MAX_CURRENCIES = 20
CASHFLOW_MAX_ENTRIES = 500


def clean_currency(value: Any) -> str | None:
    """ISO benzeri para birimi kodunu doğrular; geçersizse None."""
    if not isinstance(value, str):
        return None
    cur = value.strip().upper()
    return cur if CURRENCY_RE.match(cur) else None


def clean_cash(value: Any) -> dict[str, float]:
    """Para birimi başına nakit bakiyelerini doğrular."""
    out: dict[str, float] = {}
    if not isinstance(value, dict):
        return out
    for key, raw_amount in value.items():
        cur = clean_currency(key)
        amount = _to_float(raw_amount)
        if not cur or amount is None or abs(amount) > 1e12:
            continue
        if amount:
            out[cur] = amount
        if len(out) >= MAX_CURRENCIES:
            break
    return out


def clean_cashflow_entries(value: Any, allow_negative: bool) -> list[JsonDict]:
    """Temettü/realize k-z hareket defterini doğrular.

    Kayıt şekli: date(YYYY-MM-DD), symbol(opsiyonel), amount, currency, note.
    Eski/bozuk satırlar atılır; tarih zorunludur çünkü defter zaman serisidir.
    """
    entries = value.get("entries") if isinstance(value, dict) else value
    if not isinstance(entries, list):
        return []
    out: list[JsonDict] = []
    for rec in entries:
        if not isinstance(rec, dict):
            continue
        try:
            day = datetime.date.fromisoformat(str(rec.get("date")))
        except (TypeError, ValueError):
            continue
        amount = _to_float(rec.get("amount"))
        cur = clean_currency(rec.get("currency"))
        if amount is None or amount == 0 or abs(amount) > 1e12 or not cur:
            continue
        if not allow_negative and amount < 0:
            continue
        clean: JsonDict = {"date": day.isoformat(), "amount": amount,
                           "currency": cur}
        sym = clean_symbol(rec.get("symbol"))
        if sym:
            clean["symbol"] = sym
        note = rec.get("note")
        if isinstance(note, str) and note.strip():
            clean["note"] = " ".join(note.split())[:120]
        out.append(clean)
        if len(out) >= CASHFLOW_MAX_ENTRIES:
            break
    out.sort(key=lambda item: (item["date"], item.get("symbol") or ""))
    return out


MAX_WATCHLISTS = 10
def _valid_watchlist_name(name: str) -> bool:
    return bool(name) and len(name) <= 24 and not any(
        ord(ch) < 32 for ch in name)


def clean_watchlists(value: object) -> dict[str, list[str]]:
    """Kayıtlı takip listelerini doğrular: {ad: [sembol, ...]}.

    En fazla MAX_WATCHLISTS liste; her liste en az 1 geçerli sembol
    içermeli. Bozuk girdiler sessizce atılır.
    """
    out: dict[str, list[str]] = {}
    if not isinstance(value, dict):
        return out
    for name, symbols in value.items():
        if len(out) >= MAX_WATCHLISTS:
            break
        if not isinstance(name, str) or not _valid_watchlist_name(name.strip()):
            continue
        if not isinstance(symbols, (list, tuple)):
            continue
        cleaned: list[str] = []
        for item in symbols:
            sym = clean_symbol(item)
            if sym and sym not in cleaned:
                cleaned.append(sym)
        if cleaned:
            out[name.strip()] = cleaned[:MAX_SYMBOLS]
    return out


def clean_symbol_groups(value: object) -> dict[str, str]:
    """{sembol: grup adı} eşlemesini doğrular; boş/geçersizleri atar."""
    out: dict[str, str] = {}
    if not isinstance(value, dict):
        return out
    for key, group in value.items():
        sym = clean_symbol(key)
        if not sym or not isinstance(group, str):
            continue
        name = group.strip()[:24]
        if name:
            out[sym] = name
    return out

def clean_symbol_colors(value: object) -> dict[str, str]:
    """{sembol: #RRGGBB} renk eşlemesini doğrular."""
    out: dict[str, str] = {}
    if not isinstance(value, dict):
        return out
    for key, color in value.items():
        sym = clean_symbol(key)
        if not sym or not isinstance(color, str):
            continue
        text = color.strip()
        if re.fullmatch(r"#[0-9A-Fa-f]{6}", text):
            out[sym] = text.upper()
    return out


def clean_alarms(value: object) -> dict[str, JsonDict]:
    """Sembol başına fiyat/yüzde alarmlarını doğrular.

    Model: {"AAPL": {"above": 200, "below": 150, "pct": 5,
                     "extended": False}}. Alanların hepsi isteğe bağlıdır;
    boş kayıtlar ve geçersiz değerler atılır.
    """
    out: dict[str, dict[str, Any]] = {}
    if not isinstance(value, dict):
        return out
    for key, rec in value.items():
        sym = clean_symbol(key)
        if not sym or not isinstance(rec, dict):
            continue
        clean = {}
        for field in ("above", "below", "pct", "profit", "loss"):
            number = _to_float(rec.get(field))
            if number is not None and number > 0:
                clean[field] = number
        vol = _to_float(rec.get("vol_spike"))
        if vol is not None and vol > 1:
            clean["vol_spike"] = min(100.0, vol)
        for field in ("rsi_above", "rsi_below"):
            number = _to_float(rec.get(field))
            if number is not None and 1 <= number <= 99:
                clean[field] = number
        if rec.get("sma_cross") is True:
            clean["sma_cross"] = True
        if not clean:
            continue
        clean["extended"] = rec.get("extended") is True
        out[sym] = clean
    return out

def _atomic_write_json(path: str, payload: Any, indent: int | None = None) -> bool:
    """JSON dosyasını geçici dosya + yer değiştirme ile atomik yazar."""
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            if indent is None:
                json.dump(payload, f, separators=(",", ":"))
            else:
                json.dump(payload, f, indent=indent)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(6):
            try:
                os.replace(tmp, path)
                return True
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.005 * (attempt + 1))
        return True
    except (OSError, TypeError, ValueError) as exc:
        log.debug("JSON yazılamadı (%s): %s", path, exc)
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False

HISTORY_MAX_ENTRIES = 400


def clean_history(value: Any) -> list[JsonDict]:
    """Portföy geçmişi: günlük, para birimi başına toplamlar."""
    entries = value.get("entries") if isinstance(value, dict) else value
    if not isinstance(entries, list):
        return []
    out: list[dict[str, Any]] = []
    seen = set()
    for rec in entries:
        if not isinstance(rec, dict):
            continue
        try:
            day = datetime.date.fromisoformat(str(rec.get("date")))
        except (TypeError, ValueError):
            continue
        totals = rec.get("totals")
        if not isinstance(totals, dict):
            continue
        clean_totals = {}
        for cur, bucket in totals.items():
            if not isinstance(cur, str) or not isinstance(bucket, dict):
                continue
            value_num = _to_float(bucket.get("value"))
            if value_num is None or value_num < 0:
                continue
            clean_totals[cur[:8]] = {
                "value": value_num,
                "cost": _to_float(bucket.get("cost")) or 0.0,
                "day": _to_float(bucket.get("day")) or 0.0,
            }
        if not clean_totals or day.isoformat() in seen:
            continue
        seen.add(day.isoformat())
        out.append({"date": day.isoformat(),
                    "ts": _to_float(rec.get("ts")) or 0.0,
                    "totals": clean_totals})
    out.sort(key=lambda item: item["date"])
    return out[-HISTORY_MAX_ENTRIES:]

def record_history(entries: Any, totals: dict[str, JsonDict] | None, day: datetime.date | str | None = None) -> list[JsonDict]:
    """Bugünün toplamını ekler/üzerine yazar; geçmişi döndürür."""
    clean_totals = {}
    for cur, bucket in (totals or {}).items():
        if not isinstance(bucket, dict):
            continue
        value_num = _to_float(bucket.get("value"))
        if value_num is None or value_num < 0:
            continue
        clean_totals[str(cur)[:8]] = {
            "value": value_num,
            "cost": _to_float(bucket.get("cost")) or 0.0,
            "day": _to_float(bucket.get("day")) or 0.0,
        }
    if not clean_totals:
        return clean_history(entries)
    day = day or datetime.date.today()
    if isinstance(day, str):
        try:
            day = datetime.date.fromisoformat(day)
        except ValueError:
            day = datetime.date.today()
    iso = day.isoformat()
    clean = clean_history(entries)
    existing = next((item for item in clean if item.get("date") == iso), None)
    if existing and existing.get("totals") == clean_totals:
        return clean          # aynı gün aynı toplam: gereksiz yazma yok
    kept = [item for item in clean if item.get("date") != iso]
    kept.append({"date": iso, "ts": time.time(), "totals": clean_totals})
    return clean_history(kept)

def history_series(entries: Any, currency: str, days: int = 30) -> list[tuple[str, Any]]:
    """Tek para birimi için son N kayıtlı günü (tarih, değer) olarak döndürür."""
    points = []
    for item in clean_history(entries):
        bucket = (item.get("totals") or {}).get(currency)
        if bucket:
            points.append((item["date"], bucket["value"]))
    return points[-max(1, int(days)):]

def history_change(series: Any) -> float | None:
    """Serinin ilk ve son değeri arasındaki yüzde değişim; yetersizse None."""
    if not series or len(series) < 2:
        return None
    first = _to_float(series[0][1])
    last = _to_float(series[-1][1])
    if first is None or last is None or first <= 0:
        return None
    return (last / first - 1.0) * 100.0

ALARM_HISTORY_MAX = 100


def clean_alarm_history(value: Any) -> list[JsonDict]:
    entries = value.get("entries") if isinstance(value, dict) else value
    if not isinstance(entries, list):
        return []
    out = []
    for rec in entries:
        if not isinstance(rec, dict):
            continue
        message = rec.get("message")
        ts = _to_float(rec.get("ts"))
        if not isinstance(message, str) or not message.strip() or ts is None:
            continue
        out.append({"ts": ts, "message": message.strip()[:300]})
    out.sort(key=lambda item: item["ts"])
    return out[-ALARM_HISTORY_MAX:]

def append_alarm_history(entries: Any, messages: list[str], ts: float | None = None) -> list[JsonDict]:
    stamp = time.time() if ts is None else ts
    updated = clean_alarm_history(entries)
    for message in messages:
        updated.append({"ts": stamp, "message": str(message)[:300]})
    return updated[-ALARM_HISTORY_MAX:]

REDACT_SAFE_KEYS = frozenset({
    "theme", "opacity", "density", "always_on_top", "refresh_open",
    "refresh_closed", "pause_when_closed", "night_pause", "extended_hours",
    "close_to_tray", "sort_mode", "portfolio_show_cost",
    "hide_portfolio_amount", "quiet_enabled", "quiet_start", "quiet_end",
    "focus_mode", "language", "news_enabled", "news_side",
    "news_company_only", "news_density", "card_width", "badge_style",
    "corner_radius", "ui_font_family", "mono_font_family",
    "show_color_stripe", "show_sparkline", "show_spark_volume",
    "show_company_name", "show_row_pl", "show_portfolio_footer",
    "tab_strip_mode", "portfolio_base_currency", "treemap_color_mode",
})


def redact_config(cfg: JsonDict | None) -> JsonDict:
    """Destek paketi için yalnız güvenli olduğu bilinen ayarları bırakır."""
    cfg = cfg or {}
    safe = {k: v for k, v in cfg.items() if k in REDACT_SAFE_KEYS}
    safe["symbols_count"] = len(cfg.get("symbols") or [])
    safe["positions_count"] = len(cfg.get("positions") or {})
    safe["alarms_count"] = len(cfg.get("alarms") or {})
    safe["chart_levels_count"] = sum(
        len(v) for v in (cfg.get("chart_levels") or {}).values()
        if isinstance(v, list)
    )
    safe["groups_count"] = len(set(
        (cfg.get("symbol_groups") or {}).values()))
    return safe



def normalize_config(raw: JsonDict | None, valid_themes: Any) -> JsonDict:
    """Ham config sözlüğünü şemaya göre doğrular ve tamamlar."""
    cfg: dict[str, Any] = dict(SETTINGS_DEFAULTS)
    if raw:
        cfg.update(raw)
    cfg["symbols"] = clean_symbols(cfg.get("symbols"))
    cfg["custom_themes"] = clean_custom_themes(cfg.get("custom_themes"))
    all_valid_themes = set(valid_themes) | set(cfg["custom_themes"].keys())
    if not isinstance(cfg.get("theme"), str) or cfg["theme"] not in all_valid_themes:
        cfg["theme"] = SETTINGS_DEFAULTS["theme"]
    opacity = _to_float(cfg.get("opacity"))
    if opacity is None:
        opacity = SETTINGS_DEFAULTS["opacity"]
    cfg["opacity"] = min(1.0, max(0.6, opacity))
    if cfg.get("density") not in ("normal", "compact"):
        cfg["density"] = SETTINGS_DEFAULTS["density"]
    cfg["positions"] = clean_positions(cfg.get("positions"))
    cfg["cash"] = clean_cash(cfg.get("cash"))
    cfg["dividends"] = clean_cashflow_entries(cfg.get("dividends"), False)
    cfg["realized"] = clean_cashflow_entries(cfg.get("realized"), True)
    cfg["alarms"] = clean_alarms(cfg.get("alarms"))
    cfg["chart_levels"] = clean_chart_levels(cfg.get("chart_levels"))
    groups = clean_symbol_groups(cfg.get("symbol_groups"))
    cfg["symbol_groups"] = {s: g for s, g in groups.items()
                            if s in cfg["symbols"]}
    colors = clean_symbol_colors(cfg.get("symbol_colors"))
    cfg["symbol_colors"] = {s: c for s, c in colors.items()
                            if s in cfg["symbols"]}
    cfg["quiet_enabled"] = _cfg_bool(cfg, "quiet_enabled", False)
    for key in ("quiet_start", "quiet_end"):
        minutes = _to_int(cfg.get(key), SETTINGS_DEFAULTS[key])
        if minutes is None:
            minutes = int(SETTINGS_DEFAULTS[key])
        cfg[key] = min(23, max(0, minutes))
    cfg["focus_mode"] = _cfg_bool(cfg, "focus_mode", False)
    focus = clean_symbol(cfg.get("focus_symbol"))
    cfg["focus_symbol"] = focus if focus in cfg["symbols"] else ""
    group_filter = cfg.get("group_filter")
    if not isinstance(group_filter, str):
        group_filter = ""
    if group_filter and group_filter not in set(cfg["symbol_groups"].values()):
        group_filter = ""
    cfg["group_filter"] = group_filter
    if cfg.get("language") not in ("tr", "en"):
        cfg["language"] = SETTINGS_DEFAULTS["language"]
    cfg["news_enabled"] = _cfg_bool(cfg, "news_enabled", True)
    cfg["news_company_only"] = _cfg_bool(cfg, "news_company_only", False)
    if cfg.get("news_side") not in ("left", "right"):
        cfg["news_side"] = SETTINGS_DEFAULTS["news_side"]
    if cfg.get("news_density") not in ("comfortable", "compact"):
        cfg["news_density"] = SETTINGS_DEFAULTS["news_density"]
    if cfg.get("sort_mode") not in ("manual", "change", "symbol", "value"):
        cfg["sort_mode"] = SETTINGS_DEFAULTS["sort_mode"]
    cfg["portfolio_show_cost"] = _cfg_bool(cfg, "portfolio_show_cost", False)
    cfg["hide_portfolio_amount"] = _cfg_bool(
        cfg, "hide_portfolio_amount", False)
    cfg["always_on_top"] = _cfg_bool(cfg, "always_on_top", True)
    cfg["close_to_tray"] = _cfg_bool(cfg, "close_to_tray", True)
    cfg["pause_when_closed"] = _cfg_bool(cfg, "pause_when_closed", False)
    cfg["night_pause"] = _cfg_bool(cfg, "night_pause", True)
    cfg["extended_hours"] = _cfg_bool(cfg, "extended_hours", True)
    cfg["heatmap_mode"] = _cfg_bool(cfg, "heatmap_mode", False)
    cfg["macro_strip"] = _cfg_bool(cfg, "macro_strip", False)
    cfg["ticker_mode"] = _cfg_bool(cfg, "ticker_mode", False)
    cfg["alarm_sound"] = _cfg_bool(cfg, "alarm_sound", False)
    cfg["watchlists"] = clean_watchlists(cfg.get("watchlists"))
    if cfg.get("alloc_chart") not in ("bar", "pie", "treemap"):
        cfg["alloc_chart"] = SETTINGS_DEFAULTS["alloc_chart"]
    if cfg.get("alloc_palette") not in ("categorical", "symbol"):
        cfg["alloc_palette"] = SETTINGS_DEFAULTS["alloc_palette"]
    if cfg.get("treemap_color_mode") not in ("daily", "pl"):
        cfg["treemap_color_mode"] = SETTINGS_DEFAULTS["treemap_color_mode"]
    base_cur_raw = cfg.get("portfolio_base_currency")
    base_cur = base_cur_raw.strip().upper() if isinstance(base_cur_raw, str) else ""
    cfg["portfolio_base_currency"] = base_cur if base_cur in ("", "USD", "TRY", "EUR") else ""
    if cfg.get("tab_strip_mode") not in TAB_STRIP_MODES:
        cfg["tab_strip_mode"] = str(LAYOUT_DEFAULTS["tab_strip_mode"])
    if str(cfg.get("pf_chart_range")) not in ("7", "30", "90", "all"):
        cfg["pf_chart_range"] = SETTINGS_DEFAULTS["pf_chart_range"]
    else:
        cfg["pf_chart_range"] = str(cfg["pf_chart_range"])
    if cfg.get("pf_chart_mode") not in ("value", "pct"):
        cfg["pf_chart_mode"] = SETTINGS_DEFAULTS["pf_chart_mode"]
    cfg["pf_chart_fill"] = _cfg_bool(cfg, "pf_chart_fill", True)
    cfg["pf_chart_cost"] = _cfg_bool(cfg, "pf_chart_cost", False)
    if cfg.get("refresh_profile") not in ("auto", "sakin", "normal", "aktif"):
        cfg["refresh_profile"] = SETTINGS_DEFAULTS["refresh_profile"]
    cfg["dock_snap"] = _cfg_bool(cfg, "dock_snap", True)
    cfg["accessibility_large"] = _cfg_bool(cfg, "accessibility_large", False)
    for key in (
        "chart_log",
        "chart_sma",
        "chart_vwap",
        "chart_session_bands",
        "chart_osc_rsi",
        "chart_osc_macd",
    ):
        cfg[key] = _cfg_bool(cfg, key, False)
    cw = _to_int(cfg.get("card_width"), int(LAYOUT_DEFAULTS["card_width"]))
    cfg["card_width"] = min(380, max(240, cw if cw is not None else 300))
    if cfg.get("badge_style") not in ("pill", "square", "minimal"):
        cfg["badge_style"] = str(LAYOUT_DEFAULTS["badge_style"])
    cr = _to_int(cfg.get("corner_radius"), int(LAYOUT_DEFAULTS["corner_radius"]))
    cfg["corner_radius"] = min(18, max(0, cr if cr is not None else 14))
    for key in ("ui_font_family", "mono_font_family"):
        val = cfg.get(key)
        cfg[key] = val.strip()[:48] if isinstance(val, str) else ""
    lsv = cfg.get("last_seen_version")
    cfg["last_seen_version"] = lsv.strip()[:24] if isinstance(lsv, str) else ""
    for key in (
        "show_color_stripe",
        "show_sparkline",
        "show_spark_volume",
        "show_company_name",
        "show_row_pl",
        "show_portfolio_footer",
    ):
        cfg[key] = _cfg_bool(cfg, key, True)
    for key in ("refresh_open", "refresh_closed"):
        minutes = _to_int(cfg.get(key), SETTINGS_DEFAULTS[key])
        if minutes is None:
            minutes = int(SETTINGS_DEFAULTS[key])
        cfg[key] = min(1440, max(1, minutes))
    for key in ("x", "y"):
        cfg[key] = _to_int(cfg.get(key))
    return cfg

SNAPSHOT_NUM_FIELDS = (
    "price", "prev_close", "change_pct", "change_abs",
    "ext_price", "ext_change_pct", "ext_change_abs",
    "open", "day_high", "day_low", "high_52w", "low_52w", "volume",
    "quote_ts", "bar_ts",
)
SNAPSHOT_LIST_FIELDS = ("spark", "spark_times", "spark_volumes")

def _aligned_spark_fields(info: JsonDict) -> tuple[list[float], list[float], list[float], list[tuple[float, float, float, float]]]:
    """Paralel grafik listelerini aynı bar indekslerinde hizalar.

    Boş paralel liste "yok" sayılır; dolu listenin uzunluğu fiyat listesiyle
    uyuşmuyorsa seri güvenli olmadığı için tamamen atılır. Bozuk öğe aynı
    indeksteki tüm paralel veriyi düşürür; zaman/fiyat/hacim birbirine kaymaz.
    """
    raw_price_any = info.get("spark")
    raw_price: list[Any] = raw_price_any if isinstance(raw_price_any, list) else []
    if not raw_price:
        return [], [], [], []
    raw_times_any = info.get("spark_times")
    raw_times: list[Any] = raw_times_any if isinstance(raw_times_any, list) else []
    raw_volumes_any = info.get("spark_volumes")
    raw_volumes: list[Any] = raw_volumes_any if isinstance(raw_volumes_any, list) else []
    raw_ohlc_any = info.get("spark_ohlc")
    raw_ohlc: list[Any] = raw_ohlc_any if isinstance(raw_ohlc_any, list) else []
    use_times = bool(raw_times)
    use_volumes = bool(raw_volumes)
    use_ohlc = bool(raw_ohlc)
    count = len(raw_price)
    if ((use_times and len(raw_times) != count)
            or (use_volumes and len(raw_volumes) != count)
            or (use_ohlc and len(raw_ohlc) != count)):
        return [], [], [], []
    prices: list[float] = []
    times: list[float] = []
    volumes: list[float] = []
    ohlc_rows: list[tuple[float, float, float, float]] = []
    for i, raw_close in enumerate(raw_price[:500]):
        price_num = _to_float(raw_close)
        ts_num = _to_float(raw_times[i]) if use_times else None
        vol_num = _to_float(raw_volumes[i]) if use_volumes else None
        row_clean = _ohlc_list([raw_ohlc[i]]) if use_ohlc else []
        if (price_num is None
                or (use_times and ts_num is None)
                or (use_volumes and vol_num is None)
                or (use_ohlc and not row_clean)):
            continue
        prices.append(price_num)
        if use_times and ts_num is not None:
            times.append(ts_num)
        if use_volumes and vol_num is not None:
            volumes.append(vol_num)
        if use_ohlc and row_clean:
            ohlc_rows.append(row_clean[0])
    return prices, times, volumes, ohlc_rows


def clean_snapshot_quotes(data: Any, symbols: Any) -> tuple[dict[str, JsonDict], float | None]:
    """Snapshot JSON gövdesini güvenli quote sözlüğüne çevirir."""
    if not isinstance(data, dict):
        return {}, None
    quotes = data.get("quotes")
    if not isinstance(quotes, dict):
        return {}, None
    out = {}
    for sym in symbols or []:
        info = quotes.get(sym)
        if not isinstance(info, dict):
            continue
        price = _to_float(info.get("price"))
        prev = _to_float(info.get("prev_close"))
        pct = _to_float(info.get("change_pct"))
        if price is None or price <= 0 or prev is None or prev <= 0 or pct is None:
            continue
        # Elle bozulmuş/yarım kalmış dosya çizim sırasında çökmesin:
        # tüm sayısal alanlar ve grafik listeleri burada doğrulanır.
        clean = {}
        for key in SNAPSHOT_NUM_FIELDS:
            clean[key] = _to_float(info.get(key))
        spark, spark_times, spark_volumes, spark_ohlc = _aligned_spark_fields(info)
        clean["spark"] = spark
        clean["spark_times"] = spark_times
        clean["spark_volumes"] = spark_volumes
        clean["spark_ohlc"] = spark_ohlc
        clean["dividends"] = _dividend_list(info.get("dividends"))
        clean["splits"] = _split_list(info.get("splits"))
        clean["price"] = price
        clean["prev_close"] = prev
        clean["change_pct"] = pct
        if clean["change_abs"] is None:
            clean["change_abs"] = price - prev
        for text_key in ("name", "currency", "exchange", "exchange_code",
                         "market_state", "timezone", "instrument_type",
                         "source", "source_label"):
            text = info.get(text_key)
            clean[text_key] = text if isinstance(text, str) else ""
        clean["name"] = clean["name"] or sym
        if clean["source"] not in ("yahoo", "nasdaq"):
            clean["source"] = "yahoo"
        clean["source_label"] = (clean["source_label"]
                                 or ("Nasdaq" if clean["source"] == "nasdaq"
                                     else "Yahoo Finance"))
        clean["delayed"] = (bool(info.get("delayed"))
                            and clean["source"] == "nasdaq")
        clean["ext_session"] = (info.get("ext_session")
                                if info.get("ext_session") in ("pre", "post")
                                else None)
        if clean["ext_session"] and _to_float(clean.get("ext_price")) is None:
            clean["ext_session"] = None
        volume = _to_float(clean.get("volume"))
        clean["volume"] = volume if volume is None or volume >= 0 else None
        now = time.time()
        for ts_key in ("quote_ts", "bar_ts"):
            stamp = _to_float(clean.get(ts_key))
            if stamp is not None and stamp > now + 300:
                clean[ts_key] = None
        out[sym] = clean
    return out, _to_float(data.get("ts"))


def load_history_file(path: str) -> list[JsonDict]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return clean_history(json.load(f))
    except (OSError, ValueError):
        return []


def save_history_file(path: str, entries: Any) -> bool:
    return _atomic_write_json(path, {"entries": clean_history(entries)})


def load_alarm_history_file(path: str) -> list[JsonDict]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return clean_alarm_history(json.load(f))
    except (OSError, ValueError):
        return []


def save_alarm_history_file(path: str, entries: Any) -> bool:
    return _atomic_write_json(path, {"entries": clean_alarm_history(entries)})


def read_config_file(path: str) -> tuple[JsonDict, bool]:
    """config.json'ı okur; bozuksa `.bak` yedeğine düşer.

    Dönüş: (veri, yedekten_mi). Bayrak state'i çağıran modülde tutulur.
    """
    for candidate in (path, path + ".bak"):
        if not os.path.exists(candidate):
            continue
        try:
            with open(candidate, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
        except (OSError, ValueError) as exc:
            log.warning("config okunamadı (%s): %s", candidate, exc)
            continue
        if not isinstance(data, dict):
            log.warning("config kökü nesne değil (%s)", candidate)
            continue
        from_backup = candidate != path
        if from_backup:
            log.warning("config bozuk; yedekten kurtarıldı")
        return data, from_backup
    return {}, False


def write_config_file(path: str, cfg: JsonDict, make_backup: bool = True) -> bool:
    """Ayarları atomik yazar: yazma kesilse bile eski dosya bozulmaz."""
    if os.path.exists(path) and make_backup:
        try:
            shutil.copy2(path, path + ".bak")
        except OSError:
            pass
    if _atomic_write_json(path, cfg, indent=2):
        return True
    log.warning("config yazılamadı: atomik yazım başarısız")
    return False


def load_snapshot_file(path: str, symbols: Any) -> tuple[dict[str, JsonDict], float | None]:
    """Son başarılı fiyatları okur: açılışta anında gösterim için."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}, None
    return clean_snapshot_quotes(data, symbols)


def save_snapshot_file(path: str, quotes: Any, now: float | None = None) -> None:
    """Son fiyatları diske yazar (atomik); hata uygulamayı etkilemez."""
    if not quotes:
        return
    _atomic_write_json(path, {"ts": time.time() if now is None else now,
                              "quotes": quotes})


API_STATS_KEYS = ("yahoo", "nasdaq", "github", "news", "other")


def clean_api_stats(data: Any) -> JsonDict | None:
    """api_stats.json içeriğini doğrular; bozuksa None döner."""
    if not isinstance(data, dict):
        return None
    date = data.get("date")
    if not isinstance(date, str) or len(date) != 10:
        return None
    counts_raw = data.get("counts")
    counts: dict[str, int] = {}
    if isinstance(counts_raw, dict):
        for key in API_STATS_KEYS:
            number = _to_int(counts_raw.get(key), 0)
            if number and number > 0:
                counts[key] = min(10**7, number)
    last_429 = _to_float(data.get("last_429"))
    return {"date": date, "counts": counts,
            "last_429": last_429 if last_429 and last_429 > 0 else None}


def load_api_stats_file(path: str) -> JsonDict | None:
    """Günlük API istek sayaçlarını okur."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return clean_api_stats(data)


def save_api_stats_file(path: str, stats: Any) -> bool:
    """Günlük API istek sayaçlarını atomik yazar."""
    clean = clean_api_stats(stats)
    if clean is None:
        return False
    return _atomic_write_json(path, clean)


def merge_api_stats(base: JsonDict | None, delta_counts: Any,
                    last_429: Any = None, now: float | None = None) -> JsonDict:
    """Günlük sayaçlara süreç içi artışı ekler; tarih değişince sıfırlar."""
    import datetime as _dt
    today = _dt.date.today().isoformat() if now is None else _dt.datetime.fromtimestamp(now).date().isoformat()
    if base and base.get("date") == today:
        counts = dict(base.get("counts") or {})
        merged_429 = _to_float(base.get("last_429"))
    else:
        counts = {}
        merged_429 = None
    if isinstance(delta_counts, dict):
        for key in API_STATS_KEYS:
            number = _to_int(delta_counts.get(key), 0)
            if number and number > 0:
                counts[key] = counts.get(key, 0) + number
    new_429 = _to_float(last_429)
    if new_429 and (merged_429 is None or new_429 > merged_429):
        merged_429 = new_429
    return {"date": today, "counts": counts, "last_429": merged_429}

BACKUP_VERSION = 1
BACKUP_APP = "StockWidget"


def build_backup_payload(cfg: JsonDict, history: Any = None,
                         alarm_history: Any = None, api_stats: Any = None,
                         app_version: str = "", now: float | None = None) -> JsonDict:
    """Şema versiyonlu tam kullanıcı verisi yedeği üretir.

    Fiyat snapshot'ı bilinçli olarak yoktur: o yalnızca yeniden üretilebilir
    önbellektir. Config; semboller, portföy, alarmlar, listeler, gruplar ve
    görünüm tercihlerini zaten taşır.
    """
    stamp = datetime.datetime.fromtimestamp(
        time.time() if now is None else now, datetime.timezone.utc)
    return {
        "app": BACKUP_APP,
        "backup_version": BACKUP_VERSION,
        "created_at": stamp.isoformat().replace("+00:00", "Z"),
        "app_version": str(app_version or ""),
        "config": dict(cfg or {}),
        "history": {"entries": clean_history(history)},
        "alarm_history": {"entries": clean_alarm_history(alarm_history)},
        "api_stats": clean_api_stats(api_stats),
    }


def parse_backup_payload(data: Any, valid_themes: Any) -> tuple[JsonDict | None, str | None]:
    """Yedek JSON'unu doğrular ve uygulama şemasına normalize eder.

    Dönüş: (payload, hata). Hata varsa payload None olur. Eksik isteğe bağlı
    tarihçe bölümleri boş kabul edilir; bozuk config yedeği reddedilir.
    """
    if not isinstance(data, dict):
        return None, "Yedek kökü nesne değil."
    if data.get("app") != BACKUP_APP:
        return None, "Dosya StockWidget yedeği değil."
    version = _to_int(data.get("backup_version"))
    if version != BACKUP_VERSION:
        return None, "Desteklenmeyen yedek sürümü: %s" % data.get("backup_version")
    raw_cfg = data.get("config")
    if not isinstance(raw_cfg, dict):
        return None, "Yedekte geçerli config bölümü yok."
    cfg = normalize_config(raw_cfg, valid_themes)
    api_stats = clean_api_stats(data.get("api_stats"))
    created_at = str(data.get("created_at") or "")[:64]
    if created_at:
        try:
            datetime.datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        except ValueError:
            created_at = ""
    return {
        "config": cfg,
        "history": clean_history(data.get("history")),
        "alarm_history": clean_alarm_history(data.get("alarm_history")),
        "api_stats": api_stats,
        "created_at": created_at,
        "app_version": str(data.get("app_version") or "")[:40],
    }, None
