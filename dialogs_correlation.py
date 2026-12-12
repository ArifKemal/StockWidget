"""Korelasyon matrisi diyaloğu.

`dialogs.py`'den ayrıldı; ilk parametre StockWidget örneğidir ve ana sınıfa
metot olarak bağlanır.
"""

import sys
import tkinter as tk
from typing import Any

import widget_features


def _swm() -> Any:
    mod = sys.modules.get("stock_widget")
    if mod is None:
        mod = sys.modules.get("__main__")
    return mod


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
    dlg.bind(
        "<Destroy>",
        lambda e: (setattr(self, "_corr_dlg", None) if e.widget is dlg else None),
    )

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


