"""Detay paneli: grafik, hover, zaman dilimleri, haber rayi, karşılaştırma.

`stock_widget.py`'den ayrılan UI sınıfı. Renkler ve paylaşılan yardımcılar
çağrı anında `_swm()` üzerinden ana modülden okunur — tema değişimi
`apply_palette` ile ana modül globallerini güncellediği için bu zorunludur.
Saf bağımlılıklar (chart_math, news, formatting…) doğrudan import edilir.
"""

import bisect
import ctypes
import datetime
import logging
import math
import queue
import sys
import threading
import time
import tkinter as tk
import webbrowser
from typing import Any, cast

import widget_features
from chart_math import (
    benchmark_symbol,
    chart_price_at,
    downsample_ohlc_with_times,
    sma,
    zoom_bounds,
)
from data_parse import _to_float
from formatting import fmt_money, fmt_volume
from market_calendar import exchange_profile
from market_time import SESSION_LABEL
from news import (
    feed_is_fresh,
    manual_refresh_allowed,
)
from portfolio_logic import previous_close_value, reference_close
import fundamentals_ui
import detail_news_ui


try:
    from PIL import ImageTk

    PIL_AVAILABLE = True
except ImportError:
    ImageTk = None  # type: ignore[assignment]
    PIL_AVAILABLE = False

log = logging.getLogger("stockwidget")  # ana modülle aynı logger nesnesi


def _swm() -> Any:
    """Ana modül nesnesi — script modunda __main__ ile aynıdır.

    stock_widget.py başlangıcında sys.modules['stock_widget'] kendine
    bağlanır; donmuş ve kaynak modda aynı nesne döner.
    """
    mod = sys.modules.get("stock_widget")
    if mod is None:
        mod = sys.modules.get("__main__")
    return mod


class DetailPanel:
    WIDTH = 300
    HEIGHT = 424

    def __init__(self, app: Any, symbol: str) -> None:
        self.app = app
        self.symbol = symbol
        self.s = app.s
        self._closed = False
        self.tf = "1D"
        self.series: dict[str, Any] = {}
        self.series_ts: dict[str, Any] = {}
        self.errors: set[str] = set()
        self.loading: str | None = None
        self.mode = "line"
        self._res: queue.Queue[tuple[Any, Any]] = queue.Queue()
        self._chart_photo: Any = None

        self.win = tk.Toplevel(app.root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", getattr(app, "alpha", 0.97))
        self._native_dwm = _swm().apply_borderless_dwm(
            self.win, border_color=_swm().DIVIDER
        )
        self._win10_rgn = sys.platform == "win32" and not self._native_dwm
        bg_key = _swm().CARD if (self._native_dwm or self._win10_rgn) else _swm().KEY
        self.win.configure(bg=bg_key)
        if not self._native_dwm and not self._win10_rgn:
            try:
                self.win.attributes("-transparentcolor", _swm().KEY)
            except tk.TclError:
                pass

        self.canvas = tk.Canvas(self.win, bg=bg_key, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.tag_bind(
            "dclose",
            "<Enter>",
            lambda e: self.canvas.itemconfig("dclose", fill=_swm().RED),
        )
        self.canvas.tag_bind(
            "dclose",
            "<Leave>",
            lambda e: self.canvas.itemconfig("dclose", fill=_swm().DIM),
        )
        self.canvas.tag_bind(
            "dclose", "<Button-1>", lambda e: self.win.after(10, self.close)
        )
        for tf in _swm().TF_TABS:
            txt_tag, hit_tag = "tf_" + tf, "tfb_" + tf

            def select_tab(_event: tk.Event, t: str = tf) -> None:
                self.win.after(0, self.set_tf, t)

            def enter_tab(_event: tk.Event, t: str = tf) -> None:
                self._tab_hover(t, True)

            def leave_tab(_event: tk.Event, t: str = tf) -> None:
                self._tab_hover(t, False)

            for tag in (txt_tag, hit_tag):
                self.canvas.tag_bind(tag, "<Button-1>", select_tab)
            self.canvas.tag_bind(txt_tag, "<Enter>", enter_tab)
            self.canvas.tag_bind(txt_tag, "<Leave>", leave_tab)
        self.canvas.tag_bind(
            "modebtn", "<Button-1>", lambda e: self.win.after(0, self.toggle_mode)
        )
        self.canvas.tag_bind(
            "corr_open",
            "<Button-1>",
            lambda e: self.win.after(0, self.app.open_correlation_matrix),
        )
        self.canvas.bind("<Button-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Double-Button-1>", self._on_double_click)
        self.canvas.bind("<Button-3>", self._on_chart_right_click)
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", self._on_leave)
        # Esc ile paneli kapat: hem panelde hem ana kartta çalışsın
        self.win.bind("<Escape>", self._on_escape)
        self._esc_id = app.root.bind("<Escape>", self._on_escape, add="+")
        self._dx = 0
        self._dy = 0
        self._plot: dict[str, Any] | None = None
        self._chart_menu: tk.Menu | None = None
        self._alarm_dialog: tk.Toplevel | None = None
        self._fund_dialog: tk.Toplevel | None = None
        self._fund_rows: dict[str, Any] = {}
        self._hover_idx: int | None = None
        self._hov_items: dict[str, int] = {}
        self._hov_mode: str = ""
        self._cursor_is_crosshair: bool = False
        self._tab_geo: list[tuple[Any, ...]] = []
        self._tab_y = (0.0, 0.0)
        self.zoom: dict[str, Any] = {}
        self._drag_mode: str | None = None
        self._zoom_sel: Any = None
        self.compare_var = tk.BooleanVar(self.win, value=False)
        self.compare_sym_var = tk.StringVar(self.win, value="")
        self.log_var = tk.BooleanVar(self.win, value=bool(app.cfg.get("chart_log", False)))
        self.sma_var = tk.BooleanVar(self.win, value=bool(app.cfg.get("chart_sma", False)))
        self.vwap_var = tk.BooleanVar(self.win, value=bool(app.cfg.get("chart_vwap", False)))
        self.session_bands_var = tk.BooleanVar(
            self.win, value=bool(app.cfg.get("chart_session_bands", False))
        )
        self.osc_rsi_var = tk.BooleanVar(
            self.win, value=bool(app.cfg.get("chart_osc_rsi", False))
        )
        self.osc_macd_var = tk.BooleanVar(
            self.win, value=bool(app.cfg.get("chart_osc_macd", False))
        )
        self._ody = 0.0
        self.bench: dict[str, Any] = {}
        self.bench_ts: dict[str, Any] = {}
        self.bench_loading: str | None = None
        self._slide_gen = 0
        self._target_alpha = getattr(app, "alpha", 0.97)
        self._base_xy: tuple[int, int] | None = None

        self.has_news = bool(app.cfg.get("news_enabled", True))
        self.news_side = (
            app.cfg.get("news_side")
            if app.cfg.get("news_side") in ("left", "right")
            else "right"
        )
        self.news_company_only = bool(app.cfg.get("news_company_only", False))
        self.news_density = (
            app.cfg.get("news_density")
            if app.cfg.get("news_density") in ("comfortable", "compact")
            else "comfortable"
        )
        self.news_collapsed = False
        self._apply_news_size()
        self.news_items: list[Any] = []
        self.news_source = ""
        self.news_ts = 0.0
        self.news_loading = False
        self.news_error = False
        self._news_thread: threading.Thread | None = None
        self._news_gen = 0
        self._poll_after: str | None = None
        self._news_after: str | None = None
        self.canvas.tag_bind(
            "newsrefresh", "<Button-1>", lambda e: self._refresh_news(manual=True)
        )
        self.canvas.tag_bind(
            "newsretry", "<Button-1>", lambda e: self._refresh_news(manual=True)
        )
        self.canvas.tag_bind(
            "newscollapse", "<Button-1>", lambda e: self._toggle_news_collapsed()
        )
        self.canvas.tag_bind(
            "newsopen", "<Button-1>", lambda e: self._toggle_news_collapsed()
        )

        self.reposition()
        self.render()
        self._poll_after = app.root.after(150, self._poll_results)
        if self.has_news:
            self._news_after = app.root.after(120, self._news_on_open)
        self._animate_open()

        # ---------- animations ----------

    def _animate_open(self) -> None:
        """Panel kısa bir kayma + solma ile açılır."""
        if not _swm().anim_enabled() or self._base_xy is None:
            return
        bx, by = self._base_xy
        slide = self.s(_swm().ANIM_SLIDE)
        try:
            self.win.attributes("-alpha", 0.0)
        except tk.TclError:
            return

        def apply(p: Any) -> None:
            self.win.attributes("-alpha", self._target_alpha * p)
            self.win.geometry("+%d+%d" % (bx, int(round(by + slide * (1 - p)))))

        def finish() -> None:
            try:
                self.win.geometry("+%d+%d" % (bx, by))
                self.win.attributes("-alpha", self._target_alpha)
            except tk.TclError:
                pass

        _swm().run_anim(
            self.win, _swm().ANIM_MS, apply, done=finish, alive=lambda: not self._closed
        )

        # ---------- timeframe ----------

    def set_tf(self, tf: str) -> None:
        if self._closed:
            return
        old = self.tf
        stale = tf in self.series and self._series_stale(tf)
        if tf == self.tf:
            # Aynı sekme: taze ya da yükleniyorsa yapacak bir şey yok;
            # bayatladıysa aşağıda tazelenir.
            if tf == "1D" or (tf in self.series and not stale) or self.loading == tf:
                return
        self.tf = tf
        self.errors.discard(tf)
        if tf != "1D" and (tf not in self.series or stale):
            self.loading = tf
            threading.Thread(target=self._fetch_series, args=(tf,), daemon=True).start()
        self.render()
        self._animate_pill(old)

    def _series_stale(self, tf: str) -> bool:
        """Önbellekteki seri TTL'i geçtiyse tazelenmeli."""
        ts = self.series_ts.get(tf)
        return ts is None or time.time() - ts > _swm().TF_TTL.get(tf, 0)

    def _animate_pill(self, old_tf: Any) -> None:
        """Etkin sekme vurgusu eski sekmeden yenisine kayar."""
        if old_tf == self.tf or not _swm().anim_enabled() or not self._tab_geo:
            return
        try:
            old_i = _swm().TF_TABS.index(old_tf)
            new_i = _swm().TF_TABS.index(self.tf)
        except ValueError:
            return
        pill = self.canvas.find_withtag("tabpill")
        if not pill:
            return
        ox1, ox2 = self._tab_geo[old_i]
        nx1, nx2 = self._tab_geo[new_i]
        y1, y2 = self._tab_y

        def apply(p: Any) -> None:
            self.canvas.coords(
                pill[0], ox1 + (nx1 - ox1) * p, y1, ox2 + (nx2 - ox2) * p, y2
            )

        _swm().run_anim(self.win, _swm().ANIM_MS, apply, alive=lambda: not self._closed)

    def _fetch_series(self, tf: str) -> None:
        try:
            data = _swm().fetch_series(self.symbol, tf)
        except Exception:
            data = None
        try:
            self._res.put((tf, data))
        except Exception:
            pass

    def _handle_result(self, tf: Any, data: Any) -> None:
        """Tek bir iş parçacığı sonucunu işler; hata döngüyü öldürmez."""
        if isinstance(tf, tuple) and len(tf) == 2 and tf[0] == "news":
            if tf[1] != getattr(self, "_news_gen", 0):
                return  # tercih değişiminden önce başlayan bayat sonuç
            tf = "news"
        if tf == "news":
            self.news_loading = False
            if isinstance(data, dict) and data.get("items"):
                self.news_items = list(data["items"])
                self.news_source = data.get("source") or ""
                self.news_ts = time.time()
                self.news_error = False
                _swm().news_cache_put(
                    self.symbol,
                    self.app.cfg.get("language", "tr"),
                    self._news_profile(),
                    data,
                    company_only=self.news_company_only,
                    now=self.news_ts,
                )
            elif isinstance(data, dict):
                # Geçerli ama boş sonuç: "haber yok" durumu
                self.news_items = []
                self.news_error = False
            else:
                # İstek hatası (None/bozuk): eski veriyi koru, hata göster
                self.news_error = True
            self.render()
            return
        if tf == "fundamentals":
            self._fill_fundamentals(data)
            return
        if isinstance(tf, str) and tf.startswith("bench:"):
            key = tf.split(":", 1)[1]
            if self.bench_loading == key:
                self.bench_loading = None
            if data:
                self.bench[key] = data
                self.bench_ts[key] = time.time()
            cur = "%s:%s" % (self._compare_target(), self.tf)
            if cur == key:
                self.render()
            return
        if self.loading == tf:
            self.loading = None
        if isinstance(data, dict) and data.get("closes"):
            self.series[tf] = data
            self.series_ts[tf] = time.time()
            self.errors.discard(tf)
        else:
            self.errors.add(tf)
        if self.tf == tf:
            self.render()

    def _poll_results(self) -> None:
        if self._closed:
            return
        try:
            while True:
                tf, data = self._res.get_nowait()
                try:
                    self._handle_result(tf, data)
                except Exception:
                    log.exception("sonuç işlenemedi: %r", tf)
        except queue.Empty:
            pass
        if self._closed:
            return
        try:
            self._poll_after = self.app.root.after(200, self._poll_results)
        except tk.TclError:
            pass

        # ---------- news rail ----------

    def _news_profile(self) -> str:
        info = self.app.last.get(self.symbol) or {}
        return exchange_profile(info, self.symbol)

    def _show_news(self) -> bool:
        return bool(
            getattr(self, "has_news", False)
            and not getattr(self, "news_collapsed", False)
        )

    def _osc_count(self) -> int:
        n = 0
        for var in (getattr(self, "osc_rsi_var", None), getattr(self, "osc_macd_var", None)):
            try:
                if var is not None and var.get():
                    n += 1
            except tk.TclError:
                pass
        return n

    def _apply_news_size(self) -> None:
        show = self._show_news()
        self.WIDTH = 640 if show else 300
        self.HEIGHT = (446 if show else 424) + 32 * self._osc_count()

    def _save_chart_prefs(self) -> None:
        """Grafik katmanı tercihlerini kalıcı olarak kaydeder (ilk kurulum kapalı)."""
        cfg = getattr(self.app, "cfg", None)
        if not isinstance(cfg, dict):
            return
        mapping = (
            ("chart_log", self.log_var),
            ("chart_sma", self.sma_var),
            ("chart_vwap", self.vwap_var),
            ("chart_session_bands", self.session_bands_var),
            ("chart_osc_rsi", self.osc_rsi_var),
            ("chart_osc_macd", self.osc_macd_var),
        )
        changed = False
        for key, var in mapping:
            try:
                val = bool(var.get())
            except tk.TclError:
                continue
            if cfg.get(key) != val:
                cfg[key] = val
                changed = True
        if changed:
            _swm().save_config(cfg)

    def _toggle_overlay(self) -> None:
        if self._closed:
            return
        self._save_chart_prefs()
        self.render()

    def _toggle_osc(self) -> None:
        if self._closed:
            return
        self._save_chart_prefs()
        self._apply_news_size()
        self.reposition()
        self.render()

    def _toggle_news_collapsed(self) -> None:
        if self._closed or not self.has_news:
            return
        self.news_collapsed = not self.news_collapsed
        self._apply_news_size()
        self.reposition()
        self.render()
        if self._show_news() and not self.news_items and not self.news_loading:
            self._news_on_open()

    def apply_news_prefs(self) -> None:
        """Ayarlardan haber aç/kapat, taraf ve yoğunluğu uygular."""
        if self._closed:
            return
        self.has_news = bool(self.app.cfg.get("news_enabled", True))
        side = self.app.cfg.get("news_side", "right")
        self.news_side = side if side in ("left", "right") else "right"
        old_company = self.news_company_only
        self.news_company_only = bool(self.app.cfg.get("news_company_only", False))
        if old_company != self.news_company_only:
            # uçuşta olan bayat sonuç artık düşürülür
            self._news_gen = getattr(self, "_news_gen", 0) + 1
            self.news_items = []
            self.news_ts = 0.0
            self.news_error = False
            self.news_loading = False
        self.news_density = (
            self.app.cfg.get("news_density")
            if self.app.cfg.get("news_density") in ("comfortable", "compact")
            else "comfortable"
        )
        if not self.has_news:
            self.news_collapsed = False
        self._apply_news_size()
        self.reposition()
        self.render()
        if (
            self._show_news()
            and not self.news_loading
            and (not self.news_items or not feed_is_fresh(self.news_ts))
        ):
            self._news_on_open()

    def _news_on_open(self) -> None:
        if self._closed or not self._show_news():
            return
        language = self.app.cfg.get("language", "tr")
        cached = _swm().news_cache_get(
            self.symbol, language, self._news_profile(), self.news_company_only
        )
        if cached:
            self.news_items = cached["items"]
            self.news_source = cached["source"]
            self.news_ts = cached["ts"]
            self.news_error = False
            self.render()
            return
        self._refresh_news(manual=False)

    def _refresh_news(self, manual: bool=False) -> None:
        if self._closed or not self._show_news() or self.news_loading:
            return
        now = time.time()
        if manual and not manual_refresh_allowed(self.news_ts, now):
            return
        self.news_loading = True
        self.news_error = False
        self.render()
        gen = getattr(self, "_news_gen", 0)
        company_only = self.news_company_only
        self._news_thread = threading.Thread(
            target=self._fetch_news_worker, args=(gen, company_only), daemon=True
        )
        self._news_thread.start()

    def _fetch_news_worker(self, gen: int, company_only: bool) -> None:
        info = self.app.last.get(self.symbol) or {}
        name = info.get("name") or ""
        language = self.app.cfg.get("language", "tr")
        try:
            result = _swm().fetch_news(
                self.symbol,
                name,
                self._news_profile(),
                language,
                company_only=company_only,
            )
        except Exception:
            result = None
        try:
            self._res.put((("news", gen), result))
        except Exception:
            pass

    def _tab_hover(self, tf: str, on: bool) -> None:
        if self._closed or tf == self.tf:
            return
        try:
            self.canvas.itemconfig("tf_" + tf, fill=_swm().FG if on else _swm().MUTED)
        except tk.TclError:
            pass

    def _chart_data(self) -> dict[str, Any]:
        if self.tf == "1D":
            info = self.app.last.get(self.symbol) or {}
            return {
                "closes": list(info.get("spark") or []),
                "times": list(info.get("spark_times") or []),
                "volumes": list(info.get("spark_volumes") or []),
                "ohlc": list(info.get("spark_ohlc") or []),
                "dividends": list(info.get("dividends") or []),
                "splits": list(info.get("splits") or []),
            }
        data = self.series.get(self.tf) or {}
        return {
            "closes": list(data.get("closes") or []),
            "times": list(data.get("times") or []),
            "volumes": list(data.get("volumes") or []),
            "ohlc": list(data.get("ohlc") or []),
            "dividends": list(data.get("dividends") or []),
            "splits": list(data.get("splits") or []),
        }

        # ---------- chart hover ----------

    def _on_motion(self, event: tk.Event) -> None:
        if self._closed or not self._plot:
            return
        p = self._plot
        y1, y2 = self.s(140), self.s(202)
        if not (p["x1"] - 2 <= event.x <= p["x2"] + 2 and y1 - 4 <= event.y <= y2 + 4):
            if self._cursor_is_crosshair:
                self.canvas.config(cursor="")
                self._cursor_is_crosshair = False
            if self._hover_idx is not None:
                self._clear_hover()
            return
        n = p["n"]
        frac = (event.x - p["x1"]) / float(p["x2"] - p["x1"])
        idx = max(0, min(n - 1, int(round(frac * (n - 1)))))
        if not self._cursor_is_crosshair:
            self.canvas.config(cursor="crosshair")
            self._cursor_is_crosshair = True
        if idx == self._hover_idx and self._hov_items:
            return
        self._hover_idx = idx
        self._draw_hover(idx)

    def _on_leave(self, event: tk.Event) -> None:
        if self._cursor_is_crosshair:
            self.canvas.config(cursor="")
            self._cursor_is_crosshair = False
        self._clear_hover()

    def _clear_hover(self) -> None:
        self._hover_idx = None
        self._hov_items.clear()
        self._hov_mode = ""
        try:
            self.canvas.delete("chov")
            self.canvas.itemconfig("axislbl", state="normal")
        except tk.TclError:
            pass

    def _hover_label(self, idx: int) -> str:
        p = self._plot
        if not p:
            return ""
        stamps = p.get("stamps") or []
        if idx < 0 or idx >= len(stamps) or stamps[idx] is None:
            return "gün içi" if self.tf == "1D" else ""
        try:
            dt = datetime.datetime.fromtimestamp(float(stamps[idx]))
            if self.tf == "1D":
                return dt.strftime("%H:%M")
            months_tr = (
                "Oca", "Şub", "Mar", "Nis", "May", "Haz",
                "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara",
            )
            months_en = (
                "Jan", "Feb", "Mar", "Apr", "May", "Jun",
                "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
            )
            is_en = _swm().i18n.get_language() == "en"
            mon = (months_en if is_en else months_tr)[dt.month - 1]
            if self.tf == "1H":
                return "%02d %s %02d:%02d" % (dt.day, mon, dt.hour, dt.minute)
            if self.tf == "1A":
                return "%02d %s" % (dt.day, mon)
            return "%02d %s %02d" % (dt.day, mon, dt.year % 100)
        except (OverflowError, OSError, ValueError, TypeError):
            return ""

    def _draw_hover(self, idx: int) -> None:
        if self._closed or not self._plot:
            return
        p = self._plot
        c, s = self.canvas, self.s
        n, spark = p["n"], p["spark"]
        x1, x2, y1, y2 = p["x1"], p["x2"], p["y1"], p["y2"]
        px = x1 + (x2 - x1) * idx / float(n - 1)
        py = self._chart_y(spark[idx], p)
        if py is None:
            return

        price = spark[idx]
        base = p.get("prev") if self.tf == "1D" else spark[0]
        pct = (price / base - 1.0) * 100.0 if base else None
        tcol = (
            _swm().GREEN
            if pct is not None and pct >= 0
            else _swm().RED
            if pct is not None
            else _swm().FG
        )
        lbl = self._hover_label(idx)
        price_txt = fmt_money(price, p.get("cur"))
        mode = "osc" if self._ody else "bar"
        r = s(4)

        if self._hov_mode != mode or not self._hov_items:
            c.delete("chov")
            c.itemconfig("axislbl", state="hidden")
            self._hov_items.clear()
            self._hov_mode = mode
            self._hov_items["hline"] = c.create_line(
                x1, py, x2, py, fill=_swm().DIM, dash=(2, 4), tags=("chov",)
            )
            self._hov_items["vline"] = c.create_line(
                px, y1, px, y2, fill=_swm().ACCENT, dash=(2, 2), tags=("chov",)
            )
            self._hov_items["dot"] = c.create_oval(
                px - r,
                py - r,
                px + r,
                py + r,
                fill=p["col"],
                outline=_swm().FG,
                width=max(1, s(1)),
                tags=("chov",),
            )
            if mode == "osc":
                mid = s(210)
                self._hov_items["lbl"] = c.create_text(
                    x1 + s(4),
                    mid,
                    text=lbl,
                    anchor="w",
                    fill=_swm().FG,
                    font=("Segoe UI", 7, "bold"),
                    tags=("chov",),
                )
                pct_txt = "%+.2f%%" % pct if pct is not None else ""
                self._hov_items["pct"] = c.create_text(
                    x2 - s(4),
                    mid,
                    text=pct_txt,
                    anchor="e",
                    fill=tcol,
                    font=("Segoe UI", 7, "bold"),
                    tags=("chov",),
                )
                self._hov_items["price"] = c.create_text(
                    (x1 + x2) / 2.0,
                    mid,
                    text=price_txt,
                    fill=_swm().FG,
                    font=(self.app.mono, 8, "bold"),
                    tags=("chov",),
                )
            else:
                by1, by2 = s(205), s(225)
                mid = (by1 + by2) / 2.0
                bar_x2 = x2 + s(28)
                _swm().round_rect(
                    c,
                    x1,
                    by1,
                    bar_x2,
                    by2,
                    s(8),
                    fill=_swm().RAISED,
                    outline=_swm().DIVIDER,
                    tags=("chov",),
                )
                self._hov_items["lbl"] = c.create_text(
                    x1 + s(10),
                    mid,
                    text=lbl,
                    anchor="w",
                    fill=_swm().FG,
                    font=("Segoe UI", 8, "bold"),
                    tags=("chov",),
                )
                self._hov_items["price"] = c.create_text(
                    (x1 + bar_x2) / 2.0,
                    mid,
                    text=price_txt,
                    fill=_swm().FG,
                    font=(self.app.mono, 10, "bold"),
                    tags=("chov",),
                )
        else:
            c.coords(self._hov_items["hline"], x1, py, x2, py)
            c.coords(self._hov_items["vline"], px, y1, px, y2)
            c.coords(self._hov_items["dot"], px - r, py - r, px + r, py + r)
            c.itemconfig(self._hov_items["lbl"], text=lbl)
            if mode == "osc":
                pct_txt = "%+.2f%%" % pct if pct is not None else ""
                c.itemconfig(self._hov_items["pct"], text=pct_txt, fill=tcol)
                c.itemconfig(self._hov_items["price"], text=price_txt)

        # Crosshair üstünde farenin olduğu noktayı takip eden tarih/saat etiketi
        c.delete("chov_date")
        if lbl:
            dw = max(s(36), self.app.font_name.measure(lbl) + s(12))
            dh = s(13)
            dx1 = max(x1, min(x2 - dw, px - dw / 2.0))
            dx2 = dx1 + dw
            dy1 = y1 + s(1)
            dy2 = dy1 + dh
            _swm().round_rect(
                c,
                dx1,
                dy1,
                dx2,
                dy2,
                s(4),
                fill=_swm().CARD,
                outline=_swm().ACCENT,
                tags=("chov", "chov_date"),
            )
            c.create_text(
                (dx1 + dx2) / 2.0,
                (dy1 + dy2) / 2.0,
                text=lbl,
                fill=_swm().FG,
                font=("Segoe UI", 6, "bold"),
                tags=("chov", "chov_date"),
            )

        if mode == "osc":
            return

        by1, by2 = s(205), s(225)
        mid = (by1 + by2) / 2.0
        bar_x2 = x2 + s(28)
        c.delete("chov_pct")
        if pct is not None:
            pct_txt = "%+.2f%%" % pct
            pw = self.app.font_pct.measure(pct_txt) + s(14)
            ph = s(16)
            px2 = bar_x2 - s(8)
            px1 = px2 - pw
            py1 = mid - ph / 2.0
            _swm().round_rect(
                c,
                px1,
                py1,
                px2,
                py1 + ph,
                ph // 2,
                fill=_swm().GREEN_DIM if pct >= 0 else _swm().RED_DIM,
                tags=("chov", "chov_pct"),
            )
            c.create_text(
                (px1 + px2) / 2.0,
                mid,
                text=pct_txt,
                fill=tcol,
                font=("Segoe UI", 8, "bold"),
                tags=("chov", "chov_pct"),
            )
            lbl_end = x1 + s(10) + self.app.font_pct.measure(lbl) + s(8)
            cx = (max(x1, lbl_end) + px1) / 2.0
        else:
            cx = (x1 + bar_x2) / 2.0
        c.coords(self._hov_items["price"], cx, mid)
        c.itemconfig(self._hov_items["price"], text=price_txt)

        # ---------- geometry ----------

    def _press(self, event: tk.Event) -> None:
        self._drag_mode = None
        self._zoom_sel = None
        if event.y < self.s(104):
            self._drag_mode = "window"
            self._dx = self.win.winfo_pointerx() - self.win.winfo_rootx()
            self._dy = self.win.winfo_pointery() - self.win.winfo_rooty()
            return
        p = self._plot
        if (
            p
            and p["x1"] - self.s(2) <= event.x <= p["x2"] + self.s(2)
            and p["y1"] - self.s(2) <= event.y <= p["y2"] + self.s(2)
        ):
            self._drag_mode = "zoom"
            self._zoom_sel = (event.x, event.x)

    def _drag(self, event: tk.Event) -> None:
        if self._drag_mode == "window":
            x = self.win.winfo_pointerx() - self._dx
            y = self.win.winfo_pointery() - self._dy
            self.win.geometry("+%d+%d" % (x, y))
            return
        if self._drag_mode != "zoom" or self._zoom_sel is None:
            return
        p = self._plot
        if not p:
            return
        x = max(p["x1"], min(p["x2"], event.x))
        start = self._zoom_sel[0]
        self._zoom_sel = (start, x)
        self.canvas.delete("zoomsel")
        if abs(x - start) >= self.s(2):
            self.canvas.create_rectangle(
                min(start, x),
                p["y1"],
                max(start, x),
                p["y2"],
                outline=_swm().ACCENT,
                dash=(3, 2),
                fill=_swm().ACCENT,
                stipple="gray12",
                tags=("zoomsel",),
            )

    def _release(self, event: tk.Event) -> None:
        if self._drag_mode == "zoom" and self._zoom_sel:
            p = self._plot
            start, end = self._zoom_sel
            self.canvas.delete("zoomsel")
            self._drag_mode = None
            self._zoom_sel = None
            if p and abs(end - start) >= self.s(6):
                n = p["n"]
                width = float(p["x2"] - p["x1"]) or 1.0
                bounds = zoom_bounds(
                    n, (start - p["x1"]) / width, (end - p["x1"]) / width
                )
                if bounds:
                    self.zoom[self.tf] = (
                        bounds[0] / float(n - 1),
                        bounds[1] / float(n - 1),
                    )
                    self._hover_idx = None
                    self.render()
            return
        self._drag_mode = None

    def _on_double_click(self, event: tk.Event) -> str | None:
        p = self._plot
        if p and p["x1"] <= event.x <= p["x2"] and p["y1"] <= event.y <= p["y2"]:
            self._reset_zoom()
            return "break"
        return None

    def _reset_zoom(self) -> None:
        if self.tf in self.zoom:
            self.zoom.pop(self.tf, None)
            self._hover_idx = None
            self.render()

    def reposition(self) -> None:
        if self._closed:
            return
        s = self.s
        W, H = s(self.WIDTH), s(self.HEIGHT)
        try:
            sm = ctypes.windll.user32.GetSystemMetrics
            sw, sh = sm(0), sm(1)
        except Exception:
            sw = self.app.root.winfo_screenwidth()
            sh = self.app.root.winfo_screenheight()
        gx, gy = self.app.root.winfo_x(), self.app.root.winfo_y()
        x = gx + self.app.W + s(8)
        if x + W > sw - s(4):
            x = gx - W - s(8)
        x = max(s(4), x)
        y = max(s(4), min(gy, sh - H - s(8)))
        self._base_xy = (x, y)
        self.win.geometry("%dx%d+%d+%d" % (W, H, x, y))
        if getattr(self, "_win10_rgn", False):
            _swm().apply_win10_round_region(self.win, W, H, s(14))

    def _on_escape(self, event: tk.Event | None = None) -> str | None:
        self.close()
        return "break"

    def _destroy(self) -> None:
        try:
            self.win.destroy()
        except tk.TclError:
            pass

    def close(self, animate: bool=True) -> None:
        if self._closed:
            return
        self._closed = True
        # Bekleyen zamanlayıcıları iptal et: kapalı panelde işlem yapılmasın
        for attr in ("_poll_after", "_news_after"):
            aid = getattr(self, attr, None)
            if aid is not None:
                try:
                    self.app.root.after_cancel(aid)
                except (tk.TclError, AttributeError):
                    pass
                setattr(self, attr, None)
        fund_dlg = getattr(self, "_fund_dialog", None)
        if fund_dlg is not None:
            try:
                fund_dlg.destroy()
            except tk.TclError:
                pass
        dlg = getattr(self, "_alarm_dialog", None)
        if dlg is not None:
            try:
                dlg.destroy()
            except tk.TclError:
                pass
        if self.app._detail is self:
            self.app._detail = None
        try:
            self.app.root.unbind("<Escape>", self._esc_id)
        except (tk.TclError, AttributeError):
            pass
        if animate and _swm().anim_enabled() and self._base_xy is not None:
            bx, by = self._base_xy
            slide = self.s(_swm().ANIM_SLIDE) // 2
            start = self._target_alpha

            def apply(p: Any) -> None:
                self.win.attributes("-alpha", start * (1.0 - p))
                self.win.geometry("+%d+%d" % (bx, int(round(by - slide * p))))

                # `_closed` True olduğu için alive kontrolü ayrı: pencere yaşıyor mu?

            _swm().run_anim(
                self.win,
                _swm().ANIM_CLOSE_MS,
                apply,
                done=self._destroy,
                alive=lambda: bool(self.win.winfo_exists()),
            )
        else:
            self._destroy()

            # ---------- drawing ----------

    def _range_bar(
        self,
        x1: float,
        x2: float,
        y: float,
        lo: float | None,
        hi: float | None,
        value: float | None,
        col: str,
        ticks: Any = None,
    ) -> None:
        s = self.s
        h = s(5)
        _swm().round_rect(self.canvas, x1, y, x2, y + h, h // 2, fill=_swm().TRACK)
        if lo is None or hi is None or hi <= lo:
            return
        v = hi if value is None else min(max(value, lo), hi)
        fx = x1 + (x2 - x1) * (v - lo) / (hi - lo)
        if fx - x1 > s(2):
            _swm().round_rect(self.canvas, x1, y, fx, y + h, h // 2, fill=col)
        tick_w = max(1, int(round(self.app.S)))
        for raw_val, tcol in (ticks or ()):
            tv = _to_float(raw_val)
            if tv is None or not (lo <= tv <= hi):
                continue
            tx = x1 + (x2 - x1) * (tv - lo) / (hi - lo)
            self.canvas.create_line(
                tx,
                y - s(1.5),
                tx,
                y + h + s(1.5),
                fill=tcol,
                width=tick_w,
                tags=("rangetick",),
            )
        self.canvas.create_oval(
            fx - s(3), y - s(2), fx + s(3), y + h + s(2), fill=_swm().FG, outline=""
        )

    def _tech_strip(self, x1: float, x2: float, y: float, info: Any, price: float | None) -> None:
        """RSI gauge + MACD mini histogram + VWAP/ATR tek satırda görsel şerit."""
        c, s = self.canvas, self.s
        font7 = ("Segoe UI", 7)
        spark = info.get("spark")
        x = x1
        center = y + s(4)

        r = widget_features.rsi(spark)
        if r is not None:
            c.create_text(x, y, text="RSI", anchor="w", fill=_swm().DIM, font=font7)
            x += s(20)
            bw, bh = s(40), s(5)
            ytop = center - bh / 2.0
            zone_l = x + bw * 0.30
            zone_r = x + bw * 0.70
            # 0-30 aşırı satım, 70-100 aşırı alım; orta bant nötr
            c.create_rectangle(x, ytop, zone_l, ytop + bh, fill=_swm().GREEN_DIM, outline="")
            c.create_rectangle(zone_l, ytop, zone_r, ytop + bh, fill=_swm().TRACK, outline="")
            c.create_rectangle(zone_r, ytop, x + bw, ytop + bh, fill=_swm().RED_DIM, outline="")
            if r <= 30:
                ncol = _swm().GREEN
            elif r >= 70:
                ncol = _swm().RED
            else:
                ncol = _swm().FG
            nx = x + bw * min(100.0, max(0.0, r)) / 100.0
            c.create_line(nx, ytop - s(1), nx, ytop + bh + s(1), fill=ncol, width=2)
            c.create_text(
                x + bw + s(4), y, text="%.0f" % r, anchor="w", fill=ncol, font=font7
            )
            x += bw + s(26)

        hist = widget_features.macd_series(spark)
        if hist:
            c.create_text(x, y, text="MACD", anchor="w", fill=_swm().DIM, font=font7)
            x += s(32)
            tail = hist[-16:]
            bw = s(2)
            gap = 1.0
            hw = len(tail) * (bw + gap)
            hh = s(11)
            ymid = center
            peak = max((abs(v) for v in tail), default=0.0) or 1.0
            c.create_line(x, ymid, x + hw, ymid, fill=_swm().DIVIDER)
            bx = x
            for i, val in enumerate(tail):
                mag = abs(val) / peak * (hh / 2.0)
                col = _swm().GREEN if val >= 0 else _swm().RED
                ytop = ymid - mag if val >= 0 else ymid
                ybot = ymid if val >= 0 else ymid + mag
                c.create_rectangle(bx, ytop, bx + bw, ybot, fill=col, outline="")
                if i == len(tail) - 1:
                    # son bar çerçeveli: güncel histogram değeri belirgin
                    c.create_rectangle(bx - 1, ytop - 1, bx + bw + 1, ybot + 1, outline=col)
                bx += bw + gap
            last = hist[-1]
            ncol = _swm().GREEN if last >= 0 else _swm().RED
            c.create_text(
                x + hw + s(4), y, text="%+.2f" % last, anchor="w", fill=ncol, font=font7
            )
            x += hw + s(38)

        def fits(cx: float, text: str) -> bool:
            """Metin panel sınırını aşmadan çizilebilir mi (güvenli üstten ölçüm)."""
            return cx + self.app.font_pct.measure(text) <= x2 - s(2)

        vwap = widget_features.vwap(info.get("spark_ohlc"), info.get("spark_volumes"))
        ref = price if price is not None else info.get("price")
        if vwap and ref:
            dev = (ref / vwap - 1.0) * 100.0
            col = _swm().GREEN if dev >= 0 else _swm().RED
            arrow = "▲" if dev >= 0 else "▼"
            vtxt = "VWAP %s%.1f%%" % (arrow, abs(dev))
            if fits(x, vtxt):
                c.create_text(
                    x, y, text=vtxt, anchor="w",
                    fill=col, font=font7,
                )
            x += s(64)

        atr = widget_features.atr(info.get("spark_ohlc"))
        if atr is not None:
            atxt = "ATR %.2f" % atr
            if fits(x, atxt):
                c.create_text(x, y, text=atxt, anchor="w", fill=_swm().DIM, font=font7)

    def _draw_tabs(self, pad: float, y1: float, y2: float) -> None:
        c, s = self.canvas, self.s
        w, gap = s(34), s(5)
        geo = []
        for i, tf in enumerate(_swm().TF_TABS):
            x1 = pad + i * (w + gap)
            x2 = x1 + w
            geo.append((x1, x2))
            c.create_rectangle(
                x1, y1, x2, y2, fill=_swm().CARD, outline="", tags=("tfb_" + tf,)
            )
        self._tab_geo = geo
        self._tab_y = (y1, y2)
        # Etkin sekme vurgusu ayrı bir katman: sekme değişince kaydırılabilir
        try:
            idx = _swm().TF_TABS.index(self.tf)
        except ValueError:
            idx = 0
        if geo:
            ax1, ax2 = geo[idx]
            c.create_rectangle(
                ax1, y1, ax2, y2, fill=_swm().TRACK, outline="", tags=("tabpill",)
            )
        for i, tf in enumerate(_swm().TF_TABS):
            x1, x2 = geo[i]
            active = tf == self.tf
            c.create_text(
                (x1 + x2) / 2.0,
                (y1 + y2) / 2.0 + s(1),
                text=_swm().TF_LABEL[tf],
                fill=_swm().ACCENT if active else _swm().MUTED,
                font=("Segoe UI", 8, "bold" if active else "normal"),
                tags=("tf_" + tf,),
            )

    def _chart_y(self, value: float, plot: Any=None) -> float | None:
        """Fiyatı mevcut grafik ölçeğine (log olabilir) çevirir."""
        p = plot if plot is not None else getattr(self, "_plot", None)
        if not p or value is None:
            return None
        if p.get("log") and value > 0:
            ratio = (math.log10(value) - p["lo"]) / (p["rng"] or 1.0)
        else:
            ratio = (value - p["raw_lo"]) / (p["rng"] or 1.0)
        return p["y2"] - ratio * (p["y2"] - p["y1"])

    def _draw_chart(self, pad: float, x2: float, y1: float, y2: float, info: dict[str, Any], col: str) -> None:
        c, s = self.canvas, self.s
        data = self._chart_data()
        spark, stamps = data["closes"], data["times"]
        vols, ohlc = data["volumes"], data["ohlc"]
        self._plot = None
        if self.loading == self.tf:
            c.create_text(
                (pad + x2) / 2.0,
                (y1 + y2) / 2.0,
                text="yükleniyor…",
                fill=_swm().DIM,
                font=("Segoe UI", 8),
            )
            return
        if not spark or len(spark) < 2:
            msg = "grafik yüklenemedi" if self.tf in self.errors else "veri yok"
            c.create_text(
                (pad + x2) / 2.0,
                (y1 + y2) / 2.0,
                text=msg,
                fill=_swm().DIM,
                font=("Segoe UI", 8),
            )
            return
        full_spark = spark
        full_ohlc = ohlc
        full_vols = vols
        src_first = 0
        zoom = self.zoom.get(self.tf)
        if zoom and len(spark) > 3:
            bounds = zoom_bounds(len(spark), zoom[0], zoom[1])
            if bounds:
                first, last = bounds
                src_first = first
                spark = spark[first : last + 1]
                stamps = stamps[first : last + 1] if stamps else stamps
                vols = vols[first : last + 1] if vols else vols
                ohlc = ohlc[first : last + 1] if ohlc else ohlc
        prev = reference_close(info, self.app.cfg.get("extended_hours", True))
        candle = self.mode == "candle" and len(ohlc) > 1
        log = bool(self.log_var.get()) and spark and all(v and v > 0 for v in spark)
        max_candles = 70
        if candle:
            zn = len(ohlc)
            candles, plot_stamps = downsample_ohlc_with_times(ohlc, stamps, max_candles)
            plot_spark = [x[3] for x in candles]
            raw_lo = min(x[2] for x in candles)
            raw_hi = max(x[1] for x in candles)
            # Her mumun kapanışının zoom-öncesi serideki indeksi; osilatör
            # panelleri göstergeyi tam seriden hesaplayıp bu eşlemeyle örnekler.
            if zn <= max_candles:
                src_idx = [src_first + i for i in range(len(candles))]
            else:
                src_idx = []
                for k in range(max_candles):
                    a = int(k * zn / float(max_candles))
                    b = int((k + 1) * zn / float(max_candles))
                    if a < b:
                        src_idx.append(src_first + b - 1)
        else:
            candles = None
            plot_spark, plot_stamps = spark, stamps
            src_idx = [src_first + i for i in range(len(plot_spark))]
            values = list(spark) + ([prev] if self.tf == "1D" and prev else [])
            if log:
                values = [v for v in values if v and v > 0]
            raw_lo = min(values) if values else 0.0
            raw_hi = max(values) if values else 1.0
        if log:
            lo_t = math.log10(raw_lo)
            hi_t = math.log10(raw_hi)

            def ymap(value: float) -> Any:
                return y2 - (math.log10(value) - lo_t) / ((hi_t - lo_t) or 1.0) * (
                    y2 - y1
                )
        else:
            lo_t, hi_t = raw_lo, raw_hi

            def ymap(value: float) -> Any:
                return y2 - (value - raw_lo) / ((raw_hi - raw_lo) or 1.0) * (y2 - y1)

        rng = (hi_t - lo_t) or 1.0
        n = len(plot_spark)
        if self.session_bands_var.get() and self.tf == "1D":
            self._draw_session_bands(pad, x2, y1, y2, info, plot_stamps, n)
        if PIL_AVAILABLE and not log:
            if candle:
                img = _swm().render_candles(
                    candles,
                    x2 - pad,
                    y2 - y1,
                    _swm().GREEN,
                    _swm().RED,
                    grid=_swm().DIVIDER,
                    grid_lines=2,
                )
            else:
                img = _swm().render_spark(
                    spark,
                    x2 - pad,
                    y2 - y1,
                    col,
                    fill=col,
                    ref=prev if self.tf == "1D" else None,
                    grid=_swm().DIVIDER,
                    grid_lines=2,
                    volumes=vols,
                    dim_color=_swm().DIM,
                )
            photo = ImageTk.PhotoImage(img, master=self.win)
            self._chart_photo = photo
            c.create_image(pad, y1, image=photo, anchor="nw")
        else:
            if candle:
                step = (x2 - pad) / float(max(1, n - 1))
                half = max(1.0, step * 0.3)
                for index, (open_, high, low, close) in enumerate(candles):
                    x = pad + step * index
                    color = _swm().GREEN if close >= open_ else _swm().RED
                    c.create_line(x, ymap(high), x, ymap(low), fill=color)
                    top = min(ymap(open_), ymap(close))
                    bottom = max(ymap(open_), ymap(close))
                    c.create_rectangle(
                        x - half,
                        top,
                        x + half,
                        max(top + 1, bottom),
                        fill=color,
                        outline="",
                    )
            else:
                pts: list[float] = []
                for index, value in enumerate(plot_spark):
                    pts.extend((pad + (x2 - pad) * index / float(n - 1), ymap(value)))
                if self.tf == "1D" and prev and not candle and (not log or prev > 0):
                    pl = ymap(prev)
                    c.create_line(pad, pl, x2, pl, fill=_swm().DIM, dash=(2, 3))
                c.create_line(
                    *cast(Any, pts), fill=col, width=max(1, int(round(1.6 * self.app.S)))
                )
                c.create_oval(
                    pts[-2] - s(2),
                    pts[-1] - s(2),
                    pts[-2] + s(2),
                    pts[-1] + s(2),
                    fill=col,
                    outline="",
                )
        self._plot = {
            "x1": pad,
            "x2": x2,
            "y1": y1,
            "y2": y2,
            "spark": plot_spark,
            "stamps": plot_stamps or [],
            "lo": lo_t,
            "hi": hi_t,
            "rng": rng,
            "n": n,
            "raw_lo": raw_lo,
            "raw_hi": raw_hi,
            "log": log,
            "prev": prev,
            "col": col,
            "candle": candle,
            "cur": info.get("currency") or "USD",
            "src_closes": full_spark,
            "src_ohlc": full_ohlc,
            "src_vols": full_vols,
            "src_idx": src_idx,
        }
        if self.tf == "1D" and prev and candle and (not log or prev > 0):
            if raw_lo <= prev <= raw_hi:
                pl = self._chart_y(prev)
                if pl is not None:
                    c.create_line(
                        pad, pl, x2, pl,
                        fill=_swm().DIM, dash=(2, 3), tags=("prevclose",),
                    )
        if self.sma_var.get():
            self._draw_sma(pad, x2, y1, y2)
        if self.vwap_var.get() and self.tf == "1D":
            self._draw_vwap(pad, x2, y1, y2)
        if self.compare_var.get():
            self._ensure_bench()
            self._draw_benchmark(pad, x2, y1, y2)
        self._draw_event_markers(data, pad, x2, y1, y2)
        self._draw_position_lines(info, lo_t, hi_t, rng, pad, x2, y1, y2)
        self._draw_alarm_lines(info, lo_t, hi_t, rng, pad, x2, y1, y2)

    def _draw_oscillators(self, pad: float, x2: float, y0: float) -> None:
        """RSI ve MACD osilatör alt panelleri; fiyat grafiğiyle x-hizalı.

        Göstergeler zoom/downsample öncesi tam kapanış serisi (`src_closes`)
        üzerinden hesaplanır; yalnızca görünen noktalar `src_idx` eşlemesiyle
        örneklenip çizilir. Böylece zoom seviyesi gösterge değerini değiştirmez
        ve kısa zoomlarda MACD yok olmaz.
        """
        p = self._plot
        if not p or p["n"] < 2:
            return
        c, s = self.canvas, self.s
        n = p["n"]
        src_closes = p.get("src_closes") or []
        src_idx = p.get("src_idx") or []
        if len(src_idx) != n or any(
            not isinstance(v, (int, float)) or not math.isfinite(v)
            for v in src_closes
        ):
            return
        closes = list(src_closes)
        step = (x2 - pad) / float(max(1, n - 1))
        h = s(26)
        y = float(y0)
        font6 = ("Segoe UI", 6)
        rsi_period = 14

        def xat(i: int) -> float:
            return pad + step * i

        if self.osc_rsi_var.get():
            series = widget_features.rsi_series(closes, rsi_period)
            c.create_rectangle(pad, y, x2, y + h, fill=_swm().RAISED, outline=_swm().DIVIDER)
            c.create_text(pad + s(3), y + h - s(1), text="RSI", anchor="sw", fill=_swm().DIM, font=font6)

            def rsi_y(v: float) -> float:
                return y + h - min(100.0, max(0.0, v)) / 100.0 * h

            for level in (70.0, 30.0):
                ly = rsi_y(level)
                c.create_line(pad, ly, x2, ly, fill=_swm().DIM, dash=(2, 3))
            if series:
                pts: list[float] = []
                cur = None
                for i in range(n):
                    si = src_idx[i] - rsi_period
                    if 0 <= si < len(series):
                        pts.extend((xat(i), rsi_y(series[si])))
                        if i == n - 1:
                            cur = series[si]
                if len(pts) >= 4:
                    c.create_line(*cast(Any, pts), fill=_swm().ACCENT, width=max(1, int(round(self.app.S))))
                if cur is not None:
                    ncol = _swm().GREEN if cur <= 30 else _swm().RED if cur >= 70 else _swm().FG
                    c.create_text(x2 + s(4), y + h / 2.0, text="%.0f" % cur, anchor="w", fill=ncol, font=("Segoe UI", 6, "bold"))
            y += h + s(6)

        if self.osc_macd_var.get():
            line, signal, hist = widget_features.macd_lines(closes)
            c.create_rectangle(pad, y, x2, y + h, fill=_swm().RAISED, outline=_swm().DIVIDER)
            c.create_text(pad + s(3), y + h - s(1), text="MACD", anchor="sw", fill=_swm().DIM, font=font6)
            mid = y + h / 2.0
            c.create_line(pad, mid, x2, mid, fill=_swm().DIM, dash=(1, 3))
            if line and len(line) == len(closes):
                vis_line = [line[src_idx[i]] for i in range(n)]
                vis_sig = [signal[src_idx[i]] for i in range(n)]
                vis_hist = [hist[src_idx[i]] for i in range(n)]
                # Histogram çubukları 2x güçlendirilir; peak hesabı da aynı
                # güçlendirmeyle yapılır ki ölçek tutarlı kalsın.
                peak = max(
                    [abs(v) for v in vis_line]
                    + [abs(v) for v in vis_sig]
                    + [abs(v) * 2 for v in vis_hist]
                ) or 1.0

                def macd_y(v: float) -> float:
                    return mid - v / peak * (h / 2.0 - s(1))

                bw = max(1.0, step * 0.55)
                for i, val in enumerate(vis_hist):
                    bx = xat(i)
                    col = _swm().GREEN if val >= 0 else _swm().RED
                    yv = macd_y(val * 2)
                    c.create_rectangle(bx - bw / 2.0, min(yv, mid), bx + bw / 2.0, max(yv, mid), fill=col, outline="")
                for series, colr, is_signal in ((vis_line, _swm().FG, False), (vis_sig, _swm().AMBER, True)):
                    pts2: list[float] = []
                    for i, val in enumerate(series):
                        pts2.extend((xat(i), macd_y(val)))
                    if len(pts2) >= 4:
                        kw: dict[str, Any] = {"dash": (3, 2)} if is_signal else {}
                        c.create_line(*cast(Any, pts2), fill=colr, width=max(1, int(round(self.app.S))), **kw)
                last = vis_hist[-1]
                ncol = _swm().GREEN if last >= 0 else _swm().RED
                c.create_text(x2 + s(4), mid, text="%+.2f" % last, anchor="w", fill=ncol, font=("Segoe UI", 6, "bold"))

    def _draw_session_bands(
        self,
        pad: float,
        x2: float,
        y1: float,
        y2: float,
        info: dict[str, Any],
        stamps: Any,
        n: int,
    ) -> None:
        """ABD 1G grafiğinde piyasa öncesi/sonrası arka plan bantları."""
        if n < 2 or not stamps or exchange_profile(info, self.symbol) != "us":
            return
        spans = widget_features.us_session_spans(stamps[:n])
        if not spans:
            return
        c, s = self.canvas, self.s
        step = (x2 - pad) / float(max(1, n - 1))
        pre_fill = _swm().blend_color(_swm().AMBER, _swm().CARD, 0.88)
        post_fill = _swm().blend_color(_swm().ACCENT, _swm().CARD, 0.88)
        for phase, start_i, end_i in spans:
            bx1 = max(pad, pad + (start_i - 0.5) * step)
            bx2 = min(x2, pad + (end_i + 0.5) * step)
            if bx2 <= bx1:
                continue
            fill = pre_fill if phase == "pre" else post_fill
            c.create_rectangle(
                bx1, y1, bx2, y2, fill=fill, outline="", tags=("sessionband",)
            )
            if bx2 - bx1 >= s(16):
                c.create_text(
                    bx1 + s(3),
                    y2 - s(2),
                    text=SESSION_LABEL.get(phase, phase.upper()),
                    anchor="sw",
                    fill=_swm().DIM,
                    font=("Segoe UI", 6),
                    tags=("sessionband",),
                )

    def _draw_vwap(self, pad: float, x2: float, y1: float, y2: float) -> None:
        """Gün içi kümülatif VWAP eğrisi; tam seriden hesaplanıp zoom'a örneklenir."""
        p = self._plot
        if not p or p["n"] < 2:
            return
        src_ohlc = p.get("src_ohlc") or []
        src_vols = p.get("src_vols") or []
        src_idx = p.get("src_idx") or []
        n = p["n"]
        if not src_ohlc or len(src_idx) != n:
            return
        series = widget_features.vwap_series(src_ohlc, src_vols)
        if not series:
            return
        step = (x2 - pad) / float(max(1, n - 1))
        points: list[float] = []
        for i in range(n):
            si = src_idx[i]
            if not (0 <= si < len(series)):
                continue
            val = series[si]
            if val is None:
                continue
            y = self._chart_y(val)
            if y is None or not (y1 <= y <= y2):
                continue
            points.extend((pad + step * i, y))
        if len(points) >= 4:
            self.canvas.create_line(
                *points,
                fill=_swm().AMBER,
                width=max(1, int(round(self.app.S))),
                dash=(3, 2),
                tags=("vwapline",),
            )
            lbl_x = pad + self.s(36 if self.sma_var.get() else 2)
            self.canvas.create_text(
                lbl_x,
                y1 + self.s(4),
                text="VWAP",
                anchor="w",
                fill=_swm().AMBER,
                font=("Segoe UI", 6, "bold"),
                tags=("vwapline",),
            )

    def _draw_sma(self, pad: float, x2: float, y1: float, y2: float) -> None:
        """SMA(20) çizgisi; çizgi/mum ve log ölçekte tam seriden hesaplanır."""
        p = self._plot
        if not p or p["n"] < 2:
            return
        n = p["n"]
        src_closes = p.get("src_closes") or p["spark"]
        src_idx = p.get("src_idx") or list(range(n))
        if len(src_closes) < 20 or len(src_idx) != n:
            return
        full_sma = sma(src_closes, 20)
        points: list[float] = []
        step = (x2 - pad) / float(max(1, n - 1))
        for index in range(n):
            si = src_idx[index]
            if not (0 <= si < len(full_sma)):
                continue
            value = full_sma[si]
            if value is None:
                continue
            y = self._chart_y(value)
            if y is None or not (y1 <= y <= y2):
                continue
            points.extend((pad + step * index, y))
        if len(points) >= 4:
            self.canvas.create_line(
                *points,
                fill=_swm().ACCENT_HOVER,
                width=max(1, int(round(self.app.S))),
                dash=(4, 2),
                tags=("smaline",),
            )
            self.canvas.create_text(
                pad + self.s(2),
                y1 + self.s(4),
                text="SMA20",
                anchor="w",
                fill=_swm().ACCENT_HOVER,
                font=("Segoe UI", 6, "bold"),
                tags=("smaline",),
            )

    def _draw_benchmark(self, pad: float, x2: float, y1: float, y2: float) -> None:
        """Karşılaştırma endeksini % değişim olarak ikincil ölçekte çiz."""
        p = self._plot
        key = "%s:%s" % (self._compare_target(), self.tf)
        data = self.bench.get(key)
        if not p or not data:
            return
        closes = [v for v in (data.get("closes") or []) if v is not None]
        zoom = self.zoom.get(self.tf)
        if zoom and len(closes) > 3:
            bounds = zoom_bounds(len(closes), zoom[0], zoom[1])
            if bounds:
                closes = closes[bounds[0] : bounds[1] + 1]
        if len(closes) < 2 or not closes[0]:
            return
        pct = [(value / closes[0] - 1.0) * 100.0 for value in closes]
        low, high = min(pct), max(pct)
        spread = (high - low) or 1.0
        step = (x2 - pad) / float(len(pct) - 1)
        points: list[float] = []
        for index, value in enumerate(pct):
            points.extend((pad + step * index, y2 - (value - low) / spread * (y2 - y1)))
        self.canvas.create_line(
            *points,
            fill=_swm().AMBER,
            width=max(1, int(round(self.app.S))),
            dash=(2, 3),
        )
        label = "%s %+.2f%%" % (self._compare_target(), pct[-1])
        self.canvas.create_text(
            x2 - self.s(2),
            y1 + self.s(4),
            text=label,
            anchor="e",
            fill=_swm().AMBER,
            font=("Segoe UI", 6, "bold"),
        )

    def _draw_event_markers(self, data: dict[str, Any], pad: float, x2: float, y1: float, y2: float) -> None:
        """Grafik aralığındaki temettü (T) ve bölünme (B) işaretleri."""
        plot = self._plot
        if plot is None:
            return
        stamps = plot.get("stamps") or []
        if not stamps or plot.get("candle"):
            return
        if self.tf == "1D":
            tolerance = 3 * 3600
        elif self.tf == "1H":
            tolerance = 12 * 3600
        elif self.tf == "1A":
            tolerance = 3 * 86400
        else:
            tolerance = 12 * 86400
        lo_ts, hi_ts = min(stamps), max(stamps)
        markers = [("T", ts, _swm().AMBER) for ts, _ in data.get("dividends") or []]
        markers += [("B", ts, _swm().ACCENT) for ts, _n, _d in data.get("splits") or []]
        if not markers:
            return
        drawn = 0
        for label, ts, color in sorted(markers, key=lambda item: item[1]):
            if ts < lo_ts - tolerance or ts > hi_ts + tolerance:
                continue
            pos = bisect.bisect_left(stamps, ts)
            nearest = [i for i in (pos, pos - 1) if 0 <= i < len(stamps)]
            idx = min(nearest, key=lambda i: abs(stamps[i] - ts))
            if abs(stamps[idx] - ts) > tolerance:
                continue
            x = pad + (x2 - pad) * idx / float(max(1, len(stamps) - 1))
            self.canvas.create_text(
                x, y1 + self.s(5), text=label, fill=color, font=("Segoe UI", 6, "bold")
            )
            self.canvas.create_line(
                x, y1 + self.s(9), x, y2 - self.s(2), fill=color, dash=(1, 4)
            )
            drawn += 1
            if drawn >= 8:
                break

    def _open_fundamentals(self) -> None:
        fundamentals_ui.open_fundamentals_panel(self)

    def _open_sec_xray(self) -> None:
        self.app.open_sec_xray(self.symbol, parent=self.win)

    def _fetch_fundamentals_worker(self) -> None:
        fundamentals_ui.fetch_fundamentals_worker(self)

    def _fill_fundamentals(self, data: Any) -> None:
        fundamentals_ui.fill_fundamentals_panel(self, data)

    def _on_chart_right_click(self, event: tk.Event) -> None:
        """Grafikte sağ tık: seviyeden veya elle fiyat girerek alarm kur."""
        if self._closed:
            return
        p = self._plot
        price = None
        if p:
            price = _swm().round_chart_price(
                chart_price_at(
                    event.y,
                    p["y1"],
                    p["y2"],
                    p.get("raw_lo", p["lo"]),
                    p.get("raw_hi", p["hi"]),
                    log=bool(p.get("log")),
                )
            )
        info = self.app.last.get(self.symbol) or {}
        rules = (self.app.cfg.get("alarms") or {}).get(self.symbol) or {}
        try:
            old = getattr(self, "_chart_menu", None)
            if old is not None:
                old.destroy()
        except tk.TclError:
            pass
        menu = tk.Menu(
            self.win,
            tearoff=0,
            bg=_swm().MENU_BG,
            fg=_swm().FG,
            activebackground=_swm().MENU_ACTIVE,
            activeforeground=_swm().FG,
            bd=0,
        )
        self._chart_menu = menu
        if price is not None:
            price_txt = fmt_money(price, info.get("currency") or "USD")
            menu.add_command(
                label="Üstünde alarm kur · %s" % price_txt,
                command=lambda: self._set_chart_alarm("above", price),
            )
            menu.add_command(
                label="Altında alarm kur · %s" % price_txt,
                command=lambda: self._set_chart_alarm("below", price),
            )
            menu.add_separator()
        menu.add_command(
            label="Fiyat girerek alarm kur…",
            command=lambda: self._open_alarm_dialog(price),
        )
        if rules:
            menu.add_separator()
            menu.add_command(
                label="Alarmları düzenle…",
                command=lambda: self.app.open_alarm_editor(self.symbol),
            )
            menu.add_command(label="Alarmları kaldır", command=self._clear_chart_alarms)
        menu.add_separator()
        menu.add_checkbutton(
            label="Log ölçek", variable=self.log_var, command=self._toggle_log
        )
        menu.add_checkbutton(
            label="SMA 20", variable=self.sma_var, command=self._toggle_overlay
        )
        menu.add_checkbutton(
            label="VWAP", variable=self.vwap_var, command=self._toggle_overlay
        )
        menu.add_checkbutton(
            label="Seans bantları",
            variable=self.session_bands_var,
            command=self._toggle_overlay,
        )
        menu.add_checkbutton(
            label="RSI paneli", variable=self.osc_rsi_var, command=self._toggle_osc
        )
        menu.add_checkbutton(
            label="MACD paneli", variable=self.osc_macd_var, command=self._toggle_osc
        )
        menu.add_checkbutton(
            label="Endeksle karşılaştır (%s)" % self._benchmark_symbol(),
            variable=self.compare_var,
            command=self._toggle_compare,
        )
        cmp_menu = tk.Menu(
            menu,
            tearoff=0,
            bg=_swm().MENU_BG,
            fg=_swm().FG,
            activebackground=_swm().MENU_ACTIVE,
        )
        cmp_menu.add_radiobutton(
            label="Endeks (%s)" % self._benchmark_symbol(),
            value="",
            variable=self.compare_sym_var,
            command=self._toggle_compare_target,
        )
        for other in self.app.cfg.get("symbols") or []:
            if other == self.symbol:
                continue
            cmp_menu.add_radiobutton(
                label=other,
                value=other,
                variable=self.compare_sym_var,
                command=self._toggle_compare_target,
            )
        menu.add_cascade(label="Karşılaştırma hedefi", menu=cmp_menu)
        menu.add_separator()
        menu.add_command(label="Temel veriler…", command=self._open_fundamentals)
        menu.add_command(label="SEC Röntgen…", command=self._open_sec_xray)
        menu.add_command(label="Grafiği sıfırla", command=self._reset_zoom)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            try:
                menu.grab_release()
            except tk.TclError:
                pass

    def _set_chart_alarm(self, kind: str, price: float) -> None:
        self.app.set_chart_alarm(self.symbol, kind, price)
        self.render()

    def _clear_chart_alarms(self) -> None:
        self.app.clear_chart_alarms(self.symbol)
        self.render()

    def _open_alarm_dialog(self, price: float | None = None) -> tk.Toplevel:
        """Grafik aralığından bağımsız olarak elle alarm fiyatı gir."""
        dlg = getattr(self, "_alarm_dialog", None)
        if dlg is not None and dlg.winfo_exists():
            dlg.deiconify()
            dlg.lift()
            dlg.focus_set()
            return dlg
        s = self.s
        dlg = tk.Toplevel(self.win)
        self._alarm_dialog = dlg
        dlg.configure(bg=_swm().CARD)
        dlg.attributes("-topmost", True)
        dlg.transient(self.win)
        dlg.title("Alarm fiyatı")
        dlg.resizable(False, False)
        try:
            dlg.iconbitmap(_swm().ICON_FILE)
        except tk.TclError:
            pass
        _swm().dark_title_bar(dlg)
        _swm().dialog_header(
            dlg,
            "Alarm fiyatı",
            pad=s(14),
            subtitle="Grafik aralığının dışında bir seviye de olabilir.",
            badge=self.symbol,
        )
        entry = _swm().modern_entry(
            dlg,
            bg=_swm().RAISED,
            fg=_swm().FG,
            insertbackground=_swm().FG,
            relief="flat",
            font=(self.app.mono, 11),
            justify="right",
            width=14,
            highlightthickness=1,
            highlightbackground=_swm().ENTRY_BORDER,
            highlightcolor=_swm().ACCENT,
        )
        entry.pack(fill="x", padx=s(14), ipady=s(5))
        info = self.app.last.get(self.symbol) or {}
        initial = price if price is not None else _to_float(info.get("price"))
        if initial is not None:
            entry.insert(0, ("%.4f" if initial < 1 else "%.2f") % initial)
        error = tk.Label(
            dlg,
            text="",
            bg=_swm().CARD,
            fg=_swm().RED,
            font=self.app.f_foot,
            anchor="w",
        )
        error.pack(fill="x", padx=s(14), pady=(s(3), 0))

        def submit(kind: str) -> None:
            raw = (entry.get() or "").strip().replace(",", ".")
            value = _to_float(raw)
            if value is None or value <= 0:
                error.config(text="Geçerli, pozitif bir fiyat gir.")
                entry.focus_set()
                return
            self.app.set_chart_alarm(self.symbol, kind, value)
            self.render()
            dlg.destroy()

        buttons = tk.Frame(dlg, bg=_swm().CARD)
        buttons.pack(fill="x", padx=s(14), pady=(s(4), s(6)))
        _swm().modern_button(
            buttons,
            text="Üstünde alarm kur",
            bg=_swm().ACCENT,
            fg="#ffffff",
            bd=0,
            activebackground=_swm().ACCENT_HOVER,
            activeforeground="#ffffff",
            font=("Segoe UI", 8, "bold"),
            cursor="hand2",
            command=lambda: submit("above"),
        ).pack(side="left", expand=True, fill="x", ipady=s(4))
        _swm().modern_button(
            buttons,
            text="Altında alarm kur",
            bg=_swm().ACCENT,
            fg="#ffffff",
            bd=0,
            activebackground=_swm().ACCENT_HOVER,
            activeforeground="#ffffff",
            font=("Segoe UI", 8, "bold"),
            cursor="hand2",
            command=lambda: submit("below"),
        ).pack(side="left", expand=True, fill="x", padx=(s(5), 0), ipady=s(4))

        # Günlük ±% değişim alarmı (hızlı eşik + özel yüzde)
        pct_card = _swm().modern_card(dlg)
        pct_card.pack(fill="x", padx=s(14), pady=(s(2), s(6)))
        tk.Label(
            pct_card,
            text="GÜNLÜK ±% DEĞİŞİM ALARMI",
            bg=_swm().RAISED,
            fg=_swm().MUTED,
            font=("Segoe UI", 7, "bold"),
            anchor="w",
        ).pack(fill="x", padx=s(8), pady=(s(6), s(3)))
        pct_row = tk.Frame(pct_card, bg=_swm().RAISED)
        pct_row.pack(fill="x", padx=s(8), pady=(0, s(7)))
        existing_pct = _to_float(
            ((self.app.cfg.get("alarms") or {}).get(self.symbol) or {}).get("pct")
        )
        pct_entry = _swm().modern_entry(
            pct_row,
            width=6,
            bg=_swm().CARD,
            fg=_swm().FG,
            insertbackground=_swm().FG,
            bd=0,
            highlightthickness=1,
            highlightbackground=_swm().DIVIDER,
            highlightcolor=_swm().ACCENT,
            font=(self.app.mono, 9),
        )
        pct_entry.pack(side="left", ipady=s(2))
        pct_entry.insert(
            0,
            ("%.2f" % existing_pct).rstrip("0").rstrip(".") if existing_pct else "5",
        )

        def submit_pct(val_override: float | None = None) -> None:
            if val_override is not None:
                val: float | None = val_override
            else:
                raw = (pct_entry.get() or "").strip().replace(",", ".").replace("%", "")
                val = _to_float(raw)
            if val is None or val <= 0 or val > 1000:
                error.config(text="Geçerli bir yüzde gir (ör. 5).")
                pct_entry.focus_set()
                return
            self.app.set_chart_alarm(self.symbol, "pct", val)
            self.render()
            dlg.destroy()

        for preset in (3, 5, 10):
            _swm().modern_button(
                pct_row,
                text="±%%%d" % preset,
                bg=_swm().BTN,
                fg=_swm().FG,
                font=("Segoe UI", 7, "bold"),
                padx=s(6),
                pady=s(2),
                command=lambda p=preset: submit_pct(float(p)),
            ).pack(side="left", padx=(s(4), 0))
        _swm().modern_button(
            pct_row,
            text="±% Kur",
            bg=_swm().ACCENT,
            fg="#ffffff",
            font=("Segoe UI", 7, "bold"),
            padx=s(8),
            pady=s(2),
            command=lambda: submit_pct(),
        ).pack(side="right")

        _swm().modern_button(
            dlg,
            text="İptal",
            bg=_swm().BTN,
            fg=_swm().FG,
            bd=0,
            activebackground=_swm().BTN_HOVER,
            activeforeground=_swm().FG,
            font=("Segoe UI", 8),
            cursor="hand2",
            command=dlg.destroy,
        ).pack(fill="x", padx=s(14), pady=(0, s(12)), ipady=s(3))
        def submit_above(_event: tk.Event) -> str:
            submit("above")
            return "break"

        dlg.bind("<Return>", submit_above)
        dlg.bind("<Escape>", lambda e: dlg.destroy())
        dlg.bind(
            "<Destroy>",
            lambda e: (
                setattr(self, "_alarm_dialog", None) if e.widget is dlg else None
            ),
        )
        dlg.update_idletasks()
        w = s(330)
        h = dlg.winfo_reqheight()
        sm = ctypes.windll.user32.GetSystemMetrics
        dlg.geometry("%dx%d+%d+%d" % (w, h, sm(0) // 2 - w // 2, sm(1) // 2 - h // 2))
        entry.focus_set()
        entry.select_range(0, "end")
        return dlg

    def _draw_alarm_lines(self, info: dict[str, Any], lo: float, hi: float, rng: float, pad: float, x2: float, y1: float, y2: float) -> None:
        """Grafikte kayıtlı üst/alt alarm seviyelerini çiz."""
        rules = (self.app.cfg.get("alarms") or {}).get(self.symbol) or {}
        cur = info.get("currency") or "USD"
        p = getattr(self, "_plot", None)
        raw_lo = p.get("raw_lo", lo) if p else lo
        raw_hi = p.get("raw_hi", hi) if p else hi
        for kind, label in (("above", "üst alarm"), ("below", "alt alarm")):
            value = _to_float(rules.get(kind))
            if value is None or raw_hi <= raw_lo:
                continue
            if value > raw_hi:
                self.canvas.create_text(
                    pad + self.s(2),
                    y1 + self.s(4),
                    text="↑ %s" % fmt_money(value, cur),
                    anchor="w",
                    fill=_swm().AMBER,
                    font=("Segoe UI", 6, "bold"),
                )
                continue
            if value < raw_lo:
                self.canvas.create_text(
                    pad + self.s(2),
                    y2 - self.s(4),
                    text="↓ %s" % fmt_money(value, cur),
                    anchor="w",
                    fill=_swm().AMBER,
                    font=("Segoe UI", 6, "bold"),
                )
                continue
            y = self._chart_y(value)
            if y is None:
                y = y2 - (value - raw_lo) / ((raw_hi - raw_lo) or 1.0) * (y2 - y1)
            self.canvas.create_line(pad, y, x2, y, fill=_swm().AMBER, dash=(2, 3))
            self.canvas.create_text(
                pad + self.s(2),
                y - self.s(4),
                text=label,
                anchor="w",
                fill=_swm().AMBER,
                font=("Segoe UI", 6, "bold"),
            )

    def _draw_position_lines(self, info: dict[str, Any], lo: float, hi: float, rng: float, pad: float, x2: float, y1: float, y2: float) -> None:
        """Portföyde hedef ve ortalama maliyet varsa grafikte çizgi (dışındaysa ok) göster."""
        rec = (self.app.cfg.get("positions") or {}).get(self.symbol) or {}
        cur = info.get("currency") or "USD"
        p = getattr(self, "_plot", None)
        raw_lo = p.get("raw_lo", lo) if p else lo
        raw_hi = p.get("raw_hi", hi) if p else hi
        top_slot = 1 if self.compare_var.get() else 0
        bot_slot = 0
        for key, label, color in (
            ("target", "hedef", _swm().ACCENT),
            ("avg", "maliyet", _swm().DIM),
        ):
            value = _to_float(rec.get(key))
            if value is None or raw_hi <= raw_lo:
                continue
            if value > raw_hi:
                self.canvas.create_text(
                    x2 - self.s(2),
                    y1 + self.s(4 + top_slot * 9),
                    text="↑ %s %s" % (label, fmt_money(value, cur)),
                    anchor="e",
                    fill=color,
                    font=("Segoe UI", 6, "bold"),
                    tags=("posline",),
                )
                top_slot += 1
                continue
            if value < raw_lo:
                self.canvas.create_text(
                    x2 - self.s(2),
                    y2 - self.s(4 + bot_slot * 9),
                    text="↓ %s %s" % (label, fmt_money(value, cur)),
                    anchor="e",
                    fill=color,
                    font=("Segoe UI", 6, "bold"),
                    tags=("posline",),
                )
                bot_slot += 1
                continue
            y = self._chart_y(value)
            if y is None:
                y = y2 - (value - raw_lo) / ((raw_hi - raw_lo) or 1.0) * (y2 - y1)
            self.canvas.create_line(
                pad, y, x2, y, fill=color, dash=(3, 4), tags=("posline",)
            )
            self.canvas.create_text(
                pad + self.s(2),
                y - self.s(4),
                text=label,
                anchor="w",
                fill=color,
                font=("Segoe UI", 6),
                tags=("posline",),
            )

    def _draw_mode_btn(self, x2: float, y1: float, y2: float) -> None:
        label = "mum" if self.mode == "line" else "çizgi"
        self.canvas.create_text(
            x2,
            (y1 + y2) / 2.0,
            text=label,
            anchor="e",
            fill=_swm().ACCENT if self.mode == "candle" else _swm().MUTED,
            font=("Segoe UI", 7, "bold"),
            tags=("modebtn",),
        )

    def toggle_mode(self) -> None:
        if self._closed:
            return
        self.mode = "candle" if self.mode == "line" else "line"
        self.render()

    def _benchmark_symbol(self) -> str:
        """Profilin karşılaştırma sembolü (ABD: SPY, BIST: XU100.IS)."""
        info = self.app.last.get(self.symbol) or {}
        return benchmark_symbol(exchange_profile(info, self.symbol))

    def _compare_target(self) -> str:
        """Karşılaştırma hedefi: seçili izleme listesi sembolü ya da endeks."""
        var = getattr(self, "compare_sym_var", None)
        pick = var.get() if var is not None else ""
        symbols = self.app.cfg.get("symbols") or []
        if pick and pick in symbols and pick != self.symbol:
            return pick
        return self._benchmark_symbol()

    def _toggle_log(self) -> None:
        if self._closed:
            return
        self._save_chart_prefs()
        self._hover_idx = None
        self.render()

    def _toggle_compare(self) -> None:
        if self._closed:
            return
        if self.compare_var.get():
            self._ensure_bench()
        self.render()

    def _toggle_compare_target(self) -> None:
        """Hedef seçimi değişti: karşılaştırmayı açık tut, seriyi tazele."""
        if self._closed:
            return
        self.compare_var.set(True)
        self._ensure_bench()
        self.render()

    def _ensure_bench(self) -> None:
        """Karşılaştırma serisini tembel ve önbellekli çeker.

        İzleme listesindeki bir sembol 1G görünümünde seçildiyse ağ isteği
        yapılmaz — döngüden gelen spark serisi kullanılır.
        """
        if not self.compare_var.get():
            return
        tf = self.tf
        symbol = self._compare_target()
        key = "%s:%s" % (symbol, tf)
        now = time.time()
        if self.bench.get(key) and now - self.bench_ts.get(key, 0) < 300:
            return
        if self.bench_loading == key:
            return
        if tf == "1D" and symbol in (self.app.cfg.get("symbols") or []):
            info = self.app.last.get(symbol) or {}
            closes = list(info.get("spark") or [])
            if len(closes) > 1:
                self.bench[key] = {
                    "closes": closes,
                    "times": list(info.get("spark_times") or []),
                }
                self.bench_ts[key] = now
                return
        self.bench_loading = key

        def work() -> None:
            try:
                data = _swm().fetch_series(symbol, tf)
            except Exception:
                data = None
            try:
                self._res.put(("bench:" + key, data))
            except Exception:
                pass

        threading.Thread(target=work, daemon=True).start()

    def _draw_axis(self, chart_x2: Any, x2: float, y1: float, y2: float) -> None:
        if not self._plot:
            return
        p = self._plot
        raw_lo = p.get("raw_lo", p["lo"])
        raw_hi = p.get("raw_hi", p["hi"])
        if p.get("log") and raw_lo > 0:
            mid = math.sqrt(raw_lo * raw_hi)
        else:
            mid = (raw_hi + raw_lo) / 2.0
        for frac, val in ((0.0, raw_hi), (0.5, mid), (1.0, raw_lo)):
            y = y1 + (y2 - y1) * frac
            self.canvas.create_text(
                x2,
                y,
                text="%.2f" % val,
                anchor="e",
                fill=_swm().DIM,
                font=("Segoe UI", 6),
            )

    def render(self) -> None:
        if self._closed:
            return
        c, s = self.canvas, self.s
        W, H = s(self.WIDTH), s(self.HEIGHT)
        has_news = bool(getattr(self, "has_news", False))
        show_news = has_news and not getattr(self, "news_collapsed", False)
        if show_news:
            content_off = 0 if self.news_side == "right" else s(340)
            pad = content_off + s(16)
            x2 = content_off + s(284)
        else:
            pad = s(16)
            x2 = W - pad
        c.delete("all")
        self._hov_items.clear()
        self._hov_mode = ""
        if getattr(self, "_native_dwm", False):
            self.win.configure(bg=_swm().CARD)
            c.configure(bg=_swm().CARD)
            _swm().update_borderless_dwm_border(self.win, border_color=_swm().DIVIDER)
            c.create_rectangle(0, 0, W, H, fill=_swm().CARD, outline="")
        else:
            r = s(14)
            if getattr(self, "_win10_rgn", False):
                self.win.configure(bg=_swm().CARD)
                c.configure(bg=_swm().CARD)
            _swm().round_rect(
                c, 0, 0, W - 1, H - 1, r, fill=_swm().CARD, outline=_swm().DIVIDER
            )
            _swm().round_rect(
                c,
                1,
                1,
                W - 2,
                H - 2,
                max(2, r - 1),
                fill="",
                outline=_swm().blend_color(_swm().FG, _swm().CARD, 0.90),
            )
            if getattr(self, "_win10_rgn", False):
                _swm().apply_win10_round_region(self.win, W, H, r)

        info = self.app.last.get(self.symbol) or {}
        cur = info.get("currency") or "USD"
        price = info.get("price")
        pct = info.get("change_pct")
        ext = (
            info.get("ext_session")
            if self.app.cfg.get("extended_hours", True)
            else None
        )
        ext_price, ext_pct = info.get("ext_price"), info.get("ext_change_pct")
        use_ext = (
            ext in ("pre", "post") and ext_price is not None and ext_pct is not None
        )
        # Seans dışında büyük fiyat/rozet canlı seans dışı değeri gösterir
        disp_price = ext_price if use_ext else price
        disp_pct = ext_pct if use_ext else pct
        up = (disp_pct or 0) >= 0
        col = _swm().GREEN if up else _swm().RED
        bg = _swm().GREEN_DIM if up else _swm().RED_DIM

        c.create_text(
            pad,
            s(20),
            text=self.symbol,
            anchor="w",
            fill=_swm().FG,
            font=("Segoe UI", 11, "bold"),
        )
        if has_news and not show_news:
            c.create_text(
                x2 - s(14),
                s(20),
                text="HABER",
                anchor="e",
                fill=_swm().ACCENT,
                font=("Segoe UI", 7, "bold"),
                tags=("newsopen",),
            )
        c.create_text(
            x2,
            s(9),
            text="✕",
            anchor="ne",
            fill=_swm().DIM,
            font=("Segoe UI", 9),
            tags=("dclose",),
        )
        name = info.get("name") or "—"
        if len(name) > 42:
            name = name[:41] + "…"
        c.create_text(
            pad, s(39), text=name, anchor="w", fill=_swm().MUTED, font=("Segoe UI", 7)
        )

        c.create_text(
            pad,
            s(70),
            text=fmt_money(disp_price, cur),
            anchor="w",
            fill=_swm().FG,
            font=(self.app.mono, 19, "bold"),
        )
        if disp_pct is not None:
            pct_txt = ("▲ " if up else "▼ ") + "%+.2f%%" % disp_pct
            if use_ext:
                pct_txt = "%s %s" % (SESSION_LABEL.get(str(ext), ""), pct_txt)
            pw = self.app.font_pct.measure(pct_txt) + s(16)
            ph = s(19)
            py1 = s(61)
            _swm().round_rect(c, x2 - pw, py1, x2, py1 + ph, ph // 2, fill=bg)
            c.create_text(
                x2 - pw / 2.0,
                py1 + ph / 2.0,
                text=pct_txt,
                fill=col,
                font=("Segoe UI", 8, "bold"),
            )
        change = info.get("change_abs")
        if use_ext and pct is not None:
            # Seans dışı: son normal seans kapanışı ve değişimi
            line = "son kapanış %s (%+.2f%%)" % (fmt_money(price, cur), pct)
        elif change is not None:
            line = "bugün %+.2f" % change
        else:
            line = None
        if line:
            c.create_text(
                pad,
                s(95),
                text=line,
                anchor="w",
                fill=_swm().MUTED,
                font=("Segoe UI", 7),
            )

        self._draw_tabs(pad, s(108), s(128))
        self._draw_mode_btn(x2, s(108), s(128))

        # grafik (seçilen zaman aralığı)
        sy1, sy2 = s(140), s(202)
        chart_x2 = x2 - s(28)
        data = self._chart_data()
        chart_col = col
        if self.tf != "1D" and len(data["closes"]) > 1:
            chart_col = (
                _swm().GREEN if data["closes"][-1] >= data["closes"][0] else _swm().RED
            )
        self._draw_chart(pad, chart_x2, sy1, sy2, info, chart_col)
        self._draw_axis(chart_x2, x2, sy1, sy2)
        ody = float(s(32) * self._osc_count())
        self._ody = ody
        if ody:
            self._draw_oscillators(pad, chart_x2, s(218))

        # eksen etiketleri
        stamps = (self._plot or {}).get("stamps") or data["times"]
        if self.tf == "1D":
            left_lbl = "gün içi"
            if stamps:
                last = stamps[-1]
                right_lbl = datetime.datetime.fromtimestamp(last).strftime("%H:%M")
                if time.time() - last < 600:
                    right_lbl = "şimdi"
            else:
                right_lbl = "—"
        else:
            left_lbl = right_lbl = "—"
            if stamps:
                fmt = "%d.%m.%y" if self.tf == "1Y" else "%d.%m"
                left_lbl = datetime.datetime.fromtimestamp(stamps[0]).strftime(fmt)
                right_lbl = datetime.datetime.fromtimestamp(stamps[-1]).strftime(fmt)
        c.create_text(
            pad,
            s(212),
            text=left_lbl,
            anchor="w",
            fill=_swm().DIM,
            font=("Segoe UI", 6),
            tags=("axislbl",),
        )
        c.create_text(
            chart_x2,
            s(212),
            text=right_lbl,
            anchor="e",
            fill=_swm().DIM,
            font=("Segoe UI", 6),
            tags=("axislbl",),
        )

        c.create_line(pad, s(226) + ody, x2, s(226) + ody, fill=_swm().DIVIDER)

        def pair(y: float, label: str, value: Any, vcol: Any=_swm().FG) -> None:
            c.create_text(
                pad, y, text=label, anchor="w", fill=_swm().MUTED, font=("Segoe UI", 8)
            )
            c.create_text(
                x2, y, text=value, anchor="e", fill=vcol, font=("Segoe UI", 8, "bold")
            )

        day_lo, day_hi = info.get("day_low"), info.get("day_high")
        prev_val = previous_close_value(
            info, self.app.cfg.get("extended_hours", True)
        )
        pair(
            s(243) + ody,
            "Gün aralığı",
            (
                "{:.2f} – {:.2f}".format(day_lo, day_hi)
                if day_lo is not None and day_hi is not None
                else "—"
            ),
        )
        self._range_bar(
            pad,
            x2,
            s(252) + ody,
            day_lo,
            day_hi,
            price,
            col,
            ticks=((info.get("open"), _swm().MUTED), (prev_val, _swm().AMBER)),
        )
        pair(s(274) + ody, "Açılış", fmt_money(info.get("open"), cur))
        pair(
            s(296) + ody,
            "Önceki kapanış",
            fmt_money(prev_val, cur),
        )
        pair(s(318) + ody, "Hacim", fmt_volume(info.get("volume")))
        lo52, hi52 = info.get("low_52w"), info.get("high_52w")
        pos_rec = (self.app.cfg.get("positions") or {}).get(self.symbol) or {}
        pair(
            s(340) + ody,
            "52 hafta",
            (
                "{:.2f} – {:.2f}".format(lo52, hi52)
                if lo52 is not None and hi52 is not None
                else "—"
            ),
        )
        self._range_bar(
            pad,
            x2,
            s(349) + ody,
            lo52,
            hi52,
            price,
            _swm().ACCENT,
            ticks=((pos_rec.get("avg"), _swm().MUTED), (pos_rec.get("target"), _swm().AMBER)),
        )

        c.create_line(pad, s(366) + ody, x2, s(366) + ody, fill=_swm().DIVIDER)
        state = _swm().MARKET_STATE_LABEL.get(
            (info.get("market_state") or "").upper(), ""
        )
        event_txt = ""
        splits = info.get("splits") or []
        divs = info.get("dividends") or []
        if splits:
            _ts, num, den = splits[-1]
            event_txt = "B %g:%g" % (num, den)
        elif divs:
            event_txt = "T %.2f" % divs[-1][1]
        meta_txt = " · ".join(
            x for x in (info.get("exchange"), cur, state, event_txt) if x
        )
        c.create_text(
            pad,
            s(381) + ody,
            text=meta_txt or "—",
            anchor="w",
            fill=_swm().DIM,
            font=("Segoe UI", 7),
        )
        when = info.get("quote_ts")
        if when:
            try:
                stamp = datetime.datetime.fromtimestamp(float(when))
                right_txt = (
                    stamp.strftime("%H:%M")
                    if stamp.date() == datetime.date.today()
                    else stamp.strftime("%d.%m %H:%M")
                )
            except (OverflowError, OSError, ValueError):
                right_txt = "—"
        else:
            right_txt = datetime.datetime.now().strftime("%H:%M")
        c.create_text(
            x2,
            s(381) + ody,
            text=right_txt,
            anchor="e",
            fill=_swm().DIM,
            font=("Segoe UI", 7),
        )
        self._tech_strip(pad, x2, s(399) + ody, info, price)
        view = list(getattr(self.app, "_view_symbols", None) or [])
        series = {
            sym: ((self.app.last.get(sym) or {}).get("spark") or []) for sym in view
        }
        corr = widget_features.top_correlations(series, self.symbol, 2)
        if len(series) >= 2:
            ctxt = (
                "Kor: " + " · ".join("%s %+.2f" % (sym, val) for sym, val in corr)
                if corr
                else "Korelasyon matrisi"
            )
            c.create_text(
                pad,
                s(416) + ody,
                text=ctxt,
                anchor="w",
                fill=_swm().ACCENT,
                font=("Segoe UI", 7, "bold"),
                tags=("corr_open",),
            )
        if show_news:
            c.create_line(s(320), s(14), s(320), H - s(14), fill=_swm().DIVIDER)
            nx1, nx2 = self._news_bounds()
            self._draw_news(nx1, nx2, H)

    def _news_bounds(self) -> tuple[int, int]:
        if not self._show_news():
            return 0, 0
        if self.news_side == "right":
            return self.s(340), self.s(624)
        return self.s(16), self.s(300)

    def _draw_news(self, x1: float, x2: float, H: Any) -> None:
        detail_news_ui.draw_news(self, x1, x2, H)

    def _open_news(self, url: str) -> None:
        # Yalnızca web şemaları: beslemeden javascript:/file: gelmesin
        if not url or not url.startswith(("http://", "https://")):
            return
        try:
            webbrowser.open(url)
        except (OSError, webbrowser.Error) as exc:
            log.debug("haber tarayıcıda açılamadı: %s", exc)
