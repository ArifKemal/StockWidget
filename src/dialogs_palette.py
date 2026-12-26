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
        ("Alarmlar", "alarm düzenle", self.open_alarm_editor),
        ("Yenile", "yenile tazele refresh", self.refresh_now),
        ("Mini heatmap", "heatmap ısı haritası", self.toggle_heatmap),
        ("Makro şerit", "makro endeks spy qqq vix usdtry", self.toggle_macro_strip),
        ("Ticker modu", "ticker kayan yazı", self.toggle_ticker),
        ("Odak modu", "odak focus", self.toggle_focus),
        ("Güncelleme denetle", "güncelleme sürüm update", _update_action),
        ("Gizle", "gizle sakla", self.hide_window),
        ("Çıkış", "çıkış kapat exit", self.exit_app),
    ]
    for label, keys, fn in actions:
        commands.append((label, keys, fn))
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
