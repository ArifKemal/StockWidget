"""Portföy editörü diyaloğu (`dialogs.py` alt modülü)."""

from __future__ import annotations

import ctypes
import queue
import sys
import threading
import tkinter as tk
from functools import partial
from typing import TYPE_CHECKING, Any
import ui_kit

if TYPE_CHECKING:
    from stock_widget import TkAnchor

from formatting import fmt_money
from fx_rates import (
    SUPPORTED_BASE_CURRENCIES,
    clean_base_currency,
    default_fx_cache_path,
    fetch_fx_rates,
    fx_rate_badge,
    get_fx_rate,
    load_fx_cache,
    needed_fx_pairs,
    seed_rates_from_quotes,
)
from portfolio_chart import build_portfolio_history_card
from portfolio_logic import display_price, position_currency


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
        font=ui_kit.ui_font(7, "bold"),
        highlightthickness=1,
        highlightbackground=_swm().DIVIDER,
    )
    cur_lbl.pack(side="right", ipadx=s(6), ipady=s(2))

    # ---- baz para birimi seçici (Ayrı / USD / TRY / EUR) ----
    base_state: dict[str, str] = {
        "cur": clean_base_currency(self.cfg.get("portfolio_base_currency", ""))
    }
    fx_cache_path = default_fx_cache_path()
    disk_fx_rates, _disk_fx_ts = load_fx_cache(fx_cache_path)
    fx_queue: queue.Queue[tuple[int, dict[str, float]]] = queue.Queue()
    fx_state: dict[str, Any] = {"gen": 0, "busy": False, "closed": False, "poll_id": None}

    def current_fx_rates() -> dict[str, float]:
        merged = dict(disk_fx_rates)
        merged.update(
            seed_rates_from_quotes(self.last, getattr(self, "_macro_quotes", None))
        )
        app_rates = getattr(self, "_fx_rates", None)
        if isinstance(app_rates, dict):
            merged.update(app_rates)
        return merged

    base_bar = tk.Frame(
        head, bg=_swm().RAISED, highlightthickness=1, highlightbackground=_swm().DIVIDER
    )
    base_bar.pack(side="right", padx=(0, s(8)))
    base_btns: dict[str, tk.Button] = {}

    def paint_base_pills() -> None:
        active_code = base_state["cur"]
        accent_fg = ui_kit.contrast_fg(_swm().ACCENT)
        for code, btn in base_btns.items():
            is_act = code == active_code
            btn.configure(
                bg=_swm().ACCENT if is_act else _swm().RAISED,
                fg=accent_fg if is_act else _swm().MUTED,
                activebackground=_swm().ACCENT_HOVER if is_act else _swm().BTN_HOVER,
                activeforeground=accent_fg if is_act else _swm().FG,
            )

    def _poll_fx() -> None:
        fx_state["poll_id"] = None
        if fx_state["closed"] or not dlg.winfo_exists():
            return
        updated = False
        while True:
            try:
                gen, fetched = fx_queue.get_nowait()
            except queue.Empty:
                break
            if gen == fx_state["gen"]:
                fx_state["busy"] = False
                if fetched:
                    disk_fx_rates.update(fetched)
                    existing = getattr(self, "_fx_rates", None)
                    if isinstance(existing, dict):
                        existing.update(fetched)
                    else:
                        self._fx_rates = dict(fetched)
                updated = True
        if updated:
            recalc()
            if hasattr(self, "_update_portfolio"):
                self._update_portfolio()
        elif fx_state["busy"]:
            fx_state["poll_id"] = dlg.after(80, _poll_fx)

    def _maybe_fetch_fx() -> None:
        base_cur = base_state["cur"]
        if not base_cur:
            return
        held_curs = _active_currencies()
        rates = current_fx_rates()
        missing = needed_fx_pairs(held_curs, base_cur, rates)
        if not missing:
            return
        fx_state["gen"] += 1
        gen = fx_state["gen"]
        fx_state["busy"] = True
        snapshot_rates = dict(rates)

        def _worker() -> None:
            fetched = fetch_fx_rates(
                held_curs,
                base_cur,
                existing_rates=snapshot_rates,
                cache_path=fx_cache_path,
            )
            fx_queue.put((gen, fetched))

        threading.Thread(target=_worker, daemon=True).start()
        if fx_state["poll_id"] is None and dlg.winfo_exists():
            fx_state["poll_id"] = dlg.after(80, _poll_fx)

    def set_base_currency(code: str) -> None:
        clean_code = clean_base_currency(code)
        base_state["cur"] = clean_code
        self.cfg["portfolio_base_currency"] = clean_code
        _swm().save_config(self.cfg)
        paint_base_pills()
        _maybe_fetch_fx()
        recalc()
        if hasattr(self, "_update_portfolio"):
            self._update_portfolio()

    for code in SUPPORTED_BASE_CURRENCIES:
        pill_txt = "Ayrı" if not code else code
        b = tk.Button(
            base_bar,
            text=pill_txt,
            bd=0,
            relief="flat",
            highlightthickness=0,
            cursor="hand2",
            font=ui_kit.ui_font(7, "bold"),
            padx=s(6),
            pady=s(2),
            command=partial(set_base_currency, code),
        )

        def _pill_enter(_ev: tk.Event, c: str = code, btn: tk.Button = b) -> None:
            if base_state["cur"] != c:
                btn.configure(bg=_swm().BTN_HOVER, fg=_swm().FG)

        def _pill_leave(_ev: tk.Event, c: str = code, btn: tk.Button = b) -> None:
            if base_state["cur"] != c:
                btn.configure(bg=_swm().RAISED, fg=_swm().MUTED)

        b.bind("<Enter>", _pill_enter, add="+")
        b.bind("<Leave>", _pill_leave, add="+")
        b.pack(side="left")
        base_btns[code] = b
    paint_base_pills()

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
            font=ui_kit.ui_font(6, "bold"),
        ).pack(anchor="w")
        big = tk.Label(
            cell, text="—", bg=_swm().RAISED, fg=_swm().FG, font=(self.mono, 11, "bold")
        )
        big.pack(anchor="w")
        sub = tk.Label(
            cell, text="", bg=_swm().RAISED, fg=_swm().DIM, font=ui_kit.ui_font(6)
        )
        sub.pack(anchor="w")
        stats[key] = (big, sub)

    # ---- portföy geçmişi (ayarlanabilir takip grafiği) ----
    build_portfolio_history_card(self, dlg, cur)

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
            font=ui_kit.ui_font(6, "bold"),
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
            font=ui_kit.ui_font(7),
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
            font=ui_kit.ui_font(7, "bold"),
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
            font=ui_kit.ui_font(8),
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

    def _active_currencies() -> list[str]:
        curs: list[str] = []
        for sym, r in rows.items():
            q = parse_num(r["qty"])
            if q is None or q <= 0:
                continue
            info = self.last.get(sym) or {}
            rcur = position_currency(positions.get(sym), info, cur)
            if rcur and rcur not in curs:
                curs.append(rcur)
        return curs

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
            row_cur = position_currency(positions.get(sym), info, cur)
            price = display_price(info, self.cfg.get("extended_hours", True))
            cost = q * a
            tc += cost
            g = groups.setdefault(
                row_cur, {"value": 0.0, "cost": 0.0, "pnl": 0.0, "tc_priced": 0.0}
            )
            g["cost"] += cost
            if price:
                value = q * float(price)
                have_price = True
                tc_priced += cost
                pnl_sum += value - cost
                g["value"] += value
                g["pnl"] += value - cost
                g["tc_priced"] += cost
                r["value"].config(text=fmt_money(value, row_cur), fg=_swm().FG)
                if a > 0:
                    r["pnl"].config(
                        text="%+.2f%%" % ((value - cost) / cost * 100.0),
                        fg=_swm().GREEN if value >= cost else _swm().RED,
                    )
                else:
                    r["pnl"].config(text="maliyet yok", fg=_swm().AMBER)
            else:
                value = cost
                g["value"] += value
                r["value"].config(text=fmt_money(value, row_cur), fg=_swm().DIM)
                r["pnl"].config(text="veri yok", fg=_swm().DIM)
            tv += value

        base_cur = base_state["cur"]
        rates = current_fx_rates() if base_cur else {}
        unified_ok = False
        u_val = u_cost = u_pnl = u_tc_priced = 0.0
        if base_cur and groups:
            unified_ok = True
            for ccode, g in groups.items():
                rate = get_fx_rate(ccode, base_cur, rates)
                if rate is None:
                    unified_ok = False
                    break
                u_val += g["value"] * rate
                u_cost += g["cost"] * rate
                u_pnl += g["pnl"] * rate
                u_tc_priced += g["tc_priced"] * rate

        single_cur = next(iter(groups)) if len(groups) == 1 else cur
        mixed = len(groups) > 1

        if base_cur and unified_ok:
            stats["value"][0].config(
                text=fmt_money(u_val, base_cur) if u_val else "—",
                fg=_swm().FG if have_price else _swm().MUTED,
            )
            stats["value"][1].config(
                text=(
                    " · ".join(
                        fmt_money(g["value"], ccode)
                        for ccode, g in sorted(groups.items())
                    )
                    if mixed
                    else ""
                ),
                fg=_swm().DIM,
            )
            stats["cost"][0].config(
                text=fmt_money(u_cost, base_cur) if u_cost else "—",
                fg=_swm().FG,
            )
            stats["cost"][1].config(text="", fg=_swm().DIM)
            if u_tc_priced:
                pct = u_pnl / u_tc_priced * 100.0
                stats["pnl"][0].config(
                    text="%+.2f%%" % pct,
                    fg=_swm().GREEN if u_pnl >= 0 else _swm().RED,
                )
                pnl_sign = "+" if u_pnl >= 0 else ""
                stats["pnl"][1].config(
                    text=pnl_sign + fmt_money(u_pnl, base_cur), fg=_swm().DIM
                )
            else:
                stats["pnl"][0].config(text="—", fg=_swm().DIM)
                stats["pnl"][1].config(text="")
            badge = fx_rate_badge(groups.keys(), base_cur, rates) or base_cur
            cur_lbl.config(text=badge, fg=_swm().ACCENT)
        else:
            stats["value"][0].config(
                text=fmt_money(tv, single_cur) if tv else "—",
                fg=_swm().FG if have_price else _swm().MUTED,
            )
            stats["value"][1].config(text="", fg=_swm().DIM)
            stats["cost"][0].config(
                text=fmt_money(tc, single_cur) if tc else "—", fg=_swm().FG
            )
            stats["cost"][1].config(text="", fg=_swm().DIM)
            if tc_priced:
                pct = pnl_sum / tc_priced * 100.0
                stats["pnl"][0].config(
                    text="%+.2f%%" % pct,
                    fg=_swm().GREEN if pnl_sum >= 0 else _swm().RED,
                )
                pnl_sign = "+" if pnl_sum >= 0 else ""
                stats["pnl"][1].config(
                    text=pnl_sign + fmt_money(pnl_sum, single_cur), fg=_swm().DIM
                )
            else:
                stats["pnl"][0].config(text="—", fg=_swm().DIM)
                stats["pnl"][1].config(text="")

            if base_cur:
                if not groups:
                    cur_lbl.config(text=base_cur, fg=_swm().ACCENT)
                elif fx_state["busy"]:
                    cur_lbl.config(text="yükleniyor…", fg=_swm().MUTED)
                else:
                    cur_lbl.config(text="kur yok", fg=_swm().AMBER)
            else:
                cur_lbl.config(
                    text="KARIŞIK" if mixed else single_cur,
                    fg=_swm().AMBER if mixed else _swm().ACCENT,
                )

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
                rec: dict[str, Any] = {"qty": q, "avg": a}
                if t > 0:
                    rec["target"] = t
                note = (r["note"].get() or "").strip()[:120]
                if note:
                    rec["note"] = note
                existing_cur = (positions.get(sym) or {}).get("currency")
                if existing_cur:
                    rec["currency"] = existing_cur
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
    vars_ref: dict[str, tk.Variable] = {
        "show_cost": tk.BooleanVar(value=bool(self.cfg.get("portfolio_show_cost")))
    }

    def _toggle_show_cost() -> None:
        var = vars_ref.get("show_cost")
        if var is not None:
            self._set_portfolio_show_cost(bool(var.get()))

    _swm().modern_checkbutton(
        footer,
        text="Kartta maliyeti göster",
        variable=vars_ref["show_cost"],
        bg=_swm().CARD,
        fg=_swm().MUTED,
        activebackground=_swm().CARD,
        activeforeground=_swm().FG,
        selectcolor=_swm().RAISED,
        bd=0,
        highlightthickness=0,
        font=ui_kit.ui_font(8),
        cursor="hand2",
        command=_toggle_show_cost,
    ).pack(side="left")
    _swm().modern_button(
        footer,
        text="Nakit/Hareket…",
        bg=_swm().BTN,
        fg=_swm().FG,
        bd=0,
        activebackground=_swm().BTN_HOVER,
        activeforeground=_swm().FG,
        font=ui_kit.ui_font(8),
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
        font=ui_kit.ui_font(8),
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
        font=ui_kit.ui_font(8),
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
        font=ui_kit.ui_font(9, "bold"),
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
        font=ui_kit.ui_font(9),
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
    def _on_destroy(ev: tk.Event) -> None:
        if ev.widget is not dlg:
            return
        fx_state["closed"] = True
        pid = fx_state.get("poll_id")
        fx_state["poll_id"] = None
        if pid is not None:
            try:
                dlg.after_cancel(pid)
            except tk.TclError:
                pass
        vars_ref.clear()
        self._portfolio_dlg = None

    dlg.bind("<Destroy>", _on_destroy)

    # Test / programatik erişim kancaları
    dlg._pf_set_base = set_base_currency  # type: ignore[attr-defined]
    dlg._pf_base_btns = base_btns  # type: ignore[attr-defined]
    dlg._pf_stats = stats  # type: ignore[attr-defined]
    dlg._pf_cur_lbl = cur_lbl  # type: ignore[attr-defined]
    dlg._pf_recalc = recalc  # type: ignore[attr-defined]

    if base_state["cur"]:
        _maybe_fetch_fx()
    recalc()
    sm = ctypes.windll.user32.GetSystemMetrics
    sw_, sh_ = sm(0), sm(1)
    dlg.update_idletasks()
    w, h = max(s(512), dlg.winfo_reqwidth()), dlg.winfo_reqheight()
    dlg.geometry("%dx%d+%d+%d" % (w, h, sw_ // 2 - w // 2, sh_ // 2 - h // 2))
    return dlg


