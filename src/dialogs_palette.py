"""Ctrl+K komut paleti diyaloğu.

`dialogs.py`'den ayrıldı; ilk parametre StockWidget örneğidir ve ana sınıfa
metot olarak bağlanır.
"""

import sys
import tkinter as tk
from functools import partial
from typing import Any, Callable
import ui_kit


def _swm() -> Any:
    mod = sys.modules.get("stock_widget")
    if mod is None:
        mod = sys.modules.get("__main__")
    return mod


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
    native_dwm = _swm().apply_borderless_dwm(
        dlg, border_color=_swm().ACCENT, small_round=True
    )
    if not native_dwm:
        dlg.configure(highlightthickness=1, highlightbackground=_swm().ACCENT)
    dlg.bind(
        "<Destroy>",
        lambda e: (setattr(self, "_palette_dlg", None) if e.widget is dlg else None),
    )

    tk.Frame(dlg, bg=_swm().ACCENT, height=2).pack(fill="x")
    hdr = tk.Frame(dlg, bg=_swm().CARD)
    hdr.pack(fill="x", padx=s(10), pady=(s(6), s(2)))
    tk.Label(
        hdr,
        text="KOMUT PALETİ",
        bg=_swm().CARD,
        fg=_swm().ACCENT,
        font=ui_kit.ui_font(7, "bold"),
    ).pack(side="left")
    tk.Label(
        hdr,
        text="↑↓ · Enter · Esc",
        bg=_swm().CARD,
        fg=_swm().DIM,
        font=ui_kit.ui_font(7),
    ).pack(side="right")

    entry = _swm().modern_entry(
        dlg,
        bg=_swm().RAISED,
        fg=_swm().FG,
        font=ui_kit.ui_font(10),
        insertbackground=_swm().FG,
    )
    entry.pack(fill="x", padx=s(10), pady=(s(2), s(6)), ipady=s(5))
    entry.focus_set()

    rows_frame = tk.Frame(dlg, bg=_swm().CARD)
    rows_frame.pack(fill="both", expand=True, padx=s(6), pady=(0, s(6)))

    # komut listesi: (etiket, anahtarlar, eylem)
    def sym_action(sym: str) -> Any:
        return lambda: self.open_detail(sym)

    commands: list[tuple[str, str, Callable[[], Any]]] = []
    for sym in self.cfg.get("symbols") or []:
        commands.append(("%s detay" % sym, sym, sym_action(sym)))
        commands.append(
            (
                "%s SEC Röntgen" % sym,
                "%s sec röntgen xray dilution runway" % sym,
                partial(self.open_sec_xray, sym),
            )
        )
    def _update_action() -> None:
        if getattr(self, "_available_update", None):
            self.open_update_dialog()
        else:
            self.check_updates()

    actions = [
        ("Ayarlar", "ayarlar tercihler settings", self.open_settings_editor),
        (
            "Tema & Düzen Stüdyosu",
            "tema düzen stüdyo studio custom theme layout font",
            self.open_theme_studio,
        ),
        ("Sembol ekle / çıkar", "sembol ekle çıkar ticker", self.open_symbol_editor),
        ("Gruplar", "grup düzenle", self.open_group_editor),
        ("Portföy pozisyonları", "portföy pozisyon", self.open_portfolio_editor),
        ("Portföy dağılımı", "dağılım pasta grafik", self.open_portfolio_allocation),
        ("Nakit ve hareketler", "nakit temettü realize cashflow", self.open_portfolio_cashflow_editor),
        ("Portföy gizliliği", "gizlilik privacy maskele", self.toggle_portfolio_privacy),
        ("Korelasyon matrisi", "korelasyon matris", self.open_correlation_matrix),
        (
            "Yaklaşan olaylar",
            "yaklaşan olaylar bilanço temettü ex-div takvim catalysts earnings dividend",
            self.open_catalysts_dialog,
        ),
        ("Alarmlar", "alarm düzenle", self.open_alarm_editor),
        ("Yenile", "yenile tazele refresh", self.refresh_now),
        ("Mini heatmap", "heatmap ısı haritası", self.toggle_heatmap),
        ("Makro şerit", "makro endeks spy qqq vix usdtry", self.toggle_macro_strip),
        ("Ticker modu", "ticker kayan yazı", self.toggle_ticker),
        ("Odak modu", "odak focus", self.toggle_focus),
        ("Klavye kısayolları", "kısayol shortcut help yardım f1 ?", self.open_shortcuts_dialog),
        ("Neler yeni?", "neler yeni whats new changelog sürüm", self.open_whats_new),
        ("Güncelleme denetle", "güncelleme sürüm update", _update_action),
        ("Gizle", "gizle sakla", self.hide_window),
        ("Çıkış", "çıkış kapat exit", self.exit_app),
    ]
    for label, keys, fn in actions:
        commands.append((label, keys, fn))
    watchlists = self.cfg.get("watchlists") or {}
    for wl_name in sorted(k for k in watchlists if isinstance(k, str) and k.strip()):
        if watchlists.get(wl_name):
            commands.append(
                (
                    "Liste: %s" % wl_name,
                    "liste watchlist %s" % wl_name,
                    partial(self.switch_watchlist, wl_name),
                )
            )
    groups = sorted(
        {
            g.strip()
            for g in (self.cfg.get("symbol_groups") or {}).values()
            if isinstance(g, str) and g.strip()
        }
    )
    if groups:
        commands.append(
            (
                "Grup: Tümü",
                "grup group tümü all filtre",
                partial(self.set_group_filter, ""),
            )
        )
        for g_name in groups:
            commands.append(
                (
                    "Grup: %s" % g_name,
                    "grup group filtre %s" % g_name,
                    partial(self.set_group_filter, g_name),
                )
            )
    for tkey in _swm().all_theme_order(self.cfg):
        ttitle = _swm().theme_label(tkey, self.cfg)
        commands.append(
            (
                "Tema: %s" % ttitle,
                "tema theme %s %s" % (tkey, ttitle),
                partial(self.set_theme, tkey),
            )
        )
    dlg._palette_commands = commands  # type: ignore[attr-defined]

    state: dict[str, Any] = {"sel": 0, "matches": []}

    width = s(340)

    def execute(item: Any) -> None:
        dlg.destroy()
        label, _keys, fn = item
        try:
            fn()
        except Exception:
            _swm().log.exception("palet komutu başarısız: %s", label)

    def render() -> None:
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
                row, text=label, bg=rowbg, fg=rowfg, font=ui_kit.ui_font(9), anchor="w"
            ).pack(side="left", padx=s(8), pady=s(4))

            def _press(_e: tk.Event, it: Any = item) -> None:
                execute(it)

            def _hover(_e: tk.Event, i: int = idx) -> None:
                select(i)

            for widget in (row, row.winfo_children()[0]):
                widget.bind("<Button-1>", _press)
                widget.bind("<Enter>", _hover)

    def select(idx: int) -> None:
        if state["sel"] == idx:
            return
        state["sel"] = idx
        render()

    def refilter(_event: Any=None) -> None:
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
        h = s(28) + s(34) + min(len(state["matches"]), 8) * s(27) + s(12)
        x = self.root.winfo_rootx() + max(0, (self.W - width) // 2)
        y = self.root.winfo_rooty() + s(48)
        dlg.geometry("%dx%d+%d+%d" % (width, h, max(0, x), max(0, y)))
        if not native_dwm:
            _swm().apply_win10_round_region(dlg, width, h, s(8))

    def on_key(event: tk.Event) -> Any:
        if event.keysym == "Down":
            state["sel"] = min(
                state["sel"] + 1, max(0, len(state["matches"][:8]) - 1)
            )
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


_SHORTCUT_GROUPS: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    (
        "GENEL",
        (
            ("Ctrl+Alt+S", "Widget'ı göster / gizle (genel)"),
            ("Ctrl+K", "Komut paleti"),
            ("F5", "Fiyatları şimdi yenile"),
            ("? / F1", "Klavye kısayolları"),
            ("Ctrl++", "Büyük yazı tipi (erişilebilirlik)"),
            ("Esc", "Aramayı veya açık pencereyi kapat"),
        ),
    ),
    (
        "KART VE LİSTE",
        (
            ("Ctrl+F", "Sembollerde hızlı arama"),
            ("Ctrl+1..9", "Sekme şeridinde liste / grup değiştir"),
            ("↑ / ↓", "Satırlar arasında gezin"),
            ("Enter", "Seçili sembolün detayını aç"),
            ("Ctrl+H", "Mini heatmap şeridini aç / kapat"),
            ("Ctrl+T", "Kayan ticker modunu aç / kapat"),
            ("Ctrl+← / →", "Odak modunda önceki / sonraki sembol"),
            ("Sürükle", "Satır sırasını değiştir veya kartı taşı"),
            ("Çift tık", "Üst / alt çubukta sembol editörünü aç"),
            ("Sağ tık", "Satır veya genel bağlam menüsü"),
        ),
    ),
    (
        "DETAY VE GRAFİK",
        (
            ("Shift+Sürükle", "Grafikte iki nokta arası getiri ölç"),
            ("Sürükle (çizgi)", "Alarm veya fiyat seviyesini dikey sürükle"),
            ("Grafiğe tıkla", "Fiyat üzerinde hızlı alarm kur"),
            ("Üzerinde gez", "Crosshair ile OHLC ve tarih oku"),
        ),
    ),
    (
        "STÜDYO VE DİYALOGLAR",
        (
            ("Ctrl+S", "Değişiklikleri kaydet (portföy, gruplar, alarmlar)"),
            ("Esc", "Diyalogu kapat veya canlı önizlemeyi iptal et"),
        ),
    ),
)


def open_shortcuts_dialog(self: Any) -> tk.Toplevel:
    """Gruplanmış ve aranabilir klavye kısayolları penceresi (? / F1)."""
    existing = getattr(self, "_shortcuts_dlg", None)
    if existing is not None and existing.winfo_exists():
        existing.deiconify()
        existing.lift()
        existing.focus_set()
        return existing
    import ctypes

    sw = _swm()
    t = sw.THEME
    s = self.s
    dlg = tk.Toplevel(self.root)
    self._shortcuts_dlg = dlg
    dlg.configure(bg=t.card)
    dlg.attributes("-topmost", True)
    dlg.title("Klavye kısayolları")
    dlg.resizable(False, False)
    try:
        dlg.iconbitmap(sw.ICON_FILE)
    except tk.TclError:
        pass
    ui_kit.dark_title_bar(dlg)
    dlg.bind("<Escape>", lambda _e: dlg.destroy())
    dlg.bind(
        "<Destroy>",
        lambda e: setattr(self, "_shortcuts_dlg", None) if e.widget is dlg else None,
    )

    ui_kit.dialog_header(
        dlg,
        "Klavye kısayolları",
        pad=s(16),
        subtitle="Hızlı gezinme, grafik ölçümü ve pencere kontrolleri.",
        badge="? / F1",
    )

    search_var = tk.StringVar(dlg)
    search_entry = sw.modern_entry(
        dlg,
        textvariable=search_var,
        bg=t.raised,
        fg=t.fg,
        insertbackground=t.fg,
        font=ui_kit.ui_font(9),
        highlightthickness=1,
        highlightbackground=t.entry_border,
        highlightcolor=t.accent,
    )
    search_entry.pack(fill="x", padx=s(16), pady=(0, s(8)), ipady=s(4))
    dlg._shortcuts_search = search_entry  # type: ignore[attr-defined]

    holder = tk.Frame(dlg, bg=t.card)
    holder.pack(fill="both", expand=True, padx=s(16))
    cv = tk.Canvas(
        holder, bg=t.card, highlightthickness=0, bd=0, width=s(400), height=s(360)
    )
    cv.pack(side="left", fill="both", expand=True)
    vs = sw.modern_scrollbar(
        holder,
        orient="vertical",
        command=cv.yview,
        width=s(8),
        bg=t.card,
        troughcolor=t.card,
        bd=0,
        relief="flat",
        activebackground=t.btn,
        highlightthickness=0,
    )
    inner = tk.Frame(cv, bg=t.card)
    win = cv.create_window((0, 0), window=inner, anchor="nw")
    cv.configure(yscrollcommand=vs.set)
    inner.bind("<Configure>", lambda _e: cv.configure(scrollregion=cv.bbox("all")))
    cv.bind("<Configure>", lambda e: cv.itemconfigure(win, width=e.width))
    vs.pack(side="right", fill="y")

    def _on_wheel(ev: tk.Event) -> None:
        if ev.delta:
            cv.yview_scroll(int(-ev.delta / 120), "units")

    dlg.bind("<MouseWheel>", _on_wheel)

    def render_list(_ev: Any = None) -> None:
        for child in inner.winfo_children():
            child.destroy()
        q = search_entry.get().strip().casefold()
        shown = 0
        for group_title, items in _SHORTCUT_GROUPS:
            t_group = sw.T(group_title)
            matched: list[tuple[str, str]] = []
            for key_txt, desc in items:
                t_key = sw.T(key_txt)
                t_desc = sw.T(desc)
                if (
                    not q
                    or q in t_key.casefold()
                    or q in t_desc.casefold()
                    or q in t_group.casefold()
                    or q in key_txt.casefold()
                    or q in desc.casefold()
                ):
                    matched.append((key_txt, desc))
            if not matched:
                continue
            tk.Label(
                inner,
                text=group_title,
                bg=t.card,
                fg=t.accent,
                font=ui_kit.ui_font(7, "bold"),
                anchor="w",
            ).pack(fill="x", pady=(s(6) if shown else 0, s(3)))
            card = ui_kit.modern_card(inner)
            card.pack(fill="x", pady=(0, s(4)))
            for idx, (key_txt, desc) in enumerate(matched):
                shown += 1
                if idx > 0:
                    tk.Frame(card, bg=t.divider, height=1).pack(fill="x", padx=s(8))
                row = tk.Frame(card, bg=t.raised)
                row.pack(fill="x", padx=s(8), pady=s(4))
                tk.Label(
                    row,
                    text=desc,
                    bg=t.raised,
                    fg=t.fg,
                    font=ui_kit.ui_font(8),
                    anchor="w",
                ).pack(side="left", fill="x", expand=True)
                pill = tk.Label(
                    row,
                    text=key_txt,
                    bg=t.btn,
                    fg=t.fg,
                    font=(self.mono, 8, "bold"),
                    padx=s(6),
                    pady=s(1),
                    highlightthickness=1,
                    highlightbackground=t.divider,
                )
                pill.pack(side="right", padx=(s(8), 0))
        if shown == 0:
            tk.Label(
                inner,
                text="Eşleşen kısayol bulunamadı.",
                bg=t.card,
                fg=t.dim,
                font=ui_kit.ui_font(8),
                anchor="w",
            ).pack(fill="x", pady=s(10))
        dlg._shortcuts_count = shown  # type: ignore[attr-defined]
        cv.yview_moveto(0.0)

    search_entry.bind("<KeyRelease>", render_list)
    dlg._shortcuts_refilter = render_list  # type: ignore[attr-defined]
    render_list()

    foot = tk.Frame(dlg, bg=t.card)
    foot.pack(fill="x", padx=s(16), pady=(s(8), s(12)))
    tk.Label(
        foot,
        text="Kısayol ara… (Esc ile kapat)",
        bg=t.card,
        fg=t.dim,
        font=ui_kit.ui_font(7),
        anchor="w",
    ).pack(side="left")
    ui_kit.modern_button(
        foot,
        text="Kapat",
        bg=t.btn,
        fg=t.fg,
        font=ui_kit.ui_font(8),
        padx=s(12),
        pady=s(3),
        command=dlg.destroy,
    ).pack(side="right")

    dlg.update_idletasks()
    w = max(s(440), dlg.winfo_reqwidth())
    h = min(s(540), dlg.winfo_reqheight())
    sm = ctypes.windll.user32.GetSystemMetrics
    dlg.geometry("%dx%d+%d+%d" % (w, h, sm(0) // 2 - w // 2, sm(1) // 2 - h // 2))
    search_entry.focus_set()
    return dlg
