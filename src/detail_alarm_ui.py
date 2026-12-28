"""Detay paneli grafik sağ tık menüsü ve hızlı fiyat / ±% alarm penceresi.

`DetailPanel` sınıfına metot olarak bağlanır. Tema renklerini tipli
`stock_widget.THEME` nesnesinden okur.
"""
from __future__ import annotations

import ctypes
import sys
import tkinter as tk
from typing import Any

from chart_levels import (
    DEFAULT_LEVEL_COLOR,
    LEVEL_PRESETS,
    MAX_LEVELS_PER_SYMBOL,
    clean_chart_levels,
    clean_level_color,
    clean_level_label,
    make_level,
)
from chart_math import alarm_hit_count, chart_price_at
from data_parse import _to_float
from formatting import fmt_money
import ui_kit


def _swm() -> Any:
    return sys.modules["stock_widget"]


def on_chart_right_click(self: Any, event: tk.Event) -> None:
    """Grafikte sağ tık: seviyeden veya elle fiyat girerek alarm kur."""
    if self._closed:
        return
    sw = _swm()
    t = sw.THEME
    p = self._plot
    price = None
    if p:
        price = sw.round_chart_price(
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
        bg=t.menu_bg,
        fg=t.fg,
        activebackground=t.menu_active,
        activeforeground=t.fg,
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
    menu.add_command(
        label="Fiyat seviyesi / not çiz…",
        command=lambda: self._open_level_dialog(price),
    )
    levels = (self.app.cfg.get("chart_levels") or {}).get(self.symbol) or []
    if levels:
        menu.add_command(
            label="Seviyeleri temizle",
            command=self._clear_chart_levels,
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
        bg=t.menu_bg,
        fg=t.fg,
        activebackground=t.menu_active,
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


def open_alarm_dialog(self: Any, price: float | None = None) -> tk.Toplevel:
    """Grafik aralığından bağımsız olarak elle alarm fiyatı gir."""
    dlg = getattr(self, "_alarm_dialog", None)
    if dlg is not None and dlg.winfo_exists():
        dlg.deiconify()
        dlg.lift()
        dlg.focus_set()
        return dlg
    sw = _swm()
    t = sw.THEME
    s = self.s
    dlg = tk.Toplevel(self.win)
    self._alarm_dialog = dlg
    dlg.configure(bg=t.card)
    dlg.attributes("-topmost", True)
    dlg.transient(self.win)
    dlg.title("Alarm fiyatı")
    dlg.resizable(False, False)
    try:
        dlg.iconbitmap(sw.ICON_FILE)
    except tk.TclError:
        pass
    ui_kit.dark_title_bar(dlg)
    ui_kit.dialog_header(
        dlg,
        "Alarm fiyatı",
        pad=s(14),
        subtitle="Grafik aralığının dışında bir seviye de olabilir.",
        badge=self.symbol,
    )
    entry = ui_kit.modern_entry(
        dlg,
        bg=t.raised,
        fg=t.fg,
        insertbackground=t.fg,
        relief="flat",
        font=(self.app.mono, 11),
        justify="right",
        width=14,
        highlightthickness=1,
        highlightbackground=t.entry_border,
        highlightcolor=t.accent,
    )
    entry.pack(fill="x", padx=s(14), ipady=s(5))
    info = self.app.last.get(self.symbol) or {}
    initial = price if price is not None else _to_float(info.get("price"))
    if initial is not None:
        entry.insert(0, ("%.4f" if initial < 1 else "%.2f") % initial)
    error = tk.Label(
        dlg,
        text="",
        bg=t.card,
        fg=t.red,
        font=self.app.f_foot,
        anchor="w",
    )
    error.pack(fill="x", padx=s(14), pady=(s(3), 0))

    hist_hint = tk.Label(
        dlg,
        text="",
        bg=t.card,
        fg=t.dim,
        font=ui_kit.ui_font(7),
        anchor="w",
    )
    hist_hint.pack(fill="x", padx=s(14), pady=(0, s(2)))

    def _history_series() -> tuple[list[float], str]:
        cur_tf = getattr(self, "tf", "")
        order = [cur_tf] + [k for k in ("1A", "1Y", "1H") if k != cur_tf]
        for tf_key in order:
            if tf_key not in ("1A", "1Y", "1H"):
                continue
            sdata = (getattr(self, "series", None) or {}).get(tf_key)
            if isinstance(sdata, dict) and len(sdata.get("closes") or ()) >= 5:
                return list(sdata["closes"]), tf_key
        spark = info.get("spark") or []
        return (list(spark), "1G") if len(spark) >= 5 else ([], "")

    def _update_hist_hint(*_args: Any) -> None:
        closes, span_lbl = _history_series()
        if not closes:
            hist_hint.config(text="")
            return
        raw = (entry.get() or "").strip().replace(",", ".")
        val = _to_float(raw)
        if val is None or val <= 0:
            hist_hint.config(text="")
            return
        cur_p = _to_float(info.get("price")) or closes[-1]
        kind = "above" if val >= cur_p else "below"
        hits = alarm_hit_count(closes, val, kind)
        span_disp = sw.i18n.tr(span_lbl)
        if hits == 1:
            hist_hint.config(
                text=sw.i18n.tr("Geçmiş (%s): bu seviye 1 kez geçildi") % span_disp,
                fg=t.muted,
            )
        elif hits > 1:
            hist_hint.config(
                text=sw.i18n.tr("Geçmiş (%s): bu seviye %d kez geçildi") % (span_disp, hits),
                fg=t.amber if hits >= 3 else t.muted,
            )
        else:
            hist_hint.config(
                text=sw.i18n.tr("Geçmiş (%s): bu seviye henüz geçilmedi") % span_disp,
                fg=t.dim,
            )

    entry.bind("<KeyRelease>", _update_hist_hint)
    _update_hist_hint()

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

    buttons = tk.Frame(dlg, bg=t.card)
    buttons.pack(fill="x", padx=s(14), pady=(s(4), s(6)))
    ui_kit.modern_button(
        buttons,
        text="Üstünde alarm kur",
        bg=t.accent,
        fg="#ffffff",
        bd=0,
        activebackground=t.accent_hover,
        activeforeground="#ffffff",
        font=ui_kit.ui_font(8, "bold"),
        cursor="hand2",
        command=lambda: submit("above"),
    ).pack(side="left", expand=True, fill="x", ipady=s(4))
    ui_kit.modern_button(
        buttons,
        text="Altında alarm kur",
        bg=t.accent,
        fg="#ffffff",
        bd=0,
        activebackground=t.accent_hover,
        activeforeground="#ffffff",
        font=ui_kit.ui_font(8, "bold"),
        cursor="hand2",
        command=lambda: submit("below"),
    ).pack(side="left", expand=True, fill="x", padx=(s(5), 0), ipady=s(4))

    pct_card = ui_kit.modern_card(dlg)
    pct_card.pack(fill="x", padx=s(14), pady=(s(2), s(6)))
    tk.Label(
        pct_card,
        text="GÜNLÜK ±% DEĞİŞİM ALARMI",
        bg=t.raised,
        fg=t.muted,
        font=ui_kit.ui_font(7, "bold"),
        anchor="w",
    ).pack(fill="x", padx=s(8), pady=(s(6), s(3)))
    pct_row = tk.Frame(pct_card, bg=t.raised)
    pct_row.pack(fill="x", padx=s(8), pady=(0, s(7)))
    existing_pct = _to_float(
        ((self.app.cfg.get("alarms") or {}).get(self.symbol) or {}).get("pct")
    )
    pct_entry = ui_kit.modern_entry(
        pct_row,
        width=6,
        bg=t.card,
        fg=t.fg,
        insertbackground=t.fg,
        bd=0,
        highlightthickness=1,
        highlightbackground=t.divider,
        highlightcolor=t.accent,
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
        ui_kit.modern_button(
            pct_row,
            text="±%%%d" % preset,
            bg=t.btn,
            fg=t.fg,
            font=ui_kit.ui_font(7, "bold"),
            padx=s(6),
            pady=s(2),
            command=lambda p=preset: submit_pct(float(p)),
        ).pack(side="left", padx=(s(4), 0))
    ui_kit.modern_button(
        pct_row,
        text="±% Kur",
        bg=t.accent,
        fg="#ffffff",
        font=ui_kit.ui_font(7, "bold"),
        padx=s(8),
        pady=s(2),
        command=lambda: submit_pct(),
    ).pack(side="right")

    ui_kit.modern_button(
        dlg,
        text="İptal",
        bg=t.btn,
        fg=t.fg,
        bd=0,
        activebackground=t.btn_hover,
        activeforeground=t.fg,
        font=ui_kit.ui_font(8),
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


def add_chart_level(
    self: Any,
    price: float,
    label: str = "",
    color: str = DEFAULT_LEVEL_COLOR,
) -> dict[str, Any] | None:
    """Sembol için yeni bir kalıcı fiyat seviyesi ekler, kaydeder ve grafiği çizer."""
    sw = _swm()
    val = sw.round_chart_price(price)
    if val is None or val <= 0:
        return None
    lvl = make_level(val, clean_level_label(label), clean_level_color(color))
    levels_map = dict(self.app.cfg.get("chart_levels") or {})
    existing = [dict(x) for x in (levels_map.get(self.symbol) or [])]
    if len(existing) >= MAX_LEVELS_PER_SYMBOL:
        existing = existing[-(MAX_LEVELS_PER_SYMBOL - 1) :]
    existing.append(lvl)
    levels_map[self.symbol] = existing
    self.app.cfg["chart_levels"] = clean_chart_levels(levels_map)
    sw.save_config(self.app.cfg)
    self.render()
    return lvl


def clear_chart_levels(self: Any) -> None:
    """Semboldeki tüm özel fiyat seviyelerini temizler; mümkünse Geri Al şeridi gösterir."""
    sw = _swm()
    levels_map = dict(self.app.cfg.get("chart_levels") or {})
    prev_levels = [dict(x) for x in (levels_map.get(self.symbol) or [])]
    if not prev_levels:
        return
    levels_map.pop(self.symbol, None)
    self.app.cfg["chart_levels"] = clean_chart_levels(levels_map)
    sw.save_config(self.app.cfg)
    self.render()
    toast_fn = getattr(self.app, "show_undo_toast", None)
    if callable(toast_fn):
        sym = self.symbol

        def _undo_levels() -> None:
            restored = dict(self.app.cfg.get("chart_levels") or {})
            restored[sym] = [dict(x) for x in prev_levels]
            self.app.cfg["chart_levels"] = clean_chart_levels(restored)
            sw.save_config(self.app.cfg)
            if not getattr(self, "_closed", True):
                self.render()

        toast_fn("%s seviyeleri temizlendi" % sym, _undo_levels)


def open_level_dialog(self: Any, price: float | None = None) -> tk.Toplevel:
    """Kompakt fiyat seviyesi / not çizim diyaloğu."""
    dlg = getattr(self, "_level_dialog", None)
    if dlg is not None and dlg.winfo_exists():
        dlg.deiconify()
        dlg.lift()
        dlg.focus_set()
        return dlg
    sw = _swm()
    t = sw.THEME
    s = self.s
    dlg = tk.Toplevel(self.win)
    self._level_dialog = dlg
    dlg.configure(bg=t.card)
    dlg.attributes("-topmost", True)
    dlg.transient(self.win)
    dlg.title("Fiyat seviyesi")
    dlg.resizable(False, False)
    try:
        dlg.iconbitmap(sw.ICON_FILE)
    except tk.TclError:
        pass
    ui_kit.dark_title_bar(dlg)
    ui_kit.dialog_header(
        dlg,
        "Fiyat seviyesi",
        pad=s(14),
        badge=self.symbol,
    )
    price_entry = ui_kit.modern_entry(
        dlg,
        bg=t.raised,
        fg=t.fg,
        insertbackground=t.fg,
        relief="flat",
        font=(self.app.mono, 11),
        justify="right",
        width=14,
        highlightthickness=1,
        highlightbackground=t.entry_border,
        highlightcolor=t.accent,
    )
    price_entry.pack(fill="x", padx=s(14), ipady=s(5))
    info = self.app.last.get(self.symbol) or {}
    initial = price if price is not None else _to_float(info.get("price"))
    if initial is not None and initial > 0:
        price_entry.insert(0, ("%.4f" if initial < 1 else "%.2f") % initial)

    selected: dict[str, str] = {"color": LEVEL_PRESETS[0][1]}
    preset_btns: list[tuple[tk.Button, str]] = []

    tk.Label(
        dlg,
        text="Renk",
        bg=t.card,
        fg=t.muted,
        font=ui_kit.ui_font(7, "bold"),
        anchor="w",
    ).pack(fill="x", padx=s(14), pady=(s(8), s(3)))

    preset_row = tk.Frame(dlg, bg=t.card)
    preset_row.pack(fill="x", padx=s(14))

    tk.Label(
        dlg,
        text="Etiket",
        bg=t.card,
        fg=t.muted,
        font=ui_kit.ui_font(7, "bold"),
        anchor="w",
    ).pack(fill="x", padx=s(14), pady=(s(8), s(3)))

    label_entry = ui_kit.modern_entry(
        dlg,
        bg=t.raised,
        fg=t.fg,
        insertbackground=t.fg,
        relief="flat",
        font=ui_kit.ui_font(9),
        width=20,
        highlightthickness=1,
        highlightbackground=t.entry_border,
        highlightcolor=t.accent,
    )
    label_entry.pack(fill="x", padx=s(14), ipady=s(4))
    label_entry.insert(0, sw.i18n.tr(LEVEL_PRESETS[0][0]))

    def _refresh_preset_styles() -> None:
        cur_col = selected["color"]
        for btn, col in preset_btns:
            if col == cur_col:
                btn.config(
                    bg=col,
                    fg=ui_kit.contrast_fg(col),
                    activebackground=col,
                    activeforeground=ui_kit.contrast_fg(col),
                    highlightbackground=col,
                )
            else:
                btn.config(
                    bg=t.btn,
                    fg=col,
                    activebackground=t.btn_hover,
                    activeforeground=col,
                    highlightbackground=t.divider,
                )

    def _pick_preset(preset_name: str, preset_color: str) -> None:
        selected["color"] = preset_color
        label_entry.delete(0, "end")
        label_entry.insert(0, sw.i18n.tr(preset_name))
        _refresh_preset_styles()

    for idx, (pname, pcol) in enumerate(LEVEL_PRESETS):
        def _make_cmd(name: str = pname, color: str = pcol) -> None:
            _pick_preset(name, color)

        btn = tk.Button(
            preset_row,
            text=pname,
            bg=t.btn,
            fg=pcol,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=t.divider,
            font=ui_kit.ui_font(7, "bold"),
            cursor="hand2",
            padx=s(4),
            pady=s(3),
            command=_make_cmd,
        )
        btn.pack(
            side="left",
            expand=True,
            fill="x",
            padx=(0 if idx == 0 else s(4), 0),
        )
        preset_btns.append((btn, pcol))
    _refresh_preset_styles()

    error = tk.Label(
        dlg,
        text="",
        bg=t.card,
        fg=t.red,
        font=self.app.f_foot,
        anchor="w",
    )
    error.pack(fill="x", padx=s(14), pady=(s(4), 0))

    def submit(_event: tk.Event | None = None) -> str | None:
        raw = (price_entry.get() or "").strip().replace(",", ".")
        val = _to_float(raw)
        if val is None or val <= 0:
            error.config(text="Geçerli, pozitif bir fiyat gir.")
            price_entry.focus_set()
            return "break"
        raw_lbl = (label_entry.get() or "").strip()
        # Eğer kullanıcı varsayılan İngilizce çeviri etiketini bırakmışsa
        # depolarken TR anahtarını koru; böylece dil değişiminde çevrilir.
        store_lbl = raw_lbl
        for pname, _pcol in LEVEL_PRESETS:
            if raw_lbl == sw.i18n.tr(pname):
                store_lbl = pname
                break
        self._add_chart_level(val, store_lbl, selected["color"])
        dlg.destroy()
        return "break"

    actions = tk.Frame(dlg, bg=t.card)
    actions.pack(fill="x", padx=s(14), pady=(s(6), s(12)))
    ui_kit.modern_button(
        actions,
        text="Kaydet",
        bg=t.accent,
        fg="#ffffff",
        bd=0,
        activebackground=t.accent_hover,
        activeforeground="#ffffff",
        font=ui_kit.ui_font(8, "bold"),
        cursor="hand2",
        command=submit,
    ).pack(side="left", expand=True, fill="x", ipady=s(4))
    ui_kit.modern_button(
        actions,
        text="İptal",
        bg=t.btn,
        fg=t.fg,
        bd=0,
        activebackground=t.btn_hover,
        activeforeground=t.fg,
        font=ui_kit.ui_font(8),
        cursor="hand2",
        command=dlg.destroy,
    ).pack(side="left", expand=True, fill="x", padx=(s(6), 0), ipady=s(4))

    dlg.bind("<Return>", submit)
    dlg.bind("<Escape>", lambda e: dlg.destroy())
    dlg.bind(
        "<Destroy>",
        lambda e: (
            setattr(self, "_level_dialog", None) if e.widget is dlg else None
        ),
    )
    dlg.update_idletasks()
    w = s(310)
    h = dlg.winfo_reqheight()
    try:
        sm = ctypes.windll.user32.GetSystemMetrics
        sx, sy = sm(0), sm(1)
    except Exception:
        sx, sy = dlg.winfo_screenwidth(), dlg.winfo_screenheight()
    dlg.geometry("%dx%d+%d+%d" % (w, h, sx // 2 - w // 2, sy // 2 - h // 2))
    price_entry.focus_set()
    price_entry.select_range(0, "end")
    return dlg
