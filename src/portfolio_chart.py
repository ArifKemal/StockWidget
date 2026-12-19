"""Ayarlanabilir portföy geçmişi takip grafiği bileşeni.

`dialogs_portfolio.py`'den ayrıldı: aralık (7G/30G/90G/TÜMÜ), mod (Değer/Getiri %),
PIL dikey gradient dolgu, opsiyonel maliyet çizgisi ve canlı crosshair okuma.
"""

from __future__ import annotations

import sys
import tkinter as tk
from functools import partial
from typing import Any

from config_store import history_change, history_series
from formatting import fmt_money

try:
    from PIL import Image, ImageDraw, ImageTk

    _PIL_OK = True
except Exception:
    _PIL_OK = False


def _swm() -> Any:
    mod = sys.modules.get("stock_widget")
    if mod is None:
        mod = sys.modules.get("__main__")
    return mod


def _render_area_gradient(
    w: int,
    h: int,
    pts: list[tuple[float, float]],
    base_y: float,
    line_hex: str,
    bg_hex: str,
) -> Any:
    """Eğri altında dikey yumuşak gradient alan görüntüsü (PIL yoksa None)."""
    if not _PIL_OK or w < 8 or h < 8 or len(pts) < 2:
        return None
    lr, lg, lb = _swm()._hex_rgb(line_hex)
    br, bg, bb = _swm()._hex_rgb(bg_hex)
    img = Image.new("RGBA", (w, h), (br, bg, bb, 0))
    mask = Image.new("L", (w, h), 0)
    poly = [(int(round(x)), int(round(y))) for x, y in pts]
    poly.append((int(round(pts[-1][0])), int(round(base_y))))
    poly.append((int(round(pts[0][0])), int(round(base_y))))
    ImageDraw.Draw(mask).polygon(poly, fill=255)
    min_y = max(0, int(min(y for _x, y in pts)))
    max_y = max(min_y + 1, min(h, int(round(base_y))))
    span = float(max_y - min_y)
    grad = Image.new("RGBA", (1, h), (0, 0, 0, 0))
    px = grad.load()
    if px is not None:
        for y in range(min_y, max_y):
            t = 1.0 - (y - min_y) / span
            alpha = int(round(12 + 78 * (t ** 1.4)))
            px[0, y] = (lr, lg, lb, alpha)
    grad = grad.resize((w, h))
    img.paste(grad, (0, 0), mask)
    return ImageTk.PhotoImage(img)


def build_portfolio_history_card(app: Any, dlg: tk.Toplevel, cur: str) -> None:
    """Portföy penceresine ayarlanabilir takip grafiği (veya 1-gün boş durum kartı) ekler."""
    s = app.s
    all_hist = history_series(getattr(app, "history", []), cur, 10000)
    if len(all_hist) < 2:
        empty_card = _swm().modern_card(dlg)
        empty_card.pack(fill="x", padx=s(18), pady=(s(8), 0))
        tk.Label(
            empty_card,
            text="Portföy geçmişi 2. günden itibaren grafik olarak görünür.",
            bg=_swm().RAISED,
            fg=_swm().DIM,
            font=("Segoe UI", 7),
            anchor="w",
        ).pack(fill="x", padx=s(10), pady=s(6))
        dlg._hist_empty = True  # type: ignore[attr-defined]
        return

    hist_card = tk.Frame(
        dlg,
        bg=_swm().RAISED,
        highlightthickness=1,
        highlightbackground=_swm().DIVIDER,
    )
    hist_card.pack(fill="x", padx=s(18), pady=(s(8), 0))
    hist_head = tk.Frame(hist_card, bg=_swm().RAISED)
    hist_head.pack(fill="x", padx=s(10), pady=(s(7), s(2)))
    hist_title = tk.Label(
        hist_head,
        text="PORTFÖY GEÇMİŞİ",
        bg=_swm().RAISED,
        fg=_swm().DIM,
        font=("Segoe UI", 7, "bold"),
        anchor="w",
    )
    hist_title.pack(side="left", fill="x", expand=True)
    hist_chg = tk.Label(
        hist_head,
        text="",
        bg=_swm().RAISED,
        fg=_swm().MUTED,
        font=(app.mono, 8, "bold"),
    )
    hist_chg.pack(side="right")

    ctrl_row = tk.Frame(hist_card, bg=_swm().RAISED)
    ctrl_row.pack(fill="x", padx=s(10), pady=(s(1), s(4)))
    range_var = tk.StringVar(value=str(app.cfg.get("pf_chart_range", "30")))
    mode_var = tk.StringVar(value=str(app.cfg.get("pf_chart_mode", "value")))
    fill_var = tk.BooleanVar(value=bool(app.cfg.get("pf_chart_fill", True)))
    cost_var = tk.BooleanVar(value=bool(app.cfg.get("pf_chart_cost", False)))
    hidden_amt = bool(app.cfg.get("hide_portfolio_amount"))

    range_btns: dict[str, tk.Button] = {}
    mode_btns: dict[str, tk.Button] = {}
    hist_state: dict[str, Any] = {
        "pts": [],
        "plot_xy": [],
        "photo": None,
        "hover_idx": None,
        "default_title": "",
        "default_chg": ("", _swm().MUTED),
    }

    def _cost_basis_for_cur() -> float | None:
        total = 0.0
        for sym, rec in (app.cfg.get("positions") or {}).items():
            if not isinstance(rec, dict):
                continue
            q_info = app.last.get(sym) or {}
            sym_cur = q_info.get("currency") or (
                "TRY" if sym.endswith(".IS") else "USD"
            )
            if sym_cur != cur:
                continue
            qty = _swm()._to_float(rec.get("qty")) or 0.0
            avg = _swm()._to_float(rec.get("avg")) or 0.0
            if qty > 0 and avg > 0:
                total += qty * avg
        return total if total > 0 else None

    def _paint_hist_controls() -> None:
        for k, b in range_btns.items():
            act = range_var.get() == k
            b.configure(
                bg=_swm().ACCENT if act else _swm().BTN,
                fg="#ffffff" if act else _swm().MUTED,
            )
        for k, b in mode_btns.items():
            act = mode_var.get() == k
            b.configure(
                bg=_swm().ACCENT if act else _swm().BTN,
                fg="#ffffff" if act else _swm().MUTED,
            )
        fill_btn.configure(
            bg=_swm().ACCENT if fill_var.get() else _swm().BTN,
            fg="#ffffff" if fill_var.get() else _swm().MUTED,
        )
        cost_btn.configure(
            bg=_swm().AMBER if cost_var.get() else _swm().BTN,
            fg="#111111" if cost_var.get() else _swm().MUTED,
        )

    def _save_hist_prefs() -> None:
        app.cfg["pf_chart_range"] = range_var.get()
        app.cfg["pf_chart_mode"] = mode_var.get()
        app.cfg["pf_chart_fill"] = bool(fill_var.get())
        app.cfg["pf_chart_cost"] = bool(cost_var.get())
        _swm().save_config(app.cfg)

    def _pick_range(key: str) -> None:
        range_var.set(key)
        _save_hist_prefs()
        _paint_hist_controls()
        draw_hist()

    def _pick_mode(key: str) -> None:
        mode_var.set(key)
        _save_hist_prefs()
        _paint_hist_controls()
        draw_hist()

    def _toggle_fill() -> None:
        fill_var.set(not fill_var.get())
        _save_hist_prefs()
        _paint_hist_controls()
        draw_hist()

    def _toggle_cost() -> None:
        cost_var.set(not cost_var.get())
        _save_hist_prefs()
        _paint_hist_controls()
        draw_hist()

    for rk, rlbl in (("7", "7G"), ("30", "30G"), ("90", "90G"), ("all", "TÜMÜ")):
        rb = _swm().modern_button(
            ctrl_row,
            text=rlbl,
            bg=_swm().BTN,
            fg=_swm().MUTED,
            font=("Segoe UI", 6, "bold"),
            padx=s(5),
            pady=s(1),
            command=partial(_pick_range, rk),
        )
        rb.pack(side="left", padx=(0, s(3)))
        range_btns[rk] = rb

    cost_btn = _swm().modern_button(
        ctrl_row,
        text="Maliyet",
        bg=_swm().BTN,
        fg=_swm().MUTED,
        font=("Segoe UI", 6, "bold"),
        padx=s(6),
        pady=s(1),
        command=_toggle_cost,
    )
    cost_btn.pack(side="right", padx=(s(3), 0))

    fill_btn = _swm().modern_button(
        ctrl_row,
        text="Dolgu",
        bg=_swm().BTN,
        fg=_swm().MUTED,
        font=("Segoe UI", 6, "bold"),
        padx=s(6),
        pady=s(1),
        command=_toggle_fill,
    )
    fill_btn.pack(side="right", padx=(s(3), 0))

    for mk, mlbl in (("pct", "Getiri %"), ("value", "Değer")):
        mb = _swm().modern_button(
            ctrl_row,
            text=mlbl,
            bg=_swm().BTN,
            fg=_swm().MUTED,
            font=("Segoe UI", 6, "bold"),
            padx=s(6),
            pady=s(1),
            command=partial(_pick_mode, mk),
        )
        mb.pack(side="right", padx=(s(3), 0))
        mode_btns[mk] = mb

    hc = tk.Canvas(
        hist_card, bg=_swm().RAISED, height=s(118), highlightthickness=0, bd=0
    )
    hc.pack(fill="x", padx=s(10), pady=(s(2), s(8)))

    def _active_series() -> list[tuple[str, float]]:
        rk = range_var.get()
        lim = 10000 if rk == "all" else int(rk)
        pts = history_series(getattr(app, "history", []), cur, lim)
        return pts if len(pts) >= 2 else all_hist

    def draw_hist(event: tk.Event | None = None) -> None:
        hw = (event.width if event is not None else hc.winfo_width()) or s(460)
        hh = s(116)
        hc.delete("all")
        hist_state["hover_idx"] = None
        pts = _active_series()
        hist_state["pts"] = pts
        if len(pts) < 2:
            return
        days = [d for d, _v in pts]
        raw_vals = [v for _d, v in pts]
        base_val = raw_vals[0] or 1.0
        is_pct = mode_var.get() == "pct"
        plot_vals = (
            [(v / base_val - 1.0) * 100.0 for v in raw_vals]
            if is_pct
            else list(raw_vals)
        )
        change = history_change(pts)
        line_col = _swm().GREEN if (change or 0) >= 0 else _swm().RED

        range_lbl = {"7": "7G", "30": "30G", "90": "90G", "all": "TÜMÜ"}.get(
            range_var.get(), "30G"
        )
        default_title = "PORTFÖY GEÇMİŞİ · %s (%d kayıt)" % (range_lbl, len(pts))
        chg_txt = "%+.2f%%" % change if change is not None else ""
        hist_state["default_title"] = default_title
        hist_state["default_chg"] = (chg_txt, line_col)
        hist_title.config(text=default_title, fg=_swm().DIM)
        hist_chg.config(text=chg_txt, fg=line_col)

        pad_l = s(4)
        pad_r = s(58)
        pad_t = s(10)
        pad_b = s(18)
        x1 = pad_l
        x2 = max(x1 + s(40), hw - pad_r)
        y1 = pad_t
        y2 = hh - pad_b

        lo, hi = min(plot_vals), max(plot_vals)
        cost_val = _cost_basis_for_cur() if (cost_var.get() and not is_pct) else None
        if cost_val is not None:
            lo = min(lo, cost_val)
            hi = max(hi, cost_val)
        if hi - lo < 1e-9:
            pad_v = max(abs(hi) * 0.02, 1.0)
            lo -= pad_v
            hi += pad_v
        rng = hi - lo

        def val_y(v: float) -> float:
            return y2 - (v - lo) / rng * (y2 - y1)

        def fmt_axis(v: float) -> str:
            if is_pct:
                return "%+.1f%%" % v
            if hidden_amt:
                return "•••"
            return fmt_money(v, cur)

        for frac, gv in ((0.0, hi), (0.5, (lo + hi) / 2.0), (1.0, lo)):
            gy = y1 + frac * (y2 - y1)
            hc.create_line(x1, gy, x2, gy, fill=_swm().DIVIDER, dash=(2, 4))
            hc.create_text(
                hw - s(2),
                gy,
                text=fmt_axis(gv),
                anchor="e",
                fill=_swm().DIM,
                font=(app.mono, 6),
            )

        if is_pct and lo < 0 < hi:
            zy = val_y(0.0)
            hc.create_line(x1, zy, x2, zy, fill=_swm().MUTED, dash=(3, 3))

        if cost_val is not None:
            cy_cost = val_y(cost_val)
            hc.create_line(
                x1, cy_cost, x2, cy_cost, fill=_swm().AMBER, dash=(4, 3)
            )
            hc.create_text(
                x1 + s(3),
                cy_cost - s(5),
                text="maliyet" if hidden_amt else "maliyet %s" % fmt_money(cost_val, cur),
                anchor="w",
                fill=_swm().AMBER,
                font=("Segoe UI", 6, "bold"),
            )

        plot_xy: list[tuple[float, float]] = []
        flat_pts: list[float] = []
        denom = float(len(plot_vals) - 1)
        for i, v in enumerate(plot_vals):
            px = x1 + (x2 - x1) * i / denom
            py = val_y(v)
            plot_xy.append((px, py))
            flat_pts.extend((px, py))
        hist_state["plot_xy"] = plot_xy
        hist_state["bounds"] = (x1, x2, y1, y2)

        if fill_var.get():
            photo = _render_area_gradient(
                int(hw), int(hh), plot_xy, y2, line_col, _swm().RAISED
            )
            hist_state["photo"] = photo
            if photo is not None:
                hc.create_image(0, 0, image=photo, anchor="nw")

        hc.create_line(
            *flat_pts,
            fill=line_col,
            width=max(1, int(round(1.8 * app.S))),
            smooth=False,
        )
        hc.create_oval(
            flat_pts[-2] - s(2.5),
            flat_pts[-1] - s(2.5),
            flat_pts[-2] + s(2.5),
            flat_pts[-1] + s(2.5),
            fill=line_col,
            outline=_swm().RAISED,
            width=1,
        )

        hc.create_text(
            x1, hh - s(4), text=days[0], anchor="sw", fill=_swm().DIM, font=(app.mono, 6)
        )
        hc.create_text(
            x2, hh - s(4), text=days[-1], anchor="se", fill=_swm().DIM, font=(app.mono, 6)
        )

    def on_hist_motion(event: tk.Event) -> None:
        plot_xy = hist_state.get("plot_xy") or []
        bounds = hist_state.get("bounds")
        pts = hist_state.get("pts") or []
        if len(plot_xy) < 2 or not bounds:
            return
        x1, x2, y1, y2 = bounds
        if not (x1 - s(4) <= event.x <= x2 + s(4) and y1 - s(6) <= event.y <= y2 + s(6)):
            on_hist_leave(event)
            return
        frac = max(0.0, min(1.0, (event.x - x1) / max(1.0, x2 - x1)))
        idx = int(round(frac * (len(plot_xy) - 1)))
        if idx == hist_state.get("hover_idx"):
            return
        hist_state["hover_idx"] = idx
        px, py = plot_xy[idx]
        day, val = pts[idx]
        base_v = pts[0][1] or 1.0
        rel_pct = (val / base_v - 1.0) * 100.0
        hc.delete("phov")
        hc.create_line(px, y1, px, y2, fill=_swm().ACCENT, dash=(2, 2), tags=("phov",))
        hc.create_line(x1, py, x2, py, fill=_swm().DIM, dash=(2, 4), tags=("phov",))
        hc.create_oval(
            px - s(3.5),
            py - s(3.5),
            px + s(3.5),
            py + s(3.5),
            fill=_swm().ACCENT,
            outline=_swm().FG,
            width=1,
            tags=("phov",),
        )
        val_txt = "gizli" if hidden_amt else fmt_money(val, cur)
        hist_title.config(text="%s · %s" % (day, val_txt), fg=_swm().FG)
        hist_chg.config(
            text="%+.2f%%" % rel_pct,
            fg=_swm().GREEN if rel_pct >= 0 else _swm().RED,
        )

    def on_hist_leave(_event: tk.Event) -> None:
        if hist_state.get("hover_idx") is None:
            return
        hist_state["hover_idx"] = None
        hc.delete("phov")
        hist_title.config(text=hist_state["default_title"], fg=_swm().DIM)
        txt, col = hist_state["default_chg"]
        hist_chg.config(text=txt, fg=col)

    _paint_hist_controls()
    hc.bind("<Configure>", draw_hist)
    hc.bind("<Motion>", on_hist_motion)
    hc.bind("<Leave>", on_hist_leave)
    hc.after_idle(draw_hist)
    dlg._hist_canvas = hc  # type: ignore[attr-defined]
    dlg._hist_draw = draw_hist  # type: ignore[attr-defined]
