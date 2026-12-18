"""Portföy editörü diyaloğu (`dialogs.py` alt modülü)."""

from __future__ import annotations

import ctypes
import sys
import tkinter as tk
from functools import partial
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from stock_widget import TkAnchor

from config_store import history_change, history_series
from formatting import fmt_money
from portfolio_logic import display_price

try:
    from PIL import Image, ImageDraw, ImageTk

    _PIL_OK = True
except Exception:
    _PIL_OK = False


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


def _swm() -> Any:
    """Ana modül nesnesi — script modunda __main__ ile aynıdır."""
    mod = sys.modules.get("stock_widget")
    if mod is None:
        mod = sys.modules.get("__main__")
    return mod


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

    def shade(widget: Any, color: str) -> None:
        """Satır vurgusu: hücre ve içindeki parçaların zeminini boyar."""
        try:
            widget.configure(bg=color)
        except tk.TclError:
            pass
        for child in widget.winfo_children():
            shade(child, color)

    def highlight(rowinfo: dict[str, Any]) -> None:
        if not dlg.winfo_exists():
            return
        for w in rowinfo["cells"]:
            shade(w, _swm().HOVER)

    def clear_unfocused(rowinfo: dict[str, Any]) -> None:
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

    head = _swm().dialog_header(
        dlg,
        "Portföy",
        pad=s(18),
        subtitle="Adet, maliyet, hedef ve not gir; boş adet satırı siler.",
    )
    cur_lbl = tk.Label(
        head,
        text=cur,
        bg=_swm().RAISED,
        fg=_swm().ACCENT,
        font=("Segoe UI", 7, "bold"),
        highlightthickness=1,
        highlightbackground=_swm().DIVIDER,
    )
    cur_lbl.pack(side="right", ipadx=s(6), ipady=s(2))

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

    # ---- portföy geçmişi (ayarlanabilir takip grafiği) ----
    all_hist = history_series(getattr(self, "history", []), cur, 10000)
    if len(all_hist) >= 2:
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
            font=(self.mono, 8, "bold"),
        )
        hist_chg.pack(side="right")

        # Kontroller: aralık (7G / 30G / 90G / TÜMÜ) + mod (Değer / Getiri %) + Dolgu + Maliyet
        ctrl_row = tk.Frame(hist_card, bg=_swm().RAISED)
        ctrl_row.pack(fill="x", padx=s(10), pady=(s(1), s(4)))
        range_var = tk.StringVar(value=str(self.cfg.get("pf_chart_range", "30")))
        mode_var = tk.StringVar(value=str(self.cfg.get("pf_chart_mode", "value")))
        fill_var = tk.BooleanVar(value=bool(self.cfg.get("pf_chart_fill", True)))
        cost_var = tk.BooleanVar(value=bool(self.cfg.get("pf_chart_cost", False)))
        hidden_amt = bool(self.cfg.get("hide_portfolio_amount"))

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
            for sym, rec in (self.cfg.get("positions") or {}).items():
                if not isinstance(rec, dict):
                    continue
                q_info = self.last.get(sym) or {}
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
            self.cfg["pf_chart_range"] = range_var.get()
            self.cfg["pf_chart_mode"] = mode_var.get()
            self.cfg["pf_chart_fill"] = bool(fill_var.get())
            self.cfg["pf_chart_cost"] = bool(cost_var.get())
            _swm().save_config(self.cfg)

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
            pts = history_series(getattr(self, "history", []), cur, lim)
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

            # Yatay kılavuz çizgileri + sağ eksen etiketleri
            for frac, gv in ((0.0, hi), (0.5, (lo + hi) / 2.0), (1.0, lo)):
                gy = y1 + frac * (y2 - y1)
                hc.create_line(x1, gy, x2, gy, fill=_swm().DIVIDER, dash=(2, 4))
                hc.create_text(
                    hw - s(2),
                    gy,
                    text=fmt_axis(gv),
                    anchor="e",
                    fill=_swm().DIM,
                    font=(self.mono, 6),
                )

            # 0% referans çizgisi (Getiri % modunda)
            if is_pct and lo < 0 < hi:
                zy = val_y(0.0)
                hc.create_line(x1, zy, x2, zy, fill=_swm().MUTED, dash=(3, 3))

            # Opsiyonel maliyet çizgisi (Değer modunda)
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
                width=max(1, int(round(1.8 * self.S))),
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

            # Alt tarih etiketleri (ilk ve son gün)
            hc.create_text(
                x1, hh - s(4), text=days[0], anchor="sw", fill=_swm().DIM, font=(self.mono, 6)
            )
            hc.create_text(
                x2, hh - s(4), text=days[-1], anchor="se", fill=_swm().DIM, font=(self.mono, 6)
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

    def mk_entry(parent: Any, rowinfo: dict[str, Any]) -> Any:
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
        def focus_entry(_event: tk.Event) -> None:
            e.select_range(0, "end")
            highlight(rowinfo)

        e.bind("<FocusIn>", focus_entry)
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

        def focus_note(_event: tk.Event, rr: Any=rowinfo) -> None:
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

        def clear_entries(q: Any=qty, a: Any=avg, t: Any=target, n: Any=note) -> None:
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

            def enter_row(_event: tk.Event, rr: Any=rowinfo) -> None:
                highlight(rr)

            def leave_row(_event: tk.Event, rr: Any=rowinfo) -> None:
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

    def parse_num(widget: tk.Entry) -> Any:
        txt = (widget.get() or "").strip().replace(",", ".")
        if not txt:
            return 0.0
        try:
            return float(txt)
        except ValueError:
            return None

    def recalc(event: tk.Event | None = None) -> None:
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

            def totals(key: str) -> Any:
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

    def save() -> None:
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
        text="Nakit/Hareket…",
        bg=_swm().BTN,
        fg=_swm().FG,
        bd=0,
        activebackground=_swm().BTN_HOVER,
        activeforeground=_swm().FG,
        font=("Segoe UI", 8),
        cursor="hand2",
        command=self.open_portfolio_cashflow_editor,
    ).pack(side="left", padx=(s(8), 0), ipadx=s(8), ipady=s(3))
    _swm().modern_button(
        footer,
        text="CSV içe aktar",
        bg=_swm().BTN,
        fg=_swm().FG,
        bd=0,
        activebackground=_swm().BTN_HOVER,
        activeforeground=_swm().FG,
        font=("Segoe UI", 8),
        cursor="hand2",
        command=self.import_portfolio_csv,
    ).pack(side="left", padx=(s(8), 0), ipadx=s(8), ipady=s(3))
    _swm().modern_button(
        footer,
        text="CSV dışa aktar",
        bg=_swm().BTN,
        fg=_swm().FG,
        bd=0,
        activebackground=_swm().BTN_HOVER,
        activeforeground=_swm().FG,
        font=("Segoe UI", 8),
        cursor="hand2",
        command=self.export_portfolio_csv,
    ).pack(side="left", padx=(s(6), 0), ipadx=s(8), ipady=s(3))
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
    def save_break(_event: tk.Event) -> str:
        save()
        return "break"

    dlg.bind("<Control-s>", save_break)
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


