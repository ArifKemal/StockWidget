"""Korelasyon matrisi diyaloğu.

`dialogs.py`'den ayrıldı; ilk parametre StockWidget örneğidir ve ana sınıfa
metot olarak bağlanır.
"""

from __future__ import annotations
import ui_kit

import sys
import tkinter as tk
from typing import Any

import widget_features


def _swm() -> Any:
    mod = sys.modules.get("stock_widget")
    if mod is None:
        mod = sys.modules.get("__main__")
    return mod


def _corr_strength(val: float | None, same: bool) -> str:
    if same:
        return "aynı sembol"
    if val is None:
        return "veri yetersiz"
    av = abs(val)
    if av >= 0.70:
        return "güçlü pozitif" if val > 0 else "güçlü negatif"
    if av >= 0.35:
        return "orta pozitif" if val > 0 else "orta negatif"
    return "zayıf ilişki"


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

    pad = s(14)
    _swm().dialog_header(
        dlg,
        "Korelasyon matrisi",
        pad=pad,
        subtitle="Gün içi getiri korelasyonu · hücre üzerine gelerek çift ilişkisini incele.",
        badge="%d" % len(symbols),
    )
    n = len(symbols)
    label_w = s(54 if n >= 10 else 58)
    cell_w = s(30 if n >= 12 else (36 if n >= 8 else 42))
    cell_h = s(20 if n >= 12 else (22 if n >= 8 else 25))
    legend_h = s(24)
    width = max(s(320), pad * 2 + label_w + n * cell_w)
    height = max(s(96), pad + s(24) + n * cell_h + legend_h)
    canvas = tk.Canvas(
        dlg, width=width, height=height, bg=_swm().CARD, highlightthickness=0, bd=0
    )
    canvas.pack()
    if n < 2:
        canvas.create_text(
            pad,
            s(16),
            text="Matris için en az iki sembol gerekli.",
            anchor="nw",
            fill=_swm().MUTED,
            font=ui_kit.ui_font(9),
        )
        return dlg

    matrix = widget_features.correlation_matrix(
        {sym: ((self.last.get(sym) or {}).get("spark") or []) for sym in symbols}
    )
    x0 = pad + label_w
    y0 = s(20)
    mono = getattr(self, "mono", "Consolas")

    for col, sym in enumerate(symbols):
        x = x0 + col * cell_w + cell_w / 2.0
        short = sym if len(sym) <= 6 else sym[:5] + "…"
        canvas.create_text(
            x, y0 - s(9), text=short, fill=_swm().MUTED, font=(mono, 6, "bold")
        )

    cells: list[dict[str, Any]] = []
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
            same = row == col
            val = matrix.get(sym_a, {}).get(sym_b)
            if same:
                fill = _swm().RAISED
                fg = _swm().DIM
                text = "1.00"
            elif val is None:
                fill = _swm().RAISED
                fg = _swm().DIM
                text = "—"
            else:
                target = _swm().GREEN if val >= 0 else _swm().RED
                fill = _swm().blend_color(
                    _swm().TRACK, target, min(1.0, abs(val)) * 0.72
                )
                fg = _swm().FG
                text = "%+.2f" % val
            _swm().round_rect(
                canvas, x + 1, y + 1, x + cell_w - 2, y + cell_h - 2, s(4), fill=fill
            )
            canvas.create_text(
                x + cell_w / 2.0,
                y + cell_h / 2.0,
                text=text,
                fill=fg,
                font=(mono, 6, "bold"),
            )
            cells.append(
                {
                    "x1": x + 1,
                    "y1": y + 1,
                    "x2": x + cell_w - 2,
                    "y2": y + cell_h - 2,
                    "a": sym_a,
                    "b": sym_b,
                    "val": val,
                    "same": same,
                }
            )

    # Renk ölçeği (-1.0 .. 0 .. +1.0)
    ly = y0 + n * cell_h + s(12)
    steps = 11
    sw_w = s(10)
    sw_h = s(7)
    bar_total = steps * (sw_w + 1)
    bx0 = width - pad - bar_total - s(24)
    canvas.create_text(
        bx0 - s(4), ly + sw_h / 2.0, text="-1", anchor="e", fill=_swm().RED, font=(mono, 6, "bold")
    )
    for idx in range(steps):
        v = -1.0 + 2.0 * idx / float(steps - 1)
        target = _swm().GREEN if v >= 0 else _swm().RED
        col = _swm().blend_color(_swm().TRACK, target, abs(v) * 0.72)
        sx = bx0 + idx * (sw_w + 1)
        canvas.create_rectangle(sx, ly, sx + sw_w, ly + sw_h, fill=col, outline="")
    canvas.create_text(
        bx0 + bar_total + s(4),
        ly + sw_h / 2.0,
        text="+1",
        anchor="w",
        fill=_swm().GREEN,
        font=(mono, 6, "bold"),
    )

    # Canlı hover okuma çubuğu
    info_bar = _swm().modern_card(dlg)
    info_bar.pack(fill="x", padx=pad, pady=(0, pad))
    default_msg = "Hücre üzerine gelerek iki hissenin korelasyon yorumunu gör."
    info_lbl = tk.Label(
        info_bar,
        text=default_msg,
        bg=_swm().RAISED,
        fg=_swm().DIM,
        font=ui_kit.ui_font(8),
        anchor="w",
    )
    info_lbl.pack(fill="x", padx=s(10), pady=s(6))

    hov_state: dict[str, Any] = {"idx": None}

    def on_motion(event: tk.Event) -> None:
        hit_idx = None
        for idx, cell in enumerate(cells):
            if cell["x1"] <= event.x <= cell["x2"] and cell["y1"] <= event.y <= cell["y2"]:
                hit_idx = idx
                break
        if hit_idx == hov_state["idx"]:
            return
        hov_state["idx"] = hit_idx
        canvas.delete("corr_hov")
        if hit_idx is None:
            info_lbl.config(text=default_msg, fg=_swm().DIM)
            return
        cell = cells[hit_idx]
        _swm().round_rect(
            canvas,
            cell["x1"],
            cell["y1"],
            cell["x2"],
            cell["y2"],
            s(4),
            outline=_swm().ACCENT,
            tags=("corr_hov",),
        )
        val = cell["val"]
        val_txt = "1.00" if cell["same"] else ("—" if val is None else "%+.2f" % val)
        desc = _corr_strength(val, cell["same"])
        col = (
            _swm().DIM
            if cell["same"] or val is None
            else (_swm().GREEN if val >= 0 else _swm().RED)
        )
        info_lbl.config(
            text="%s × %s : %s · %s" % (cell["a"], cell["b"], val_txt, desc),
            fg=col,
        )

    def on_leave(_event: tk.Event) -> None:
        if hov_state["idx"] is not None:
            hov_state["idx"] = None
            canvas.delete("corr_hov")
            info_lbl.config(text=default_msg, fg=_swm().DIM)

    canvas.bind("<Motion>", on_motion)
    canvas.bind("<Leave>", on_leave)
    dlg._corr_canvas = canvas  # type: ignore[attr-defined]
    return dlg
