"""Sağ tık diyalogları: ayarlar, sembol/grup/alarm/portföy editörleri.

`stock_widget.py`'den ayrılan UI fonksiyonları. İlk parametre `self` —
`StockWidget` örneği — olduğu için sinif içinde doğrudan metot olarak
bağlanır; `self` üzerinden erişilen her şey (cfg, last, yardımcı metotlar)
olduğu gibi çalışır. Renkler ve modül-içi yardımcılar `_swm()` ile çağrı
anında ana modülden okunur (tema değişimi için zorunlu).
"""

import ctypes  # noqa: F401  (bazı diyaloglarda ctypes.wintypes erişimi)
import datetime  # noqa: F401
import logging
import math
import queue
import sys
import threading
import time
import tkinter as tk
from functools import partial
from typing import TYPE_CHECKING, Any, Callable

if TYPE_CHECKING:
    from stock_widget import TkAnchor  # noqa: F401

import widget_features
from config_store import (
    MAX_SYMBOLS,
    clean_alarms,
    clean_symbol,
    clean_symbol_groups,
    clean_watchlists,
    history_change,
    history_series,
)
from formatting import fmt_money
from portfolio_logic import display_price, portfolio_allocation
from sw_types import QuoteDict  # noqa: F401

log = logging.getLogger("stockwidget")  # ana modülle aynı logger nesnesi


def _swm() -> Any:
    """Ana modül nesnesi — script modunda __main__ ile aynıdır."""
    mod = sys.modules.get("stock_widget")
    if mod is None:
        mod = sys.modules.get("__main__")
    return mod


def open_settings_editor(self) -> tk.Toplevel:
    dlg = self._settings_dlg
    if dlg is not None and dlg.winfo_exists():
        dlg.deiconify()
        dlg.lift()
        dlg.focus_set()
        return dlg
    dlg = tk.Toplevel(self.root)
    self._settings_dlg = dlg
    self._settings_pending = None
    dlg.configure(bg=_swm().CARD)
    dlg.attributes("-topmost", True)
    dlg.title("Ayarlar")
    dlg.resizable(False, False)
    dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
    try:
        dlg.iconbitmap(_swm().ICON_FILE)
    except tk.TclError:
        pass
    _swm().dark_title_bar(dlg)
    dlg.bind("<Escape>", lambda ev: dlg.destroy())
    dlg.bind("<Destroy>", lambda ev: self._settings_destroyed(ev, dlg))
    self._build_settings(dlg, center=True)
    return dlg


def _build_settings(self, dlg, center) -> None:
    s = self.s
    if center:
        self._settings_scroll = (0.0, 1.0)
    dlg.configure(bg=_swm().CARD)
    for child in dlg.winfo_children():
        child.destroy()
    self._settings_last_lbl = None
    self._settings_hotkey_lbl = None
    self._settings_status_lbl = None

    # ---- başlık ----
    head = tk.Frame(dlg, bg=_swm().CARD)
    head.pack(fill="x", padx=s(18), pady=(s(14), 0))
    tk.Label(
        head,
        text="Ayarlar",
        bg=_swm().CARD,
        fg=_swm().FG,
        font=("Segoe UI", 12, "bold"),
    ).pack(side="left")
    tk.Label(
        head,
        text=_swm().APP_VERSION,
        bg=_swm().RAISED,
        fg=_swm().MUTED,
        font=("Segoe UI", 6, "bold"),
    ).pack(side="left", padx=(s(8), 0), ipadx=s(4), ipady=s(1))
    tk.Label(
        dlg,
        text="Değişiklikler anında uygulanır.",
        bg=_swm().CARD,
        fg=_swm().DIM,
        font=self.f_foot,
    ).pack(anchor="w", padx=s(18), pady=(s(2), s(6)))

    # ---- kaydırılabilir gövde ----
    holder = tk.Frame(dlg, bg=_swm().CARD)
    holder.pack(fill="both", expand=True, padx=s(18))
    canvas = tk.Canvas(holder, bg=_swm().CARD, highlightthickness=0, bd=0)
    canvas.pack(side="left", fill="both", expand=True)
    vs = _swm().modern_scrollbar(
        holder,
        orient="vertical",
        command=canvas.yview,
        width=s(9),
        bg=_swm().CARD,
        troughcolor=_swm().CARD,
        bd=0,
        relief="flat",
        activebackground=_swm().BTN,
        highlightthickness=0,
    )
    body = tk.Frame(canvas, bg=_swm().CARD)
    win_id = canvas.create_window((0, 0), window=body, anchor="nw")
    body.bind(
        "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
    )
    canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win_id, width=e.width))

    body.grid_columnconfigure(0, weight=1, uniform="col")
    body.grid_columnconfigure(1, weight=1, uniform="col")
    left_col = tk.Frame(body, bg=_swm().CARD)
    left_col.grid(row=0, column=0, sticky="nsew", padx=(0, s(5)))
    right_col = tk.Frame(body, bg=_swm().CARD)
    right_col.grid(row=0, column=1, sticky="nsew", padx=(s(5), 0))

    # ---- ortak parçalar ----
    def section(parent, title):
        tk.Label(
            parent,
            text=title,
            bg=_swm().CARD,
            fg=_swm().DIM,
            font=("Segoe UI", 6, "bold"),
            anchor="w",
        ).pack(fill="x", padx=s(2), pady=(s(10), s(3)))
        card = tk.Frame(
            parent,
            bg=_swm().RAISED,
            highlightthickness=1,
            highlightbackground=_swm().DIVIDER,
        )
        card.pack(fill="x")
        return card

    def add_row(card, title, hint=None, last=False):
        row = tk.Frame(card, bg=_swm().RAISED)
        row.pack(fill="x")
        left = tk.Frame(row, bg=_swm().RAISED)
        left.pack(side="left", padx=(s(11), s(4)), pady=s(6))
        tk.Label(
            left,
            text=title,
            bg=_swm().RAISED,
            fg=_swm().FG,
            font=("Segoe UI", 9),
            anchor="w",
        ).pack(anchor="w")
        hint_lbl = None
        if hint:
            hint_lbl = tk.Label(
                left,
                text=hint,
                bg=_swm().RAISED,
                fg=_swm().DIM,
                font=("Segoe UI", 7),
                anchor="w",
                justify="left",
            )
            hint_lbl.pack(anchor="w", pady=(s(1), 0))
        if not last:
            tk.Frame(card, bg=_swm().DIVIDER, height=1).pack(fill="x", padx=s(11))
        return row, hint_lbl

    def segmented(parent, options, getter, on_pick):
        box = tk.Frame(parent, bg=_swm().RAISED)
        cells = {}
        for label, value in options:
            cell = tk.Frame(box, bg=_swm().RAISED)
            cell.pack(side="left", padx=(s(1), 0))
            btn = _swm().modern_button(
                cell,
                text=label,
                bd=0,
                relief="flat",
                bg=_swm().RAISED,
                fg=_swm().MUTED,
                activebackground=_swm().RAISED,
                activeforeground=_swm().FG,
                font=("Segoe UI", 8),
                cursor="hand2",
                padx=s(5),
                pady=s(2),
                command=partial(on_pick, value),
            )
            btn.pack()
            line = tk.Frame(cell, bg=_swm().RAISED, height=s(2))
            line.pack(fill="x", padx=s(3))
            cells[value] = (btn, line)
        cur = getter()
        for value, (btn, line) in cells.items():
            sel = value == cur
            btn.configure(
                fg=_swm().FG if sel else _swm().MUTED,
                font=("Segoe UI", 8, "bold" if sel else "normal"),
            )
            line.configure(bg=_swm().ACCENT if sel else _swm().RAISED)
        return box

    def switch(parent, getter, on_change):
        w, h = s(30), s(16)
        cv = tk.Canvas(
            parent,
            width=w,
            height=h,
            bg=_swm().RAISED,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )

        def draw():
            on = bool(getter())
            col = _swm().ACCENT if on else _swm().TRACK
            cv.delete("all")
            r = h / 2.0
            cv.create_oval(0, 0, h, h, fill=col, outline="")
            cv.create_oval(w - h, 0, w, h, fill=col, outline="")
            cv.create_rectangle(r, 0, w - r, h, fill=col, outline="")
            knob = h - s(4)
            x = (w - h + s(2)) if on else s(2)
            cv.create_oval(
                x,
                s(2),
                x + knob,
                s(2) + knob,
                fill="#ffffff" if on else _swm().FG,
                outline="",
            )

        def clicked(event: tk.Event | None = None):
            on_change(not getter())
            draw()

        cv.bind("<Button-1>", clicked)
        draw()
        return cv

    def small_button(parent, text, command):
        return _swm().modern_button(
            parent,
            text=text,
            bg=_swm().BTN,
            fg=_swm().FG,
            bd=0,
            activebackground=_swm().BTN_HOVER,
            activeforeground=_swm().FG,
            font=("Segoe UI", 8),
            cursor="hand2",
            padx=s(9),
            pady=s(3),
            command=command,
        )

        # ---- sol: görünüm ----

    card = section(left_col, "GÖRÜNÜM")
    row, _ = add_row(card, "Tema")
    segmented(
        row,
        [(_swm().THEME_LABEL[k], k) for k in _swm().THEME_ORDER],
        lambda: self.cfg["theme"],
        self._pick_theme,
    ).pack(side="right", padx=(0, s(9)))

    row, _ = add_row(card, "Dil / Language")
    segmented(
        row,
        [("Türkçe", "tr"), ("English", "en")],
        lambda: self.cfg.get("language", "tr"),
        self._pick_language,
    ).pack(side="right", padx=(0, s(9)))

    row, _ = add_row(card, "Opaklık")
    op_val = tk.Label(
        row,
        text="%d%%" % int(round(self.alpha * 100)),
        bg=_swm().RAISED,
        fg=_swm().FG,
        font=(self.mono, 9, "bold"),
        width=4,
        anchor="e",
    )
    op_val.pack(side="right", padx=(0, s(11)))

    def on_opacity(val, commit):
        pct = int(round(val))
        op_val.config(text="%d%%" % pct)
        if commit:
            self.set_opacity(pct / 100.0)
            self._settings_note("Opaklık: %d%%." % pct)
        else:
            self._apply_opacity(pct / 100.0)

    def slider(parent, value, on_change):
        w, h = s(112), s(18)
        cv = tk.Canvas(
            parent,
            width=w,
            height=h,
            bg=_swm().RAISED,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        pad = s(7)
        cy = h / 2.0
        thick = max(2, s(3))
        state = {"val": float(value)}

        def draw(val):
            cv.delete("all")
            x1, x2 = pad, w - pad
            x = x1 + (x2 - x1) * (val - 60.0) / 40.0
            cv.create_line(
                x1, cy, x2, cy, fill=_swm().TRACK, width=thick, capstyle="round"
            )
            if x > x1:
                cv.create_line(
                    x1, cy, x, cy, fill=_swm().ACCENT, width=thick, capstyle="round"
                )
            r = s(6)
            cv.create_oval(
                x - r,
                cy - r,
                x + r,
                cy + r,
                fill=_swm().ACCENT,
                outline=_swm().RAISED,
                width=max(1, s(1)),
            )

        def value_at(px):
            frac = (px - pad) / float(w - 2 * pad)
            return 60.0 + min(1.0, max(0.0, frac)) * 40.0

        def move(ev: tk.Event):
            state["val"] = value_at(ev.x)
            draw(state["val"])
            on_change(state["val"], False)

        def release(ev: tk.Event):
            move(ev)
            on_change(state["val"], True)

        cv.bind("<Button-1>", move)
        cv.bind("<B1-Motion>", move)
        cv.bind("<ButtonRelease-1>", release)
        draw(state["val"])
        return cv

    slider(row, int(round(self.alpha * 100)), on_opacity).pack(
        side="right", padx=(0, s(6))
    )

    row, _ = add_row(card, "Yoğunluk")
    segmented(
        row,
        [("Normal", "normal"), ("Kompakt", "compact")],
        lambda: self.cfg["density"],
        self._pick_density,
    ).pack(side="right", padx=(0, s(9)))

    row, _ = add_row(card, "Her zaman üstte", "Diğer pencerelerin üstünde kalır")
    switch(
        row, lambda: self.cfg.get("always_on_top", True), self._pick_always_on_top
    ).pack(side="right", padx=(0, s(11)))

    row, _ = add_row(card, "Mini heatmap", "Sembolleri değişim rengine göre döşer")
    switch(row, lambda: self.cfg.get("heatmap_mode", False), self._pick_heatmap).pack(
        side="right", padx=(0, s(11))
    )

    row, _ = add_row(
        card, "Ticker modu", "Tek satır kayan yazı; liste görünümünü kapatır"
    )
    switch(row, lambda: self.cfg.get("ticker_mode", False), self._pick_ticker).pack(
        side="right", padx=(0, s(11))
    )

    row, _ = add_row(
        card, "Büyük metin", "Erişilebilirlik için satır ve yazıları büyütür"
    )
    switch(
        row,
        lambda: self.cfg.get("accessibility_large", False),
        self._pick_accessibility_large,
    ).pack(side="right", padx=(0, s(11)))

    row, _ = add_row(card, "Konum", "Kartı sağ alta taşır", last=True)
    small_button(row, "Konumu sıfırla", self._pick_reset_position).pack(
        side="right", padx=(0, s(9))
    )

    # ---- sol: gelişmiş ----
    card = section(left_col, "GELİŞMİŞ")
    row, _ = add_row(card, "Ayar dosyası", "config.json")
    small_button(row, "Klasörü aç", self._open_data_dir).pack(
        side="right", padx=(0, s(9))
    )
    row, _ = add_row(
        card, "Tanılama paketi", "Log + sistem özeti (portföy gizlenir)", last=True
    )
    small_button(row, "Oluştur", self.export_diagnostics).pack(
        side="right", padx=(0, s(9))
    )

    # ---- sağ: haberler ----
    card = section(right_col, "HABERLER")
    row, _ = add_row(card, "Haberleri göster", "Detay panelinde 5 güncel başlık")
    switch(
        row, lambda: self.cfg.get("news_enabled", True), self._pick_news_enabled
    ).pack(side="right", padx=(0, s(11)))
    row, _ = add_row(card, "Haber tarafı", "Grafiğin solunda veya sağında")
    segmented(
        row,
        [("Sağ", "right"), ("Sol", "left")],
        lambda: self.cfg.get("news_side", "right"),
        self._pick_news_side,
    ).pack(side="right", padx=(0, s(9)))
    row, _ = add_row(
        card, "Sadece şirket haberleri", "Genel piyasa bültenlerini ayıklar"
    )
    switch(
        row,
        lambda: self.cfg.get("news_company_only", False),
        self._pick_news_company_only,
    ).pack(side="right", padx=(0, s(11)))
    row, _ = add_row(
        card, "Haber yoğunluğu", "Rahat veya kompakt başlık aralığı", last=True
    )
    segmented(
        row,
        [("Rahat", "comfortable"), ("Kompakt", "compact")],
        lambda: self.cfg.get("news_density", "comfortable"),
        self._pick_news_density,
    ).pack(side="right", padx=(0, s(9)))

    # ---- sağ: veri ----
    card = section(right_col, "VERİ")
    row, _ = add_row(
        card, "Yenileme profili", "Otomatik sembol sayısına göre ölçeklenir"
    )
    segmented(
        row,
        [("Oto", "auto"), ("Sakin", "sakin"), ("Normal", "normal"), ("Aktif", "aktif")],
        lambda: self.cfg.get("refresh_profile", "normal"),
        self._pick_refresh_profile,
    ).pack(side="right", padx=(0, s(9)))

    row, _ = add_row(card, "Piyasa kapalıyken", "Yenileme aralığı")
    segmented(
        row,
        [("%d dk" % m, m) for m in _swm().REFRESH_CLOSED_OPTIONS],
        lambda: self.cfg.get("refresh_closed", 60),
        lambda v: self.set_refresh("refresh_closed", v),
    ).pack(side="right", padx=(0, s(9)))

    row, _ = add_row(card, "Piyasa öncesi/sonrası", "PÖ / PS fiyat ve değişimi göster")
    switch(
        row, lambda: self.cfg.get("extended_hours", True), self._pick_extended_hours
    ).pack(side="right", padx=(0, s(11)))

    row, _ = add_row(
        card, "Piyasa kapalıyken durdur", "İstek göndermez, açılışı bekler"
    )
    switch(
        row,
        lambda: self.cfg.get("pause_when_closed", False),
        self._pick_pause_when_closed,
    ).pack(side="right", padx=(0, s(11)))

    row, _ = add_row(card, "Gece isteğini durdur", "20:05–04:00 ET arası istek yok")
    switch(row, lambda: self.cfg.get("night_pause", True), self._pick_night_pause).pack(
        side="right", padx=(0, s(11))
    )

    row, last_lbl = add_row(card, "Son veri", self._rel_time())
    self._settings_last_lbl = last_lbl
    small_button(row, "Yenile", self._settings_refresh_now).pack(
        side="right", padx=(0, s(9))
    )

    row, _usage_lbl = add_row(card, "API kullanımı", self._api_usage_text(), last=True)
    self._settings_usage_lbl = _usage_lbl
    tk.Label(
        right_col,
        text="Kaynak: Yahoo Finance; yedek: Nasdaq.",
        bg=_swm().CARD,
        fg=_swm().DIM,
        font=("Segoe UI", 7),
        anchor="w",
        justify="left",
        wraplength=s(280),
    ).pack(fill="x", padx=s(2), pady=(s(4), 0))

    # ---- sağ: davranış ----
    card = section(right_col, "DAVRANIŞ")
    row, _ = add_row(card, "Windows'ta otomatik başlat", "Oturum açılınca başlar")
    switch(row, _swm().startup_enabled, self._pick_startup).pack(
        side="right", padx=(0, s(11))
    )

    row, _ = add_row(card, "Kenara yapış", "Bırakınca ekran kenarına hizalar")
    switch(row, lambda: self.cfg.get("dock_snap", True), self._pick_dock_snap).pack(
        side="right", padx=(0, s(11))
    )

    row, _ = add_row(card, "Kapatınca tepsiye gizle", "Kapalıysa ✕ uygulamayı kapatır")
    switch(
        row, lambda: self.cfg.get("close_to_tray", True), self._pick_close_to_tray
    ).pack(side="right", padx=(0, s(11)))

    row, _ = add_row(card, "Göster / gizle kısayolu", "Değiştirme henüz yok", last=True)
    hk_ok = self.hotkey_ok is not False
    hk = tk.Label(
        row,
        text="Ctrl + Alt + S" if hk_ok else "kaydedilemedi",
        bg=_swm().TRACK,
        fg=_swm().FG if hk_ok else _swm().RED,
        font=(self.mono, 8, "bold"),
        padx=s(6),
        pady=s(2),
    )
    hk.pack(side="right", padx=(0, s(11)))
    self._settings_hotkey_lbl = hk

    # ---- alt bar ----
    tk.Frame(dlg, bg=_swm().DIVIDER, height=1).pack(
        fill="x", padx=s(18), pady=(s(10), 0)
    )
    status = tk.Label(
        dlg, text="", bg=_swm().CARD, fg=_swm().DIM, font=self.f_foot, anchor="w"
    )
    status.pack(fill="x", padx=s(18), pady=(s(6), 0))
    self._settings_status_lbl = status
    if self._settings_pending:
        text, color = self._settings_pending
        status.config(text=text, fg=color)

    footer = tk.Frame(dlg, bg=_swm().CARD)
    footer.pack(fill="x", padx=s(18), pady=(s(4), s(14)))
    _swm().modern_button(
        footer,
        text="Sıfırla",
        bg=_swm().BTN,
        fg=_swm().MUTED,
        bd=0,
        activebackground=_swm().BTN_HOVER,
        activeforeground=_swm().RED,
        font=("Segoe UI", 9),
        cursor="hand2",
        command=self._confirm_reset_settings,
    ).pack(side="left", ipadx=s(12), ipady=s(4))
    small_button(footer, "Semboller…", self.open_symbol_editor).pack(
        side="left", padx=(s(6), 0)
    )
    small_button(footer, "Portföy…", self.open_portfolio_editor).pack(
        side="left", padx=(s(6), 0)
    )
    small_button(footer, "Alarmlar…", self.open_alarm_editor).pack(
        side="left", padx=(s(6), 0)
    )
    _swm().modern_button(
        footer,
        text="Kapat",
        bg=_swm().ACCENT,
        fg="#ffffff",
        bd=0,
        activebackground=_swm().ACCENT_HOVER,
        activeforeground="#ffffff",
        font=("Segoe UI", 9, "bold"),
        cursor="hand2",
        command=dlg.destroy,
    ).pack(side="right", ipadx=s(26), ipady=s(5))

    # ---- yerleşim ----
    dlg.update_idletasks()
    body_h = body.winfo_reqheight()
    sm = ctypes.windll.user32.GetSystemMetrics
    sw_, sh_ = sm(0), sm(1)
    cap = max(s(280), int(sh_ * 0.66))
    canvas.configure(height=min(max(body_h, s(160)), cap))
    if body_h > cap:

        def on_yscroll(first, last):
            vs.set(first, last)
            self._settings_scroll = (float(first), float(last))

        canvas.configure(yscrollcommand=on_yscroll)
        vs.pack(side="right", fill="y", padx=(s(4), 0))
        dlg.bind(
            "<MouseWheel>",
            lambda ev: canvas.yview_scroll(-1 if ev.delta > 0 else 1, "units"),
        )

    dlg.update_idletasks()
    if center:
        w = min(max(s(620), dlg.winfo_reqwidth()), sw_ - s(40))
        h = dlg.winfo_reqheight()
        dlg.geometry(
            "%dx%d+%d+%d" % (w, h, max(0, sw_ // 2 - w // 2), max(0, sh_ // 2 - h // 2))
        )
    canvas.yview_moveto(self._settings_scroll[0])


def open_portfolio_editor(self) -> tk.Toplevel:
    dlg = getattr(self, "_portfolio_dlg", None)
    if dlg is not None and dlg.winfo_exists():
        dlg.deiconify()
        dlg.lift()
        dlg.focus_set()
        return dlg
    s = self.s
    dlg = tk.Toplevel(self.root)
    self._portfolio_dlg = dlg
    dlg.configure(bg=_swm().CARD)
    dlg.attributes("-topmost", True)
    dlg.title("Portföy")
    dlg.resizable(False, False)
    dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
    try:
        dlg.iconbitmap(_swm().ICON_FILE)
    except tk.TclError:
        pass
    _swm().dark_title_bar(dlg)

    positions = self.cfg.get("positions") or {}
    symbols = list(self.cfg["symbols"])
    cur = (
        next((v.get("currency") for v in self.last.values() if v.get("currency")), None)
        or "USD"
    )
    rows = {}

    def shade(widget, color):
        """Satır vurgusu: hücre ve içindeki parçaların zeminini boyar."""
        try:
            widget.configure(bg=color)
        except tk.TclError:
            pass
        for child in widget.winfo_children():
            shade(child, color)

    def highlight(rowinfo):
        if not dlg.winfo_exists():
            return
        for w in rowinfo["cells"]:
            shade(w, _swm().HOVER)

    def clear_unfocused(rowinfo):
        if not dlg.winfo_exists():
            return
        try:
            focus = dlg.focus_get()
        except tk.TclError:
            return
        if focus in rowinfo["cells"]:
            return
        for w in rowinfo["cells"]:
            shade(w, _swm().RAISED)

            # ---- başlık ----

    head = tk.Frame(dlg, bg=_swm().CARD)
    head.pack(fill="x", padx=s(18), pady=(s(14), 0))
    tk.Label(
        head,
        text="Portföy",
        bg=_swm().CARD,
        fg=_swm().FG,
        font=("Segoe UI", 12, "bold"),
    ).pack(side="left")
    cur_lbl = tk.Label(
        head, text=cur, bg=_swm().RAISED, fg=_swm().MUTED, font=("Segoe UI", 6, "bold")
    )
    cur_lbl.pack(side="left", padx=(s(8), 0), ipadx=s(4), ipady=s(1))
    tk.Label(
        dlg,
        text="Adet, maliyet, hedef ve not gir; boş adet satırı siler.",
        bg=_swm().CARD,
        fg=_swm().DIM,
        font=self.f_foot,
    ).pack(anchor="w", padx=s(18), pady=(s(2), s(10)))

    # ---- özet şeridi ----
    summary = tk.Frame(
        dlg, bg=_swm().RAISED, highlightthickness=1, highlightbackground=_swm().DIVIDER
    )
    summary.pack(fill="x", padx=s(18))
    tk.Frame(summary, bg=_swm().ACCENT, width=max(2, s(3))).pack(side="left", fill="y")
    statsf = tk.Frame(summary, bg=_swm().RAISED)
    statsf.pack(side="left", fill="both", expand=True)
    stats = {}
    for idx, (key, label) in enumerate(
        (("value", "TOPLAM DEĞER"), ("cost", "MALİYET"), ("pnl", "K/Z"))
    ):
        statsf.grid_columnconfigure(idx, weight=1)
        cell = tk.Frame(statsf, bg=_swm().RAISED)
        cell.grid(
            row=0, column=idx, sticky="nsew", padx=(s(12), s(6)), pady=(s(8), s(9))
        )
        tk.Label(
            cell,
            text=label,
            bg=_swm().RAISED,
            fg=_swm().DIM,
            font=("Segoe UI", 6, "bold"),
        ).pack(anchor="w")
        big = tk.Label(
            cell, text="—", bg=_swm().RAISED, fg=_swm().FG, font=(self.mono, 11, "bold")
        )
        big.pack(anchor="w")
        sub = tk.Label(
            cell, text="", bg=_swm().RAISED, fg=_swm().DIM, font=("Segoe UI", 6)
        )
        sub.pack(anchor="w")
        stats[key] = (big, sub)

        # ---- portföy geçmişi ----
    hist_points = history_series(getattr(self, "history", []), cur, 30)
    if len(hist_points) >= 2:
        hist_card = tk.Frame(
            dlg,
            bg=_swm().RAISED,
            highlightthickness=1,
            highlightbackground=_swm().DIVIDER,
        )
        hist_card.pack(fill="x", padx=s(18), pady=(s(8), 0))
        hist_head = tk.Frame(hist_card, bg=_swm().RAISED)
        hist_head.pack(fill="x", padx=s(10), pady=(s(6), 0))
        tk.Label(
            hist_head,
            text="PORTFÖY GEÇMİŞİ · SON 30 KAYIT",
            bg=_swm().RAISED,
            fg=_swm().DIM,
            font=("Segoe UI", 6, "bold"),
        ).pack(side="left")
        change = history_change(hist_points)
        if change is not None:
            tk.Label(
                hist_head,
                text="%+.2f%%" % change,
                bg=_swm().RAISED,
                fg=_swm().GREEN if change >= 0 else _swm().RED,
                font=("Segoe UI", 8, "bold"),
            ).pack(side="right")
        hc = tk.Canvas(
            hist_card, bg=_swm().RAISED, height=s(58), highlightthickness=0, bd=0
        )
        hc.pack(fill="x", padx=s(10), pady=(s(2), s(8)))
        hh = s(56)
        vals = [value for _day, value in hist_points]
        lo, hi = min(vals), max(vals)
        rng = (hi - lo) or 1.0
        line_col = _swm().GREEN if (change or 0) >= 0 else _swm().RED

        def draw_hist(event: tk.Event | None = None):
            hw = (event.width if event is not None else hc.winfo_width()) or s(410)
            hc.delete("all")
            pts: list[float] = []
            for i, value in enumerate(vals):
                pts.extend(
                    (
                        s(2) + (hw - s(4)) * i / float(len(vals) - 1),
                        hh - s(4) - (value - lo) / rng * (hh - s(8)),
                    )
                )
            hc.create_line(*pts, fill=line_col, width=max(1, int(round(1.6 * self.S))))
            hc.create_oval(
                pts[-2] - s(2),
                pts[-1] - s(2),
                pts[-2] + s(2),
                pts[-1] + s(2),
                fill=line_col,
                outline="",
            )

        hc.bind("<Configure>", draw_hist)
        hc.after_idle(draw_hist)

        # ---- tablo ----
    body = tk.Frame(dlg, bg=_swm().CARD)
    body.pack(fill="x", padx=s(18), pady=(s(12), 0))
    left = tk.Frame(body, bg=_swm().CARD)
    left.pack(side="left", fill="both", expand=True)

    MINS = {0: s(112), 1: s(60), 2: s(74), 3: s(78), 4: s(58), 5: s(20)}
    PADS = {
        0: (s(10), 0),
        1: (s(2), 0),
        2: (s(2), 0),
        3: (s(6), s(6)),
        4: (0, s(6)),
        5: (0, 0),
    }

    header = tk.Frame(left, bg=_swm().CARD)
    header.pack(fill="x", pady=(0, s(4)))
    for col in range(6):
        header.grid_columnconfigure(col, minsize=MINS[col], weight=1 if col == 3 else 0)
    headers: tuple[tuple[int, str, TkAnchor], ...] = (
        (0, "SEMBOL · HEDEF · NOT", "w"),
        (1, "ADET", "e"),
        (2, "ORTALAMA", "e"),
        (3, "DEĞER", "e"),
        (4, "K/Z", "e"),
    )
    for col, text, anchor in headers:
        tk.Label(
            header,
            text=text,
            bg=_swm().CARD,
            fg=_swm().DIM,
            font=("Segoe UI", 6, "bold"),
            anchor=anchor,
        ).grid(row=0, column=col, sticky="ew", padx=PADS[col])

    canvas = tk.Canvas(left, bg=_swm().CARD, highlightthickness=0, bd=0)
    canvas.pack(fill="x")
    vs = _swm().modern_scrollbar(
        body,
        orient="vertical",
        command=canvas.yview,
        width=s(9),
        bg=_swm().CARD,
        troughcolor=_swm().CARD,
        bd=0,
        relief="flat",
        activebackground=_swm().BTN,
        highlightthickness=0,
    )
    canvas.configure(yscrollcommand=vs.set)

    table = tk.Frame(
        canvas,
        bg=_swm().RAISED,
        highlightthickness=1,
        highlightbackground=_swm().DIVIDER,
    )
    win_id = canvas.create_window((0, 0), window=table, anchor="nw")
    for col in range(6):
        table.grid_columnconfigure(col, minsize=MINS[col], weight=1 if col == 3 else 0)
    table.bind(
        "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
    )
    canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win_id, width=e.width))

    def mk_entry(parent, rowinfo):
        e = _swm().modern_entry(
            parent,
            bg=_swm().RAISED,
            fg=_swm().FG,
            insertbackground=_swm().FG,
            relief="flat",
            width=4,
            font=(self.mono, 9),
            justify="right",
            highlightthickness=1,
            highlightbackground=_swm().ENTRY_BORDER,
            highlightcolor=_swm().ACCENT,
        )
        e.bind("<KeyRelease>", lambda ev: recalc())
        e.bind("<FocusIn>", lambda ev: (e.select_range(0, "end"), highlight(rowinfo)))
        e.bind(
            "<FocusOut>", lambda ev: dlg.after_idle(lambda: clear_unfocused(rowinfo))
        )
        return e

    for idx, sym in enumerate(symbols):
        p = positions.get(sym) or {}
        rowinfo: dict[str, Any] = {"cells": []}
        r = idx * 2

        c0 = tk.Frame(table, bg=_swm().RAISED)
        c0.grid(row=r, column=0, sticky="nsew", padx=(s(10), 0), pady=s(6))
        sym_lbl = tk.Label(
            c0, text=sym, bg=_swm().RAISED, fg=_swm().FG, font=self.f_sym, anchor="w"
        )
        sym_lbl.pack(fill="x")
        target = mk_entry(c0, rowinfo)
        target.configure(width=8)
        if p.get("target"):
            target.insert(0, ("%.6g" % p["target"]).replace(".", ","))
        target.pack(fill="x", ipady=s(1), pady=(s(1), 0))
        note = _swm().modern_entry(
            c0,
            bg=_swm().RAISED,
            fg=_swm().MUTED,
            insertbackground=_swm().FG,
            relief="flat",
            width=10,
            font=("Segoe UI", 7),
            highlightthickness=1,
            highlightbackground=_swm().ENTRY_BORDER,
            highlightcolor=_swm().ACCENT,
        )
        if p.get("note"):
            note.insert(0, p["note"])

        def focus_note(_event: tk.Event, rr=rowinfo) -> None:
            highlight(rr)

        note.bind("<FocusIn>", focus_note)
        note.pack(fill="x", ipady=s(1), pady=(s(1), 0))

        c1 = tk.Frame(table, bg=_swm().RAISED)
        c1.grid(row=r, column=1, sticky="nsew", padx=(s(2), 0), pady=s(4))
        qty = mk_entry(c1, rowinfo)
        qty.insert(0, str(p.get("qty") or ""))
        qty.pack(fill="x", ipady=s(3))

        c2 = tk.Frame(table, bg=_swm().RAISED)
        c2.grid(row=r, column=2, sticky="nsew", padx=(s(2), 0), pady=s(4))
        avg = mk_entry(c2, rowinfo)
        avg.insert(0, str(p.get("avg") or ""))
        avg.pack(fill="x", ipady=s(3))

        c3 = tk.Frame(table, bg=_swm().RAISED)
        c3.grid(row=r, column=3, sticky="nsew", padx=(s(6), s(6)), pady=s(6))
        val_lbl = tk.Label(
            c3,
            text="—",
            bg=_swm().RAISED,
            fg=_swm().FG,
            font=(self.mono, 8, "bold"),
            anchor="e",
        )
        val_lbl.pack(fill="x")

        c4 = tk.Frame(table, bg=_swm().RAISED)
        c4.grid(row=r, column=4, sticky="nsew", padx=(0, s(6)), pady=s(6))
        pnl_lbl = tk.Label(
            c4,
            text="",
            bg=_swm().RAISED,
            fg=_swm().DIM,
            font=("Segoe UI", 7, "bold"),
            anchor="e",
        )
        pnl_lbl.pack(fill="x")

        c5 = tk.Frame(table, bg=_swm().RAISED)
        c5.grid(row=r, column=5, sticky="nsew", pady=s(4))

        def clear_entries(q=qty, a=avg, t=target, n=note) -> None:
            q.delete(0, "end")
            a.delete(0, "end")
            t.delete(0, "end")
            n.delete(0, "end")
            recalc()

        clear = _swm().modern_button(
            c5,
            text="✕",
            bg=_swm().RAISED,
            fg=_swm().DIM,
            bd=0,
            activebackground=_swm().RED_DIM,
            activeforeground=_swm().RED,
            font=("Segoe UI", 8),
            cursor="hand2",
            command=clear_entries,
        )
        clear.pack()

        rowinfo["cells"] = [
            c0,
            sym_lbl,
            target,
            note,
            c1,
            qty,
            c2,
            avg,
            c3,
            val_lbl,
            c4,
            pnl_lbl,
            c5,
            clear,
        ]
        rows[sym] = {
            "qty": qty,
            "avg": avg,
            "target": target,
            "note": note,
            "value": val_lbl,
            "pnl": pnl_lbl,
        }
        for w in rowinfo["cells"]:

            def enter_row(_event: tk.Event, rr=rowinfo) -> None:
                highlight(rr)

            def leave_row(_event: tk.Event, rr=rowinfo) -> None:
                dlg.after(30, partial(clear_unfocused, rr))

            w.bind("<Enter>", enter_row, add="+")
            w.bind("<Leave>", leave_row, add="+")

        if idx < len(symbols) - 1:
            tk.Frame(table, bg=_swm().DIVIDER, height=1).grid(
                row=r + 1, column=0, columnspan=6, sticky="ew"
            )

    if not symbols:
        tk.Label(
            table,
            text="Takip listesi boş.\nSağ tık → Sembol ekle ile başla.",
            bg=_swm().RAISED,
            fg=_swm().DIM,
            font=self.f_foot,
            justify="center",
        ).grid(row=0, column=0, columnspan=6, pady=s(24))

        # ---- hesaplama ve kaydetme ----

    def parse_num(widget):
        txt = (widget.get() or "").strip().replace(",", ".")
        if not txt:
            return 0.0
        try:
            return float(txt)
        except ValueError:
            return None

    def recalc(event: tk.Event | None = None):
        tv = tc = pnl_sum = tc_priced = 0.0
        have_price = False
        bad = None
        groups: dict[str, dict[str, float]] = {}
        for sym, r in rows.items():
            q = parse_num(r["qty"])
            a = parse_num(r["avg"])
            r["qty"].config(
                highlightbackground=(
                    _swm().ENTRY_BORDER if q is not None else _swm().RED
                )
            )
            r["avg"].config(
                highlightbackground=(
                    _swm().ENTRY_BORDER if a is not None else _swm().RED
                )
            )
            if q is None or a is None:
                bad = sym
                r["value"].config(text="—", fg=_swm().DIM)
                r["pnl"].config(text="geçersiz", fg=_swm().RED)
                continue
            if q <= 0:
                r["value"].config(text="—", fg=_swm().DIM)
                r["pnl"].config(text="", fg=_swm().DIM)
                continue
            info = self.last.get(sym) or {}
            price = display_price(info, self.cfg.get("extended_hours", True))
            cost = q * a
            tc += cost
            g = groups.setdefault(
                info.get("currency") or cur, {"value": 0.0, "cost": 0.0, "pnl": 0.0}
            )
            g["cost"] += cost
            if price:
                value = q * float(price)
                have_price = True
                tc_priced += cost
                pnl_sum += value - cost
                g["value"] += value
                g["pnl"] += value - cost
                r["value"].config(text=fmt_money(value, cur), fg=_swm().FG)
                if a > 0:
                    r["pnl"].config(
                        text="%+.2f%%" % ((value - cost) / cost * 100.0),
                        fg=_swm().GREEN if value >= cost else _swm().RED,
                    )
                else:
                    r["pnl"].config(text="maliyet yok", fg=_swm().AMBER)
            else:
                value = cost
                r["value"].config(text=fmt_money(value, cur), fg=_swm().DIM)
                r["pnl"].config(text="veri yok", fg=_swm().DIM)
            tv += value
        stats["value"][0].config(
            text=fmt_money(tv, cur) if tv else "—",
            fg=_swm().FG if have_price else _swm().MUTED,
        )
        stats["cost"][0].config(text=fmt_money(tc, cur) if tc else "—")
        if tc_priced:
            pct = pnl_sum / tc_priced * 100.0
            stats["pnl"][0].config(
                text="%+.2f%%" % pct, fg=_swm().GREEN if pnl_sum >= 0 else _swm().RED
            )
            pnl_sign = "+" if pnl_sum >= 0 else ""
            stats["pnl"][1].config(
                text=pnl_sign + fmt_money(pnl_sum, cur), fg=_swm().DIM
            )
        else:
            stats["pnl"][0].config(text="—", fg=_swm().DIM)
            stats["pnl"][1].config(text="")
        mixed = len(groups) > 1
        cur_lbl.config(text="KARIŞIK" if mixed else cur)
        if mixed:

            def totals(key):
                return " · ".join(
                    fmt_money(g[key], ccode)
                    for ccode, g in sorted(groups.items())
                    if key != "cost" or g["cost"]
                )

            stats["value"][0].config(text="karışık", fg=_swm().AMBER)
            stats["value"][1].config(text=totals("value"), fg=_swm().DIM)
            stats["cost"][0].config(text="karışık", fg=_swm().AMBER)
            stats["cost"][1].config(text=totals("cost"), fg=_swm().DIM)
            stats["pnl"][0].config(text="karışık", fg=_swm().AMBER)
            stats["pnl"][1].config(text=totals("pnl"), fg=_swm().DIM)
        if bad:
            status.config(text="%s: geçersiz sayı." % bad, fg=_swm().RED)
        else:
            status.config(text="Değişiklikler Kaydet ile uygulanır.", fg=_swm().DIM)

    def save():
        out = {}
        for sym, r in rows.items():
            q = parse_num(r["qty"])
            a = parse_num(r["avg"])
            if q is None or a is None:
                recalc()
                (r["qty"] if q is None else r["avg"]).focus_set()
                status.config(text="%s: geçersiz sayı." % sym, fg=_swm().RED)
                return
            t = parse_num(r["target"])
            if t is None or t < 0:
                recalc()
                r["target"].focus_set()
                status.config(text="%s: geçersiz hedef fiyat." % sym, fg=_swm().RED)
                return
            if q > 0:
                rec = {"qty": q, "avg": a}
                if t > 0:
                    rec["target"] = t
                note = (r["note"].get() or "").strip()[:120]
                if note:
                    rec["note"] = note
                out[sym] = rec
        self.cfg["positions"] = out
        _swm().save_config(self.cfg)
        self.build_ui()
        self._restore_position()
        recalc()
        if out:
            status.config(text="Kaydedildi · %d pozisyon" % len(out), fg=_swm().GREEN)
        else:
            status.config(text="Portföy boş.", fg=_swm().DIM)

            # ---- alt bar ----

    tk.Frame(dlg, bg=_swm().DIVIDER, height=1).pack(
        fill="x", padx=s(18), pady=(s(12), 0)
    )
    status = tk.Label(
        dlg, text="", bg=_swm().CARD, fg=_swm().DIM, font=self.f_foot, anchor="w"
    )
    status.pack(fill="x", padx=s(18), pady=(s(6), 0))
    footer = tk.Frame(dlg, bg=_swm().CARD)
    footer.pack(fill="x", padx=s(18), pady=(s(6), s(14)))
    show_cost = tk.BooleanVar(value=bool(self.cfg.get("portfolio_show_cost")))
    _swm().modern_checkbutton(
        footer,
        text="Kartta maliyeti göster",
        variable=show_cost,
        bg=_swm().CARD,
        fg=_swm().MUTED,
        activebackground=_swm().CARD,
        activeforeground=_swm().FG,
        selectcolor=_swm().RAISED,
        bd=0,
        highlightthickness=0,
        font=("Segoe UI", 8),
        cursor="hand2",
        command=lambda: self._set_portfolio_show_cost(show_cost.get()),
    ).pack(side="left")
    _swm().modern_button(
        footer,
        text="CSV",
        bg=_swm().BTN,
        fg=_swm().FG,
        bd=0,
        activebackground=_swm().BTN_HOVER,
        activeforeground=_swm().FG,
        font=("Segoe UI", 8),
        cursor="hand2",
        command=self.export_portfolio_csv,
    ).pack(side="left", padx=(s(8), 0), ipadx=s(8), ipady=s(3))
    _swm().modern_button(
        footer,
        text="Kaydet",
        bg=_swm().ACCENT,
        fg="#ffffff",
        bd=0,
        activebackground=_swm().ACCENT_HOVER,
        activeforeground="#ffffff",
        font=("Segoe UI", 9, "bold"),
        cursor="hand2",
        command=save,
    ).pack(side="right", ipadx=s(26), ipady=s(5))
    _swm().modern_button(
        footer,
        text="Kapat",
        bg=_swm().BTN,
        fg=_swm().FG,
        bd=0,
        activebackground=_swm().BTN_HOVER,
        activeforeground=_swm().FG,
        font=("Segoe UI", 9),
        cursor="hand2",
        command=dlg.destroy,
    ).pack(side="right", padx=(0, s(6)), ipadx=s(16), ipady=s(5))

    # ---- yerleşim ----
    dlg.update_idletasks()
    rows_h = table.winfo_reqheight()
    cap = s(280)
    canvas.configure(height=min(rows_h, cap))
    if rows_h > cap:
        vs.pack(side="right", fill="y", padx=(s(4), 0))

    dlg.bind(
        "<MouseWheel>",
        lambda ev: canvas.yview_scroll(-1 if ev.delta > 0 else 1, "units")
        if rows_h > cap
        else None,
    )
    dlg.bind("<Escape>", lambda ev: dlg.destroy())
    dlg.bind("<Return>", lambda ev: save())
    dlg.bind("<Control-s>", lambda ev: (save(), "break")[1])
    dlg.bind(
        "<Destroy>",
        lambda ev: (
            setattr(self, "_portfolio_dlg", None) if ev.widget is dlg else None
        ),
    )

    recalc()
    sm = ctypes.windll.user32.GetSystemMetrics
    sw_, sh_ = sm(0), sm(1)
    dlg.update_idletasks()
    w, h = s(512), dlg.winfo_reqheight()
    dlg.geometry("%dx%d+%d+%d" % (w, h, sw_ // 2 - w // 2, sh_ // 2 - h // 2))
    return dlg


def open_alarm_editor(self, focus_sym=None) -> tk.Toplevel:
    dlg = getattr(self, "_alarms_dlg", None)
    if dlg is not None and dlg.winfo_exists():
        dlg.deiconify()
        dlg.lift()
        dlg.focus_set()
        return dlg
    s = self.s
    dlg = tk.Toplevel(self.root)
    self._alarms_dlg = dlg
    dlg.configure(bg=_swm().CARD)
    dlg.attributes("-topmost", True)
    dlg.title("Alarmlar")
    dlg.resizable(False, False)
    dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
    try:
        dlg.iconbitmap(_swm().ICON_FILE)
    except tk.TclError:
        pass
    _swm().dark_title_bar(dlg)

    _swm().dialog_header(dlg, "Alarmlar", pad=s(18))
    tk.Label(
        dlg,
        text="Boş alan alarm yok demektir. HACIM× son barın önceki ortalamaya oranı, RSI 1-99, SMA20 kesişimi yön değişiminde bildirir. Eşik aşıldığında bir kez "
        "tepsi bildirimi gelir; fiyat geri dönünce alarm yeniden kurulur. "
        "Kâr/Zarar % alanları pozisyon maliyetine göredir.",
        bg=_swm().CARD,
        fg=_swm().DIM,
        font=self.f_foot,
        justify="left",
        wraplength=s(450),
    ).pack(anchor="w", padx=s(18), pady=(0, s(6)))

    quiet_row = tk.Frame(dlg, bg=_swm().CARD)
    quiet_row.pack(fill="x", padx=s(18), pady=(0, s(6)))
    quiet_on = tk.BooleanVar(value=bool(self.cfg.get("quiet_enabled")))
    _swm().modern_checkbutton(
        quiet_row,
        text="Sessiz saat",
        variable=quiet_on,
        bg=_swm().CARD,
        fg=_swm().MUTED,
        activebackground=_swm().CARD,
        activeforeground=_swm().FG,
        selectcolor=_swm().RAISED,
        bd=0,
        highlightthickness=0,
        font=("Segoe UI", 8),
        cursor="hand2",
    ).pack(side="left")
    q_start = _swm().modern_entry(
        quiet_row,
        width=3,
        bg=_swm().RAISED,
        fg=_swm().FG,
        insertbackground=_swm().FG,
        relief="flat",
        justify="center",
        font=(self.mono, 8),
        highlightthickness=1,
        highlightbackground=_swm().ENTRY_BORDER,
    )
    q_start.insert(0, str(self.cfg.get("quiet_start", 23)))
    q_start.pack(side="left", padx=(s(6), 0), ipady=s(2))
    tk.Label(
        quiet_row, text="–", bg=_swm().CARD, fg=_swm().MUTED, font=("Segoe UI", 8)
    ).pack(side="left", padx=s(3))
    q_end = _swm().modern_entry(
        quiet_row,
        width=3,
        bg=_swm().RAISED,
        fg=_swm().FG,
        insertbackground=_swm().FG,
        relief="flat",
        justify="center",
        font=(self.mono, 8),
        highlightthickness=1,
        highlightbackground=_swm().ENTRY_BORDER,
    )
    q_end.insert(0, str(self.cfg.get("quiet_end", 8)))
    q_end.pack(side="left", ipady=s(2))
    tk.Label(
        quiet_row, text="(0–23)", bg=_swm().CARD, fg=_swm().DIM, font=("Segoe UI", 6)
    ).pack(side="left", padx=(s(4), 0))

    sound_on = tk.BooleanVar(value=bool(self.cfg.get("alarm_sound")))
    _swm().modern_checkbutton(
        quiet_row,
        text="Ses",
        variable=sound_on,
        bg=_swm().CARD,
        fg=_swm().MUTED,
        activebackground=_swm().CARD,
        activeforeground=_swm().FG,
        selectcolor=_swm().RAISED,
        bd=0,
        highlightthickness=0,
        font=("Segoe UI", 8),
        cursor="hand2",
    ).pack(side="left", padx=(s(12), 0))

    holder = tk.Frame(dlg, bg=_swm().CARD)
    holder.pack(fill="both", expand=True, padx=s(18))
    cv = tk.Canvas(holder, bg=_swm().CARD, highlightthickness=0, bd=0, height=s(360))
    cv.pack(side="left", fill="both", expand=True)
    vs = _swm().modern_scrollbar(
        holder,
        orient="vertical",
        command=cv.yview,
        width=s(9),
        bg=_swm().CARD,
        troughcolor=_swm().CARD,
        bd=0,
        relief="flat",
        activebackground=_swm().BTN,
        highlightthickness=0,
    )
    table = tk.Frame(cv, bg=_swm().CARD)
    win_id = cv.create_window((0, 0), window=table, anchor="nw")
    cv.configure(yscrollcommand=vs.set)
    table.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
    cv.bind("<Configure>", lambda e: cv.itemconfigure(win_id, width=e.width))
    vs.pack(side="right", fill="y")

    cols: tuple[tuple[int, int, str, TkAnchor], ...] = (
        (0, s(62), "SEMBOL", "w"),
        (1, s(58), "ÜSTÜNDE", "e"),
        (2, s(58), "ALTINDA", "e"),
        (3, s(52), "DEĞİŞİM %", "e"),
        (4, s(52), "KÂR %", "e"),
        (5, s(52), "ZARAR %", "e"),
        (6, s(40), "PÖ/PS", "center"),
        (7, s(44), "HACIM×", "e"),
        (8, s(40), "RSI▲", "e"),
        (9, s(40), "RSI▼", "e"),
        (10, s(30), "SMA", "center"),
        (11, s(20), "", "center"),
    )
    for col, width, label, anchor in cols:
        table.grid_columnconfigure(col, minsize=width)
        tk.Label(
            table,
            text=label,
            bg=_swm().CARD,
            fg=_swm().DIM,
            font=("Segoe UI", 6, "bold"),
            anchor=anchor,
        ).grid(row=0, column=col, sticky="ew", padx=(0, s(4)), pady=(0, s(4)))

    def mk_num(parent):
        e = _swm().modern_entry(
            parent,
            bg=_swm().RAISED,
            fg=_swm().FG,
            insertbackground=_swm().FG,
            relief="flat",
            width=6,
            font=(self.mono, 9),
            justify="right",
            highlightthickness=1,
            highlightbackground=_swm().ENTRY_BORDER,
            highlightcolor=_swm().ACCENT,
        )
        e.pack(fill="x", ipady=s(3))
        return e

    rows = {}
    alarms = self.cfg.get("alarms") or {}
    for idx, sym in enumerate(self.cfg.get("symbols") or []):
        rule = alarms.get(sym) or {}
        r = idx + 1
        tk.Label(
            table, text=sym, bg=_swm().CARD, fg=_swm().FG, font=self.f_sym, anchor="w"
        ).grid(row=r, column=0, sticky="w", pady=s(4))
        cells = {}
        for col, field in enumerate(
            ("above", "below", "pct", "profit", "loss"), start=1
        ):
            box = tk.Frame(table, bg=_swm().CARD)
            box.grid(row=r, column=col, sticky="ew", padx=(0, s(3)), pady=s(2))
            e = mk_num(box)
            if field in rule:
                e.insert(0, ("%.6g" % rule[field]).replace(".", ","))
            cells[field] = e
        ext = tk.BooleanVar(value=bool(rule.get("extended")))
        chk = _swm().modern_checkbutton(
            table,
            variable=ext,
            bg=_swm().CARD,
            fg=_swm().MUTED,
            activebackground=_swm().CARD,
            activeforeground=_swm().FG,
            selectcolor=_swm().RAISED,
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )
        chk.grid(row=r, column=6, pady=s(2))
        extra_cells = {}
        for col, field in ((7, "vol_spike"), (8, "rsi_above"), (9, "rsi_below")):
            box = tk.Frame(table, bg=_swm().CARD)
            box.grid(row=r, column=col, sticky="ew", padx=(0, s(3)), pady=s(2))
            e = mk_num(box)
            if field in rule:
                e.insert(0, ("%.6g" % rule[field]).replace(".", ","))
            extra_cells[field] = e
        sma_var = tk.BooleanVar(value=bool(rule.get("sma_cross")))
        sma_chk = _swm().modern_checkbutton(
            table,
            variable=sma_var,
            bg=_swm().CARD,
            fg=_swm().MUTED,
            activebackground=_swm().CARD,
            activeforeground=_swm().FG,
            selectcolor=_swm().RAISED,
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )
        sma_chk.grid(row=r, column=10, pady=s(2))
        clear = _swm().modern_button(
            table,
            text="✕",
            bg=_swm().CARD,
            fg=_swm().DIM,
            bd=0,
            activebackground=_swm().RED_DIM,
            activeforeground=_swm().RED,
            font=("Segoe UI", 8),
            cursor="hand2",
            command=lambda: clear_row(sym),
        )
        clear.grid(row=r, column=11, pady=s(2))
        rows[sym] = {
            "above": cells["above"],
            "below": cells["below"],
            "pct": cells["pct"],
            "profit": cells["profit"],
            "loss": cells["loss"],
            "extended": ext,
            "vol_spike": extra_cells["vol_spike"],
            "rsi_above": extra_cells["rsi_above"],
            "rsi_below": extra_cells["rsi_below"],
            "sma_cross": sma_var,
        }

    if not rows:
        tk.Label(
            table,
            text="Takip listesi boş.",
            bg=_swm().CARD,
            fg=_swm().MUTED,
            font=self.f_foot,
        ).grid(row=1, column=0, columnspan=12, pady=s(20))

    def clear_row(sym):
        rec = rows.get(sym)
        if not rec:
            return
        for key in (
            "above",
            "below",
            "pct",
            "profit",
            "loss",
            "vol_spike",
            "rsi_above",
            "rsi_below",
        ):
            rec[key].delete(0, "end")
        rec["extended"].set(False)
        rec["sma_cross"].set(False)

    def parse(widget):
        txt = (widget.get() or "").strip().replace(",", ".")
        if not txt:
            return None
        try:
            value = float(txt)
        except ValueError:
            return False
        return value if math.isfinite(value) and value > 0 else False

    dlg.update_idletasks()
    cv.configure(height=min(s(360), table.winfo_reqheight() + s(4)))
    status = tk.Label(
        dlg, text="", bg=_swm().CARD, fg=_swm().DIM, font=self.f_foot, anchor="w"
    )
    status.pack(fill="x", padx=s(18), pady=(s(6), 0))

    def save(event: tk.Event | None = None):
        out = {}
        for sym, rec in rows.items():
            values = {}
            for key in ("above", "below", "pct", "profit", "loss"):
                value = parse(rec[key])
                rec[key].config(
                    highlightbackground=(
                        _swm().ENTRY_BORDER if value is not False else _swm().RED
                    )
                )
                if value is False:
                    status.config(
                        text="%s: geçerli, pozitif sayı gir." % sym, fg=_swm().RED
                    )
                    rec[key].focus_set()
                    return
                if value is not None:
                    values[key] = value
            for key in ("vol_spike", "rsi_above", "rsi_below"):
                value = parse(rec[key])
                rec[key].config(
                    highlightbackground=(
                        _swm().ENTRY_BORDER if value is not False else _swm().RED
                    )
                )
                if value is False:
                    status.config(
                        text="%s: geçerli, pozitif sayı gir." % sym, fg=_swm().RED
                    )
                    rec[key].focus_set()
                    return
                if value is not None:
                    if key == "vol_spike" and value <= 1:
                        status.config(
                            text="%s: hacim katı 1'den büyük olmalı." % sym,
                            fg=_swm().RED,
                        )
                        rec[key].focus_set()
                        return
                    if key.startswith("rsi") and not (1 <= value <= 99):
                        status.config(
                            text="%s: RSI eşiği 1-99 arası olmalı." % sym, fg=_swm().RED
                        )
                        rec[key].focus_set()
                        return
                    values[key] = value
            if rec["sma_cross"].get():
                values["sma_cross"] = True
            if values:
                values["extended"] = bool(rec["extended"].get())
                out[sym] = values
        try:
            qs = int(q_start.get())
            qe = int(q_end.get())
        except ValueError:
            status.config(text="Sessiz saat 0–23 arası tam sayı olmalı.", fg=_swm().RED)
            return
        if not (0 <= qs <= 23 and 0 <= qe <= 23):
            status.config(text="Sessiz saat 0–23 arası olmalı.", fg=_swm().RED)
            return
        self.cfg["alarm_sound"] = bool(sound_on.get())
        self.cfg["quiet_enabled"] = bool(quiet_on.get())
        self.cfg["quiet_start"] = qs
        self.cfg["quiet_end"] = qe
        self.cfg["alarms"] = clean_alarms(out)
        _swm().save_config(self.cfg)
        self._alarm_state.clear()
        self.build_ui()
        status.config(
            text="Kaydedildi · %d sembolde alarm" % len(self.cfg["alarms"]),
            fg=_swm().GREEN,
        )

    hist = getattr(self, "alarm_history", [])[-3:]
    if hist:
        lines = [
            datetime.datetime.fromtimestamp(item["ts"]).strftime("%d.%m %H:%M")
            + " · "
            + item["message"]
            for item in hist
        ]
        tk.Label(
            dlg,
            text="Son alarmlar:\n" + "\n".join(lines),
            bg=_swm().CARD,
            fg=_swm().DIM,
            font=("Segoe UI", 6),
            justify="left",
            anchor="w",
            wraplength=s(450),
        ).pack(fill="x", padx=s(18), pady=(s(2), 0))

    footer = tk.Frame(dlg, bg=_swm().CARD)
    footer.pack(fill="x", padx=s(18), pady=(s(6), s(12)))
    _swm().modern_button(
        footer,
        text="Kaydet",
        bg=_swm().ACCENT,
        fg="#ffffff",
        bd=0,
        activebackground=_swm().ACCENT_HOVER,
        activeforeground="#ffffff",
        font=("Segoe UI", 9, "bold"),
        cursor="hand2",
        command=save,
    ).pack(side="right", ipadx=s(22), ipady=s(4))
    _swm().modern_button(
        footer,
        text="Kapat",
        bg=_swm().BTN,
        fg=_swm().FG,
        bd=0,
        activebackground=_swm().BTN_HOVER,
        activeforeground=_swm().FG,
        font=("Segoe UI", 9),
        cursor="hand2",
        command=dlg.destroy,
    ).pack(side="right", padx=(0, s(6)), ipadx=s(14), ipady=s(4))
    dlg.bind("<Escape>", lambda e: dlg.destroy())
    dlg.bind("<Control-s>", lambda e: (save(), "break")[1])
    dlg.bind(
        "<Destroy>",
        lambda e: (setattr(self, "_alarms_dlg", None) if e.widget is dlg else None),
    )
    table.update_idletasks()
    w = s(680)
    h = min(s(620), dlg.winfo_reqheight())
    sm = ctypes.windll.user32.GetSystemMetrics
    dlg.geometry("%dx%d+%d+%d" % (w, h, sm(0) // 2 - w // 2, sm(1) // 2 - h // 2))
    if focus_sym in rows:
        rows[focus_sym]["above"].focus_set()
        dlg.after(
            200,
            lambda: cv.yview_moveto(
                max(0.0, (list(rows).index(focus_sym)) / float(max(1, len(rows))))
            ),
        )
    return dlg


def open_portfolio_allocation(self) -> tk.Toplevel:
    """Portföy dağılım penceresi: çubuk veya pasta grafik seçeneği."""
    dlg = getattr(self, "_alloc_dlg", None)
    if dlg is not None and dlg.winfo_exists():
        dlg.deiconify()
        dlg.lift()
        dlg.focus_set()
        return dlg
    s = self.s
    dlg = tk.Toplevel(self.root)
    self._alloc_dlg = dlg
    dlg.configure(bg=_swm().CARD)
    dlg.attributes("-topmost", True)
    dlg.title("Portföy dağılımı")
    dlg.resizable(False, False)
    dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
    try:
        dlg.iconbitmap(_swm().ICON_FILE)
    except tk.TclError:
        pass
    _swm().dark_title_bar(dlg)
    dlg.bind("<Escape>", lambda ev: dlg.destroy())
    dlg.bind(
        "<Destroy>",
        lambda e: (setattr(self, "_alloc_dlg", None) if e.widget is dlg else None),
    )

    data = portfolio_allocation(
        self.cfg.get("positions"),
        self.last,
        self.cfg.get("symbol_groups"),
        bool(self.cfg.get("extended_hours", True)),
    )
    pad = s(12)
    row_h = s(17)
    width = s(430)
    hidden = bool(self.cfg.get("hide_portfolio_amount"))
    mono = getattr(self, "mono", "Consolas")
    currencies = sorted(data["by_currency"], key=lambda c: -data["by_currency"][c])

    # başlık + grafik türü seçimi
    header = tk.Frame(dlg, bg=_swm().CARD)
    header.pack(fill="x", padx=pad, pady=(pad, 0))
    tk.Label(
        header,
        text="Portföy dağılımı",
        bg=_swm().CARD,
        fg=_swm().FG,
        font=("Segoe UI", 11, "bold"),
    ).pack(side="left")
    line = tk.Frame(dlg, bg=_swm().ACCENT, height=2)
    line.pack(fill="x", padx=pad, pady=(s(3), s(4)))
    mode_var = tk.StringVar(value=self.cfg.get("alloc_chart", "bar"))

    canvas = tk.Canvas(dlg, width=width, bg=_swm().CARD, highlightthickness=0, bd=0)
    canvas.pack()

    seg_btns: dict[str, tk.Button] = {}

    def paint_seg():
        for m, b in seg_btns.items():
            active = mode_var.get() == m
            b.configure(
                bg=_swm().ACCENT if active else _swm().BTN,
                fg="#ffffff" if active else _swm().FG,
                activebackground=_swm().ACCENT_HOVER if active else _swm().BTN_HOVER,
            )

    def pick(mode):
        if mode not in ("bar", "pie"):
            return
        mode_var.set(mode)
        self.cfg["alloc_chart"] = mode
        _swm().save_config(self.cfg)
        paint_seg()
        draw()

    for label, mode in (("Çubuk", "bar"), ("Pasta", "pie")):
        b = _swm().modern_button(
            header,
            text=label,
            bd=0,
            cursor="hand2",
            font=("Segoe UI", 8),
            padx=s(10),
            command=partial(pick, mode),
        )
        b.pack(side="right", padx=(s(4), 0), ipady=s(1))
        seg_btns[mode] = b

        # Grafik renkleri satır/ticker renklerinden bağımsız: kategorik palet.
        # Sıra, para birimi içindeki büyüklük sırasına göre atanır; böylece
        # sembol rengi özelleştirilmiş olsa bile dilimler birbirinden ayrılır.
    color_map: dict[str, str] = {}

    def rebuild_colors():
        color_map.clear()
        for cur in currencies:
            rows = data["symbols"][cur]
            for idx, (name, _value, _pct) in enumerate(rows):
                color_map[name] = _swm().CHART_PALETTE[idx % len(_swm().CHART_PALETTE)]
            gstart = len(rows)
            for idx, (name, _value, _pct) in enumerate(data["groups"][cur]):
                color_map["G:" + name] = _swm().CHART_PALETTE[
                    (gstart + idx) % len(_swm().CHART_PALETTE)
                ]

    def color_for(name):
        return color_map.get(name) or color_map.get("G:" + name) or _swm().ACCENT

    rebuild_colors()

    inner_w = width - pad * 2

    def draw():
        canvas.delete("all")
        paint_seg()
        mode = mode_var.get()
        canvas.create_text(
            pad,
            s(2),
            text="Para birimleri ayrı normalize edilir; kur dönüşümü yok.",
            anchor="nw",
            fill=_swm().DIM,
            font=("Segoe UI", 7),
        )
        y = s(24)
        if not currencies:
            canvas.create_text(
                pad,
                y + s(8),
                anchor="nw",
                text="Fiyatı bilinen pozisyon yok.",
                fill=_swm().MUTED,
                font=("Segoe UI", 9),
            )
            canvas.config(height=y + s(40))
            return
        for cur in currencies:
            rows = data["symbols"][cur]
            group_rows = data["groups"][cur]
            if mode == "pie":
                content_h = pie_height(rows)
            else:
                content_h = len(rows) * (row_h + s(2))
                if len(group_rows) > 1:
                    content_h += row_h + len(group_rows) * (row_h + s(2))
            card_top = y
            card_h = s(30) + content_h + s(10)
            _swm().round_rect(
                canvas,
                pad,
                card_top,
                pad + inner_w,
                card_top + card_h,
                s(8),
                fill=_swm().RAISED,
            )
            total_txt = "gizli" if hidden else fmt_money(data["by_currency"][cur], cur)
            canvas.create_text(
                pad + s(10),
                card_top + s(15),
                text=cur,
                anchor="w",
                fill=_swm().AMBER,
                font=("Segoe UI", 8, "bold"),
            )
            canvas.create_text(
                pad + inner_w - s(10),
                card_top + s(15),
                text=total_txt,
                anchor="e",
                fill=_swm().DIM,
                font=(mono, 8),
            )
            cy = card_top + s(30)
            if mode == "pie":
                draw_pie(rows, cur, cy)
            else:
                cy = draw_bars(rows, cur, cy)
                if len(group_rows) > 1:
                    canvas.create_text(
                        pad + s(10),
                        cy + row_h / 2.0,
                        text="Gruplar",
                        anchor="w",
                        fill=_swm().MUTED,
                        font=("Segoe UI", 7),
                    )
                    cy += row_h
                    draw_bars(group_rows, cur, cy, group=True)
            y = card_top + card_h + s(8)
        canvas.config(height=y + s(4))

    def pie_height(rows):
        size = s(108)
        legend_h = len(rows) * s(19) + s(6)
        return max(size + s(8), legend_h)

    def draw_bars(rows, cur, y0, group=False):
        bar_w = s(150)
        label_w = s(78)
        inset = pad + s(10)
        rh = row_h + s(2)
        for name, value, pct in rows:
            cy = y0 + rh / 2.0
            short = name if len(name) <= 10 else name[:9] + "…"
            canvas.create_text(
                inset,
                cy,
                text=short,
                anchor="w",
                fill=_swm().FG,
                font=(mono, 8, "bold"),
            )
            bx = inset + label_w
            _swm().round_rect(
                canvas,
                bx,
                y0 + s(3),
                bx + bar_w,
                y0 + rh - s(3),
                s(4),
                fill=_swm().TRACK,
            )
            fill_w = max(s(2), bar_w * pct / 100.0) if pct > 0 else 0
            if fill_w:
                _swm().round_rect(
                    canvas,
                    bx,
                    y0 + s(3),
                    bx + fill_w,
                    y0 + rh - s(3),
                    s(4),
                    fill=color_for("G:" + name if group else name),
                )
            canvas.create_text(
                pad + inner_w - s(10),
                cy,
                text="%.1f%%" % pct,
                anchor="e",
                fill=_swm().FG,
                font=(mono, 8, "bold"),
            )
            if not hidden:
                canvas.create_text(
                    bx + bar_w + s(8),
                    cy,
                    text=fmt_money(value, cur),
                    anchor="w",
                    fill=_swm().DIM,
                    font=(mono, 7),
                )
            y0 += rh
        return y0

    def draw_pie(rows, cur, y0):
        size = s(108)
        cx = pad + s(10) + size / 2.0
        cy = y0 + size / 2.0 + s(4)
        start = 90.0  # üstten başla
        multi = len(rows) > 1
        for name, _value, pct in rows:
            extent = -360.0 * pct / 100.0  # saat yönü
            if abs(extent) < 0.5:
                continue
            if pct >= 99.95:
                # tk arc tam turu (±360) hiç çizmez; tek dilimde oval kullan
                canvas.create_oval(
                    cx - size / 2,
                    cy - size / 2,
                    cx + size / 2,
                    cy + size / 2,
                    fill=color_for(name),
                    outline="",
                )
            else:
                canvas.create_arc(
                    cx - size / 2,
                    cy - size / 2,
                    cx + size / 2,
                    cy + size / 2,
                    start=start,
                    extent=extent,
                    fill=color_for(name),
                    outline=_swm().RAISED if multi else "",
                    width=3 if multi else 1,
                    style="pieslice",
                )
            start += extent
        hole = size * 0.62
        canvas.create_oval(
            cx - hole / 2,
            cy - hole / 2,
            cx + hole / 2,
            cy + hole / 2,
            fill=_swm().RAISED,
            outline="",
        )
        top = rows[0] if rows else None
        if top is not None:
            canvas.create_text(
                cx, cy - s(7), text=top[0], fill=_swm().DIM, font=("Segoe UI", 6)
            )
            canvas.create_text(
                cx,
                cy + s(6),
                text="%.0f%%" % top[2],
                fill=_swm().FG,
                font=("Segoe UI", 11, "bold"),
            )
            # gösterge: renk chip + sembol + yüzde sağda, tutar altında
        lx = pad + s(10) + size + s(18)
        ly = y0 + s(5)
        right_x = pad + inner_w - s(10)
        for name, value, pct in rows:
            short = name if len(name) <= 9 else name[:8] + "…"
            _swm().round_rect(
                canvas, lx, ly + s(3), lx + s(8), ly + s(11), s(2), fill=color_for(name)
            )
            canvas.create_text(
                lx + s(13),
                ly + s(7),
                text=short,
                anchor="w",
                fill=_swm().FG,
                font=(mono, 8, "bold"),
            )
            canvas.create_text(
                right_x,
                ly + s(7),
                text="%.1f%%" % pct,
                anchor="e",
                fill=_swm().FG,
                font=(mono, 8),
            )
            if not hidden:
                canvas.create_text(
                    lx + s(13),
                    ly + s(15),
                    text=fmt_money(value, cur),
                    anchor="w",
                    fill=_swm().DIM,
                    font=(mono, 6),
                )
            ly += s(19)
        return

    draw()
    return dlg


def open_symbol_editor(self) -> tk.Toplevel:
    if self._editor is not None and self._editor.winfo_exists():
        self._editor.deiconify()
        self._editor.lift()
        self._editor.focus_set()
        return self._editor
    s = self.s
    dlg = tk.Toplevel(self.root)
    self._editor = dlg
    dlg.configure(bg=_swm().CARD)
    dlg.attributes("-topmost", True)
    dlg.title("Semboller")
    dlg.resizable(False, False)
    dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
    try:
        dlg.iconbitmap(_swm().ICON_FILE)
    except tk.TclError:
        pass
    _swm().dark_title_bar(dlg)

    _swm().dialog_header(dlg, "Takip listesi", pad=s(14))
    listf = tk.Frame(dlg, bg=_swm().CARD)
    listf.pack(fill="both", expand=True, padx=s(14))

    status = tk.Label(
        dlg,
        text="Ticker yazıp Enter'a bas. BIST için .IS (örn. ASELS.IS).",
        bg=_swm().CARD,
        fg=_swm().DIM,
        font=self.f_foot,
        wraplength=s(250),
        justify="left",
        anchor="w",
    )
    status.pack(fill="x", padx=s(14), pady=(s(6), s(2)))

    entry_row = tk.Frame(dlg, bg=_swm().CARD)
    entry_row.pack(fill="x", padx=s(14), pady=(s(2), s(2)))
    entry = _swm().modern_entry(
        entry_row,
        bg=_swm().RAISED,
        fg=_swm().FG,
        insertbackground=_swm().FG,
        relief="flat",
        font=("Segoe UI", 10),
        highlightthickness=1,
        highlightbackground=_swm().ENTRY_BORDER,
        highlightcolor=_swm().ACCENT,
        width=10,
    )
    entry.pack(side="left", fill="x", expand=True, ipady=s(4), ipadx=s(6))

    def fit():
        dlg.update_idletasks()
        dlg.geometry("%dx%d" % (s(300), dlg.winfo_reqheight()))

    def rebuild_list():
        for w in listf.winfo_children():
            w.destroy()
        if not self.cfg["symbols"]:
            tk.Label(
                listf,
                text="(liste boş)",
                bg=_swm().CARD,
                fg=_swm().MUTED,
                font=self.f_foot,
            ).pack(anchor="w")
        for sym in list(self.cfg["symbols"]):
            r = tk.Frame(listf, bg=_swm().RAISED)
            r.pack(fill="x", pady=1)
            tk.Label(
                r,
                text=sym,
                bg=_swm().RAISED,
                fg=_swm().FG,
                font=self.f_sym,
                width=10,
                anchor="w",
            ).pack(side="left", padx=(s(8), 0), pady=s(4))
            del_btn = _swm().modern_button(
                r,
                text="✕",
                bg=_swm().RAISED,
                fg=_swm().DIM,
                bd=0,
                activebackground=_swm().RED_DIM,
                activeforeground=_swm().RED,
                font=("Segoe UI", 9),
                cursor="hand2",
                command=partial(do_remove, sym),
            )
            del_btn.pack(side="right", padx=s(2))

    def do_remove(sym):
        if sym in self.cfg["symbols"]:
            self.cfg["symbols"].remove(sym)
            _swm().save_config(self.cfg)
            self.last.pop(sym, None)
            self.build_ui()
            self._restore_position()
            rebuild_list()
            status.config(text="%s kaldırıldı." % sym, fg=_swm().MUTED)
            fit()
            self.refresh_now()

    add_results: queue.Queue[tuple[int, str | None, QuoteDict | None, str | None]] = (
        queue.Queue()
    )
    add_seq = {"n": 0, "active": 0}

    def do_add(event: tk.Event | None = None):
        raw = entry.get()
        sym = clean_symbol(raw)
        if not sym:
            status.config(
                text="Geçerli bir ticker yaz (örn. AAPL, ASELS.IS).", fg=_swm().AMBER
            )
            return
        if sym in self.cfg["symbols"]:
            status.config(text="%s zaten listede." % sym, fg=_swm().AMBER)
            return
        if len(self.cfg["symbols"]) >= MAX_SYMBOLS:
            status.config(
                text="Liste dolu (en fazla %d sembol)." % MAX_SYMBOLS, fg=_swm().AMBER
            )
            return
            # Doğrulama ağ isteği ana thread'i dondurmasın: ayrı thread'de
            # çalışır. Sonuç, Tk'ye dokunmayan bir kuyruğa bırakılır; ana
            # thread `dlg.after` ile toplar (thread'den root.after çağırmak
            # "main thread is not in main loop" hatası verebiliyordu).
        add_btn.config(state="disabled")
        entry.config(state="disabled")
        status.config(text="%s doğrulanıyor…" % sym, fg=_swm().MUTED)
        # Zaman aşımından sonra geciken eski sonuç yeni isteğe karışmasın.
        add_seq["n"] += 1
        my_seq = add_seq["n"]
        add_seq["active"] = my_seq

        def worker():
            found, info, error = _swm().resolve_symbol(raw)
            add_results.put((my_seq, found, info, error))

        threading.Thread(target=worker, daemon=True).start()
        deadline = time.time() + 90

        def poll_add():
            if not dlg.winfo_exists():
                return
            if my_seq != add_seq["active"]:
                return  # yeni istek başladı; onun poll'u devraldı
            payload = None
            while True:
                try:
                    item = add_results.get_nowait()
                except queue.Empty:
                    break
                if item[0] == my_seq:
                    payload = item
                    break
            if payload is None:
                if time.time() > deadline:
                    add_btn.config(state="normal")
                    entry.config(state="normal")
                    status.config(text="Zaman aşımı. Tekrar dene.", fg=_swm().RED)
                    return
                dlg.after(120, poll_add)
                return
            _, found, info, error = payload
            add_btn.config(state="normal")
            entry.config(state="normal")
            if error == "network":
                status.config(
                    text="Bağlantı hatası. İnterneti kontrol edip tekrar dene.",
                    fg=_swm().RED,
                )
                return
            if error == "format":
                status.config(
                    text="Geçerli bir ticker yaz (örn. AAPL, ASELS.IS).",
                    fg=_swm().AMBER,
                )
                return
            if error or not found:
                status.config(
                    text="%s bulunamadı. BIST hissesiyse .IS ekle "
                    "(örn. ASELS.IS)." % sym,
                    fg=_swm().RED,
                )
                return
            if found in self.cfg["symbols"]:
                status.config(text="%s zaten listede." % found, fg=_swm().AMBER)
                return
            self.cfg["symbols"].append(found)
            _swm().save_config(self.cfg)
            if info:
                self.last[found] = info
            self.build_ui()
            self._restore_position()
            self.refresh_now()
            rebuild_list()
            entry.delete(0, "end")
            if found != sym:
                status.config(
                    text="%s eklendi (%s olarak bulundu)." % (sym, found),
                    fg=_swm().GREEN,
                )
            else:
                status.config(text="%s eklendi." % found, fg=_swm().GREEN)
            fit()

        poll_add()

    entry.bind("<Return>", do_add)
    add_btn = _swm().modern_button(
        entry_row,
        text="Ekle",
        bg=_swm().ACCENT,
        fg="#ffffff",
        bd=0,
        activebackground=_swm().ACCENT_HOVER,
        activeforeground="#ffffff",
        font=("Segoe UI", 9, "bold"),
        cursor="hand2",
        command=do_add,
    )
    add_btn.pack(side="left", padx=(s(6), 0), ipadx=s(10), ipady=s(4))
    _swm().modern_button(
        dlg,
        text="Kapat",
        bg=_swm().BTN,
        fg=_swm().FG,
        bd=0,
        activebackground=_swm().BTN_HOVER,
        activeforeground=_swm().FG,
        font=("Segoe UI", 9),
        cursor="hand2",
        command=dlg.destroy,
    ).pack(fill="x", padx=s(14), pady=(s(6), s(14)), ipady=s(3))

    sm = ctypes.windll.user32.GetSystemMetrics
    sw, sh = sm(0), sm(1)
    rebuild_list()
    fit()
    h = dlg.winfo_reqheight()
    w = s(300)
    dlg.geometry("%dx%d+%d+%d" % (w, h, sw // 2 - w // 2, sh // 2 - h // 2))
    entry.focus_set()
    return dlg


def open_group_editor(self) -> tk.Toplevel:
    dlg = getattr(self, "_groups_dlg", None)
    if dlg is not None and dlg.winfo_exists():
        dlg.deiconify()
        dlg.lift()
        dlg.focus_set()
        return dlg
    s = self.s
    dlg = tk.Toplevel(self.root)
    self._groups_dlg = dlg
    dlg.configure(bg=_swm().CARD)
    dlg.attributes("-topmost", True)
    dlg.title("Gruplar")
    dlg.resizable(False, False)
    dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
    try:
        dlg.iconbitmap(_swm().ICON_FILE)
    except tk.TclError:
        pass
    _swm().dark_title_bar(dlg)
    _swm().dialog_header(dlg, "Sembol grupları", pad=s(18))
    tk.Label(
        dlg,
        text="Grup adı yaz; boş bırakılan sembol grupsuz kalır. "
        "Menüdeki Grup filtresinden seçebilirsin.",
        bg=_swm().CARD,
        fg=_swm().DIM,
        font=self.f_foot,
        justify="left",
        wraplength=s(320),
    ).pack(anchor="w", padx=s(18), pady=(0, s(8)))
    holder = tk.Frame(dlg, bg=_swm().CARD)
    holder.pack(fill="both", expand=True, padx=s(18))
    cv = tk.Canvas(holder, bg=_swm().CARD, highlightthickness=0, bd=0, height=s(330))
    cv.pack(side="left", fill="both", expand=True)
    vs = _swm().modern_scrollbar(
        holder,
        orient="vertical",
        command=cv.yview,
        width=s(9),
        bg=_swm().CARD,
        troughcolor=_swm().CARD,
        bd=0,
        relief="flat",
        activebackground=_swm().BTN,
        highlightthickness=0,
    )
    table = tk.Frame(cv, bg=_swm().CARD)
    win = cv.create_window((0, 0), window=table, anchor="nw")
    cv.configure(yscrollcommand=vs.set)
    table.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
    cv.bind("<Configure>", lambda e: cv.itemconfigure(win, width=e.width))
    vs.pack(side="right", fill="y")
    entries = {}
    groups = self.cfg.get("symbol_groups") or {}
    for idx, sym in enumerate(self.cfg.get("symbols") or []):
        row = tk.Frame(table, bg=_swm().CARD)
        row.pack(fill="x", pady=2)
        tk.Label(
            row,
            text=sym,
            bg=_swm().CARD,
            fg=_swm().FG,
            font=self.f_sym,
            width=10,
            anchor="w",
        ).pack(side="left")
        e = _swm().modern_entry(
            row,
            bg=_swm().RAISED,
            fg=_swm().FG,
            insertbackground=_swm().FG,
            relief="flat",
            font=("Segoe UI", 9),
            highlightthickness=1,
            highlightbackground=_swm().ENTRY_BORDER,
            highlightcolor=_swm().ACCENT,
        )
        if groups.get(sym):
            e.insert(0, groups[sym])
        e.pack(side="left", fill="x", expand=True, ipady=s(3), padx=(s(6), 0))
        entries[sym] = e
    dlg.update_idletasks()
    cv.configure(height=min(s(330), table.winfo_reqheight() + s(4)))
    status = tk.Label(
        dlg, text="", bg=_swm().CARD, fg=_swm().DIM, font=self.f_foot, anchor="w"
    )
    status.pack(fill="x", padx=s(18), pady=(s(6), 0))

    def save(event: tk.Event | None = None):
        out = {}
        for sym, entry in entries.items():
            name = (entry.get() or "").strip()
            if name:
                out[sym] = name[:24]
        self.cfg["symbol_groups"] = clean_symbol_groups(out)
        names = set(self.cfg["symbol_groups"].values())
        if self.cfg.get("group_filter") not in names:
            self.cfg["group_filter"] = ""
            self.group_var.set("")
        _swm().save_config(self.cfg)
        self._refresh_group_menu()
        self.build_ui()
        self._restore_position()
        status.config(text="Kaydedildi · %d grup" % len(names), fg=_swm().GREEN)

    footer = tk.Frame(dlg, bg=_swm().CARD)
    footer.pack(fill="x", padx=s(18), pady=(s(6), s(12)))
    _swm().modern_button(
        footer,
        text="Kaydet",
        bg=_swm().ACCENT,
        fg="#ffffff",
        bd=0,
        activebackground=_swm().ACCENT_HOVER,
        activeforeground="#ffffff",
        font=("Segoe UI", 9, "bold"),
        cursor="hand2",
        command=save,
    ).pack(side="right", ipadx=s(22), ipady=s(4))
    _swm().modern_button(
        footer,
        text="Kapat",
        bg=_swm().BTN,
        fg=_swm().FG,
        bd=0,
        activebackground=_swm().BTN_HOVER,
        activeforeground=_swm().FG,
        font=("Segoe UI", 9),
        cursor="hand2",
        command=dlg.destroy,
    ).pack(side="right", padx=(0, s(6)), ipadx=s(14), ipady=s(4))
    dlg.bind("<Escape>", lambda e: dlg.destroy())
    dlg.bind("<Control-s>", lambda e: (save(), "break")[1])
    dlg.bind(
        "<Destroy>",
        lambda e: (setattr(self, "_groups_dlg", None) if e.widget is dlg else None),
    )
    dlg.update_idletasks()
    w = s(360)
    h = min(s(560), dlg.winfo_reqheight())
    sm = ctypes.windll.user32.GetSystemMetrics
    dlg.geometry("%dx%d+%d+%d" % (w, h, sm(0) // 2 - w // 2, sm(1) // 2 - h // 2))
    return dlg


def open_correlation_matrix(self) -> tk.Toplevel:
    """Görünür sembollerin gün içi getiri korelasyon matrisini göster."""
    dlg = getattr(self, "_corr_dlg", None)
    if dlg is not None and dlg.winfo_exists():
        dlg.deiconify()
        dlg.lift()
        dlg.focus_set()
        return dlg
    symbols = list(
        getattr(self, "_view_symbols", None) or self.cfg.get("symbols") or []
    )
    s = self.s
    dlg = tk.Toplevel(self.root)
    self._corr_dlg = dlg
    dlg.configure(bg=_swm().CARD)
    dlg.attributes("-topmost", True)
    dlg.title("Korelasyon matrisi")
    dlg.resizable(False, False)
    try:
        dlg.iconbitmap(_swm().ICON_FILE)
    except tk.TclError:
        pass
    _swm().dark_title_bar(dlg)
    dlg.bind("<Escape>", lambda ev: dlg.destroy())

    pad = s(12)
    label_w = s(56)
    cell_w = s(38)
    cell_h = s(23)
    n = len(symbols)
    width = max(s(260), pad * 2 + label_w + n * cell_w)
    height = max(s(150), pad * 2 + s(48) + n * cell_h)
    canvas = tk.Canvas(
        dlg, width=width, height=height, bg=_swm().CARD, highlightthickness=0, bd=0
    )
    canvas.pack()
    canvas.create_text(
        pad,
        pad,
        text="Gün içi getiri korelasyonu",
        anchor="nw",
        fill=_swm().FG,
        font=("Segoe UI", 10, "bold"),
    )
    canvas.create_text(
        pad,
        pad + s(19),
        text="Mevcut grafik serileriyle yerel hesap; ek API isteği yok.",
        anchor="nw",
        fill=_swm().DIM,
        font=("Segoe UI", 7),
    )
    canvas.create_rectangle(
        pad, pad + s(33), pad + s(58), pad + s(35), fill=_swm().ACCENT, outline=""
    )
    if n < 2:
        canvas.create_text(
            pad,
            pad + s(48),
            text="Matris için en az iki sembol gerekli.",
            anchor="nw",
            fill=_swm().MUTED,
            font=("Segoe UI", 9),
        )
        return dlg

    matrix = widget_features.correlation_matrix(
        {sym: ((self.last.get(sym) or {}).get("spark") or []) for sym in symbols}
    )
    x0 = pad + label_w
    y0 = pad + s(45)
    mono = getattr(self, "mono", "Consolas")
    for col, sym in enumerate(symbols):
        x = x0 + col * cell_w + cell_w / 2.0
        short = sym if len(sym) <= 6 else sym[:5] + "…"
        canvas.create_text(
            x, y0 - s(8), text=short, fill=_swm().DIM, font=(mono, 6, "bold")
        )
    for row, sym_a in enumerate(symbols):
        y = y0 + row * cell_h
        short_a = sym_a if len(sym_a) <= 8 else sym_a[:7] + "…"
        canvas.create_text(
            pad,
            y + cell_h / 2.0,
            text=short_a,
            anchor="w",
            fill=_swm().FG,
            font=(mono, 7, "bold"),
        )
        for col, sym_b in enumerate(symbols):
            x = x0 + col * cell_w
            val = matrix.get(sym_a, {}).get(sym_b)
            if val is None:
                fill, text = _swm().RAISED, "—"
            else:
                target = _swm().GREEN if val >= 0 else _swm().RED
                fill = _swm().blend_color(
                    _swm().TRACK, target, min(1.0, abs(val)) * 0.72
                )
                text = "%+.2f" % val
            _swm().round_rect(
                canvas, x + 1, y + 1, x + cell_w - 2, y + cell_h - 2, s(4), fill=fill
            )
            canvas.create_text(
                x + cell_w / 2.0,
                y + cell_h / 2.0,
                text=text,
                fill=_swm().FG,
                font=(mono, 6, "bold"),
            )
    return dlg


def save_watchlist_dialog(self) -> None:
    """Geçerli sembolleri isimli liste olarak kaydeden küçük diyalog."""
    if not (self.cfg.get("symbols") or []):
        return
    s = self.s
    dlg = tk.Toplevel(self.root)
    dlg.configure(bg=_swm().CARD)
    dlg.attributes("-topmost", True)
    dlg.title("Liste kaydet")
    dlg.resizable(False, False)
    try:
        dlg.iconbitmap(_swm().ICON_FILE)
    except tk.TclError:
        pass
    _swm().dark_title_bar(dlg)
    tk.Label(
        dlg, text="Liste adı", bg=_swm().CARD, fg=_swm().MUTED, font=self.f_foot
    ).pack(anchor="w", padx=s(14), pady=(s(12), s(3)))
    entry = _swm().modern_entry(
        dlg,
        width=20,
        bg=_swm().RAISED,
        fg=_swm().FG,
        insertbackground=_swm().FG,
        relief="flat",
        font=(self.mono, 10),
        highlightthickness=1,
        highlightbackground=_swm().ENTRY_BORDER,
        highlightcolor=_swm().ACCENT,
    )
    entry.pack(padx=s(14), ipady=s(3))
    entry.focus_set()
    status = tk.Label(dlg, text="", bg=_swm().CARD, fg=_swm().RED, font=self.f_foot)
    status.pack(anchor="w", padx=s(14), pady=(s(3), 0))

    def save(event: tk.Event | None = None):
        name = entry.get().strip()
        if not name or len(name) > 24 or any(ord(ch) < 32 for ch in name):
            status.config(text="1-24 karakter; kontrol karakteri olamaz.")
            return "break"
        lists = dict(self.cfg.get("watchlists") or {})
        if name not in lists and len(lists) >= 10:
            status.config(text="En fazla 10 liste.")
            return "break"
        lists[name] = list(self.cfg.get("symbols") or [])
        self.cfg["watchlists"] = clean_watchlists(lists)
        _swm().save_config(self.cfg)
        self._refresh_watchlist_menu()
        dlg.destroy()
        return "break"

    entry.bind("<Return>", save)
    entry.bind("<Escape>", lambda e: dlg.destroy())
    _swm().modern_button(
        dlg,
        text="Kaydet",
        bg=_swm().ACCENT,
        fg="#ffffff",
        bd=0,
        activebackground=_swm().ACCENT_HOVER,
        activeforeground="#ffffff",
        font=("Segoe UI", 9, "bold"),
        cursor="hand2",
        command=save,
    ).pack(pady=s(10), ipadx=s(20), ipady=s(3))
    dlg.update_idletasks()
    x = self.root.winfo_rootx() + self.W // 2 - dlg.winfo_reqwidth() // 2
    y = self.root.winfo_rooty() + s(80)
    dlg.geometry("+%d+%d" % (max(0, x), max(0, y)))


def toggle_command_palette(self) -> tk.Toplevel | None:
    """Ctrl+K komut paleti: eylemler + semboller, bulanık filtreli."""
    existing = getattr(self, "_palette_dlg", None)
    if existing is not None and existing.winfo_exists():
        existing.destroy()
        self._palette_dlg = None
        return None
    s = self.s
    dlg = tk.Toplevel(self.root)
    self._palette_dlg = dlg
    dlg.configure(bg=_swm().CARD)
    dlg.attributes("-topmost", True)
    dlg.overrideredirect(True)
    dlg.configure(highlightthickness=1, highlightbackground=_swm().ENTRY_BORDER)
    dlg.bind(
        "<Destroy>",
        lambda e: (setattr(self, "_palette_dlg", None) if e.widget is dlg else None),
    )

    entry = _swm().modern_entry(
        dlg,
        bg=_swm().RAISED,
        fg=_swm().FG,
        font=("Segoe UI", 11),
        insertbackground=_swm().FG,
    )
    entry.pack(fill="x", padx=s(8), pady=(s(8), s(4)), ipady=s(5))
    entry.focus_set()

    rows_frame = tk.Frame(dlg, bg=_swm().CARD)
    rows_frame.pack(fill="both", expand=True, padx=s(4), pady=(0, s(4)))

    # komut listesi: (etiket, anahtarlar, eylem)
    def sym_action(sym):
        return lambda: self.open_detail(sym)

    commands: list[tuple[str, str, Callable[[], Any]]] = []
    for sym in self.cfg.get("symbols") or []:
        commands.append(("%s detay" % sym, sym, sym_action(sym)))
    actions = [
        ("Ayarlar", "ayarlar tercihler", self.open_settings_editor),
        ("Sembol ekle / çıkar", "sembol ekle çıkar ticker", self.open_symbol_editor),
        ("Gruplar", "grup düzenle", self.open_group_editor),
        ("Portföy pozisyonları", "portföy pozisyon", self.open_portfolio_editor),
        ("Portföy dağılımı", "dağılım pasta grafik", self.open_portfolio_allocation),
        ("Korelasyon matrisi", "korelasyon matris", self.open_correlation_matrix),
        ("Alarmlar", "alarm düzenle", self.open_alarm_editor),
        ("Yenile", "yenile tazele refresh", self.refresh_now),
        ("Ticker modu", "ticker kayan yazı", self.toggle_ticker),
        ("Odak modu", "odak focus", self.toggle_focus),
        ("Gizle", "gizle sakla", self.hide_window),
        ("Çıkış", "çıkış kapat exit", self.exit_app),
    ]
    for label, keys, fn in actions:
        commands.append((label, keys, fn))

    state: dict[str, Any] = {"sel": 0, "matches": []}

    width = s(340)

    def execute(item):
        dlg.destroy()
        label, _keys, fn = item
        try:
            fn()
        except Exception:
            _swm().log.exception("palet komutu başarısız: %s", label)

    def render():
        for w in rows_frame.winfo_children():
            w.destroy()
        for idx, item in enumerate(state["matches"][:8]):
            label, keys, _fn = item
            sel = idx == state["sel"]
            rowbg = _swm().ACCENT if sel else _swm().CARD
            rowfg = "#ffffff" if sel else _swm().FG
            row = tk.Frame(rows_frame, bg=rowbg)
            row.pack(fill="x", pady=1)
            tk.Label(
                row, text=label, bg=rowbg, fg=rowfg, font=("Segoe UI", 9), anchor="w"
            ).pack(side="left", padx=s(8), pady=s(4))

            def _press(_e: tk.Event, it: Any = item) -> None:
                execute(it)

            def _hover(_e: tk.Event, i: int = idx) -> None:
                select(i)

            for widget in (row, row.winfo_children()[0]):
                widget.bind("<Button-1>", _press)
                widget.bind("<Enter>", _hover)

    def select(idx):
        state["sel"] = idx
        render()

    def refilter(_event=None):
        if _event is not None and _event.keysym in ("Up", "Down", "Return", "Escape"):
            return  # ok/enter tuşlarının bırakılması filtreyi sıfırlamasın
        text = entry.get().strip().casefold()
        if not text:
            state["matches"] = list(commands)
        else:
            state["matches"] = [
                c
                for c in commands
                if text in c[0].casefold() or text in c[1].casefold()
            ]
        state["sel"] = 0
        render()
        dlg.update_idletasks()
        h = s(8) * 2 + s(30) + min(len(state["matches"]), 8) * s(25) + s(6)
        x = self.root.winfo_rootx() + max(0, (self.W - width) // 2)
        y = self.root.winfo_rooty() + s(48)
        dlg.geometry("%dx%d+%d+%d" % (width, h, max(0, x), max(0, y)))

    def on_key(event: tk.Event):
        if event.keysym == "Down":
            state["sel"] = min(state["sel"] + 1, len(state["matches"][:8]) - 1)
            render()
            return "break"
        if event.keysym == "Up":
            state["sel"] = max(state["sel"] - 1, 0)
            render()
            return "break"
        if event.keysym == "Return":
            if state["matches"]:
                execute(state["matches"][:8][state["sel"]])
            return "break"
        if event.keysym == "Escape":
            dlg.destroy()
            return "break"
        return None

    entry.bind("<KeyRelease>", refilter)
    entry.bind("<Key>", on_key, add="+")
    refilter()
    return dlg
