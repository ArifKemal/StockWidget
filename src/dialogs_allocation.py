"""Portföy dağılım grafiği diyaloğu.

`dialogs.py`'den ayrıldı; ilk parametre StockWidget örneğidir ve ana sınıfa
metot olarak bağlanır. Renk/yardımcı erişimi çağrı anında ana modülden okunur.
"""

import sys
import tkinter as tk
from functools import partial
from typing import Any

from formatting import fmt_money
from portfolio_logic import portfolio_allocation


def _swm() -> Any:
    mod = sys.modules.get("stock_widget")
    if mod is None:
        mod = sys.modules.get("__main__")
    return mod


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

    def paint_seg() -> None:
        for m, b in seg_btns.items():
            active = mode_var.get() == m
            b.configure(
                bg=_swm().ACCENT if active else _swm().BTN,
                fg="#ffffff" if active else _swm().FG,
                activebackground=_swm().ACCENT_HOVER if active else _swm().BTN_HOVER,
            )

    def pick(mode: str) -> None:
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

    def rebuild_colors() -> None:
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

    def color_for(name: str) -> Any:
        return color_map.get(name) or color_map.get("G:" + name) or _swm().ACCENT

    rebuild_colors()

    inner_w = width - pad * 2

    def draw() -> None:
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

    def pie_height(rows: Any) -> Any:
        size = s(108)
        legend_h = len(rows) * s(19) + s(6)
        return max(size + s(8), legend_h)

    def draw_bars(rows: Any, cur: str, y0: Any, group: bool = False) -> Any:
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

    def draw_pie(rows: Any, cur: str, y0: Any) -> None:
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


