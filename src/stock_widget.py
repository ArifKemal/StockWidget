import os
import re
import sys
import json
import math
import time
import queue
import ctypes
import ctypes.wintypes
import datetime
import logging
import platform
import random
import shutil
import threading
import urllib.parse
import webbrowser
import zipfile
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox
from logging.handlers import RotatingFileHandler
from functools import partial
from typing import Any, Callable, Literal

import requests

import i18n
from i18n import tr as T

from ui_kit import (  # noqa: F401  (eski genel API korunur)
    ANIM_CLOSE_MS, ANIM_FRAME_MS, ANIM_HOVER_MS, ANIM_MS, ANIM_SLIDE,
    CHART_PALETTE, _ensure_ttk_style, _hex_rgb, _hex_to_colorref, _shade,
    anim_enabled, apply_borderless_dwm, apply_win10_round_region, blend_color,
    cancel_after_events, dark_title_bar, dialog_header, ease_out, fade,
    is_win11, modern_button, modern_card, modern_checkbutton, modern_entry,
    modern_scrollbar, pick_mono, release_tk_variables, round_rect, run_anim,
    sync_theme, update_borderless_dwm_border)

from formatting import fmt_money, fmt_volume  # noqa: F401
from fundamentals import compact_number, parse_fundamentals  # noqa: F401
from rendering import render_candles, render_spark  # noqa: F401
from portfolio_logic import (  # noqa: F401  (eski genel API korunur)
    PORTFOLIO_CSV_HEADER, PORTFOLIO_CSV_MAX_BYTES, alarm_quote,
    display_price, evaluate_alarm, is_quiet_time, parse_portfolio_csv_text,
    portfolio_allocation, portfolio_csv_rows, portfolio_extras_totals,
    position_currency, previous_close_value, reference_close)
import widget_features
import updater as _updater
import sec_xray_ui as _sec_xray_ui
from detail_panel import DetailPanel
import dialogs as _dialogs
import menus as _menus
import data_transfer_ui as _data_transfer_ui
from config_store import (  # noqa: F401  (eski genel API korunur)
    ALARM_HISTORY_MAX, DEFAULT_SYMBOLS, EXCHANGE_PREFIXES,
    HISTORY_MAX_ENTRIES, MAX_SYMBOLS, SETTINGS_DEFAULTS,
    SNAPSHOT_LIST_FIELDS, SNAPSHOT_NUM_FIELDS, SYMBOL_RE,
    _atomic_write_json, _cfg_bool, _to_int, append_alarm_history,
    build_backup_payload, parse_backup_payload,
    clean_alarm_history, clean_alarms, clean_history, clean_positions,
    clean_symbol, clean_symbol_groups, clean_symbols, history_change,
    history_series, normalize_config, read_config_file, record_history,
    redact_config, save_alarm_history_file, save_history_file,
    save_snapshot_file, load_alarm_history_file, load_history_file,
    load_snapshot_file, clean_api_stats, merge_api_stats,
    load_api_stats_file, save_api_stats_file, clean_watchlists,
    symbol_candidates, write_config_file)
from quotes import (  # noqa: F401  (eski genel API korunur)
    API_URL, is_us_exchange, quote_url)
from quotes import fetch_quote as _fetch_quote_impl
from quotes import fetch_fallback_quote as _fetch_fallback_quote_impl
from sw_types import QuoteDict, Theme  # noqa: F401
from net import (  # noqa: F401  (eski genel API ve test kancaları korunur)
    HEADERS, INTERVAL_CLOSED, INTERVAL_OPEN, INTERVAL_RETRY,
    RETRY_BACKOFF_MAX, THROTTLE_429, _HTTP, _HTTP_LOCK, _http_get,
    _retry_after, _host_key, _record_http, fetch_error_kind,
    fetch_error_summary, http_stats_snapshot, retry_delay)
from win32_screen import clamp_to_screen, monitor_work_area, virtual_screen  # noqa: F401
from market_time import (  # noqa: F401  (eski genel API korunur)
    DATA_FRESH_SECONDS, SESSION_LABEL, _et_offset_hours, _easter,
    _last_weekday, _nth_weekday, _observed, _rel_seconds, bar_session,
    data_age_text, early_closes, et_now, initial_stale, is_market_holiday,
    market_holidays, market_phase, newest_quote_ts, offline_status_text,
    session_epoch_range, trading_day, us_quiet_hours)
from market_calendar import (  # noqa: F401  (takvim fonksiyonları dışa aktarılır)
    PROFILE_LABEL, crypto_phase, exchange_profile, market_state_phase,
    phase_label, tr_half_days, tr_holidays, tr_phase)

from chart_math import (  # noqa: F401  (eski genel API korunur)
    benchmark_symbol, chart_price_at, downsample_ohlc, sma, zoom_bounds)
from data_parse import (  # noqa: F401  (eski genel API korunur)
    SNAPSHOT_MAX_POINTS, _dividend_list, _num_list, _ohlc_list, _split_list,
    _to_float, parse_dividends, parse_splits,
    series_data_clean as _series_data_clean)
from data_sources import (  # noqa: F401  (yeni yedek kaynak API'si)
    NASDAQ_ASSET_CLASSES, NASDAQ_HEADERS, is_nasdaq_symbol,
    nasdaq_chart_url, nasdaq_info_url, parse_nasdaq_chart,
    parse_nasdaq_info)
from news import (  # noqa: F401  (haber yardımcıları)
    NEWS_MAX, NEWS_REFRESH_COOLDOWN, NEWS_TTL, build_feed_urls, clean_title,
    feed_is_fresh, format_item_time, manual_refresh_allowed, parse_rss,
    source_color, source_initial)
from symbol_list import filter_symbols, reorder_symbols  # noqa: F401

try:
    import pystray
    TRAY_AVAILABLE = True
except ImportError:
    TRAY_AVAILABLE = False

RESAMPLE_LANCZOS: Any
try:
    from PIL import Image, ImageDraw, ImageTk
    PIL_AVAILABLE = True
    try:
        RESAMPLE_LANCZOS = Image.Resampling.LANCZOS
    except AttributeError:      # Pillow < 9.1
        RESAMPLE_LANCZOS = getattr(Image, "LANCZOS")
except ImportError:
    PIL_AVAILABLE = False
    RESAMPLE_LANCZOS = None

i18n.install_tk_translation()


# Script modunda (__main__) bile `import stock_widget` aynı nesneyi döndürsün;
# detail_panel paylaşılan globallere bu isimle ulaşır.
sys.modules.setdefault("stock_widget", sys.modules[__name__])


def market_open() -> bool:
    """Normal seans açık mı?"""
    return market_phase() == "regular"


def market_active() -> bool:
    """Herhangi bir seans (öncesi/normal/sonrası) açık mı?"""
    return market_phase() is not None

APP_NAME = "StockWidget"
APP_VERSION = "1.8.0"
FROZEN = bool(getattr(sys, "frozen", False))

UPDATE_URL = ("https://api.github.com/repos/ArifKemal/StockWidget/"
              "releases/latest")
RELEASES_URL = "https://github.com/ArifKemal/StockWidget/releases/latest"
UPDATE_TTL = 24 * 3600          # güncelleme kontrolü: günde en fazla 1 istek
VERSION_RE = re.compile(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?")

# PyInstaller: kod _MEIPASS'e açılır, kalıcı veri oraya yazılamaz.
def _asset_dir() -> str:
    if FROZEN:
        return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    here = os.path.dirname(os.path.abspath(__file__))
    if os.path.isdir(os.path.join(here, "assets")):
        return here
    parent = os.path.dirname(here)
    return parent if os.path.isdir(os.path.join(parent, "assets")) else here


ASSET_DIR = _asset_dir()
BASE_DIR = ASSET_DIR
ICON_FILE = os.path.join(ASSET_DIR, "assets", "stock.ico")


def _data_dir() -> Any:
    """Kalıcı ayar/log dizini: %APPDATA%\\StockWidget (yazılamazsa yanına düş)."""
    override = os.environ.get("SW_DATA_DIR")
    base = override or os.path.join(
        os.environ.get("APPDATA") or os.path.expanduser("~"), APP_NAME)
    try:
        os.makedirs(base, exist_ok=True)
    except OSError:
        base = ASSET_DIR
    return base


DATA_DIR = _data_dir()
CONFIG_FILE = os.path.join(DATA_DIR, "config.json")
LOG_FILE = os.path.join(DATA_DIR, "sw.log")
SNAPSHOT_FILE = os.path.join(DATA_DIR, "snapshot.json")
UPDATE_FILE = os.path.join(DATA_DIR, "update.json")
HISTORY_FILE = os.path.join(DATA_DIR, "portfolio-history.json")
ALARM_HISTORY_FILE = os.path.join(DATA_DIR, "alarm-history.json")
API_STATS_FILE = os.path.join(DATA_DIR, "api_stats.json")
SERIES_CACHE_FILE = os.path.join(DATA_DIR, "series-cache.json")
# Eski sürümler config'i script/exe yanına yazıyordu; ilk açılışta taşınır.
LEGACY_CONFIG = os.path.join(
    os.path.dirname(os.path.abspath(sys.executable)) if FROZEN else BASE_DIR,
    "config.json")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "StockWidget"

# İkinci kopya --toggle/--quit ile bu isimli olayları işaretler; ana pencere dinler.
# Duman testleri kurulu kopyayla çakışmasın: ayrı mutex/olay ad alanı.
_INSTANCE_SUFFIX = re.sub(
    r"[^A-Za-z0-9_-]", "", os.environ.get("SW_INSTANCE_SUFFIX", ""))[:40]
_INSTANCE_TAG = ("_" + _INSTANCE_SUFFIX) if _INSTANCE_SUFFIX else ""
TOGGLE_EVENT = "Local\\StockWidgetToggleEvent" + _INSTANCE_TAG
QUIT_EVENT = "Local\\StockWidgetQuitEvent" + _INSTANCE_TAG
EVENT_MODIFY_STATE = 0x0002

log = logging.getLogger("stockwidget")


def setup_logging() -> None:
    """pythonw.exe'de görünmeyen hataları sw.log'a yazar."""
    if log.handlers:
        return
    log.setLevel(logging.INFO)
    try:
        handler = RotatingFileHandler(LOG_FILE, maxBytes=200_000,
                                      backupCount=2, encoding="utf-8")
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(handler)
    except OSError:
        pass

def migrate_legacy_config() -> None:
    """Eski sürümün yanındaki config.json'ı kalıcı dizine taşır (bir kez)."""
    if os.path.exists(CONFIG_FILE) or not os.path.exists(LEGACY_CONFIG):
        return
    try:
        shutil.copy2(LEGACY_CONFIG, CONFIG_FILE)
    except OSError:
        pass


HOTKEY_ID = 1
HOTKEY_MODS = 0x0001 | 0x0002   # ALT | CONTROL
HOTKEY_NOREPEAT = 0x4000
HOTKEY_VK = 0x53                # S
WM_HOTKEY = 0x0312

# Ayarlar penceresi: yenileme aralığı seçenekleri (dakika)
REFRESH_OPEN_OPTIONS = (5, 15, 30)
REFRESH_CLOSED_OPTIONS = (15, 60, 120)
PAUSE_POLL = 60          # duraklatılmışken yalnızca saat kontrolü aralığı (s)

# config.json bozuk çıkıp yedekten kurtarıldıysa yedeği ezmemek için
_CONFIG_FROM_BACKUP = False

KEY = "#010203"          # transparentcolor key (rounded corners)
TkAnchor = Literal["nw", "n", "ne", "w", "center", "e", "sw", "s", "se"]
JsonDict = dict[str, Any]


def load_history() -> list[JsonDict]:
    return load_history_file(HISTORY_FILE)


def save_history(entries: Any) -> bool:
    return save_history_file(HISTORY_FILE, entries)


def load_alarm_history() -> list[JsonDict]:
    return load_alarm_history_file(ALARM_HISTORY_FILE)


def save_alarm_history(entries: Any) -> bool:
    return save_alarm_history_file(ALARM_HISTORY_FILE, entries)


def _read_config_file() -> JsonDict:
    """config.json'ı okur; bozuksa `.bak` yedeğine düşer."""
    global _CONFIG_FROM_BACKUP
    data, from_backup = read_config_file(CONFIG_FILE)
    if from_backup:
        _CONFIG_FROM_BACKUP = True
    return data


def load_config() -> JsonDict:
    return normalize_config(_read_config_file(), PALETTES)


def save_config(cfg: JsonDict) -> bool:
    """Ayarları atomik yazar; yedekten kurtarma bayrağını korur."""
    global _CONFIG_FROM_BACKUP
    ok = write_config_file(
        CONFIG_FILE, cfg, make_backup=not _CONFIG_FROM_BACKUP)
    if ok:
        _CONFIG_FROM_BACKUP = False
    return ok


def load_snapshot(symbols: Any) -> Any:
    """Son başarılı fiyatları okur: açılışta anında gösterim için."""
    return load_snapshot_file(SNAPSHOT_FILE, symbols)


def save_snapshot(quotes: dict[str, Any]) -> None:
    """Son fiyatları diske yazar (atomik); hata uygulamayı etkilemez."""
    save_snapshot_file(SNAPSHOT_FILE, quotes)


def fetch_quote(symbol: str, include_prepost: bool = True) -> QuoteDict:
    """Yahoo fiyatını çeker; testler sw._http_get patch'ini kullanır."""
    return _fetch_quote_impl(
        symbol, include_prepost, http_get=_http_get)


def fetch_fallback_quote(symbol: str, include_prepost: bool = True) -> QuoteDict | None:
    """Nasdaq yedeği; testler sw._http_get patch'ini kullanır."""
    return _fetch_fallback_quote_impl(
        symbol, include_prepost, http_get=_http_get)

PALETTES = {
    "gece": {
        "card": "#14161b", "fg": "#f2f3f5", "muted": "#8b909b",
        "dim": "#5f6570", "divider": "#22262e", "hover": "#1a1d24",
        "green": "#3ddc84", "green_dim": "#12301f",
        "red": "#ff5a5f", "red_dim": "#33181c",
        "amber": "#e8b13f", "accent": "#4c8dff",
        "raised": "#1e222a", "track": "#252a34", "menu_bg": "#1b1e25",
        "menu_active": "#2b3038", "btn": "#242833",
        "btn_hover": "#2e333f", "accent_hover": "#3b7bff",
        "entry_border": "#2c313a",
    },
    "slate": {
        "card": "#11151c", "fg": "#e6edf3", "muted": "#8b98a9",
        "dim": "#5b6676", "divider": "#1e2733", "hover": "#17202b",
        "green": "#34d399", "green_dim": "#0d2b22",
        "red": "#f87171", "red_dim": "#331a1a",
        "amber": "#fbbf24", "accent": "#60a5fa",
        "raised": "#18202a", "track": "#22303f", "menu_bg": "#151c25",
        "menu_active": "#22303f", "btn": "#1d2a36",
        "btn_hover": "#263646", "accent_hover": "#4b93f0",
        "entry_border": "#263646",
    },
    "grafit": {
        "card": "#1a1a1c", "fg": "#ececec", "muted": "#9a9a9e",
        "dim": "#6a6a6e", "divider": "#2a2a2e", "hover": "#222226",
        "green": "#4ade80", "green_dim": "#14301f",
        "red": "#ef4444", "red_dim": "#331616",
        "amber": "#eab308", "accent": "#818cf8",
        "raised": "#242428", "track": "#2e2e33", "menu_bg": "#1f1f22",
        "menu_active": "#2e2e33", "btn": "#28282c",
        "btn_hover": "#323238", "accent_hover": "#6f7ae8",
        "entry_border": "#333338",
    },
    "acik": {
        "card": "#f4f5f8", "fg": "#171a20", "muted": "#5b6472",
        "dim": "#98a0ad", "divider": "#e2e5ea", "hover": "#e9ecf1",
        "green": "#0f9d58", "green_dim": "#d7f2e3",
        "red": "#d93025", "red_dim": "#fbe3e1",
        "amber": "#a86400", "accent": "#1a73e8",
        "raised": "#eef1f5", "track": "#dfe3ea", "menu_bg": "#ffffff",
        "menu_active": "#e8eefc", "btn": "#e9ecf1",
        "btn_hover": "#dde3ec", "accent_hover": "#1565d8",
        "entry_border": "#c9ced8",
    },
    "kontrast": {
        "card": "#000000", "fg": "#ffffff", "muted": "#e0e0e0",
        "dim": "#c0c0c0", "divider": "#ffffff", "hover": "#222222",
        "green": "#00ff66", "green_dim": "#003314",
        "red": "#ff3333", "red_dim": "#330000",
        "amber": "#ffff00", "accent": "#00ccff",
        "raised": "#111111", "track": "#333333", "menu_bg": "#000000",
        "menu_active": "#333333", "btn": "#111111",
        "btn_hover": "#333333", "accent_hover": "#66e5ff",
        "entry_border": "#ffffff",
    },
    "neon": {
        "card": "#0b0a14", "fg": "#f3f1ff", "muted": "#a198cc",
        "dim": "#6b6296", "divider": "#271f47", "hover": "#151226",
        "green": "#00f5a0", "green_dim": "#093326",
        "red": "#ff3366", "red_dim": "#3b0f22",
        "amber": "#fcee0a", "accent": "#d91b8a",
        "raised": "#121022", "track": "#221c3d", "menu_bg": "#100e1f",
        "menu_active": "#261f47", "btn": "#1b1733",
        "btn_hover": "#29224d", "accent_hover": "#f02da0",
        "entry_border": "#3a2d6b",
    },
    "siber": {
        "card": "#090e14", "fg": "#ecfbff", "muted": "#82a9bd",
        "dim": "#4e7387", "divider": "#162d3d", "hover": "#101b26",
        "green": "#00ff9f", "green_dim": "#073324",
        "red": "#ff2e63", "red_dim": "#380e1f",
        "amber": "#f7d002", "accent": "#0088b8",
        "raised": "#0f1822", "track": "#182b3a", "menu_bg": "#0d151e",
        "menu_active": "#172c3d", "btn": "#142330",
        "btn_hover": "#1d3346", "accent_hover": "#00a3db",
        "entry_border": "#1f3e54",
    },
    "synth": {
        "card": "#120b1a", "fg": "#fdf2ff", "muted": "#b494c9",
        "dim": "#78588f", "divider": "#2f1c42", "hover": "#1c1129",
        "green": "#38f2af", "green_dim": "#0f332c",
        "red": "#ff4d6d", "red_dim": "#3d1324",
        "amber": "#ff9e00", "accent": "#7b2cbf",
        "raised": "#190f24", "track": "#29183b", "menu_bg": "#160d20",
        "menu_active": "#2d1a42", "btn": "#221433",
        "btn_hover": "#311c4a", "accent_hover": "#9d4edd",
        "entry_border": "#442663",
    },
    "blade": {
        "card": "#09090b", "fg": "#fff7ed", "muted": "#b89f8c",
        "dim": "#756154", "divider": "#2b1d14", "hover": "#1a1614",
        "green": "#00f59b", "green_dim": "#073022",
        "red": "#ff2e4c", "red_dim": "#380d16",
        "amber": "#ff9e1b", "accent": "#d45000",
        "raised": "#111114", "track": "#241a14", "menu_bg": "#0e0c0b",
        "menu_active": "#291a10", "btn": "#1c1410",
        "btn_hover": "#2b1e16", "accent_hover": "#ff7315",
        "entry_border": "#4a2914",
    },
}
THEME_LABEL = {
    "gece": "Gece",
    "slate": "Slate",
    "grafit": "Grafit",
    "acik": "Açık",
    "kontrast": "Kontrast",
    "neon": "Neon",
    "siber": "Siber",
    "synth": "Synth",
    "blade": "Blade",
}
THEME_ORDER = (
    "gece",
    "slate",
    "grafit",
    "acik",
    "kontrast",
    "neon",
    "siber",
    "synth",
    "blade",
)

CARD = FG = MUTED = DIM = DIVIDER = HOVER = ""
GREEN = GREEN_DIM = RED = RED_DIM = AMBER = ACCENT = ""
RAISED = TRACK = MENU_BG = MENU_ACTIVE = BTN = BTN_HOVER = ""
ACCENT_HOVER = ENTRY_BORDER = ""
THEME: Theme = Theme(**PALETTES["gece"])


def apply_palette(name: str) -> None:
    p = PALETTES.get(name) or PALETTES["gece"]
    g = globals()
    theme = Theme(**p)
    g["THEME"] = theme
    sync_theme(theme)
    g["CARD"] = p["card"]
    g["FG"] = p["fg"]
    g["MUTED"] = p["muted"]
    g["DIM"] = p["dim"]
    g["DIVIDER"] = p["divider"]
    g["HOVER"] = p["hover"]
    g["GREEN"] = p["green"]
    g["GREEN_DIM"] = p["green_dim"]
    g["RED"] = p["red"]
    g["RED_DIM"] = p["red_dim"]
    g["AMBER"] = p["amber"]
    g["ACCENT"] = p["accent"]
    g["RAISED"] = p["raised"]
    g["TRACK"] = p["track"]
    g["MENU_BG"] = p["menu_bg"]
    g["MENU_ACTIVE"] = p["menu_active"]
    g["BTN"] = p["btn"]
    g["BTN_HOVER"] = p["btn_hover"]
    g["ACCENT_HOVER"] = p["accent_hover"]
    g["ENTRY_BORDER"] = p["entry_border"]


apply_palette("gece")


def _init_dpi() -> float:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    override = _to_float(os.environ.get("SW_SCALE"))
    if override is not None:      # yalnızca DPI matris testleri için
        return min(3.0, max(0.75, override))
    try:
        return ctypes.windll.user32.GetDpiForSystem() / 96.0
    except Exception:
        return 1.0


def resolve_symbol(value: object, fetcher: Callable[..., QuoteDict] | None = None) -> tuple[str | None, QuoteDict | None, str | None]:
    """Girilen metni Yahoo sembolüne çözer.

    Dönüş: (sembol, quote, hata); hata None | "format" | "notfound" | "network".
    """
    fetch = fetcher or fetch_quote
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


def diagnostics_info(cfg: JsonDict, last: dict[str, JsonDict] | None, history: list[JsonDict] | None, version: str = APP_VERSION, now: float | None = None) -> str:
    """Destek/tanılama için okunabilir sistem özeti üretir."""
    now = time.time() if now is None else now
    data_ts = 0.0
    for info in (last or {}).values():
        ts = _to_float((info or {}).get("quote_ts"))
        if ts:
            data_ts = max(data_ts, ts)
    age = ("%.0f dk" % ((now - data_ts) / 60.0)) if data_ts else "bilinmiyor"
    lines = [
        "%s %s" % (APP_NAME, version),
        "zaman: %s" % datetime.datetime.fromtimestamp(now).strftime(
            "%Y-%m-%d %H:%M:%S"),
        "frozen: %s" % ("evet" if FROZEN else "hayır"),
        "platform: %s" % platform.platform(),
        "python: %s" % platform.python_version(),
        "veri dizini: %s" % DATA_DIR,
        "sembol: %d | portföy: %d | alarm: %d | geçmiş: %d gün" % (
            len(cfg.get("symbols") or []),
            len(cfg.get("positions") or {}),
            len(cfg.get("alarms") or {}),
            len(history or [])),
        "son fiyat yaşı: %s" % age,
        "tema/yoğunluk: %s / %s" % (cfg.get("theme"), cfg.get("density")),
        "sürüm notu: pozisyon adet/maliyet ve alarm eşikleri pakete girmez",
    ]
    return "\n".join(lines) + "\n"


def cleanup_stale_mei(max_age: int=7 * 24 * 3600) -> None:
    """Çökmelerden kalan eski PyInstaller `_MEIxxxx` klasörlerini siler.

    Yalnızca bir haftadan eski klasörlere dokunur: aynı anda çalışan başka
    bir onefile uygulamasının dizinini yanlışlıkla silmemek için.
    """
    if not FROZEN:
        return
    current = os.path.normcase(getattr(sys, "_MEIPASS", "") or "")
    temp = os.environ.get("TEMP") or os.environ.get("TMP")
    if not temp or not os.path.isdir(temp):
        return
    now = time.time()
    try:
        names = os.listdir(temp)
    except OSError:
        return
    for name in names:
        if not name.startswith("_MEI"):
            continue
        path = os.path.join(temp, name)
        if os.path.normcase(path) == current or not os.path.isdir(path):
            continue
        try:
            if now - os.path.getmtime(path) < max_age:
                continue
            shutil.rmtree(path, ignore_errors=True)
            log.info("eski onefile klasörü silindi: %s", name)
        except OSError:
            pass


def parse_version(text: str) -> Any:
    """'v1.2.3' -> (1, 2, 3); geçersizse None."""
    if not isinstance(text, str):
        return None
    match = VERSION_RE.search(text.strip().lstrip("vV"))
    if not match:
        return None
    return tuple(int(part or 0) for part in match.groups())


def _latest_release_from_redirect(timeout: int=5) -> Any:
    """API limitine takılmadan son sürüm: releases/latest yönlendirmesi.

    GitHub API anonim istekleri 403 ile sınırlayabiliyor; HTML yönlendirmesi
    `/releases/tag/vX.Y.Z` verir ve ayrı bir kota tüketmez.
    """
    try:
        resp = _http_get(RELEASES_URL, headers={
            "User-Agent": "StockWidget/%s" % APP_VERSION,
        }, timeout=timeout, allow_redirects=False)
    except requests.exceptions.RequestException:
        return None
    headers = getattr(resp, "headers", None) or {}
    location = headers.get("Location") or ""
    match = re.search(r"/releases/tag/v?([0-9][^/?#\s]*)", location)
    if not match:
        return None
    version = parse_version(match.group(1))
    if not version:
        return None
    return {"version": ".".join(str(x) for x in version),
            "url": location, "ts": time.time()}


def check_latest_release(timeout: int=5) -> Any:
    """GitHub'daki son sürümü sorar; ağ hatasında None döner.

    Önce `releases/latest` HTML yönlendirmesi denenir (API kotası tüketmez,
    günde tek istek); olmazsa GitHub API yedeği kullanılır.
    """
    info = _latest_release_from_redirect(timeout)
    if info:
        return info
    try:
        resp = _http_get(UPDATE_URL, headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "StockWidget/%s" % APP_VERSION,
        }, timeout=timeout)
        resp.raise_for_status()
        data = resp.json() or {}
    except (requests.exceptions.RequestException, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    version = parse_version(data.get("tag_name") or data.get("name") or "")
    url = data.get("html_url")
    if not version or not isinstance(url, str):
        return None
    return {"version": ".".join(str(x) for x in version),
            "url": url, "ts": time.time()}


def read_update_cache() -> Any:
    """Son güncelleme kontrolünün sonucu (günde 1 istek için)."""
    try:
        with open(UPDATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write_update_cache(info: dict[str, Any]) -> None:
    try:
        with open(UPDATE_FILE, "w", encoding="utf-8") as f:
            json.dump(info, f)
    except (OSError, TypeError, ValueError):
        pass


MARKET_STATE_LABEL = {
    "PRE": "PÖ", "PREPRE": "PÖ", "PRE-MARKET": "PÖ", "REGULAR": "açık",
    "POST": "PS", "POSTPOST": "PS", "AFTER-HOURS": "PS", "CLOSED": "kapalı",
}


NEWS_CACHE: dict[tuple[str, str, str, bool], dict[str, Any]] = {}


def news_cache_key(symbol: object, language: object, profile: object, company_only: bool = False) -> tuple[str, str, str, bool]:
    return (str(symbol or "").upper(), str(language or ""),
            str(profile or ""), bool(company_only))


def news_cache_get(symbol: object, language: object, profile: object, company_only: bool = False, now: float | None = None) -> JsonDict | None:
    entry = NEWS_CACHE.get(
        news_cache_key(symbol, language, profile, company_only))
    if entry is not None and feed_is_fresh(entry.get("ts", 0), now=now):
        return {
            "items": list(entry.get("items") or []),
            "source": entry.get("source") or "",
            "ts": entry.get("ts") or 0.0,
        }
    return None


def news_cache_put(symbol: object, language: object, profile: object, result: JsonDict | None, company_only: bool = False,
                   now: float | None = None) -> None:
    if not result:
        return
    entry = {
        "ts": time.time() if now is None else float(now),
        "items": list(result.get("items") or []),
        "source": result.get("source") or "",
    }
    NEWS_CACHE[news_cache_key(
        symbol, language, profile, company_only)] = entry


def fetch_news(symbol: str, name: str, profile: str, language: str, company_only: bool = False) -> JsonDict | None:
    """Google News birincil, Yahoo Finance yedek; başarısızsa None."""
    for url, source in build_feed_urls(
            symbol, name, profile, language):
        try:
            resp = _http_get(url, timeout=8)
        except Exception:
            continue
        if getattr(resp, "status_code", 0) != 200:
            continue
        try:
            items = parse_rss(
                resp.text, symbol=symbol, name=name,
                limit=NEWS_MAX, default_source=source,
                company_only=company_only)
        except Exception:
            continue
        if items:
            return {"items": items, "source": source}
    return None


def startup_enabled() -> Any:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_NAME)
        return True
    except (OSError, ImportError):
        return False


def app_launch_command() -> Any:
    """Otomatik başlatma için komut: exe ise exe, kaynak ise pythonw + script."""
    if FROZEN:
        return '"%s"' % sys.executable
    pyw = sys.executable
    if pyw.lower().endswith("python.exe"):
        pyw = pyw[:-10] + "pythonw.exe"
    return '"%s" "%s"' % (pyw, os.path.join(BASE_DIR, "stock_widget.py"))


def set_startup(enabled: bool) -> Any:
    try:
        import winreg
        if enabled:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ,
                                  app_launch_command())
        else:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                                winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, RUN_NAME)
        return True
    except (OSError, ImportError):
        return False


def acquire_single_instance() -> Any:
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool,
                                          ctypes.c_wchar_p]
        handle = kernel32.CreateMutexW(
            None, False, "Local\\StockWidgetDesktopInstance" + _INSTANCE_TAG)
        if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            return None
        return handle
    except Exception:
        return 1


def create_signal_event(name: str) -> Any:
    """Çalışan kopyanın dinleyeceği isimli olayı oluşturur."""
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateEventW.restype = ctypes.c_void_p
        kernel32.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_bool,
                                          ctypes.c_bool, ctypes.c_wchar_p]
        return kernel32.CreateEventW(None, False, False, name)
    except Exception:
        return None


def request_signal(name: str, retries: int=20) -> Any:
    """Çalışan kopyaya sinyal gönderir; olay yoksa False döner."""
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.OpenEventW.restype = ctypes.c_void_p
        kernel32.OpenEventW.argtypes = [ctypes.c_uint32, ctypes.c_bool,
                                        ctypes.c_wchar_p]
        kernel32.SetEvent.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        for _ in range(retries):
            handle = kernel32.OpenEventW(EVENT_MODIFY_STATE, False, name)
            if handle:
                try:
                    kernel32.SetEvent(ctypes.c_void_p(handle))
                    return True
                finally:
                    kernel32.CloseHandle(ctypes.c_void_p(handle))
            time.sleep(0.1)
    except Exception:
        pass
    return False


def request_toggle(retries: int=20) -> Any:
    """Çalışan kopyaya göster/gizle sinyali gönder (yoksa False)."""
    return request_signal(TOGGLE_EVENT, retries)


def request_quit(retries: int=20) -> Any:
    """Çalışan kopyaya temiz çıkış sinyali gönder (yoksa False)."""
    return request_signal(QUIT_EVENT, retries)


def signal_watch_loop(targets: Any, events: Any, stop_flag: Any) -> None:
    """Ana kopyada çalışır; olayları ('toggle'/'quit') kuyruğa aktarır.

    targets: [(handle, "toggle"), (handle, "quit")] — None handle'lar atlanır.
    """
    pairs = [(h, n) for h, n in targets if h]
    if not pairs:
        return
    kernel32 = ctypes.windll.kernel32
    handles = (ctypes.c_void_p * len(pairs))(
        *[ctypes.c_void_p(h) for h, _ in pairs])
    kernel32.WaitForMultipleObjects.argtypes = [
        ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p), ctypes.c_bool,
        ctypes.c_uint32]
    kernel32.WaitForMultipleObjects.restype = ctypes.c_uint32
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    try:
        while not stop_flag.is_set():
            res = kernel32.WaitForMultipleObjects(len(pairs), handles, False,
                                                  500)
            if res == 258:  # WAIT_TIMEOUT
                continue
            if res == 0xFFFFFFFF:  # WAIT_FAILED
                return
            index = res  # WAIT_OBJECT_0 + i
            if index >= len(pairs):
                continue  # WAIT_ABANDONED: döngü devam etsin
            name = pairs[index][1]
            events.put(name)
            if name == "quit":
                return
    finally:
        for h, _ in pairs:
            kernel32.CloseHandle(ctypes.c_void_p(h))


def hotkey_loop(events: Any, stop_flag: Any) -> None:
    """Ctrl+Alt+S'yi sistem genelinde dinler, basılınca kuyruğa 'toggle' yazar."""
    try:
        user32 = ctypes.windll.user32
        msg = ctypes.wintypes.MSG()
        registered = user32.RegisterHotKey(
            None, HOTKEY_ID, HOTKEY_MODS | HOTKEY_NOREPEAT, HOTKEY_VK)
        if not registered:
            registered = user32.RegisterHotKey(
                None, HOTKEY_ID, HOTKEY_MODS, HOTKEY_VK)
        if not registered:
            events.put("unavailable")
            return
        events.put("registered")
        try:
            while not stop_flag.is_set():
                if user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    if msg.message == WM_HOTKEY:
                        events.put("toggle")
                time.sleep(0.05)
        finally:
            user32.UnregisterHotKey(None, HOTKEY_ID)
    except Exception:
        events.put("unavailable")


SERIES_URL = ("https://query1.finance.yahoo.com/v8/finance/chart/"
              "{s}?range={r}&interval={i}&events=div%2Csplits")

TF_RANGE = {"1D": ("1d", "5m"), "1H": ("5d", "15m"), "1A": ("1mo", "1d"), "1Y": ("1y", "1d")}
TF_TTL = {"1D": 5 * 60, "1H": 15 * 60, "1A": 60 * 60, "1Y": 60 * 60}
TF_LABEL = {"1D": "1G", "1H": "1H", "1A": "1A", "1Y": "1Y"}
TF_TABS = ("1D", "1H", "1A", "1Y")

_SERIES_CACHE = {}
SERIES_CACHE_MAX = 32
_SERIES_DISK_LOADED = False


def load_series_disk(now: Any=None) -> None:
    """Disk önbelleğini TTL içindeki kayıtlarla belleğe yükler (bir kez)."""
    global _SERIES_DISK_LOADED
    if _SERIES_DISK_LOADED:
        return
    _SERIES_DISK_LOADED = True
    try:
        with open(SERIES_CACHE_FILE, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return
    entries = raw.get("entries") if isinstance(raw, dict) else None
    if not isinstance(entries, dict):
        return
    now = time.time() if now is None else now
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
            _SERIES_CACHE[(symbol, tf)] = (ts, data)


def save_series_disk() -> None:
    entries = {}
    for (symbol, tf), (ts, data) in list(_SERIES_CACHE.items())[-SERIES_CACHE_MAX:]:
        clean = _series_data_clean(data)
        if clean:
            entries["%s|%s" % (symbol, tf)] = {"ts": ts, "data": clean}
    _atomic_write_json(SERIES_CACHE_FILE, {"entries": entries})


def fetch_series(symbol: str, tf: str) -> Any:
    """Seçilen zaman aralığı için kapanış serisi (tembel + önbellekli)."""
    load_series_disk()
    key = (symbol, tf)
    now = time.time()
    hit = _SERIES_CACHE.get(key)
    if hit and now - hit[0] < TF_TTL[tf]:
        return hit[1]
    rng, interval = TF_RANGE[tf]
    resp = _http_get(SERIES_URL.format(s=symbol, r=rng, i=interval),
                     timeout=10)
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

    def _at(key: str, i: Any) -> Any:
        a = raw[key]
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
    if len(_SERIES_CACHE) >= SERIES_CACHE_MAX:
        _SERIES_CACHE.clear()
    _SERIES_CACHE[key] = (now, data)
    save_series_disk()
    return data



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
            _http_get("https://fc.yahoo.com", timeout=8)
        except Exception:
            # Bazı ağlarda 404/ bağlantı hatası olsa bile session cookie almış olabilir;
            # crumb isteği yine de denenir.
            pass
        resp = _http_get("https://query1.finance.yahoo.com/v1/test/getcrumb",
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
            crumb = yahoo_crumb(force=attempt > 0)
            query = urllib.parse.urlencode({
                "modules": FUNDAMENTALS_MODULES,
                "crumb": crumb,
            })
            url = FUNDAMENTALS_URL.format(s=quoted_symbol) + "?" + query
            resp = _http_get(url, timeout=10)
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


def round_chart_price(price: float) -> Any:
    """Grafik tıklamasını makul fiyat ondalığına yuvarlar."""
    value = _to_float(price)
    if value is None or value <= 0:
        return None
    return round(value, 4 if value < 1 else 2)


MACRO_STRIP_SYMBOLS: tuple[tuple[str, str], ...] = (
    ("SPY", "SPY"),
    ("QQQ", "QQQ"),
    ("^VIX", "VIX"),
    ("USDTRY=X", "USD/TRY"),
)
MACRO_STRIP_TTL = 300  # 5 dakika


def set_alarm_level(alarms: dict[str, Any], symbol: str, kind: str, price: float) -> Any:
    """`above`/`below`/`pct` alarm seviyesini ekler; diğer alanları korur."""
    if kind not in ("above", "below", "pct"):
        return clean_alarms(alarms)
    if kind == "pct":
        val = _to_float(price)
        if val is None or val <= 0 or val > 1000:
            return clean_alarms(alarms)
        value: float | None = round(val, 2)
    else:
        value = round_chart_price(price)
    if value is None:
        return clean_alarms(alarms)
    rules = dict(alarms or {})
    rule = dict(rules.get(symbol) or {})
    rule[kind] = value
    rules[symbol] = rule
    return clean_alarms(rules)


def clear_alarm_level(alarms: dict[str, Any], symbol: str, kind: str | None = None) -> Any:
    """Tek yönü ya da sembolün tüm alarmlarını kaldırır."""
    rules = dict(alarms or {})
    rule = dict(rules.get(symbol) or {})
    if kind in ("above", "below", "pct"):
        rule.pop(kind, None)
    else:
        rule = {}
    if rule:
        rules[symbol] = rule
    else:
        rules.pop(symbol, None)
    return clean_alarms(rules)


class StockWidget:
    @property
    def theme(self) -> Theme:
        """Etkin tipli tema paleti."""
        return THEME
    # Diyaloglar dialogs.py modülünde tanımlı; burada metot olarak bağlanır.
    open_settings_editor = _dialogs.open_settings_editor
    _build_settings = _dialogs._build_settings
    open_portfolio_editor = _dialogs.open_portfolio_editor
    open_portfolio_cashflow_editor = _dialogs.open_portfolio_cashflow_editor
    open_alarm_editor = _dialogs.open_alarm_editor
    open_portfolio_allocation = _dialogs.open_portfolio_allocation

    def open_sec_xray(
        self, sym: str, parent: tk.Misc | None = None
    ) -> tk.Toplevel:
        """Seçili sembol için SEC EDGAR 5 Saniyelik Röntgen penceresini açar."""
        return _sec_xray_ui.open_sec_xray_panel(self, sym, parent=parent)
    open_symbol_editor = _dialogs.open_symbol_editor
    open_group_editor = _dialogs.open_group_editor
    open_correlation_matrix = _dialogs.open_correlation_matrix
    save_watchlist_dialog = _dialogs.save_watchlist_dialog
    toggle_command_palette = _dialogs.toggle_command_palette
    import_portfolio_csv = _data_transfer_ui.import_portfolio_csv
    export_portfolio_csv = _data_transfer_ui.export_portfolio_csv
    export_backup = _data_transfer_ui.export_backup
    restore_backup = _data_transfer_ui.restore_backup
    _build_menu = _menus._build_menu
    _refresh_group_menu = _menus._refresh_group_menu
    _refresh_watchlist_menu = _menus._refresh_watchlist_menu
    _style_menus = _menus._style_menus
    _build_row_menu = _menus._build_row_menu

    # menus.py'deki _build_menu tarafından kurulan attribute'lar
    menu: tk.Menu
    focus_var: tk.BooleanVar
    group_var: tk.StringVar
    sort_var: tk.StringVar
    privacy_var: tk.BooleanVar
    remove_menu: tk.Menu
    watchlist_menu: tk.Menu
    group_menu: tk.Menu
    sort_menu: tk.Menu
    portfolio_menu: tk.Menu
    alarm_menu: tk.Menu
    row_menu: tk.Menu
    def __init__(self) -> None:
        self.S = _init_dpi()
        self.cfg = load_config()
        i18n.set_language(self.cfg.get("language", "tr"))
        apply_palette(self.cfg["theme"])
        self.alpha = float(self.cfg["opacity"])
        self.density = self.cfg["density"]
        # Açılışta kart boş kalmasın: son başarılı fiyatlar anında gösterilir.
        self.last, self._snap_ts = load_snapshot(self.cfg["symbols"])
        self.history = load_history()
        self.alarm_history = load_alarm_history()
        self._alarm_mute_until = 0.0
        self.offline = False
        self.stale = initial_stale(bool(self.last), self.cfg)  # canlı yanıt gelene kadar
        self._hover_row: int | None = None
        self._selected_idx = 0
        self._view_symbols = list(self.cfg["symbols"])
        self._render_keys: dict[str, tuple[Any, ...]] = {}
        self._spark_cache: dict[tuple[Any, ...], Any] = {}
        self._snapshot_blob: str | None = None
        self._alarm_state: dict[str, Any] = {}
        self._alarms_dlg: tk.Toplevel | None = None
        self._alloc_dlg: tk.Toplevel | None = None
        self._corr_dlg: tk.Toplevel | None = None
        self._alarm_msg = ""
        self._alarm_until = 0.0
        self._market_tip: tk.Toplevel | None = None
        self._market_detail = ""

        self.root = tk.Tk()
        self.root.title("StockWidget")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", bool(self.cfg["always_on_top"]))
        self.root.attributes("-alpha", self.alpha)
        self._native_dwm = apply_borderless_dwm(self.root, border_color=DIVIDER)
        self._win10_rgn = sys.platform == "win32" and not self._native_dwm
        bg_key = CARD if (self._native_dwm or self._win10_rgn) else KEY
        self.root.configure(bg=bg_key)
        if not self._native_dwm and not self._win10_rgn:
            try:
                self.root.attributes("-transparentcolor", KEY)
            except tk.TclError:
                pass
        self.root.tk.call("tk", "scaling", 96 * self.S / 72.0)

        self.W = self._win_width()
        self.HEADER_H = self.s(34)
        self.PAD = self.s(16)
        self._set_density()

        self.mono = pick_mono(self.root)
        self._setup_fonts()

        self.canvas = tk.Canvas(self.root, bg=bg_key, highlightthickness=0, bd=0,
                                takefocus=1)
        self.canvas.pack(fill="both", expand=True)

        self.queue: queue.Queue[tuple[dict[str, Any], bool]] = queue.Queue()
        self.wake = threading.Event()
        self.stop_flag = threading.Event()
        self.tray_icon: Any = None
        self._editor: tk.Toplevel | None = None
        self._detail: DetailPanel | None = None
        self._moved = False
        self._px = 0
        self._py = 0
        self._row_photos: dict[str, Any] = {}
        self._chart_photo: Any = None
        self._data_ts = newest_quote_ts(self.last, self._snap_ts)
        self._last_success_at = self._snap_ts
        self._fetch_fail_streak = 0
        self._fetch_error_kinds: dict[str, int] = {}
        self._api_stats = load_api_stats_file(API_STATS_FILE)
        self._api_stats_flushed: dict[str, int] = {}
        self._fallback_enabled = True
        self._force_refresh = False
        self._update_busy = False
        self._available_update: dict[str, Any] | None = None
        self._foot_y: float = 0.0
        self._macro_quotes: dict[str, QuoteDict] = {}
        self._macro_ts: float = 0.0
        self._macro_busy: bool = False
        self._macro_y: float | None = None
        self._tray_ok = bool(TRAY_AVAILABLE and PIL_AVAILABLE)
        self._settings_dlg: tk.Toplevel | None = None
        self._settings_last_lbl: tk.Label | None = None
        self._settings_hotkey_lbl: tk.Label | None = None
        self._settings_status_lbl: tk.Label | None = None
        self._settings_usage_lbl: tk.Label | None = None
        self._settings_pending: tuple[str, str] | None = None
        self._settings_scroll = (0.0, 1.0)

        self.hotkey_ok: bool | None = None
        self.hotkey_queue: queue.Queue[str] = queue.Queue()
        self._build_menu()

        self._dx = 0
        self._dy = 0
        self._row_drag: str | None = None
        self._drag_state: dict[str, Any] | None = None
        self._search_query = ""
        self._search_var = tk.StringVar()
        self._search_entry: tk.Entry | None = None
        self.build_ui()
        self._restore_position()
        self._record_history()

        self.canvas.bind("<Button-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Button-3>", self._popup_menu)
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", self._on_leave)
        self.canvas.bind("<Double-Button-1>", self._on_double_click)
        self.canvas.tag_bind("close_btn", "<Enter>",
                             lambda e: self.canvas.itemconfig("close_btn",
                                                              fill=RED))
        self.canvas.tag_bind("close_btn", "<Leave>",
                             lambda e: self.canvas.itemconfig("close_btn",
                                                              fill=DIM))
        self.canvas.tag_bind("close_btn", "<Button-1>",
                             lambda e: self.root.after(10, self.close_window))
        self.canvas.tag_bind("refresh_btn", "<Enter>",
                             lambda e: self._set_refresh_color(ACCENT))
        self.canvas.tag_bind("refresh_btn", "<Leave>",
                             lambda e: self._set_refresh_color(DIM))
        self.canvas.tag_bind("refresh_btn", "<Button-1>",
                             lambda e: self.root.after(
                                 10, self._header_refresh))
        self.canvas.tag_bind("privacy_btn", "<Enter>",
                             lambda e: self._set_privacy_color(ACCENT))
        self.canvas.tag_bind("privacy_btn", "<Leave>",
                             lambda e: self._set_privacy_color(MUTED))
        self.canvas.tag_bind("privacy_btn", "<Button-1>",
                             lambda e: self.root.after(
                                 10, self.toggle_portfolio_privacy))
        self.canvas.tag_bind("market_dot", "<Enter>",
                             self._show_market_tip)
        self.canvas.tag_bind("market_dot", "<Leave>",
                             lambda e: self._hide_market_tip())
        self.canvas.tag_bind("upd_badge", "<Button-1>",
                             lambda e: self.open_update_dialog())
        self.canvas.tag_bind("upd_badge", "<Enter>",
                             lambda e: self.canvas.config(cursor="hand2"))
        self.canvas.tag_bind("upd_badge", "<Leave>",
                             lambda e: self.canvas.config(cursor=""))
        self.root.protocol("WM_DELETE_WINDOW", self.close_window)
        self.root.bind("<F5>", lambda e: self._header_refresh())
        self.root.bind("<Control-f>", lambda e: self._toggle_search())
        self.root.bind("<Control-h>", lambda e: self.toggle_heatmap())
        self.root.bind("<Control-t>", lambda e: self.toggle_ticker())
        self.root.bind("<Control-k>", lambda e: self.toggle_command_palette())
        self.root.bind("<Control-plus>", lambda e: self.toggle_accessibility_large())
        self.root.bind("<Up>", lambda e: self._select_relative(-1))
        self.root.bind("<Down>", lambda e: self._select_relative(1))
        self.root.bind("<Return>", self._activate_selected)
        self.root.bind("<Escape>", self._on_escape)
        self.root.bind("<Control-Right>",
                       lambda e: self._focus_step(1))
        self.root.bind("<Control-Left>",
                       lambda e: self._focus_step(-1))

        self._setup_tray()
        threading.Thread(target=hotkey_loop,
                         args=(self.hotkey_queue, self.stop_flag),
                         daemon=True).start()

        self.thread = threading.Thread(target=self.fetch_loop, daemon=True)
        self.thread.start()
        self.root.after(150, self.poll_queue)
        self.root.after(20000, self._status_tick)
        if os.environ.get("SW_SMOKE"):
            self.root.after(12000, self.exit_app)
        else:
            # Açılışta ve her 24 saatte bir; sessizce yalnızca yenilik varsa bildirir.
            self.root.after(6000, self._periodic_update_check)
            if self.cfg.get("macro_strip"):
                self.root.after(1500, self._ensure_macro_quotes)

    # ---------- personalization ----------

    def _setup_fonts(self) -> None:
        boost = 2 if self.cfg.get("accessibility_large") else 0
        self.f_title = ("Segoe UI", 7 + boost, "bold")
        self.f_sym = ("Segoe UI", 10 + boost, "bold")
        self.f_price = (self.mono, 11 + boost, "bold")
        self.f_pct = ("Segoe UI", 8 + boost, "bold")
        self.f_foot = ("Segoe UI", 7 + boost)
        self.f_name = ("Segoe UI", 6 + boost)
        self.font_pct = tkfont.Font(root=self.root, family="Segoe UI",
                                    size=8 + boost, weight="bold")
        self.font_name = tkfont.Font(root=self.root, family="Segoe UI",
                                     size=6 + boost)

    def _set_density(self) -> None:
        base = 46 if self.density == "normal" else 40
        if self.cfg.get("accessibility_large"):
            base += 8
        self.ROW_H = self.s(base)
        self._row_f = self.ROW_H / float(self.s(46))

    def _win_width(self) -> int:
        return self.s(560) if self.cfg.get("ticker_mode") else self.s(300)

    def _ticker_height(self) -> int:
        base = 30 if self.density == "normal" else 26
        if self.cfg.get("accessibility_large"):
            base += 8
        return self.s(base)

    def ro(self, v: Any) -> int:
        return int(round(v * self.S * self._row_f))

    # ---------- ordering / shortcuts ----------

    def _ordered_symbols(self) -> list[str]:
        """Görünüm sırası; cfg'deki elle sıralama her zaman korunur."""
        symbols = list(self.cfg.get("symbols") or [])
        focus = self.cfg.get("focus_symbol") or ""
        if self.cfg.get("focus_mode") and focus in symbols:
            return [focus]
        group_filter = self.cfg.get("group_filter") or ""
        if group_filter:
            groups = self.cfg.get("symbol_groups") or {}
            filtered = [s for s in symbols if groups.get(s) == group_filter]
            if filtered:
                symbols = filtered
        search = getattr(self, "_search_query", "")
        if search:
            symbols = filter_symbols(symbols, getattr(self, "last", {}) or {}, search)
        mode = self.cfg.get("sort_mode", "manual")
        if mode == "symbol":
            return sorted(symbols)
        if mode == "change":
            def key(sym: str) -> Any:
                pct = _to_float((self.last.get(sym) or {}).get("change_pct"))
                return pct if pct is not None else -math.inf
            return sorted(symbols, key=key, reverse=True)
        if mode == "value":
            def key(sym: str) -> Any:
                rec = (self.cfg.get("positions") or {}).get(sym) or {}
                qty = _to_float(rec.get("qty")) or 0.0
                price = _to_float((self.last.get(sym) or {}).get("price"))
                return qty * price if qty > 0 and price is not None else -1.0
            return sorted(symbols, key=key, reverse=True)
        return symbols

    def set_sort_mode(self, mode: str) -> None:
        if mode not in ("manual", "change", "symbol", "value"):
            return
        self.cfg["sort_mode"] = mode
        self.sort_var.set(mode)
        save_config(self.cfg)
        self.build_ui()



    def switch_watchlist(self, name: str) -> None:
        symbols = (self.cfg.get("watchlists") or {}).get(name)
        if not symbols:
            return
        self.cfg["symbols"] = list(symbols)
        # filtre/odak artık var olmayan sembollere işaret edebilir
        if self.cfg.get("focus_symbol") not in symbols:
            self.cfg["focus_symbol"] = ""
            self.cfg["focus_mode"] = False
        save_config(self.cfg)
        self._render_keys.clear()
        self.build_ui()
        self._restore_position()
        self.refresh_now()

    def delete_watchlist(self, name: str) -> None:
        lists = dict(self.cfg.get("watchlists") or {})
        if name not in lists:
            return
        lists.pop(name)
        self.cfg["watchlists"] = lists
        save_config(self.cfg)
        self._refresh_watchlist_menu()


    def set_group_filter(self, name: str) -> None:
        self.cfg["group_filter"] = name if isinstance(name, str) else ""
        self.group_var.set(self.cfg["group_filter"])
        save_config(self.cfg)
        self.build_ui()
        self._restore_position()

    def toggle_focus(self) -> None:
        if self.cfg.get("focus_mode"):
            self.cfg["focus_mode"] = False
        else:
            sym = (self.cfg.get("focus_symbol")
                   or (self._view_symbols[0] if self._view_symbols else ""))
            if not sym:
                self.focus_var.set(False)
                return
            self.cfg["focus_symbol"] = sym
            self.cfg["focus_mode"] = True
        self.focus_var.set(bool(self.cfg.get("focus_mode")))
        save_config(self.cfg)
        self.build_ui()
        self._restore_position()

    def set_focus_symbol(self, sym: str) -> None:
        if sym not in (self.cfg.get("symbols") or []):
            return
        self.cfg["focus_symbol"] = sym
        self.cfg["focus_mode"] = True
        self.focus_var.set(True)
        save_config(self.cfg)
        self.build_ui()
        self._restore_position()

    def _focus_step(self, delta: int) -> None:
        symbols = self.cfg.get("symbols") or []
        if not symbols:
            return
        cur = self.cfg.get("focus_symbol") or ""
        idx = symbols.index(cur) if cur in symbols else 0
        self.set_focus_symbol(symbols[(idx + delta) % len(symbols)])

    def mute_alarms(self, minutes: int=60) -> None:
        self._alarm_mute_until = time.time() + max(1, int(minutes)) * 60
        log.info("alarmlar %d dakika susturuldu", minutes)
        self._alarm_msg = "Alarmlar %d dakika susturuldu" % minutes
        self._alarm_until = time.time() + 5
        self._update_status()

    def unmute_alarms(self) -> None:
        self._alarm_mute_until = 0.0
        log.info("alarm susturma kaldırıldı")
        self._alarm_msg = "Alarm susturma kaldırıldı"
        self._alarm_until = time.time() + 5
        self._update_status()

    def _move_symbol(self, sym: str, delta: int) -> None:
        symbols = self.cfg.get("symbols") or []
        if sym not in symbols:
            return
        old = symbols.index(sym)
        new = max(0, min(len(symbols) - 1, old + delta))
        if old == new:
            return
        symbols.insert(new, symbols.pop(old))
        if self.cfg.get("sort_mode") != "manual":
            self.cfg["sort_mode"] = "manual"
            self.sort_var.set("manual")
        save_config(self.cfg)
        self.build_ui()

    def _move_symbol_to_view(self, symbol: str, before: Any=None) -> bool:
        """Sürükle-bırak: `symbol`ü görünümde `before`un konumuna taşır."""
        new_symbols, changed = reorder_symbols(
            self.cfg.get("symbols") or [], symbol, before)
        if not changed:
            return False
        self.cfg["symbols"] = new_symbols
        if self.cfg.get("sort_mode") != "manual":
            self.cfg["sort_mode"] = "manual"
            self.sort_var.set("manual")
        save_config(self.cfg)
        return True

    def _select_relative(self, delta: int) -> None:
        symbols = self._view_symbols
        if not symbols:
            return
        idx = max(0, min(len(symbols) - 1, self._selected_idx + delta))
        self._selected_idx = idx
        self._on_leave()
        self._hover_row = idx
        hover_ids = self.canvas.find_withtag("hover")
        if idx < len(hover_ids):
            self.canvas.itemconfig(hover_ids[idx], fill=HOVER)

    def _activate_selected(self, event: tk.Event | None = None) -> None:
        if 0 <= self._selected_idx < len(self._view_symbols):
            self.open_detail(self._view_symbols[self._selected_idx])

    def _toggle_search(self) -> None:
        """Ctrl+F: satır üstünde hızlı arama alanı aç/kapat."""
        if self._search_entry is not None:
            self._close_search()
            return
        entry = modern_entry(
            self.root,
            textvariable=self._search_var,
            bg=RAISED, fg=FG,
            insertbackground=FG,
            relief="flat",
            highlightthickness=1,
            highlightbackground=DIVIDER,
            highlightcolor=ACCENT,
            font=self.f_title,
        )
        entry.place(x=self.PAD, y=self.s(6),
                    width=self.W - 2 * self.PAD - self.s(70),
                    height=self.s(20))
        entry.bind("<KeyRelease>", self._on_search_key)
        entry.bind("<Return>", self._on_search_enter)
        entry.bind("<Escape>", lambda e: self._search_escape())
        entry.focus_set()
        self._search_entry = entry

    def _on_search_key(self, event: tk.Event | None = None) -> None:
        query = self._search_var.get().strip()
        if query == self._search_query:
            return
        self._search_query = query
        self.build_ui()
        self._restore_position()
        self._update_status()

    def _on_search_enter(self, event: tk.Event | None = None) -> str:
        if self._view_symbols:
            symbol = self._view_symbols[0]
            self._close_search()
            self.open_detail(symbol)
        return "break"

    def _search_escape(self) -> str:
        self._close_search()
        return "break"

    def _close_search(self) -> None:
        if self._search_entry is not None:
            self._search_entry.destroy()
            self._search_entry = None
        self._search_var.set("")
        if self._search_query:
            self._search_query = ""
            self.build_ui()
            self._restore_position()
            self._update_status()

    def _on_escape(self, event: tk.Event | None = None) -> str | None:
        if self._search_entry is not None:
            self._close_search()
            return "break"
        # Detay paneli kendi Esc bağını kurar; burada durdurma.
        return None

    def copy_text(self, text: str) -> None:
        """Panoya kopyala; boş değer için sessizce hiçbir şey yapma."""
        if text in (None, ""):
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(str(text))
        except tk.TclError:
            pass

    @staticmethod
    def open_yahoo(sym: str) -> None:
        webbrowser.open("https://finance.yahoo.com/quote/"
                        + urllib.parse.quote(sym, safe=""))



    def set_symbol_color(self, sym: str, color: str) -> None:
        colors = dict(self.cfg.get("symbol_colors") or {})
        if color:
            colors[sym] = color
        else:
            colors.pop(sym, None)
        self.cfg["symbol_colors"] = colors
        save_config(self.cfg)
        self._render_keys.clear()
        self.build_ui()

    def toggle_heatmap(self) -> None:
        self.cfg["heatmap_mode"] = not bool(self.cfg.get("heatmap_mode"))
        save_config(self.cfg)
        var = getattr(self, "heatmap_var", None)
        if var is not None:
            var.set(bool(self.cfg.get("heatmap_mode")))
        self._render_keys.clear()
        self.build_ui()

    def toggle_macro_strip(self) -> None:
        self.cfg["macro_strip"] = not bool(self.cfg.get("macro_strip"))
        save_config(self.cfg)
        var = getattr(self, "macro_var", None)
        if var is not None:
            var.set(bool(self.cfg.get("macro_strip")))
        self._render_keys.clear()
        self.build_ui()
        self._restore_position()
        if self.cfg.get("macro_strip"):
            self._ensure_macro_quotes()

    def toggle_accessibility_large(self) -> None:
        self.cfg["accessibility_large"] = not bool(self.cfg.get("accessibility_large"))
        save_config(self.cfg)
        var = getattr(self, "a11y_var", None)
        if var is not None:
            var.set(bool(self.cfg.get("accessibility_large")))
        self._setup_fonts()
        self._set_density()
        self.build_ui()
        self._restore_position()

    def set_theme(self, key: str) -> None:
        if key not in PALETTES or key == self.cfg.get("theme"):
            return
        apply_palette(key)
        self.cfg["theme"] = key
        save_config(self.cfg)
        self._style_menus()
        self.build_ui()
        self._restore_position()
        if self._detail is not None:
            self._detail.render()
        self._refresh_settings()

    def _apply_opacity(self, val: float) -> None:
        self.alpha = min(1.0, max(0.6, float(val)))
        try:
            self.root.attributes("-alpha", self.alpha)
        except tk.TclError:
            pass
        if self._detail is not None:
            try:
                self._detail.win.attributes("-alpha", self.alpha)
            except tk.TclError:
                pass

    def set_opacity(self, val: float) -> None:
        self._apply_opacity(val)
        self.cfg["opacity"] = self.alpha
        save_config(self.cfg)

    def set_density(self, key: str) -> None:
        if key not in ("normal", "compact"):
            return
        self.density = key
        self.cfg["density"] = key
        save_config(self.cfg)
        self._set_density()
        self.build_ui()
        self._restore_position()
        if self._detail is not None:
            self._detail.reposition()
        self._refresh_settings()

    def set_always_on_top(self, value: float) -> None:
        self.cfg["always_on_top"] = bool(value)
        save_config(self.cfg)
        try:
            self.root.attributes("-topmost", bool(value))
        except tk.TclError:
            pass

    def set_pause_when_closed(self, value: float) -> None:
        self.cfg["pause_when_closed"] = bool(value)
        save_config(self.cfg)
        self.wake.set()

    def set_night_pause(self, value: float) -> None:
        self.cfg["night_pause"] = bool(value)
        save_config(self.cfg)
        self.wake.set()

    def set_close_to_tray(self, value: float) -> None:
        self.cfg["close_to_tray"] = bool(value)
        save_config(self.cfg)

    def set_extended_hours(self, value: float) -> None:
        self.cfg["extended_hours"] = bool(value)
        save_config(self.cfg)
        self.wake.set()
        # Veri kaynağı değişti: satırları hemen tazele
        self.refresh_now()

    def _status_tick(self) -> None:
        try:
            self._update_status()
            self._sync_settings_time()
            self.root.after(20000, self._status_tick)
        except tk.TclError:
            pass

    def _rel_time(self) -> str:
        if not self._data_ts:
            return "güncelleniyor…"
        return _rel_seconds(time.time() - self._data_ts)

    def _ellipsize(self, text: str, font: Any, max_w: float) -> str:
        try:
            if font.measure(text) <= max_w:
                return text
            t = text
            while t and font.measure(t + "…") > max_w:
                t = t[:-1]
            return (t + "…") if t else ""
        except tk.TclError:
            return text

    # ---------- portfolio ----------

    def _has_portfolio(self) -> bool:
        pos = self.cfg.get("positions") or {}
        if not isinstance(pos, dict):
            return False
        for rec in pos.values():
            if not isinstance(rec, dict):
                continue
            qty = _to_float(rec.get("qty"))
            if qty is not None and qty > 0:
                return True
        return False

    def _portfolio_stats(self) -> tuple[Any, ...]:
        pos = self.cfg.get("positions") or {}
        extended = self.cfg.get("extended_hours", True)
        val = cost = day = 0.0
        ok = False
        cur = None
        mixed = False
        for sym, p in pos.items():
            if not isinstance(p, dict):
                continue
            qty = _to_float(p.get("qty"))
            avg = _to_float(p.get("avg"))
            if qty is None or avg is None:
                continue
            info = self.last.get(sym)
            if qty <= 0 or not info:
                continue
            price = display_price(info, extended)
            ref = reference_close(info, extended)
            if price is None:
                continue
            ok = True
            sym_cur = position_currency(p, info)
            if cur is None:
                cur = sym_cur
            elif sym_cur and cur and sym_cur != cur:
                mixed = True
            val += qty * price
            cost += qty * avg
            if ref is not None:
                day += qty * (price - ref)
        return ok, val, cost, day, cur, mixed

    def _portfolio_by_currency(self) -> dict[str, Any]:
        """Para birimi başına toplamlar; karışık portföyde yanlış toplamayı önler."""
        out: dict[str, dict[str, float]] = {}
        extended = self.cfg.get("extended_hours", True)
        for sym, rec in (self.cfg.get("positions") or {}).items():
            info = self.last.get(sym)
            if not isinstance(rec, dict) or not info:
                continue
            qty = _to_float(rec.get("qty"))
            avg = _to_float(rec.get("avg"))
            price = display_price(info, extended)
            ref = reference_close(info, extended)
            if qty is None or qty <= 0 or avg is None or price is None:
                continue
            cur = position_currency(rec, info)
            bucket = out.setdefault(cur, {"value": 0.0, "cost": 0.0,
                                          "day": 0.0})
            bucket["value"] += qty * price
            bucket["cost"] += qty * avg
            if ref is not None:
                bucket["day"] += qty * (price - ref)
        return out

    def _draw_portfolio(self, y: float) -> None:
        c = self.canvas
        w = self.W
        mid = y + self.s(9)
        self._round_rect(self.PAD - self.s(4), y,
                         w - self.PAD + self.s(4), y + self.s(18),
                         self.s(9), fill=RAISED, tags=("pf",))
        c.create_text(self.PAD, mid, text="Portföy", anchor="w", fill=MUTED,
                      font=("Segoe UI", 7), tags=("pf",))
        ok, val, cost, day, cur, mixed = self._portfolio_stats()
        if not ok:
            c.create_text(w - self.PAD, mid, text="adet gir", anchor="e",
                          fill=DIM, font=("Segoe UI", 7), tags=("pf",))
            return
        hidden = bool(self.cfg.get("hide_portfolio_amount"))
        if mixed:
            # Farklı para birimlerini toplamak yanlış sonuç verir; ayrı göster.
            totals = [fmt_money(v["value"], ccode)
                      for ccode, v in sorted(self._portfolio_by_currency().items())]
            text = " · ".join(totals[:2])
            if len(totals) > 2:
                text += " +%d" % (len(totals) - 2)
            c.create_text(w - self.PAD, mid,
                          text="••••" if hidden else (text or "farklı para birimi"),
                          anchor="e", fill=AMBER if not hidden else FG,
                          font=(self.mono, 7, "bold"), tags=("pf",))
            return
        base = val - day
        pct = (day / base * 100.0) if base else 0.0
        pct_txt = "%+.2f%%" % pct
        pw = self.font_pct.measure(pct_txt) + self.s(12)
        ph = self.s(14)
        px2 = w - self.PAD
        px1 = px2 - pw
        py1 = mid - ph / 2.0
        col = GREEN if day >= 0 else RED
        bg = GREEN_DIM if day >= 0 else RED_DIM
        self._round_rect(px1, py1, px2, py1 + ph, ph // 2, fill=bg,
                         tags=("pf",))
        c.create_text((px1 + px2) / 2.0, mid, text=pct_txt, fill=col,
                      font=("Segoe UI", 7, "bold"), tags=("pf",))
        if hidden:
            label = "•••• / ••••" if self.cfg.get("portfolio_show_cost") else "••••"
            font = (self.mono, 8, "bold")
        elif self.cfg.get("portfolio_show_cost"):
            label = "%s / %s" % (fmt_money(val, cur), fmt_money(cost, cur))
            font = (self.mono, 7, "bold")
        else:
            label = fmt_money(val, cur)
            font = (self.mono, 8, "bold")
        c.create_text(px1 - self.s(8), mid, text=label,
                      anchor="e", fill=FG, font=font, tags=("pf",))

    def _update_portfolio(self) -> None:
        if getattr(self, "_pf_y", None) is None:
            return
        try:
            self.canvas.delete("pf")
            pf_y = self._pf_y
            if pf_y is not None:
                self._draw_portfolio(pf_y)
        except tk.TclError:
            pass

    def _set_privacy_color(self, color: str) -> None:
        try:
            self.canvas.itemconfig(self.privacy_id, fill=color)
        except (tk.TclError, AttributeError):
            pass

    def _update_privacy_button(self) -> None:
        try:
            self.canvas.itemconfig(
                self.privacy_id,
                text="◌" if self.cfg.get("hide_portfolio_amount") else "◉")
        except (tk.TclError, AttributeError):
            pass

    def set_portfolio_privacy(self, hidden: bool) -> None:
        self.cfg["hide_portfolio_amount"] = bool(hidden)
        save_config(self.cfg)
        var = getattr(self, "privacy_var", None)
        if var is not None:
            var.set(bool(hidden))
        self._update_privacy_button()
        self._update_portfolio()

    def toggle_portfolio_privacy(self) -> None:
        self.set_portfolio_privacy(
            not self.cfg.get("hide_portfolio_amount"))

    # ---------- geometry helpers ----------

    def s(self, v: Any) -> int:
        return int(round(v * self.S))

    def _round_rect(self, x1: float, y1: float, x2: float, y2: float, r: float, fill: str | None = None, outline: str | None = None,
                    tags: Any = None) -> None:
        round_rect(self.canvas, x1, y1, x2, y2, r, fill, outline, tags)

    def _row_y(self, index: int) -> int:
        return self.HEADER_H + index * self.ROW_H

    def _set_refresh_color(self, color: str) -> None:
        try:
            self.canvas.itemconfig("refresh_btn", fill=color)
        except tk.TclError:
            pass

    def _heatmap_row_count(self) -> int:
        n = len(getattr(self, "_view_symbols", None)
                or self.cfg.get("symbols") or [])
        return max(1, math.ceil(n / 10.0)) if n else 0

    def _heatmap_extra_height(self) -> int:
        if not self.cfg.get("heatmap_mode"):
            return 0
        rows = self._heatmap_row_count()
        return self.s(6) + rows * self.s(21) if rows else 0

    def _macro_extra_height(self) -> int:
        return self.s(22) if self.cfg.get("macro_strip") else 0

    def _row_height(self) -> int:
        if self.cfg.get("ticker_mode"):
            return self._ticker_height()
        n = len(getattr(self, "_view_symbols", None)
                or self.cfg["symbols"])
        extra = self.s(26) if self._has_portfolio() else 0
        extra += self._heatmap_extra_height()
        extra += self._macro_extra_height()
        return (self.HEADER_H + n * self.ROW_H + self.s(30) + extra)

    def _draw_macro_strip(self, y: float) -> None:
        """Opsiyonel tek satırlık makro özet şeridi (SPY · QQQ · VIX · USD/TRY)."""
        c = self.canvas
        c.delete("macro_strip")
        count = len(MACRO_STRIP_SYMBOLS)
        if not count:
            return
        width = self.W - 2 * self.PAD
        slot_w = width / float(count)
        mid_y = y + self.s(9)
        quotes = getattr(self, "_macro_quotes", {}) or {}
        last = getattr(self, "last", {}) or {}
        for idx, (sym, label) in enumerate(MACRO_STRIP_SYMBOLS):
            info = quotes.get(sym) or last.get(sym) or {}
            price = _to_float(info.get("price"))
            pct = _to_float(info.get("change_pct"))
            if sym in ("^VIX", "USDTRY=X"):
                val_txt = (("%.1f" if sym == "^VIX" else "%.2f") % price) if price is not None else "—"
            else:
                val_txt = ("%+.1f%%" % pct) if pct is not None else "—"
            col = (
                GREEN if pct is not None and pct > 0
                else RED if pct is not None and pct < 0
                else MUTED
            )
            cx = self.PAD + slot_w * (idx + 0.5)
            c.create_text(
                cx,
                mid_y,
                text="%s %s" % (label, val_txt),
                anchor="center",
                fill=col if val_txt != "—" else DIM,
                font=("Segoe UI", 7, "bold"),
                tags=("macro_strip",),
            )

    def _redraw_macro_strip(self) -> None:
        if not self.cfg.get("macro_strip") or self.cfg.get("ticker_mode"):
            return
        my = getattr(self, "_macro_y", None)
        if my is not None:
            try:
                self._draw_macro_strip(my)
            except tk.TclError:
                pass

    def _ensure_macro_quotes(self, force: bool = False) -> None:
        """Makro şerit açıksa 5 dk TTL ile arka planda özet verileri çeker."""
        if not self.cfg.get("macro_strip") or self._macro_busy or self.stop_flag.is_set():
            return
        now = time.time()
        if not force and now - getattr(self, "_macro_ts", 0.0) < MACRO_STRIP_TTL and self._macro_quotes:
            return
        self._macro_busy = True

        def _worker() -> None:
            fetched: dict[str, QuoteDict] = {}
            try:
                for sym, _lbl in MACRO_STRIP_SYMBOLS:
                    if self.stop_flag.is_set():
                        break
                    if sym in self.last and not force:
                        fetched[sym] = self.last[sym]
                        continue
                    try:
                        fetched[sym] = fetch_quote(sym, False)
                    except Exception:
                        pass
            finally:
                def _apply() -> None:
                    self._macro_busy = False
                    if fetched:
                        self._macro_quotes.update(fetched)
                        self._macro_ts = time.time()
                        self._redraw_macro_strip()

                try:
                    self.root.after(0, _apply)
                except (tk.TclError, RuntimeError):
                    self._macro_busy = False

        threading.Thread(target=_worker, daemon=True).start()

    # ---------- UI ----------

    def _draw_heatmap_strip(self, y: float) -> None:
        """Değişim yüzdesine göre renklenen tıklanabilir mini sembol matrisi."""
        c = self.canvas
        symbols = list(self._view_symbols or [])
        if not symbols:
            return
        cols = min(10, len(symbols))
        gap = self.s(3)
        width = self.W - 2 * self.PAD
        cell_w = max(self.s(18), (width - (cols - 1) * gap) / float(cols))
        cell_h = self.s(18)
        for idx, sym in enumerate(symbols):
            row, col = divmod(idx, 10)
            x1 = self.PAD + col * (cell_w + gap)
            y1 = y + row * self.s(21)
            x2 = min(self.W - self.PAD, x1 + cell_w)
            info = self.last.get(sym) or {}
            pct = _to_float(info.get("change_pct"))
            fill = widget_features.heat_color(pct, RAISED, GREEN, RED)
            tag = "heatcell_%d" % idx
            self._round_rect(x1, y1, x2, y1 + cell_h, self.s(4),
                             fill=fill, tags=(tag, "heatmap_cell"))
            label = sym if len(sym) <= 5 else sym[:4] + "…"
            c.create_text((x1 + x2) / 2.0, y1 + cell_h / 2.0, text=label,
                          fill=FG, font=("Segoe UI", 6, "bold"), tags=(tag,))

            def open_cell(_event: Any, symbol: str=sym) -> None:
                self.root.after(0, self.open_detail, symbol)

            c.tag_bind(tag, "<Button-1>", open_cell)

    # ---------- ticker modu ----------


    def toggle_ticker(self) -> None:
        self.cfg["ticker_mode"] = not bool(self.cfg.get("ticker_mode"))
        save_config(self.cfg)
        self._ticker_gen = getattr(self, "_ticker_gen", 0) + 1
        self._render_keys.clear()
        self.build_ui()
        self._restore_position()

    def _ticker_text_for(self, sym: str) -> tuple[str, str]:
        """Tek sembollük kayan yazı parçası ve rengi."""
        info = self.last.get(sym) or {}
        price = _to_float(info.get("price"))
        pct = _to_float(info.get("change_pct"))
        ext = (info.get("ext_session")
               if self.cfg.get("extended_hours", True) else None)
        if ext and info.get("ext_price") is not None                 and info.get("ext_change_pct") is not None:
            price = _to_float(info.get("ext_price"))
            pct = _to_float(info.get("ext_change_pct"))
        if price is None or pct is None:
            return "%s —" % sym, DIM
        up = pct >= 0
        col = GREEN if up else RED
        if self.offline or getattr(self, "stale", False):
            col = MUTED
        arrow = "▲" if up else "▼"
        text = "%s %s %s%+.2f%%" % (sym, fmt_money(price, info.get("currency")),
                                    arrow, pct)
        if info.get("source") == "nasdaq":
            text = "NQ " + text
        return text, col

    def _build_ticker_ui(self) -> None:
        """Tek satır kayan yazı görünümü: liste/portföy/heatmap yerine."""
        c = self.canvas
        W, H = self.W, self._ticker_height()
        self._pf_y: int | None = None
        if getattr(self, "_native_dwm", False):
            self.root.configure(bg=CARD)
            c.configure(bg=CARD)
            update_borderless_dwm_border(self.root, border_color=DIVIDER)
            c.create_rectangle(0, 0, W, H, fill=CARD, outline="")
        else:
            r = self.s(12)
            if getattr(self, "_win10_rgn", False):
                self.root.configure(bg=CARD)
                c.configure(bg=CARD)
            self._round_rect(0, 0, W - 1, H - 1, r, fill=CARD,
                             outline=DIVIDER)
            self._round_rect(1, 1, W - 2, H - 2, max(2, r - 1), fill="",
                             outline=blend_color(FG, CARD, 0.90))
            if getattr(self, "_win10_rgn", False):
                apply_win10_round_region(self.root, W, H, r)
        mid = H / 2.0
        self._ticker_mid = mid
        self._ticker_clip = (self.s(14), W - self.s(46))
        self._ticker_gap = self.s(26)
        self.close_id = c.create_text(W - self.s(14), mid, text="✕",
                                      anchor="center", fill=DIM,
                                      font=("Segoe UI", 8),
                                      tags=("close_btn",))
        dot_x = W - self.s(34)
        dr = self.s(2.5)
        self.dot_id = c.create_oval(dot_x - dr, mid - dr, dot_x + dr, mid + dr,
                                    fill=MUTED, outline="",
                                    tags=("market_dot",))
        self._build_ticker_items()
        # Metin kart sınırının dışına taşmasın diye iki uca maske şeridi.
        # Şerit yalnızca metin bandını örter; yuvarlak köşelere dokunmaz.
        band = self.s(11)
        clip_l, clip_r = self._ticker_clip
        c.create_rectangle(0, mid - band, clip_l, mid + band,
                           fill=CARD, outline="", tags=("tick_mask",))
        c.create_rectangle(clip_r, mid - band, W, mid + band,
                           fill=CARD, outline="", tags=("tick_mask",))
        c.tag_raise("tick_mask", "tick")
        c.tag_raise("close_btn")
        c.tag_raise("market_dot")
        self._ticker_start()

    def _build_ticker_items(self) -> None:
        """Kayan yazı zincirini kurar; kısa listeler görüntüyü dolduracak
        kadar tekrarlanır."""
        c = self.canvas
        c.delete("tick")
        self._ticker_items = []
        symbols = list(getattr(self, "_view_symbols", None) or [])
        if not symbols:
            return
        clip_l, clip_r = self._ticker_clip
        gap = self._ticker_gap
        viewport = clip_r - clip_l
        boost = 2 if self.cfg.get("accessibility_large") else 0
        font = ("Segoe UI", 9 + boost, "bold")
        x = float(clip_l)
        items = []
        for _ in range(8):
            batch = []
            for sym in symbols:
                text, col = self._ticker_text_for(sym)
                iid = c.create_text(x, self._ticker_mid, text=text, anchor="w",
                                    fill=col, font=font,
                                    tags=("tick", "ticksym_%s" % sym))
                bb = c.bbox(iid)
                w = float(bb[2] - bb[0]) if bb else float(self.s(90))
                batch.append({"id": iid, "sym": sym, "x": x,
                              "y": self._ticker_mid, "w": w})
                x += w + gap
            items.extend(batch)
            widest = max((it["w"] for it in batch), default=0.0)
            if x - clip_l >= viewport + gap + widest:
                break
        self._ticker_items = items
        c.tag_raise("tick_mask", "tick")
        c.tag_raise("close_btn")
        c.tag_raise("market_dot")

    def _ticker_symbol_at(self, x: float) -> str | None:
        for it in getattr(self, "_ticker_items", None) or []:
            if it["x"] <= x <= it["x"] + it["w"]:
                return it["sym"]
        return None

    def _ticker_paused(self) -> bool:
        if getattr(self, "_pointer_in_window", False):
            return True
        try:
            if self.root.state() == "withdrawn":
                return True
        except (tk.TclError, AttributeError):
            pass
        return False

    def _ticker_advance(self, dx: float | None = None) -> None:
        items = getattr(self, "_ticker_items", None)
        if not items:
            return
        step = dx if dx is not None else max(1, int(round(self.s(2))))
        clip_l, _clip_r = getattr(self, "_ticker_clip", (0, self.W))
        gap = getattr(self, "_ticker_gap", self.s(26))
        for it in items:
            it["x"] -= step
        if len(items) > 1:
            for it in items:
                if it["x"] + it["w"] < clip_l:
                    right = max(o["x"] + o["w"] for o in items)
                    it["x"] = right + gap
        for it in items:
            self.canvas.coords(it["id"], it["x"], it["y"])

    def _ticker_start(self) -> None:
        self._ticker_gen = getattr(self, "_ticker_gen", 0) + 1
        gen = self._ticker_gen
        root = getattr(self, "root", None)
        if root is None:
            return

        def step() -> None:
            if gen != getattr(self, "_ticker_gen", 0):
                return
            if not self.cfg.get("ticker_mode"):
                return
            try:
                if not self._ticker_paused():
                    self._ticker_advance()
                self.root.after(40, step)
            except tk.TclError:
                pass

        try:
            root.after(40, step)
        except tk.TclError:
            pass

    def build_ui(self) -> None:
        c = self.canvas
        c.delete("all")
        self.items: dict[str, dict[str, Any]] = {}
        self.row_bounds: list[tuple[int, int]] = []
        self._view_symbols = self._ordered_symbols()
        self._render_keys.clear()
        self._spark_cache.clear()
        self._row_photos.clear()
        self.W = self._win_width()
        if self.cfg.get("ticker_mode"):
            self._build_ticker_ui()
            return
        W, H = self.W, self._row_height()
        if getattr(self, "_native_dwm", False):
            self.root.configure(bg=CARD)
            c.configure(bg=CARD)
            update_borderless_dwm_border(self.root, border_color=DIVIDER)
            c.create_rectangle(0, 0, W, H, fill=CARD, outline="")
        else:
            r = self.s(14)
            if getattr(self, "_win10_rgn", False):
                self.root.configure(bg=CARD)
                c.configure(bg=CARD)
            self._round_rect(0, 0, W - 1, H - 1, r, fill=CARD,
                             outline=DIVIDER)
            self._round_rect(1, 1, W - 2, H - 2, max(2, r - 1), fill="",
                             outline=blend_color(FG, CARD, 0.90))
            if getattr(self, "_win10_rgn", False):
                apply_win10_round_region(self.root, W, H, r)
        c.create_text(self.PAD, self.s(17), text="TAKİP LİSTESİ",
                      anchor="w", fill=MUTED, font=self.f_title)
        self.close_id = c.create_text(W - self.PAD - self.s(3), self.s(16),
                                      text="✕", anchor="center", fill=DIM,
                                      font=("Segoe UI", 9),
                                      tags=("close_btn",))
        self.refresh_id = c.create_text(W - self.PAD - self.s(21), self.s(16),
                                        text="⟳", anchor="center", fill=MUTED,
                                        font=("Segoe UI Symbol", 11),
                                        tags=("refresh_btn",))
        self.privacy_id = c.create_text(
            W - self.PAD - self.s(39), self.s(16),
            text="◌" if self.cfg.get("hide_portfolio_amount") else "◉",
            anchor="center", fill=MUTED, font=("Segoe UI Symbol", 9),
            tags=("privacy_btn",))
        time_x = W - self.PAD - self.s(53)
        dot_x = time_x - self.s(30)
        self.dot_id = c.create_oval(dot_x, self.s(14),
                                    dot_x + self.s(5), self.s(19),
                                    fill=MUTED, outline="",
                                    tags=("market_dot",))
        self.phase_id = c.create_text(dot_x - self.s(5), self.s(17), text="",
                                      anchor="e", fill=AMBER,
                                      font=("Segoe UI", 6, "bold"))
        self.time_id = c.create_text(time_x, self.s(17), text="--:--",
                                     anchor="e", fill=MUTED,
                                     font=self.f_foot)
        self._row_tags = []
        self._row_sym_ids = {}
        for i, sym in enumerate(self._view_symbols):
            y = self._row_y(i)
            row_tag = "row_%d" % i
            self._row_tags.append(row_tag)
            if i:
                c.create_line(self.PAD, y, W - self.PAD, y, fill=DIVIDER,
                              tags=(row_tag,))
            c.create_rectangle(self.s(6), y + self.ro(2),
                               W - self.s(6), y + self.ROW_H - self.ro(2),
                               fill="", outline="", tags=("hover", row_tag))
            sym_id = c.create_text(self.PAD, y + self.ro(9), text=sym,
                                   anchor="nw", fill=FG, font=self.f_sym,
                                   tags=(row_tag,))
            price_id = c.create_text(W - self.PAD, y + self.ro(9), text="—",
                                     anchor="ne", fill=DIM,
                                     font=self.f_price, tags=(row_tag,))
            self._row_sym_ids[sym] = sym_id
            self.items[sym] = {"price": price_id, "y": y,
                               "tag": "dyn_%d" % i, "row_tag": row_tag}
            self.row_bounds.append((y, y + self.ROW_H))
        fy = self._row_y(len(self._view_symbols))
        c.create_line(self.PAD, fy, W - self.PAD, fy, fill=DIVIDER)
        if self.cfg.get("heatmap_mode") and self._view_symbols:
            self._draw_heatmap_strip(fy + self.s(4))
            fy += self._heatmap_extra_height()
        self._macro_y = None
        if self.cfg.get("macro_strip"):
            self._macro_y = fy + self.s(2)
            self._draw_macro_strip(self._macro_y)
            fy += self._macro_extra_height()
            c.create_line(self.PAD, fy, W - self.PAD, fy, fill=DIVIDER)
        self._pf_y = None
        if self._has_portfolio():
            self._pf_y = fy + self.s(4)
            self._draw_portfolio(self._pf_y)
            fy2 = self._pf_y + self.s(22)
            c.create_line(self.PAD, fy2, W - self.PAD, fy2, fill=DIVIDER)
            foot_y = fy2 + self.s(15)
        else:
            foot_y = fy + self.s(15)
        self._foot_y = foot_y
        self.src_id = c.create_text(self.PAD, foot_y, text="Yahoo Finance",
                                    anchor="w", fill=DIM, font=self.f_foot)
        self.upd_id = c.create_text(W - self.PAD, foot_y,
                                    text="yükleniyor…", anchor="e",
                                    fill=DIM, font=self.f_foot)
        self._render_update_badge()
        for sym, info in self.last.items():
            if sym in self.items:
                self._render_row(sym, info)
        self._update_status()
        if self._detail is not None and self._detail.symbol not in self.cfg["symbols"]:
            self.close_detail()

    def _restore_position(self) -> None:
        W, H = self.W, self._row_height()
        vx, vy, vw, vh = virtual_screen()
        x = self.cfg.get("x")
        y = self.cfg.get("y")
        if x is None:
            x = vx + vw - W - self.s(24)
        if y is None:
            y = vy + vh - H - self.s(60)
        x, y = clamp_to_screen(x, y, W, H)
        self.cfg["x"], self.cfg["y"] = x, y
        self.root.geometry("%dx%d+%d+%d" % (W, H, x, y))
        if getattr(self, "_win10_rgn", False):
            r = self.s(12) if self.cfg.get("ticker_mode") else self.s(14)
            apply_win10_round_region(self.root, W, H, r)

    def _render_row(self, sym: str, info: dict[str, Any]) -> None:
        c = self.canvas
        it = self.items.get(sym)
        if not it:
            return
        row_tag = it.get("row_tag")
        tags = (it["tag"], row_tag) if row_tag else (it["tag"],)
        spark = info.get("spark") or []
        flags = (getattr(self, "_alarm_state", {}).get(sym) or {})
        alarm_flags = tuple(sorted(k for k, v in flags.items() if v))
        pos_rec = (self.cfg.get("positions") or {}).get(sym) or {}
        pos_key = (_to_float(pos_rec.get("qty")), _to_float(pos_rec.get("avg")))
        # Değişmeyen satırı yeniden çizmek yerine mevcut canvas öğelerini koru.
        key = (info.get("price"), info.get("change_pct"),
               info.get("ext_session"), info.get("ext_price"),
               info.get("ext_change_pct"), info.get("name"),
               info.get("currency"), info.get("source"), info.get("delayed"),
               self.offline, getattr(self, "stale", False), alarm_flags,
               pos_key, tuple(spark),
               tuple(_to_float(v) or 0.0
                     for v in (info.get("spark_volumes") or [])[-4:]))
        keys = getattr(self, "_render_keys", None)
        if keys is None:
            keys = self._render_keys = {}
        if keys.get(sym) == key:
            return
        keys[sym] = key
        c.delete(it["tag"])
        y = it["y"]
        pct = info["change_pct"]
        group = (self.cfg.get("symbol_groups") or {}).get(sym, "")
        custom_color = (self.cfg.get("symbol_colors") or {}).get(sym)
        scol = custom_color or widget_features.symbol_color(sym, group)
        c.create_rectangle(self.PAD - self.s(7), y + self.ro(8),
                           self.PAD - self.s(4), y + self.ro(36),
                           fill=scol, outline="", tags=tags)
        if group:
            c.create_text(self.PAD + self.s(62), y + self.ro(9), text=group[:8],
                          anchor="w", fill=scol, font=("Segoe UI", 6, "bold"),
                          tags=tags)
        up = pct >= 0
        col = GREEN if up else RED
        bg = GREEN_DIM if up else RED_DIM
        price_val = info["price"]
        # Seans dışı (piyasa öncesi/sonrası) veri varsa onu göster
        ext = (info.get("ext_session")
               if self.cfg.get("extended_hours", True) else None)
        ext_pct = info.get("ext_change_pct")
        if ext and info.get("ext_price") is not None and ext_pct is not None:
            price_val = info["ext_price"]
            pct = ext_pct
            up = pct >= 0
            col = GREEN if up else RED
            bg = GREEN_DIM if up else RED_DIM
            label = SESSION_LABEL.get(ext, "")
            txt = "%s %s %+.2f%%" % (label, "▲" if up else "▼", pct)
        else:
            txt = ("▲ " if up else "▼ ") + "%+.2f%%" % pct
        if info.get("source") == "nasdaq":
            txt = "NQ " + txt
        # sparkline rozetin (PÖ/PS dahil) rengini izler
        spark_col = col
        price_txt = fmt_money(price_val, info.get("currency"))
        price_col = (DIM if getattr(self, "stale", False)
                     else MUTED if self.offline else FG)
        c.itemconfig(it["price"], text=price_txt, fill=price_col)
        # değişim rozeti (trend oklu)
        tw = self.font_pct.measure(txt)
        ph = self.ro(17)
        pw = tw + self.s(14)
        x2 = self.W - self.PAD
        x1 = x2 - pw
        y1 = y + self.ro(26)
        self._round_rect(x1, y1, x2, y1 + ph, ph // 2, fill=bg,
                         tags=tags)
        c.create_text((x1 + x2) / 2.0, y1 + ph / 2.0, text=txt, fill=col,
                      font=self.f_pct, tags=tags)
        # Aktif alarm: renkten bağımsız küçük elmas işareti
        if alarm_flags:
            c.create_text(self.PAD + self.s(64), y + self.ro(12), text="◆",
                          fill=AMBER, font=("Segoe UI", 6),
                          tags=tags)
        # şirket adı ve (varsa) pozisyon K/Z yüzdesi
        name = info.get("name") or ""
        nx = self.PAD + self.s(78)
        pl_txt = ""
        pl_col = DIM
        qty = _to_float(pos_rec.get("qty"))
        avg = _to_float(pos_rec.get("avg"))
        base_price = price_val   # PÖ/PS açıkken gösterilen (seans dışı) fiyat
        if qty and qty > 0 and avg and avg > 0 and base_price is not None:
            pl_pct = (base_price / avg - 1.0) * 100.0
            pl_txt = "%+.1f%%" % pl_pct
            pl_col = GREEN if pl_pct >= 0 else RED
        pl_w = self.font_name.measure(pl_txt) + self.s(6) if pl_txt else 0
        avail = x1 - nx - self.s(6) - pl_w
        if name and avail > self.s(14):
            txtname = self._ellipsize(name, self.font_name, avail)
            if txtname:
                c.create_text(nx, y1 + ph / 2.0, text=txtname, anchor="w",
                              fill=DIM, font=self.f_name,
                              tags=tags)
        if pl_txt:
            c.create_text(x1 - self.s(6), y1 + ph / 2.0, text=pl_txt,
                          anchor="e", fill=pl_col, font=self.f_name,
                          tags=tags)
        # mini hacim barları: sparkline alanının altında silik çubuklar
        vols = [_to_float(v) or 0.0 for v in (info.get("spark_volumes") or [])]
        sw, sh = self.s(72), self.ro(16)
        sx1, sy1 = self.PAD, y + self.ro(25)
        if len(spark) > 1 and len(vols) == len(spark) and max(vols or [0]) > 0:
            vmax = max(vols)
            n = len(vols)
            bw = sw / float(n)
            vh_max = self.ro(5)
            vcol = blend_color(CARD, spark_col, 0.55)
            base = sy1 + sh
            for vi, vv in enumerate(vols):
                if vv <= 0:
                    continue
                bh = max(1, int(round(vh_max * vv / vmax)))
                bx = sx1 + int(round(vi * bw))
                c.create_rectangle(bx, base - bh,
                                   max(bx + 1, int(round(bx + bw * 0.7))),
                                   base, fill=vcol, outline="", tags=tags)
            ratio = widget_features.volume_spike(vols)
            if ratio is not None and ratio >= 2.0:
                c.create_text(sx1 + sw + self.s(3), sy1 + self.ro(2),
                              text="H", anchor="nw", fill=AMBER,
                              font=("Segoe UI", 6, "bold"), tags=tags)
        # sparkline (PIL ile anti-aliased; aynı seri için PhotoImage önbelleği)
        if len(spark) > 1:
            sx1, sy1 = self.PAD, y + self.ro(25)
            if PIL_AVAILABLE:
                cache = getattr(self, "_spark_cache", None)
                if cache is None:
                    cache = self._spark_cache = {}
                cache_key = (tuple(spark), sw, sh, spark_col)
                photo = cache.get(cache_key)
                if photo is None:
                    img = render_spark(spark, sw, sh, spark_col,
                                       fill=spark_col)
                    photo = ImageTk.PhotoImage(img, master=self.root)
                    if len(cache) >= 64:
                        cache.clear()
                    cache[cache_key] = photo
                self._row_photos[sym] = photo
                c.create_image(sx1, sy1, image=photo, anchor="nw",
                               tags=tags)
            else:
                lo, hi = min(spark), max(spark)
                rng = (hi - lo) or 1.0
                pts: list[float] = []
                n = len(spark)
                for i, v in enumerate(spark):
                    pts.extend((sx1 + sw * i / float(n - 1),
                                sy1 + sh - (v - lo) / rng * sh))
                c.create_line(*pts, fill=spark_col,
                              width=max(1, int(round(1.4 * self.S))),
                              tags=tags)
                c.create_oval(pts[-2] - self.s(2), pts[-1] - self.s(2),
                              pts[-2] + self.s(2), pts[-1] + self.s(2),
                              fill=spark_col, outline="", tags=tags)
        else:
            # veri gelene kadar iskelet çizgi
            c.create_line(self.PAD, y + self.ro(32), self.PAD + sw,
                          y + self.ro(32), fill=DIVIDER, width=1,
                          tags=tags)

    def _check_alarms(self) -> list[str]:
        """Yeni fiyatlarla eşikleri denetle; bildirimleri tek özette topla."""
        events = []
        for sym, rule in (self.cfg.get("alarms") or {}).items():
            info = self.last.get(sym)
            if not info:
                continue
            use_ext = (self.cfg.get("extended_hours", True)
                       and rule.get("extended", False))
            position = (self.cfg.get("positions") or {}).get(sym)
            events.extend(evaluate_alarm(sym, info, rule, self._alarm_state,
                                         use_ext, position))
        if events:
            self._notify_alarms(events)
        return events

    def _notify_alarms(self, events: Any) -> None:
        for message in events:
            log.warning("alarm: %s", message)
        text = events[0]
        if len(events) > 1:
            text += " (+%d alarm)" % (len(events) - 1)
        self.alarm_history = append_alarm_history(self.alarm_history, events)
        save_alarm_history(self.alarm_history)
        now = datetime.datetime.now()
        quiet = (self.cfg.get("quiet_enabled")
                 and is_quiet_time(now, self.cfg.get("quiet_start", 23),
                                   self.cfg.get("quiet_end", 8)))
        muted = getattr(self, "_alarm_mute_until", 0) > time.time()
        if quiet or muted:
            log.info("alarm bildirimi sessize alındı")
            return
        self._alarm_msg = text
        self._alarm_until = time.time() + 60
        self._update_status()
        if self.cfg.get("alarm_sound"):
            try:
                import winsound
                winsound.PlaySound("SystemExclamation",
                                   winsound.SND_ALIAS
                                   | winsound.SND_ASYNC)
            except Exception:
                log.info("alarm sesi çalınamadı")
        icon = self.tray_icon
        if not icon:
            return
        try:
            icon.notify(text, "StockWidget alarmı")
        except Exception:
            log.info("alarm tepsi bildirimi gösterilemedi")

    def _record_history(self) -> None:
        """Portföyün günlük toplamını (para birimi başına) yerelde sakla."""
        totals = self._portfolio_by_currency()
        if not totals:
            return
        updated = record_history(getattr(self, "history", []), totals)
        old = getattr(self, "history", [])
        if updated != old:
            self.history = updated
            save_history(updated)

    def _show_market_tip(self, event: tk.Event | None = None) -> None:
        text = getattr(self, "_market_detail", "")
        if not text:
            return
        self._hide_market_tip()
        try:
            tip = tk.Toplevel(self.root)
            tip.overrideredirect(True)
            tip.attributes("-topmost", True)
            tip.configure(bg=MENU_BG, highlightthickness=1,
                          highlightbackground=DIVIDER)
            tk.Label(tip, text=text, bg=MENU_BG, fg=FG,
                     font=("Segoe UI", 8), justify="left").pack(
                padx=self.s(8), pady=self.s(5))
            tip.update_idletasks()
            x = self.root.winfo_rootx() + self.W - tip.winfo_reqwidth() - self.s(8)
            y = self.root.winfo_rooty() + self.s(24)
            tip.geometry("+%d+%d" % (max(0, x), y))
            self._market_tip = tip
        except tk.TclError:
            self._market_tip = None

    def _hide_market_tip(self) -> None:
        tip = getattr(self, "_market_tip", None)
        self._market_tip = None
        if tip is not None:
            try:
                tip.destroy()
            except tk.TclError:
                pass

    def _refresh_source_footer(self) -> None:
        """Kart altbilgisinde hangi kaynağın kullanıldığını göster."""
        src_id = getattr(self, "src_id", None)
        if src_id is None:
            return
        infos = [self.last.get(sym) or {}
                 for sym in getattr(self, "_view_symbols", ())]
        has_fallback = any(info.get("source") == "nasdaq"
                           for info in infos)
        has_delayed = any(info.get("source") == "nasdaq"
                          and info.get("delayed") for info in infos)
        if has_fallback:
            text = ("Yahoo Finance · NQ gecikmeli" if has_delayed
                    else "Yahoo Finance · Nasdaq")
        else:
            text = "Yahoo Finance"
        try:
            self.canvas.itemconfig(src_id, text=text)
        except tk.TclError:
            pass

    def _flush_api_stats(self) -> None:
        """Süreç içi HTTP sayaçlarının yeni kısmını günlük dosyaya işler."""
        counts, last_429 = http_stats_snapshot()
        flushed = getattr(self, "_api_stats_flushed", None) or {}
        delta = {k: v - flushed.get(k, 0) for k, v in counts.items()}
        delta = {k: v for k, v in delta.items() if v > 0}
        base_429 = (getattr(self, "_api_stats", None) or {}).get("last_429")
        if not delta and (not last_429 or last_429 == base_429):
            return
        merged = merge_api_stats(getattr(self, "_api_stats", None), delta, last_429)
        if save_api_stats_file(API_STATS_FILE, merged):
            self._api_stats = merged
            self._api_stats_flushed = dict(counts)

    def _api_usage_text(self) -> str:
        """Ayarlar/tanılama için bugünkü istek özeti."""
        counts, last_429 = http_stats_snapshot()
        base = getattr(self, "_api_stats", None) or {}
        base_counts = base.get("counts") or {}
        total_today = sum(base_counts.values())
        # Kalıcı dosya zaten flush edilmiş süreç sayaçlarını içerir;
        # flush edilmemiş farkı üstüne ekle.
        flushed = getattr(self, "_api_stats_flushed", None) or {}
        live = dict(base_counts)
        for key, value in counts.items():
            live[key] = live.get(key, 0) + max(0, value - flushed.get(key, 0))
        total_today = sum(live.values())
        parts = ["%s %d" % (k, live[k]) for k in sorted(live) if live.get(k)]
        text = "bugün %d istek" % total_today
        if parts:
            text += " · " + ", ".join(parts)
        seen_429 = last_429 or base.get("last_429")
        if seen_429:
            when = datetime.datetime.fromtimestamp(seen_429).strftime("%H:%M")
            text += " · son 429 %s" % when
        return text

    def _update_status(self) -> None:
        c = self.canvas
        phase, label, details = self._market_summary()
        details.extend(widget_features.market_countdowns())
        self._market_detail = "\n".join(details)
        if self.offline or getattr(self, "stale", False):
            dot = AMBER
        elif phase == "regular":
            dot = GREEN
        elif phase in ("pre", "post"):
            dot = AMBER
        else:
            dot = DIM
        try:
            c.itemconfig(self.dot_id, fill=dot)
            c.itemconfig(self.phase_id, text=label)
            c.itemconfig(self.time_id, text=datetime.datetime.now().strftime("%H:%M"))
            if (getattr(self, "_alarm_until", 0) > time.time()
                    and self._alarm_msg):
                status = "⚠ " + self._alarm_msg[:46]
            elif getattr(self, "_search_query", ""):
                total = len(self.cfg.get("symbols") or [])
                status = "%d/%d" % (len(self._view_symbols), total)
            elif self.offline:
                status = offline_status_text(
                    getattr(self, "_last_success_at", None))
            elif getattr(self, "stale", False):
                status = "önbellek · %s" % self._rel_time()
            else:
                age = (time.time() - self._data_ts) if self._data_ts else None
                status = data_age_text(age, phase)
            c.itemconfig(self.upd_id, text=status)
        except (tk.TclError, AttributeError):
            pass
        self._refresh_source_footer()

    def apply_data(self, results: dict[str, Any], offline: bool | None) -> None:
        offline = bool(offline)
        self.offline = offline
        if results:
            # Durum satırı istek zamanını değil verinin saatini göstersin:
            # hafta sonu/tatilde aynı Cuma barı tekrar gelse bile "az önce"
            # yazılmaz. bar_ts son 5 dk barı, quote_ts regularMarketTime.
            self._data_ts = newest_quote_ts(results, time.time())
            self.stale = False
        for sym, info in results.items():
            self.last[sym] = info
        if results:
            # Sembol listesinden çıkarılanlar anlık görüntüye de yazılmasın.
            keep = [s for s in (self.cfg.get("symbols") or []) if s in self.last]
            if len(keep) != len(self.last):
                self.last = {s: self.last[s] for s in keep}
            self._check_alarms()
            if (self.cfg.get("sort_mode") != "manual"
                    and self._ordered_symbols() != self._view_symbols):
                self.build_ui()     # sıralama değişti; satırlar yer değiştirdi
            else:
                for sym in results:
                    # Uçuştaki tur, sembol listeden çıkarılmadan önce başlamış
                    # olabilir; budanan sembol için KeyError üretme.
                    if sym in self.last:
                        self._render_row(sym, self.last[sym])
            # Aynı fiyat paketi için diske yeniden yazma (SSD/GC dostu).
            blob = json.dumps(self.last, sort_keys=True,
                              separators=(",", ":"))
            if blob != getattr(self, "_snapshot_blob", None):
                save_snapshot(self.last)
                self._snapshot_blob = blob
            self._flush_api_stats()
        if offline:
            # Çevrimdışıyken başarısız satırların fiyatını da soluklaştır
            for sym, info in self.last.items():
                if sym not in results:
                    self._render_row(sym, info)
        self._update_status()
        self._update_portfolio()
        self._record_history()
        if (results or offline) and self.cfg.get("ticker_mode")                 and getattr(self, "_ticker_items", None):
            try:
                self._build_ticker_items()
            except tk.TclError:
                pass
        if self._detail is not None:
            self._detail.render()

    # ---------- interaction ----------

    def _press(self, event: tk.Event) -> None:
        self._px = event.x_root
        self._py = event.y_root
        self._moved = False
        self._row_drag = None
        self._drag_state = None
        idx = self._row_index_at(event.y)
        if idx is not None and idx < len(self._view_symbols):
            symbol = self._view_symbols[idx]
            self._row_drag = symbol
            self._drag_state = {"symbol": symbol, "index": idx,
                          "last_y": event.y, "drop": idx, "ghost": False}
            return
        self._dx = self.root.winfo_pointerx() - self.root.winfo_rootx()
        self._dy = self.root.winfo_pointery() - self.root.winfo_rooty()

    def _drag(self, event: tk.Event) -> None:
        if abs(event.x_root - self._px) > 3 or abs(event.y_root - self._py) > 3:
            self._moved = True
        if self._drag_state is not None:
            if not self._moved:
                return
            self._ensure_row_ghost()
            self._move_row_ghost(event.y)
            self._update_drop_line(event.y)
            return
        x = self.root.winfo_pointerx() - self._dx
        y = self.root.winfo_pointery() - self._dy
        try:
            x, y = clamp_to_screen(x, y, self.W, self.root.winfo_height())
        except Exception:
            pass
        self.root.geometry("+%d+%d" % (x, y))
        if self._detail is not None:
            self._detail.reposition()

    def _release(self, event: tk.Event) -> None:
        if self._drag_state is not None:
            state = self._drag_state
            moved = self._moved
            sym = state["symbol"]
            self._end_row_ghost()
            self._drag_state = None
            self._row_drag = None
            if moved:
                # Son B1-Motion kaçırılmış olabilir; hedefi bırakma noktasından hesapla.
                drop = self._drop_index(event.y)
                view = self._view_symbols
                before = view[drop] if drop < len(view) else None
                start_y = self._row_y(state["index"]) + state.get("offset", 0.0)
                self._move_symbol_to_view(sym, before)
                self.build_ui()
                self._restore_position()
                # Yalnız sürüklenen satır kayar; diğerleri anında yerleşir. Böylece
                # satırlar birbirinin üstünden geçerken yazılar üst üste binmez.
                self._slide_row(sym, start_y)
            else:
                idx = self._row_index_at(event.y)
                if idx is not None and idx < len(self._view_symbols):
                    self._selected_idx = idx
                    self.open_detail(self._view_symbols[idx])
            return
        if self._moved:
            x = self.root.winfo_x()
            y = self.root.winfo_y()
            if self.cfg.get("dock_snap", True):
                height = self.root.winfo_height()
                vx, vy, vw, vh = monitor_work_area(
                    x + self.W // 2, y + height // 2)
                snap = self.s(28)
                right = vx + vw
                bottom = vy + vh
                # clamp_to_screen kenar dışına taşmayı bilinçli olarak serbest
                # bırakır. Bu yüzden uzak taşmalarda da yönlü eşik gerekir;
                # abs(...) yalnızca kenara çok yakın bırakınca snap yapar.
                if x <= vx + snap:
                    x = vx
                elif x + self.W >= right - snap:
                    x = right - self.W
                if y <= vy + snap:
                    y = vy
                elif y + height >= bottom - snap:
                    y = bottom - height
            if (x, y) != (self.root.winfo_x(), self.root.winfo_y()):
                self.root.geometry("+%d+%d" % (x, y))
                detail = getattr(self, "_detail", None)
                if detail is not None:
                    detail.reposition()
            self.cfg["x"] = x
            self.cfg["y"] = y
            save_config(self.cfg)
            return
        if self.cfg.get("ticker_mode"):
            sym = self._ticker_symbol_at(event.x)
            if sym:
                self.open_detail(sym)
            return
        idx = self._row_index_at(event.y)
        if idx is not None:
            self._selected_idx = idx
            self.open_detail(self._view_symbols[idx])

    def _ensure_row_ghost(self) -> None:
        """Sürüklenen satırı olduğu gibi kaldır: gerçek satır öğeleri imleci izler."""
        state = self._drag_state
        if state is None or state["ghost"]:
            return
        state["ghost"] = True
        state["offset"] = 0.0
        self.canvas.config(cursor="fleur")
        index = state["index"]
        top = self._row_y(index)
        self._round_rect(self.PAD - self.s(2), top + self.ro(1),
                         self.W - self.PAD + self.s(2),
                         top + self.ROW_H - self.ro(1), self.s(12),
                         fill=CARD, outline=ACCENT, tags=("drag_bg",))
        self.canvas.tag_raise("drag_bg")
        self.canvas.tag_raise("row_%d" % index)
        self.canvas.create_line(self.PAD, top, self.W - self.PAD, top,
                                fill=ACCENT, width=2, tags=("drop_line",))
        self.canvas.tag_raise("drop_line")

    def _move_row_ghost(self, y: float) -> None:
        state = self._drag_state
        if state is None:
            return
        delta = y - state["last_y"]
        if not delta:
            return
        # Satırı kart sınırları içinde tut: başlığın üstüne/alt bilgiye taşma.
        count = len(self._view_symbols)
        top = self._row_y(state["index"]) + state.get("offset", 0.0)
        low = self.HEADER_H
        high = self.HEADER_H + max(0, count - 1) * self.ROW_H
        new_top = max(low, min(high, top + delta))
        delta = new_top - top
        if not delta:
            state["last_y"] = y
            return
        tag = "row_%d" % state["index"]
        self.canvas.move(tag, 0, delta)
        self.canvas.move("drag_bg", 0, delta)
        self.canvas.tag_raise("drag_bg")
        self.canvas.tag_raise(tag)
        self.canvas.tag_raise("drop_line")
        state["last_y"] = y
        state["offset"] = state.get("offset", 0.0) + delta

    def _drop_index(self, y: float) -> int:
        count = len(self._view_symbols)
        rel = (y - self.HEADER_H) / float(self.ROW_H)
        return max(0, min(count, int(round(rel))))

    def _update_drop_line(self, y: float) -> None:
        state = self._drag_state
        if state is None:
            return
        drop = self._drop_index(y)
        state["drop"] = drop
        line_y = self.HEADER_H + drop * self.ROW_H
        self.canvas.coords("drop_line", self.PAD, line_y,
                           self.W - self.PAD, line_y)
        self.canvas.tag_raise("drop_line")

    def _end_row_ghost(self) -> None:
        self.canvas.delete("drag_bg")
        self.canvas.delete("drop_line")
        self.canvas.config(cursor="hand2")

    def _slide_row(self, sym: str, start_y: Any, ms: int | None = None) -> None:
        """Bırakılan satırı bırakma noktasından yeni yerine kaydır.

        Satır, kart zeminiyle birlikte tek başına hareket eder; diğer satırlar
        sabit olduğu için kayma sırasında metinler üst üste binmez.
        """
        if sym not in self._view_symbols:
            return
        index = self._view_symbols.index(sym)
        final_y = self._row_y(index)
        delta = start_y - final_y
        if abs(delta) < 1:
            return
        self.canvas.delete("anim_bg")
        self._slide_gen = getattr(self, "_slide_gen", 0) + 1
        gen = self._slide_gen
        tag = "row_%d" % index
        self._round_rect(self.PAD - self.s(2), final_y + self.ro(1),
                         self.W - self.PAD + self.s(2),
                         final_y + self.ROW_H - self.ro(1), self.s(12),
                         fill=CARD, outline=ACCENT, tags=("anim_bg",))
        self.canvas.move(tag, 0, delta)
        self.canvas.move("anim_bg", 0, delta)
        self.canvas.tag_raise("anim_bg")
        self.canvas.tag_raise(tag)
        state = {"p": 0.0}

        def apply(p: Any) -> None:
            step = p - state["p"]
            state["p"] = p
            self.canvas.move(tag, 0, -delta * step)
            self.canvas.move("anim_bg", 0, -delta * step)

        def done() -> None:
            if gen == self._slide_gen:
                self.canvas.delete("anim_bg")

        run_anim(self.canvas, ms or (ANIM_HOVER_MS + 70), apply,
                 done=done, alive=lambda: gen == self._slide_gen)

    def _row_index_at(self, y: float) -> int | None:
        for i, (y1, y2) in enumerate(self.row_bounds):
            if y1 <= y < y2:
                return i
        return None

    def _on_motion(self, event: tk.Event) -> None:
        self._pointer_in_window = True
        if self.cfg.get("ticker_mode"):
            self.canvas.config(cursor="hand2")
            return
        idx = self._row_index_at(event.y)
        self.canvas.config(cursor="hand2" if idx is not None else "")
        if idx == self._hover_row:
            return
        if idx is not None:
            self._selected_idx = idx
        self._hover_row = idx
        self._hover_gen = getattr(self, "_hover_gen", 0) + 1
        gen = self._hover_gen
        hover_ids = self.canvas.find_withtag("hover")
        for i, hid in enumerate(hover_ids):
            if i == idx:
                self._fade_item(hid, HOVER, gen)
            else:
                self.canvas.itemconfig(hid, fill="")

    def _fade_item(self, item_id: Any, target: str, gen: Any) -> None:
        """Satır vurgusunu kısa bir renk geçişiyle açar."""
        if not anim_enabled():
            self.canvas.itemconfig(item_id, fill=target)
            return

        def apply(p: Any) -> None:
            self.canvas.itemconfig(item_id,
                                   fill=blend_color(CARD, target, p))

        run_anim(self.canvas, ANIM_HOVER_MS, apply,
                 alive=lambda: gen == self._hover_gen)

    def _on_leave(self, event: tk.Event | None = None) -> None:
        self._pointer_in_window = False
        self._hover_row = None
        self._hover_gen = getattr(self, "_hover_gen", 0) + 1
        self.canvas.config(cursor="")
        for hid in self.canvas.find_withtag("hover"):
            self.canvas.itemconfig(hid, fill="")

    def _on_double_click(self, event: tk.Event) -> None:
        current = self.canvas.find_withtag("current")
        tags = self.canvas.gettags(current[0]) if current else ()
        if "refresh_btn" in tags or "close_btn" in tags:
            return
        if event.y < self.HEADER_H or event.y > self._row_height() - self.s(24):
            self.open_symbol_editor()

    def _popup_menu(self, event: tk.Event) -> None:
        idx = self._row_index_at(event.y)
        menu = self.menu
        if idx is not None and idx < len(self._view_symbols):
            menu = self._build_row_menu(self._view_symbols[idx])
        else:
            self._refresh_remove_menu()
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            try:
                menu.grab_release()
            except tk.TclError:
                pass


    def _set_target_alarm(self, sym: str) -> None:
        rec = (self.cfg.get("positions") or {}).get(sym) or {}
        target = _to_float(rec.get("target"))
        if target is None or target <= 0:
            return
        alarms = dict(self.cfg.get("alarms") or {})
        rule = dict(alarms.get(sym) or {})
        rule["above"] = target
        rule.pop("profit", None)
        rule.pop("loss", None)
        alarms[sym] = rule
        self.cfg["alarms"] = clean_alarms(alarms)
        save_config(self.cfg)
        self._alarm_state.pop(sym, None)
        self.build_ui()
        log.info("%s için hedef alarmı kuruldu: %s", sym, target)

    def set_chart_alarm(self, sym: str, kind: str, price: float) -> None:
        self.cfg["alarms"] = set_alarm_level(
            self.cfg.get("alarms") or {}, sym, kind, price)
        save_config(self.cfg)
        self._alarm_state.pop(sym, None)
        getattr(self, "_render_keys", {}).pop(sym, None)
        info = self.last.get(sym)
        if info:
            self._render_row(sym, info)
        log.info("%s grafik alarmı %s: %s", sym, kind, price)

    def clear_chart_alarms(self, sym: str) -> None:
        self.cfg["alarms"] = clear_alarm_level(
            self.cfg.get("alarms") or {}, sym)
        save_config(self.cfg)
        self._alarm_state.pop(sym, None)
        getattr(self, "_render_keys", {}).pop(sym, None)
        info = self.last.get(sym)
        if info:
            self._render_row(sym, info)
        log.info("%s grafik alarmları kaldırıldı", sym)

    def _refresh_remove_menu(self) -> None:
        self.remove_menu.delete(0, "end")
        if not self.cfg["symbols"]:
            self.remove_menu.add_command(label="(boş)", state="disabled")
        for sym in list(self.cfg["symbols"]):
            self.remove_menu.add_command(
                label=sym, command=partial(self.remove_symbol, sym))

    def refresh_now(self) -> None:
        self._force_refresh = True
        self.wake.set()
        if self.cfg.get("macro_strip"):
            self._ensure_macro_quotes(force=True)

    def _header_refresh(self) -> None:
        """Kart başlığındaki yenile simgesi: yeniler ve kısa süre vurgular."""
        self.refresh_now()
        self._set_refresh_color(ACCENT)
        try:
            self.root.after(900, self._refresh_icon_idle)
        except tk.TclError:
            pass

    def _refresh_icon_idle(self) -> None:
        self._set_refresh_color(DIM)

    # ---------- detail panel ----------

    def open_detail(self, sym: str) -> None:
        if sym not in self.cfg["symbols"]:
            return
        if self._detail is not None and self._detail.symbol == sym:
            self.close_detail()
            return
        if self._detail is not None:
            # Yerine yeni panel açılıyor: eskiyi animasyonsuz kapat
            self._detail.close(animate=False)
        self._detail = DetailPanel(self, sym)

    def close_detail(self, animate: bool=True) -> None:
        if self._detail is not None:
            self._detail.close(animate=animate)

    def apply_startup(self, value: float) -> None:
        set_startup(bool(value))
        if self.tray_icon:
            try:
                self.tray_icon.update_menu()
            except Exception:
                pass

    # ---------- symbol editor ----------


    def remove_symbol(self, sym: str) -> None:
        if sym in self.cfg["symbols"]:
            self.cfg["symbols"].remove(sym)
            save_config(self.cfg)
            self.last.pop(sym, None)
            self.build_ui()
            self._restore_position()

    # ---------- group editor ----------




    # ---------- alarm editor ----------


    # ---------- portfolio editor ----------


    def _set_portfolio_show_cost(self, value: float) -> None:
        self.cfg["portfolio_show_cost"] = bool(value)
        save_config(self.cfg)
        self.build_ui()
        self._restore_position()



    # ---------- settings ----------


    def _settings_destroyed(self, event: tk.Event, dlg: Any) -> None:
        if event.widget is not dlg:
            return
        self._settings_dlg = None
        self._settings_last_lbl = None
        self._settings_hotkey_lbl = None
        self._settings_status_lbl = None
        self._settings_pending = None

    def _refresh_settings(self) -> None:
        """Tema gibi renkleri değiştiren işlemlerden sonra pencereyi kur."""
        dlg = self._settings_dlg
        if dlg is None:
            return
        try:
            if dlg.winfo_exists():
                dlg.after_idle(lambda: self._rebuild_settings(dlg))
        except tk.TclError:
            pass

    def _rebuild_settings(self, dlg: Any) -> None:
        try:
            if dlg.winfo_exists():
                self._build_settings(dlg, center=False)
        except tk.TclError:
            pass

    def _settings_note(self, text: str, color: str | None = None) -> None:
        self._settings_pending = (text, color or DIM)
        lbl = self._settings_status_lbl
        if lbl is None:
            return
        try:
            if lbl.winfo_exists():
                lbl.config(text=text, fg=color or DIM)
        except tk.TclError:
            pass

    def _sync_settings_time(self) -> None:
        lbl = self._settings_last_lbl
        if lbl is None:
            return
        try:
            if lbl.winfo_exists():
                lbl.config(text=self._rel_time())
        except tk.TclError:
            pass

    def _pick_theme(self, key: str) -> None:
        if key == self.cfg.get("theme"):
            return
        self.set_theme(key)
        self._settings_note("Tema: %s." % THEME_LABEL.get(key, key))

    def _pick_language(self, key: str) -> None:
        if key not in ("tr", "en") or key == self.cfg.get("language"):
            return
        self.cfg["language"] = key
        i18n.set_language(key)
        save_config(self.cfg)
        self.close_detail(animate=False)
        for attr in ("_alarms_dlg", "_groups_dlg", "_portfolio_dlg",
                     "_editor"):
            dlg = getattr(self, attr, None)
            if dlg is not None:
                try:
                    dlg.destroy()
                except tk.TclError:
                    pass
        # Menü etiketleri oluşturulurken çevrildiği için yeniden kur.
        for attr in ("menu", "remove_menu", "sort_menu", "group_menu",
                     "row_menu"):
            old = getattr(self, attr, None)
            if old is not None:
                try:
                    old.destroy()
                except tk.TclError:
                    pass
        self._build_menu()
        self.build_ui()
        self._restore_position()
        self._style_menus()
        if self.tray_icon is not None:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
            self.tray_icon = None
            self._setup_tray()
        self._refresh_settings()
        self._settings_note("Dil: %s" % ("English" if key == "en"
                                         else "Türkçe"))

    def _pick_density(self, key: str) -> None:
        if key == self.cfg.get("density"):
            return
        self.set_density(key)
        self._settings_note("Yoğunluk: %s."
                            % ("Normal" if key == "normal" else "Kompakt"))

    def _pick_always_on_top(self, value: float) -> None:
        self.set_always_on_top(value)
        self._settings_note("Her zaman üstte %s."
                            % ("açık" if value else "kapalı"))

    def _pick_pause_when_closed(self, value: float) -> None:
        self.set_pause_when_closed(value)
        self._settings_note("Piyasa kapalıyken yenileme %s."
                            % ("duruyor" if value else "sürüyor"))

    def _pick_night_pause(self, value: float) -> None:
        self.set_night_pause(value)
        self._settings_note("Gece isteği %s."
                            % ("duruyor" if value else "sürüyor"))

    def _pick_extended_hours(self, value: float) -> None:
        self.set_extended_hours(value)
        self._settings_note("Piyasa öncesi/sonrası veri %s."
                            % ("gösteriliyor" if value else "kapalı"))

    def _pick_close_to_tray(self, value: float) -> None:
        self.set_close_to_tray(value)
        self._settings_note("✕ %s."
                            % ("tepsiye gizler" if value else "uygulamayı "
                               "kapatır"))

    def _pick_startup(self, value: float) -> None:
        self.apply_startup(value)
        actual = startup_enabled()
        if actual != bool(value):
            self._settings_note("Otomatik başlatma değiştirilemedi.", RED)
        else:
            self._settings_note("Otomatik başlatma %s."
                                % ("açık" if actual else "kapalı"))

    def _pick_news_enabled(self, value: float) -> None:
        self.cfg["news_enabled"] = bool(value)
        save_config(self.cfg)
        if self._detail is not None:
            self._detail.apply_news_prefs()
        self._settings_note("Haberler %s."
                            % ("açık" if value else "kapalı"))

    def _pick_news_side(self, value: float) -> None:
        if value not in ("left", "right"):
            return
        self.cfg["news_side"] = value
        save_config(self.cfg)
        if self._detail is not None:
            self._detail.apply_news_prefs()
        self._settings_note("Haber tarafı: %s."
                            % ("Sol" if value == "left" else "Sağ"))

    def _pick_news_company_only(self, value: float) -> None:
        self.cfg["news_company_only"] = bool(value)
        save_config(self.cfg)
        if self._detail is not None:
            self._detail.apply_news_prefs()
        self._settings_note("Yalnız şirket haberleri %s."
                            % ("açık" if value else "kapalı"))

    def _pick_news_density(self, value: float) -> None:
        if value not in ("comfortable", "compact"):
            return
        self.cfg["news_density"] = value
        save_config(self.cfg)
        if self._detail is not None:
            self._detail.apply_news_prefs()
        self._settings_note("Haber yoğunluğu: %s."
                            % ("Kompakt" if value == "compact" else "Rahat"))

    def _pick_heatmap(self, value: float) -> None:
        if bool(value) != bool(self.cfg.get("heatmap_mode")):
            self.toggle_heatmap()
        self._settings_note("Mini heatmap %s."
                            % ("açık" if value else "kapalı"))

    def _pick_macro_strip(self, value: float) -> None:
        if bool(value) != bool(self.cfg.get("macro_strip")):
            self.toggle_macro_strip()
        self._settings_note("Makro şerit %s."
                            % ("açık" if value else "kapalı"))

    def _pick_ticker(self, value: float) -> None:
        if bool(value) != bool(self.cfg.get("ticker_mode")):
            self.toggle_ticker()
        self._settings_note("Ticker modu %s."
                            % ("açık" if value else "kapalı"))

    def _pick_accessibility_large(self, value: float) -> None:
        if bool(value) != bool(self.cfg.get("accessibility_large")):
            self.toggle_accessibility_large()
        self._settings_note("Büyük metin %s."
                            % ("açık" if value else "kapalı"))

    def _pick_refresh_profile(self, value: str) -> None:
        if value not in ("auto", "sakin", "normal", "aktif"):
            return
        self.cfg["refresh_profile"] = value
        save_config(self.cfg)
        self.wake.set()
        labels = {"auto": "Otomatik", "sakin": "Sakin",
                  "normal": "Normal", "aktif": "Aktif"}
        self._settings_note("Yenileme profili: %s · açık piyasa %d dk."
                            % (labels[value], self._refresh_minutes(True)))

    def _pick_dock_snap(self, value: bool) -> None:
        self.cfg["dock_snap"] = bool(value)
        save_config(self.cfg)
        self._settings_note("Kenara yapışma %s."
                            % ("açık" if value else "kapalı"))

    def _pick_reset_position(self) -> None:
        self.reset_position()
        self._settings_note("Konum sıfırlandı.", GREEN)

    def _settings_refresh_now(self) -> None:
        self.refresh_now()
        lbl = self._settings_last_lbl
        if lbl is not None:
            try:
                lbl.config(text="yenileniyor…")
            except tk.TclError:
                pass

    def set_refresh(self, key: str, minutes: int) -> None:
        if key not in ("refresh_open", "refresh_closed"):
            return
        self.cfg[key] = int(minutes)
        save_config(self.cfg)
        self.wake.set()
        self._refresh_settings()
        label = ("Piyasa açıkken" if key == "refresh_open"
                 else "Piyasa kapalıyken")
        self._settings_note("%s yenileme: %d dk." % (label, int(minutes)))

    def reset_position(self) -> None:
        sm = ctypes.windll.user32.GetSystemMetrics
        sw_, sh_ = sm(0), sm(1)
        W, H = self.W, self._row_height()
        self.cfg["x"] = sw_ - W - self.s(24)
        self.cfg["y"] = sh_ - H - self.s(60)
        save_config(self.cfg)
        self._restore_position()

    def _confirm_reset_settings(self) -> None:
        """Sıfırla düğmesi: alarm/grup kaybını önlemek için onay ister."""
        parent = (self._settings_dlg
                  if self._settings_dlg is not None else self.root)
        title = T("Ayarları sıfırla")
        message = T(
            "Görünüm, veri ve davranış ayarları varsayılana döner.\n"
            "Alarmlar ve sembol grupları da silinir.\n"
            "Semboller, portföy ve otomatik başlatma korunur.\n\n"
            "Devam edilsin mi?")
        if messagebox.askyesno(title, message, parent=parent):
            self.reset_settings()

    def reset_settings(self) -> None:
        for key, value in SETTINGS_DEFAULTS.items():
            self.cfg[key] = value
        save_config(self.cfg)
        apply_palette(self.cfg["theme"])
        self.density = self.cfg["density"]
        self._set_density()
        self._apply_opacity(self.cfg["opacity"])
        self.cfg["opacity"] = self.alpha
        try:
            self.root.attributes("-topmost", self.cfg["always_on_top"])
        except tk.TclError:
            pass
        self._style_menus()
        self.build_ui()
        self._restore_position()
        if self._detail is not None:
            self._detail.render()
        self.wake.set()
        self._settings_note("Ayarlar varsayılana döndü.", GREEN)
        self._refresh_settings()

    def _open_data_dir(self) -> None:
        try:
            os.startfile(DATA_DIR)
        except OSError:
            log.exception("ayar klasörü açılamadı")
            self._settings_note("Klasör açılamadı.", RED)



    def export_diagnostics(self) -> None:
        dlg = self._settings_dlg
        parent = dlg if dlg is not None and dlg.winfo_exists() else self.root
        path = filedialog.asksaveasfilename(
            parent=parent, title="Tanılama paketi oluştur",
            defaultextension=".zip",
            initialfile="stockwidget-tanilama-%s.zip"
                        % datetime.date.today().strftime("%Y%m%d"),
            filetypes=[("ZIP", "*.zip")])
        if not path:
            return
        try:
            info = diagnostics_info(self.cfg, self.last,
                                    getattr(self, "history", []))
            info += "api: %s\n" % self._api_usage_text()
            info += "tk: %s\n" % tk.TkVersion
            if self._detail is not None:
                info += "açık detay: %s\n" % self._detail.symbol
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("sistem.txt", info)
                zf.writestr("config-redacted.json", json.dumps(
                    redact_config(self.cfg), indent=2, ensure_ascii=False))
                for src, name in ((LOG_FILE, "sw.log"),
                                  (ALARM_HISTORY_FILE, "alarm-history.json"),
                                  (SNAPSHOT_FILE, "snapshot.json")):
                    if os.path.exists(src):
                        try:
                            with open(src, "r", encoding="utf-8",
                                      errors="replace") as f:
                                text = f.read()[-200000:]
                            zf.writestr(name, text)
                        except OSError:
                            pass
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            log.warning("tanılama paketi yazılamadı: %s", exc)
            messagebox.showwarning("Tanılama", "Paket yazılamadı:\n%s" % exc,
                                   parent=parent)
            return
        log.info("tanılama paketi: %s", path)
        messagebox.showinfo("Tanılama", "Paket kaydedildi:\n%s" % path,
                            parent=parent)


    # ---------- data loop ----------

    def _set_hotkey_hint(self, ok: Any) -> None:
        self.hotkey_ok = ok
        lbl = getattr(self, "_settings_hotkey_lbl", None)
        if lbl is None:
            return
        try:
            lbl.config(text=("Ctrl + Alt + S" if ok else "kaydedilemedi"),
                       fg=FG if ok else RED)
        except tk.TclError:
            pass

    def poll_queue(self) -> None:
        try:
            try:
                while True:
                    event = self.hotkey_queue.get_nowait()
                    if event == "toggle":
                        self.toggle_visibility()
                    elif event == "quit":
                        # --quit: tepsi/başlat menüsünden gelen temiz kapanış
                        self.exit_app()
                        return
                    elif event == "registered":
                        self._set_hotkey_hint(True)
                    elif event == "unavailable":
                        self._set_hotkey_hint(False)
            except queue.Empty:
                pass
            try:
                results, offline = self.queue.get_nowait()
            except queue.Empty:
                results, offline = None, None
            if results is not None:
                self.apply_data(results, offline)
        except Exception:
            # Bir istisna kuyruk döngüsünü kalıcı olarak durdurmasın
            log.exception("poll_queue hatası")
        finally:
            if not self.stop_flag.is_set():
                try:
                    self.root.after(200, self.poll_queue)
                except tk.TclError:
                    pass

    def _phase_for(self, sym: str) -> str | None:
        info = self.last.get(sym) or {}
        profile = exchange_profile(info, sym)
        if profile == "generic" and not info:
            profile = "us"       # ilk veri gelene kadar eski davranış
        if profile == "tr":
            return tr_phase()
        if profile == "crypto":
            return crypto_phase()
        if profile == "us":
            return market_phase()
        return market_state_phase(info.get("market_state"))

    def _market_active(self) -> bool:
        """Herhangi bir sembolün piyasası açık mı? (ABD/BIST/kripto)"""
        symbols = list(self.cfg.get("symbols") or [])
        if not symbols:
            return False
        return any(self._phase_for(sym) is not None for sym in symbols)

    def _market_summary(self) -> tuple[Any, ...]:
        """(herhangi faz, başlık etiketi, ayrıntı satırları) üretir."""
        profiles = {}
        for sym in self._view_symbols or self.cfg.get("symbols") or []:
            info = self.last.get(sym) or {}
            profile = exchange_profile(info, sym)
            if profile == "generic" and not info:
                profile = "us"
            if profile not in profiles:
                profiles[profile] = self._phase_for(sym)
        if not profiles:
            profiles = {"us": market_phase()}
        phases = list(profiles.values())
        if "regular" in phases:
            any_phase = "regular"
        elif any(p in ("pre", "post") for p in phases):
            any_phase = "pre" if "pre" in phases else "post"
        else:
            any_phase = None
        details = ["%s: %s" % (PROFILE_LABEL.get(profile, profile),
                               phase_label(phase, profile))
                   for profile, phase in profiles.items()]
        if len(profiles) == 1:
            profile, phase = next(iter(profiles.items()))
            label = phase_label(phase, profile)
            if (profile == "us" and phase in ("pre", "post")
                    and not self.cfg.get("extended_hours", True)):
                label = ""
        else:
            label = "çoklu"
        return any_phase, label, details

    def _auto_refresh_minutes(self) -> int:
        """Sembol sayısına göre ölçeklenen açık-piyasa aralığı.

        Hedef bütçe yaklaşık günde 480 Yahoo isteği (16 saatlik aktif
        pencere): dakika ~= 2x sembol sayısı, 5'in katına yukarı yuvarlanır.
        Alt sınır 15 dk — otomatik profil hiçbir zaman varsayılan manual
        davranıştan daha sık istek göndermez.
        """
        n = len(self.cfg.get("symbols") or []) or 1
        return min(45, max(15, math.ceil(2 * n / 5.0) * 5))

    def _refresh_minutes(self, is_open: Any) -> int:
        if is_open:
            profile = self.cfg.get("refresh_profile", "normal")
            if profile == "sakin":
                return 30
            if profile == "aktif":
                return 5
            if profile == "auto":
                return self._auto_refresh_minutes()
            # "normal": manual anahtar (varsayılan 15) geçerli kalır.
        key = "refresh_open" if is_open else "refresh_closed"
        default = (INTERVAL_OPEN if is_open else INTERVAL_CLOSED) // 60
        try:
            return max(1, int(self.cfg.get(key, default)))
        except (TypeError, ValueError):
            return default

    def fetch_loop(self) -> None:
        """Veri döngüsü: tek bir hata döngüyü kalıcı olarak durdurmamalı."""
        while not self.stop_flag.is_set():
            try:
                delay = self._fetch_cycle()
            except Exception:
                log.exception("veri döngüsü hatası; yeniden denenecek")
                try:
                    self.queue.put(({}, True))
                except Exception:
                    pass
                self._fetch_fail_streak = getattr(
                    self, "_fetch_fail_streak", 0) + 1
                delay = retry_delay(self._fetch_fail_streak)
            self.wake.wait(delay)
            self.wake.clear()

    def _fetch_cycle(self) -> float:
        """Bir tur veri çeker ve bir sonraki turun gecikmesini döndürür."""
        if not hasattr(self, "_fetch_fail_streak"):
            self._fetch_fail_streak = 0
        extended = self.cfg.get("extended_hours", True)
        is_open = self._market_active()
        night_stop = (self.cfg.get("night_pause", True)
                      and us_quiet_hours())
        if (not is_open and not self._force_refresh
                and (self.cfg.get("pause_when_closed") or night_stop)):
            # Piyasa kapalı/gece: ağ isteği yok, yalnızca açılışı yakalamak
            # için saat kontrol edilir (60 s'de bir, istek üretmez).
            return PAUSE_POLL
        self._force_refresh = False
        symbols = list(self.cfg.get("symbols") or [])
        if not symbols:
            # Boş liste: sadece bekle, çevrimdışı sayma
            self.queue.put(({}, False))
            return self._refresh_minutes(False) * 60
        results, failures, attempted, backoff = self._fetch_symbols(
            symbols, extended)
        error_text = fetch_error_summary(
            getattr(self, "_fetch_error_kinds", {}))
        if results:
            self._fetch_fail_streak = 0
            self._last_success_at = time.time()
            if error_text:
                log.info("fetch: %d/%d başarılı (%s)",
                         len(results), attempted, error_text)
            else:
                log.info("fetch: %d/%d başarılı", len(results), attempted)
        elif attempted:
            self._fetch_fail_streak = getattr(
                self, "_fetch_fail_streak", 0) + 1
            suffix = " (%s)" % error_text if error_text else ""
            log.warning("fetch: %d/%d başarısız%s [üst üste %d]",
                        failures, attempted, suffix,
                        self._fetch_fail_streak)
        if backoff:
            # 429: kalan sembolleri de zorlamak durumu kötüleştirir.
            # Retry-After'ın üstüne küçük jitter: eşzamanlı istemciler
            # aynı saniyede geri dönmesin.
            self.queue.put((results, not results))
            return backoff + random.uniform(3, min(30, backoff * 0.1))
        is_open = self._market_active()
        interval = self._refresh_minutes(is_open) * 60
        offline = bool(attempted) and not results
        if offline:
            interval = retry_delay(self._fetch_fail_streak)
        self.queue.put((results, offline))
        return interval

    def _fallback_quote(self, sym: str, extended: bool) -> QuoteDict | None:
        """Yedek kaynak kapalıysa/başarısızsa None döner."""
        if not getattr(self, "_fallback_enabled", False):
            return None
        try:
            return fetch_fallback_quote(sym, extended)
        except Exception:
            return None

    def _fetch_symbols(self, symbols: Any, extended: bool) -> tuple[dict[str, QuoteDict], int, int, float | None]:
        """Sembolleri sırayla çeker; 429 gelirse kalanları atlar."""
        results = {}
        failures = attempted = 0
        fallback_count = 0
        backoff = None
        kinds = self._fetch_error_kinds = {}
        for i, sym in enumerate(symbols):
            if self.stop_flag.is_set():
                break
            if i and self.stop_flag.wait(0.4):
                break
            attempted += 1
            try:
                results[sym] = fetch_quote(sym, extended)
            except requests.exceptions.HTTPError as exc:
                response = getattr(exc, "response", None)
                status = getattr(response, "status_code", 0)
                if status == 429:
                    failures += 1
                    kind = fetch_error_kind(exc)
                    kinds[kind] = kinds.get(kind, 0) + 1
                    backoff = _retry_after(response)
                    log.warning("429: kalan semboller atlandı (%s sn)", backoff)
                    break
                fallback = self._fallback_quote(sym, extended)
                if fallback:
                    results[sym] = fallback
                    fallback_count += 1
                    log.info("%s: Yahoo HTTP %s, Nasdaq yedeği", sym, status)
                    continue
                failures += 1
                kind = fetch_error_kind(exc)
                kinds[kind] = kinds.get(kind, 0) + 1
                log.warning("%s: HTTP %s", sym, status)
            except Exception as exc:
                fallback = self._fallback_quote(sym, extended)
                if fallback:
                    results[sym] = fallback
                    fallback_count += 1
                    log.info("%s: Yahoo hatası, Nasdaq yedeği", sym)
                    continue
                failures += 1
                kind = fetch_error_kind(exc)
                kinds[kind] = kinds.get(kind, 0) + 1
                log.warning("%s: %s", sym, exc)
        if fallback_count:
            log.info("fetch: %d/%d Nasdaq yedeğinden", fallback_count, attempted)
        return results, failures, attempted, backoff

    # ---------- güncelleme ----------

    @staticmethod
    def _newer_release(info: dict[str, Any]) -> bool:
        """Yanıttaki sürüm çalışan sürümden yeniyse True."""
        if not isinstance(info, dict):
            return False
        latest = parse_version(info.get("version") or "")
        current = parse_version(APP_VERSION)
        if not latest or not current:
            return False
        return latest > current

    def _periodic_update_check(self) -> None:
        """Açılışta ve uygulama açık kaldıkça 24 saatte bir güncelleme denetler."""
        if self.stop_flag.is_set():
            return
        self.check_updates(silent=True)
        try:
            self.root.after(UPDATE_TTL * 1000, self._periodic_update_check)
        except tk.TclError:
            pass

    def check_updates(self, silent: Any=False) -> None:
        """GitHub'daki son sürümü denetler; önbellek sayesinde günde 1 istek."""
        if self._update_busy or self.stop_flag.is_set():
            return
        self._update_busy = True
        threading.Thread(target=self._update_worker,
                         args=(bool(silent),), daemon=True).start()

    def _update_worker(self, silent: Any) -> None:
        info = read_update_cache()
        try:
            fresh = (silent and time.time() - float(info.get("ts") or 0)
                     < UPDATE_TTL)
        except (AttributeError, TypeError, ValueError):
            fresh = False
        if not fresh:
            fetched = check_latest_release()
            if fetched:
                write_update_cache(fetched)
                info = fetched
            else:
                info = None
        try:
            # Tk yalnızca ana thread'de kullanılır (bkz. AGENT.md).
            self.root.after(0, lambda: self._update_done(info, silent))
        except (tk.TclError, RuntimeError):
            self._update_busy = False

    def _update_done(self, info: dict[str, Any], silent: Any) -> None:
        self._update_busy = False
        if self._newer_release(info):
            log.info("yeni sürüm bulundu: %s", info["version"])
            self._available_update = dict(info)
            self._set_update_hint(info)
            self._render_update_badge()
            if silent:
                self._notify_update(info)
            elif isinstance(getattr(self, "root", None), tk.Misc):
                self.open_update_dialog(info)
            else:
                msg = ("StockWidget %s hazır (bu sürüm %s).\n\n"
                       "İndirme sayfası açılsın mı?"
                       % (info["version"], APP_VERSION))
                if messagebox.askyesno("Güncelleme", msg,
                                       parent=self.root):
                    self._open_available_update(info)
            return
        if info is not None:
            self._available_update = None
            self._render_update_badge()
        if silent:
            return
        if info is None:
            messagebox.showwarning(
                "Güncelleme",
                "Güncelleme bilgisi alınamadı.\nİnternet bağlantınızı "
                "denetleyip yeniden deneyin.", parent=self.root)
        else:
            messagebox.showinfo("Güncelleme",
                                "En son sürümü kullanıyorsunuz (%s)."
                                % APP_VERSION, parent=self.root)

    def _open_available_update(self, info: dict[str, Any] | None = None) -> None:
        """Yeni sürüm indirme sayfasını güvenli https URL ile tarayıcıda açar."""
        data = info if isinstance(info, dict) else getattr(self, "_available_update", None)
        url = (data or {}).get("url")
        if not (isinstance(url, str) and url.startswith("https://")):
            url = RELEASES_URL
        webbrowser.open(url)

    def open_update_dialog(
        self, info: dict[str, Any] | None = None
    ) -> tk.Toplevel | None:
        """Yeni sürüm için SHA-256 doğrulamalı tek tıkla güncelleme penceresi."""
        data = info if isinstance(info, dict) else getattr(self, "_available_update", None)
        if not isinstance(data, dict) or not data.get("version"):
            self._open_available_update(data)
            return None
        existing = getattr(self, "_update_dlg", None)
        if existing is not None and existing.winfo_exists():
            existing.deiconify()
            existing.lift()
            existing.focus_set()
            return existing

        ver = str(data["version"]).strip()
        mode = _updater.detect_install_mode()
        s = self.s
        dlg = tk.Toplevel(self.root)
        self._update_dlg = dlg
        dlg.configure(bg=CARD)
        dlg.attributes("-topmost", True)
        dlg.title("Güncelleme · v%s" % ver)
        dlg.resizable(False, False)
        try:
            dlg.iconbitmap(ICON_FILE)
        except tk.TclError:
            pass
        dark_title_bar(dlg)
        dlg.bind("<Escape>", lambda _ev: dlg.destroy())
        dlg.bind(
            "<Destroy>",
            lambda ev: setattr(self, "_update_dlg", None) if ev.widget is dlg else None,
        )

        dialog_header(
            dlg,
            "Yeni sürüm hazır",
            pad=s(16),
            subtitle="Mevcut sürüm: v%s → Yeni sürüm: v%s" % (APP_VERSION, ver),
            badge="v%s" % ver,
        )

        card = modern_card(dlg)
        card.pack(fill="x", padx=s(16), pady=(0, s(10)))
        if mode == "setup":
            mode_note = (
                "Kurulum paketi indirilecek, SHA-256 ile doğrulanacak ve "
                "uygulama kapatılıp sessizce güncellenecektir."
            )
        elif mode == "onefile":
            mode_note = (
                "Yeni tek dosya StockWidget.exe indirilecek, SHA-256 ile "
                "doğrulanacak, mevcut dosyanın yerine yazılıp yeniden başlatılacaktır."
            )
        elif mode == "scoop":
            mode_note = (
                "Scoop kurulumu algılandı. Terminalden 'scoop update stockwidget' "
                "komutuyla güncelleyebilir ya da GitHub sayfasını açabilirsin."
            )
        else:
            mode_note = (
                "Kaynak koddan çalıştırılıyor; yerinde exe güncellemesi yerine "
                "GitHub Releases sayfasını açabilirsin."
            )

        tk.Label(
            card,
            text=mode_note,
            bg=RAISED,
            fg=MUTED,
            font=("Segoe UI", 8),
            justify="left",
            wraplength=s(320),
            anchor="w",
        ).pack(fill="x", padx=s(10), pady=(s(8), s(6)))

        # İlerleme çubuğu
        bar_w = s(320)
        bar_h = s(6)
        pbar = tk.Canvas(
            card, width=bar_w, height=bar_h, bg=RAISED, highlightthickness=0, bd=0
        )
        pbar.pack(fill="x", padx=s(10), pady=(0, s(4)))
        round_rect(pbar, 0, 0, bar_w, bar_h, s(3), fill=TRACK)

        status_lbl = tk.Label(
            card,
            text="Hazır · SHA-256 doğrulaması zorunludur.",
            bg=RAISED,
            fg=DIM,
            font=("Segoe UI", 7),
            anchor="w",
        )
        status_lbl.pack(fill="x", padx=s(10), pady=(0, s(8)))

        btn_row = tk.Frame(dlg, bg=CARD)
        btn_row.pack(fill="x", padx=s(16), pady=(0, s(14)))
        can_auto = mode in ("setup", "onefile")
        busy = {"on": False}

        def set_progress(frac: float, text: str, fg_col: str | None = None) -> None:
            if not dlg.winfo_exists():
                return
            pbar.delete("fill")
            fw = max(0.0, min(1.0, frac)) * bar_w
            if fw >= s(4):
                round_rect(pbar, 0, 0, fw, bar_h, s(3), fill=ACCENT, tags=("fill",))
            status_lbl.config(text=text, fg=fg_col or MUTED)

        def start_download() -> None:
            if busy["on"] or not can_auto:
                return
            busy["on"] = True
            install_btn.config(state="disabled", text="İndiriliyor…")
            set_progress(0.05, "SHA256SUMS.txt alınıyor ve indirme başlıyor…")

            def _progress(done: int, total: int) -> None:
                if total > 0:
                    frac = done / float(total)
                    mb_d = done / 1048576.0
                    mb_t = total / 1048576.0
                    txt = "İndiriliyor… %.1f / %.1f MB (%%%d)" % (
                        mb_d, mb_t, int(round(frac * 100))
                    )
                else:
                    frac = 0.5
                    txt = "İndiriliyor… %.1f MB" % (done / 1048576.0)
                try:
                    self.root.after(0, partial(set_progress, frac, txt))
                except (tk.TclError, RuntimeError):
                    pass

            def _worker() -> None:
                try:
                    path = _updater.download_verified_release(
                        ver, mode, progress_cb=_progress
                    )
                except Exception as exc:
                    err = str(exc)

                    def _fail() -> None:
                        busy["on"] = False
                        if dlg.winfo_exists():
                            install_btn.config(state="normal", text="Tekrar dene")
                            set_progress(0.0, "Hata: %s" % err, RED)

                    try:
                        self.root.after(0, _fail)
                    except (tk.TclError, RuntimeError):
                        pass
                    return

                def _apply() -> None:
                    set_progress(1.0, "SHA-256 doğrulandı. Güncelleme başlatılıyor…", GREEN)
                    try:
                        if mode == "setup":
                            _updater.launch_installer_update(path)
                        else:
                            _updater.launch_onefile_replace(path)
                    except Exception as exc:
                        busy["on"] = False
                        install_btn.config(state="normal", text="Tekrar dene")
                        set_progress(0.0, "Başlatılamadı: %s" % exc, RED)
                        return
                    self.root.after(250, self.exit_app)

                try:
                    self.root.after(0, _apply)
                except (tk.TclError, RuntimeError):
                    pass

            threading.Thread(target=_worker, daemon=True).start()

        install_btn = modern_button(
            btn_row,
            text="İndir ve Güncelle",
            bg=ACCENT if can_auto else BTN,
            fg="#ffffff" if can_auto else DIM,
            font=("Segoe UI", 8, "bold"),
            padx=s(12),
            pady=s(4),
            state="normal" if can_auto else "disabled",
            command=start_download,
        )
        install_btn.pack(side="left")

        modern_button(
            btn_row,
            text="GitHub'da aç",
            bg=BTN,
            fg=FG,
            font=("Segoe UI", 8),
            padx=s(10),
            pady=s(4),
            command=lambda: self._open_available_update(data),
        ).pack(side="left", padx=(s(6), 0))

        modern_button(
            btn_row,
            text="Kapat",
            bg=BTN,
            fg=MUTED,
            font=("Segoe UI", 8),
            padx=s(10),
            pady=s(4),
            command=dlg.destroy,
        ).pack(side="right")

        dlg.update_idletasks()
        w = max(s(360), dlg.winfo_reqwidth())
        h = dlg.winfo_reqheight()
        sm = ctypes.windll.user32.GetSystemMetrics
        dlg.geometry("%dx%d+%d+%d" % (w, h, sm(0) // 2 - w // 2, sm(1) // 2 - h // 2))
        return dlg

    def _render_update_badge(self) -> None:
        """Yeni sürüm varsa alt çubukta sessiz, tıklanabilir ↑ vX.Y.Z rozeti çizer."""
        c = getattr(self, "canvas", None)
        if c is None:
            return
        try:
            c.delete("upd_badge")
        except tk.TclError:
            return
        info = getattr(self, "_available_update", None)
        if not info or self.cfg.get("ticker_mode"):
            return
        ver = str(info.get("version") or "").strip()
        foot_y = getattr(self, "_foot_y", 0.0)
        if not ver or foot_y <= 0:
            return
        try:
            c.create_text(
                self.W / 2.0,
                foot_y,
                text="↑ v%s" % ver,
                anchor="center",
                fill=ACCENT,
                font=("Segoe UI", 7, "bold"),
                tags=("upd_badge",),
            )
        except tk.TclError:
            pass

    def _set_update_hint(self, info: dict[str, Any]) -> None:
        """Menüdeki güncelleme satırını yeni sürüme işaretle."""
        idx = getattr(self, "_menu_update_index", None)
        if idx is None:
            return
        try:
            self.menu.entryconfig(idx, label="Yeni sürüm: %s" % info["version"])
        except (tk.TclError, TypeError):
            pass

    def _notify_update(self, info: dict[str, Any]) -> None:
        """Aynı sürüm için her açılışta değil, yalnızca bir kez tepsi uyarısı."""
        if info.get("notified") == info["version"]:
            return
        icon = self.tray_icon
        if not icon:
            return
        try:
            icon.notify("StockWidget %s hazır. Menüden indirebilirsiniz."
                        % info["version"], APP_NAME)
        except Exception:
            return
        info["notified"] = info["version"]
        write_update_cache(info)

    # ---------- tray ----------

    @staticmethod
    def _patch_tray_message_filter() -> None:
        """Frozen exe'de pystray'in mesaj filtresi çağrısı WinError 5 veriyor.

        ChangeWindowMessageFilterEx yalnızca explorer yeniden başladığında
        simgenin geri gelmesini sağlar; başarısız olursa tepsi simgesi yine
        çalışır (Shell_NotifyIcon etkilenmez). Bu yüzden hatayı yutuyoruz.
        """
        try:
            from pystray._util import win32 as pystray_win32
        except ImportError:
            return
        original = pystray_win32.ChangeWindowMessageFilterEx
        state = {"warned": False}

        def tolerant(*args: Any, **kwargs: Any) -> Any:
            try:
                return original(*args, **kwargs)
            except OSError:
                if not state["warned"]:
                    state["warned"] = True
                    log.info("tepsi mesaj filtresi uygulanamadı (önemsiz)")
                return 0

        pystray_win32.ChangeWindowMessageFilterEx = tolerant

    def _tray_image(self) -> Any:
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([2, 2, 62, 62], radius=14, fill=(20, 22, 27, 255))
        for x, top, bot, col in ((16, 26, 46, (61, 220, 132, 255)),
                                 (30, 18, 40, (61, 220, 132, 255)),
                                 (44, 22, 48, (255, 90, 95, 255))):
            d.line([x, top - 5, x, bot + 5], fill=col, width=2)
            d.rounded_rectangle([x - 4, top, x + 4, bot], radius=2, fill=col)
        return img

    def _create_tray_icon(self) -> Any:
        # pystray menü callback'leri tray thread'inde çalışır; Tk'ye dokunmamaları
        # için hepsi root.after ile ana thread'e taşınır (bkz. AGENT.md "Tk tek thread").
        menu = pystray.Menu(
            pystray.MenuItem(
                T("Göster / Gizle"),
                lambda *a: self.root.after(0, self.toggle_visibility),
                default=True),
            pystray.MenuItem(T("Yenile"), lambda *a: self.refresh_now()),
            pystray.MenuItem(
                T("Ayarlar…"),
                lambda *a: self.root.after(0, self.open_settings_editor)),
            pystray.MenuItem(
                T("Semboller…"),
                lambda *a: self.root.after(0, self.open_symbol_editor)),
            pystray.MenuItem(
                T("Alarmlar…"),
                lambda *a: self.root.after(0, self.open_alarm_editor)),
            pystray.MenuItem(
                T("Portföy…"),
                lambda *a: self.root.after(0, self.open_portfolio_editor)),
            pystray.MenuItem(
                T("Gruplar…"),
                lambda *a: self.root.after(0, self.open_group_editor)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                T("Odak modu"),
                lambda *a: self.root.after(0, self.toggle_focus),
                checked=lambda item: bool(self.cfg.get("focus_mode"))),
            pystray.MenuItem(
                T("Önceki sembol"),
                lambda *a: self.root.after(0, lambda: self._focus_step(-1))),
            pystray.MenuItem(
                T("Sonraki sembol"),
                lambda *a: self.root.after(0, lambda: self._focus_step(1))),
            pystray.MenuItem(
                T("Alarmları 1 saat sustur"),
                lambda *a: self.root.after(0, lambda: self.mute_alarms(60))),
            pystray.MenuItem(
                T("Alarm susturmayı kaldır"),
                lambda *a: self.root.after(0, self.unmute_alarms)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                T("Windows'ta otomatik başlat"),
                lambda *a: self.root.after(0, self._tray_toggle_startup),
                checked=lambda item: startup_enabled()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(T("Çıkış"),
                             lambda *a: self.root.after(0, self.exit_app)),
        )
        return pystray.Icon("StockWidget", self._tray_image(),
                            "%s %s" % (APP_NAME, APP_VERSION), menu)

    def _tray_toggle_startup(self) -> None:
        set_startup(not startup_enabled())
        if self.tray_icon:
            try:
                self.tray_icon.update_menu()
            except Exception:
                pass
        self._refresh_settings()

    def _setup_tray(self) -> None:
        if os.environ.get("SW_DISABLE_TRAY"):
            return
        if not (TRAY_AVAILABLE and PIL_AVAILABLE):
            return
        self._patch_tray_message_filter()
        self.tray_icon = self._create_tray_icon()
        threading.Thread(target=self._tray_run, daemon=True).start()
        self.root.after(1500, self._log_tray_state)

    def _log_tray_state(self) -> None:
        """Tanı: tepsi simgesi bildirim alanına eklendi mi?"""
        if not self.tray_icon:
            return
        try:
            visible = bool(self.tray_icon.visible)
        except Exception:
            visible = False
        log.info("tepsi simgesi: %s", "hazır" if visible else "görünür değil")

    def _tray_run(self) -> None:
        # Tepsi simgesi bazı oturumlarda (uzak masaüstü/servis) engellenebilir;
        # bu durumda widget penceresi çalışmaya devam etmeli.
        if self.tray_icon is None:
            return
        try:
            self.tray_icon.run()
        except Exception:
            self._tray_ok = False
            log.exception("tepsi simgesi başlatılamadı")

    def toggle_visibility(self, icon: Any=None, item: Any=None) -> None:
        if self.root.winfo_viewable():
            self.hide_window()
        else:
            self.show_window()

    def show_window(self) -> None:
        """Kartı kısa bir solmayla göster."""
        self._fade_gen = getattr(self, "_fade_gen", 0) + 1
        gen = self._fade_gen
        self.root.deiconify()
        self.root.lift()
        root = self.root
        if not anim_enabled():
            root.attributes("-alpha", self.alpha)
            return
        root.attributes("-alpha", 0.0)
        fade(root, 0.0, self.alpha, ANIM_MS,
             done=lambda: self._end_fade(gen),
             alive=lambda: gen == self._fade_gen)

    def _end_fade(self, gen: Any) -> None:
        if gen != getattr(self, "_fade_gen", 0):
            return
        try:
            self.root.attributes("-alpha", self.alpha)
        except tk.TclError:
            pass

    def hide_window(self) -> None:
        self.close_detail(animate=False)
        self._hide_market_tip()
        # Ana pencere gizlenirken açık pencereler tek başına kalmasın
        for attr in ("_settings_dlg", "_portfolio_dlg", "_editor",
                     "_alarms_dlg", "_groups_dlg"):
            dlg = getattr(self, attr, None)
            if dlg is None:
                continue
            try:
                dlg.destroy()
            except tk.TclError:
                pass
        if not anim_enabled() or not self.root.winfo_viewable():
            self.root.withdraw()
            return
        self._fade_gen = getattr(self, "_fade_gen", 0) + 1
        gen = self._fade_gen
        fade(self.root, self.alpha, 0.0, ANIM_CLOSE_MS,
             done=lambda: self._finish_hide(gen),
             alive=lambda: gen == self._fade_gen)

    def _finish_hide(self, gen: Any) -> None:
        if gen != getattr(self, "_fade_gen", 0):
            return
        try:
            self.root.attributes("-alpha", self.alpha)
            self.root.withdraw()
        except tk.TclError:
            pass

    def close_window(self) -> None:
        """✕ / Alt+F4: tercihe göre tepsiye gizle ya da tamamen çık."""
        can_restore = bool(self._tray_ok or self.hotkey_ok is True)
        if self.cfg.get("close_to_tray", True) and can_restore:
            self.hide_window()
        else:
            self.exit_app()

    # ---------- lifecycle ----------

    def exit_app(self) -> None:
        log.info("çıkış")
        self.cfg["x"] = self.root.winfo_x()
        self.cfg["y"] = self.root.winfo_y()
        save_config(self.cfg)
        self.close_detail(animate=False)
        self.stop_flag.set()
        self.wake.set()
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        cancel_after_events(self.root)
        release_tk_variables(self)
        try:
            self.root.destroy()
        except tk.TclError:
            pass




def main() -> None:
    setup_logging()
    if "--version" in sys.argv:
        try:
            print("%s %s" % (APP_NAME, APP_VERSION))
        except Exception:
            pass
        return
    if "--paths" in sys.argv:
        # Destek/hata ayıklama: hangi ayar ve log dosyası kullanılıyor?
        try:
            print(CONFIG_FILE)
            print(LOG_FILE)
        except Exception:
            pass
        return
    if "--quit" in sys.argv:
        # Kurulum/kaldırma ve kısayol: çalışan kopyayı kapat. Kopya yoksa
        # uygulamayı başlatmadan sessizce çık.
        request_quit()
        return
    mutex = acquire_single_instance()
    if mutex is None:
        # Kurulu sürümde masaüstü kısayolu --toggle ile gelir.
        if "--toggle" in sys.argv:
            request_toggle()
        else:
            log.info("ikinci kopya, çıkılıyor")
        return
    migrate_legacy_config()
    cleanup_stale_mei()
    log.info("başladı (pid %s)", os.getpid())
    toggle_event = create_signal_event(TOGGLE_EVENT)
    quit_event = create_signal_event(QUIT_EVENT)
    app = StockWidget()
    if toggle_event or quit_event:
        threading.Thread(
            target=signal_watch_loop,
            args=([(toggle_event, "toggle"), (quit_event, "quit")],
                  app.hotkey_queue, app.stop_flag),
            daemon=True).start()
    app.root.mainloop()


if __name__ == "__main__":
    main()
