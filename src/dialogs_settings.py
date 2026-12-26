"""Ayarlar diyaloğu (`dialogs.py` alt modülü)."""

import ctypes
import sys
import tkinter as tk
from functools import partial
from typing import Any
import ui_kit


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


def _build_settings(self, dlg: Any, center: bool) -> None:
    s = self.s
    if center:
        self._settings_scroll = (0.0, 1.0)
    dlg.configure(bg=_swm().CARD)
    _swm().dark_title_bar(dlg)
    for child in dlg.winfo_children():
        child.destroy()
    self._settings_last_lbl = None
    self._settings_hotkey_lbl = None
    self._settings_status_lbl = None

    # ---- başlık ----
    head = _swm().dialog_header(
        dlg,
        "Ayarlar",
        pad=s(18),
        subtitle="Değişiklikler anında uygulanır.",
        badge=_swm().APP_VERSION,
    )
    avail = getattr(self, "_available_update", None)
    if isinstance(avail, dict) and avail.get("version"):
        _swm().modern_button(
            head,
            text="↑ v%s" % avail["version"],
            bg=_swm().ACCENT,
            fg="#ffffff",
            font=ui_kit.ui_font(7, "bold"),
            padx=s(7),
            pady=s(2),
            command=self.open_update_dialog,
        ).pack(side="right", anchor="n")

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
    def section(parent: Any, title: str) -> Any:
        tk.Label(
            parent,
            text=title,
            bg=_swm().CARD,
            fg=_swm().DIM,
            font=ui_kit.ui_font(6, "bold"),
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

    def add_row(card: Any, title: str, hint: Any=None, last: Any=False) -> Any:
        row = tk.Frame(card, bg=_swm().RAISED)
        row.pack(fill="x")
        left = tk.Frame(row, bg=_swm().RAISED)
        left.pack(side="left", padx=(s(11), s(4)), pady=s(6))
        tk.Label(
            left,
            text=title,
            bg=_swm().RAISED,
            fg=_swm().FG,
            font=ui_kit.ui_font(9),
            anchor="w",
        ).pack(anchor="w")
        hint_lbl = None
        if hint:
            hint_lbl = tk.Label(
                left,
                text=hint,
                bg=_swm().RAISED,
                fg=_swm().DIM,
                font=ui_kit.ui_font(7),
                anchor="w",
                justify="left",
            )
            hint_lbl.pack(anchor="w", pady=(s(1), 0))
        if not last:
            tk.Frame(card, bg=_swm().DIVIDER, height=1).pack(fill="x", padx=s(11))
        return row, hint_lbl

    def segmented(
        parent: Any,
        options: Any,
        getter: Any,
        on_pick: Any,
        cols: int | None = None,
        swatches: dict[str, str] | None = None,
    ) -> Any:
        box = tk.Frame(parent, bg=_swm().RAISED)
        cells = {}
        rows = (
            [options[i : i + cols] for i in range(0, len(options), cols)]
            if cols and len(options) > cols
            else [options]
        )
        for r_idx, chunk in enumerate(rows):
            line_box = tk.Frame(box, bg=_swm().RAISED)
            line_box.pack(anchor="e", pady=(s(2) if r_idx else 0, 0))
            for label, value in chunk:
                cell = tk.Frame(line_box, bg=_swm().RAISED)
                cell.pack(side="left", padx=(s(2), 0))
                top = tk.Frame(cell, bg=_swm().RAISED)
                top.pack()
                if swatches and value in swatches:
                    dot = tk.Frame(
                        top,
                        bg=swatches[value],
                        width=s(5),
                        height=s(5),
                        cursor="hand2",
                    )
                    dot.pack_propagate(False)
                    dot.pack(side="left", padx=(s(2), 0))

                    def _on_dot(_e: tk.Event, v: Any = value) -> Any:
                        return on_pick(v)

                    dot.bind("<Button-1>", _on_dot)
                btn = _swm().modern_button(
                    top,
                    text=label,
                    bd=0,
                    relief="flat",
                    bg=_swm().RAISED,
                    fg=_swm().MUTED,
                    activebackground=_swm().RAISED,
                    activeforeground=_swm().FG,
                    font=ui_kit.ui_font(8),
                    cursor="hand2",
                    padx=s(4 if swatches else 5),
                    pady=s(2),
                    command=partial(on_pick, value),
                )
                btn.pack(side="left")
                line = tk.Frame(cell, bg=_swm().RAISED, height=s(2))
                line.pack(fill="x", padx=s(3))
                cells[value] = (btn, line)
        cur = getter()
        for value, (btn, line) in cells.items():
            sel = value == cur
            btn.configure(
                fg=_swm().FG if sel else _swm().MUTED,
                font=ui_kit.ui_font(8, "bold" if sel else "normal"),
            )
            line.configure(bg=_swm().ACCENT if sel else _swm().RAISED)
        return box

    def switch(parent: Any, getter: Any, on_change: Any) -> Any:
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

        def draw() -> None:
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

        def clicked(event: tk.Event | None = None) -> None:
            on_change(not getter())
            draw()

        cv.bind("<Button-1>", clicked)
        draw()
        return cv

    def small_button(parent: Any, text: str, command: Any) -> Any:
        return _swm().modern_button(
            parent,
            text=text,
            bg=_swm().BTN,
            fg=_swm().FG,
            bd=0,
            activebackground=_swm().BTN_HOVER,
            activeforeground=_swm().FG,
            font=ui_kit.ui_font(8),
            cursor="hand2",
            padx=s(9),
            pady=s(3),
            command=command,
        )

        # ---- sol: görünüm ----

    card = section(left_col, "GÖRÜNÜM")
    row, _ = add_row(card, "Tema")
    all_pals = _swm().all_palettes(self.cfg)
    t_order = _swm().all_theme_order(self.cfg)
    segmented(
        row,
        [(_swm().theme_label(k, self.cfg), k) for k in t_order],
        lambda: self.cfg["theme"],
        self._pick_theme,
        cols=5,
        swatches={k: all_pals[k]["accent"] for k in t_order if k in all_pals},
    ).pack(side="right", padx=(0, s(9)), pady=s(4))

    row, _ = add_row(
        card,
        "Tema & Düzen Stüdyosu",
        "Özel renk paleti, kart genişliği, rozet ve fontlar",
    )
    small_button(row, "Stüdyo…", self.open_theme_studio).pack(
        side="right", padx=(0, s(11))
    )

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

    def on_opacity(val: float, commit: bool) -> None:
        pct = int(round(val))
        op_val.config(text="%d%%" % pct)
        if commit:
            self.set_opacity(pct / 100.0)
            self._settings_note("Opaklık: %d%%." % pct)
        else:
            self._apply_opacity(pct / 100.0)

    def slider(parent: Any, value: float, on_change: Any) -> Any:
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

        def draw(val: float) -> None:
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

        def value_at(px: Any) -> Any:
            frac = (px - pad) / float(w - 2 * pad)
            return 60.0 + min(1.0, max(0.0, frac)) * 40.0

        def move(ev: tk.Event) -> None:
            state["val"] = value_at(ev.x)
            draw(state["val"])
            on_change(state["val"], False)

        def release(ev: tk.Event) -> None:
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
        card, "Makro şerit", "SPY · QQQ · VIX · USD/TRY tek satır özeti"
    )
    switch(
        row, lambda: self.cfg.get("macro_strip", False), self._pick_macro_strip
    ).pack(side="right", padx=(0, s(11)))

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
        card, "Tanılama paketi", "Log + sistem özeti (portföy gizlenir)"
    )
    small_button(row, "Oluştur", self.export_diagnostics).pack(
        side="right", padx=(0, s(9))
    )
    row, _ = add_row(
        card, "Yedekle / geri yükle", "Tam kullanıcı verisi; snapshot hariç", last=True
    )
    small_button(row, "Geri yükle", self.restore_backup).pack(
        side="right", padx=(0, s(9))
    )
    small_button(row, "Yedekle", self.export_backup).pack(
        side="right", padx=(0, s(4))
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
        font=ui_kit.ui_font(7),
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
        font=ui_kit.ui_font(9),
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
        font=ui_kit.ui_font(9, "bold"),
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

        def on_yscroll(first: Any, last: Any) -> None:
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
        body_w = body.winfo_reqwidth()
        w = min(max(s(680), body_w + s(56), dlg.winfo_reqwidth()), sw_ - s(40))
        h = dlg.winfo_reqheight()
        dlg.geometry(
            "%dx%d+%d+%d" % (w, h, max(0, sw_ // 2 - w // 2), max(0, sh_ // 2 - h // 2))
        )
    canvas.yview_moveto(self._settings_scroll[0])


