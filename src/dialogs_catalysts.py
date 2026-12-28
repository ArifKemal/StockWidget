"""Yaklaşan bilanço ve temettü (Ex-Div) olayları zaman çizelgesi diyaloğu.

`dialogs.py` üzerinden yeniden dışa aktarılır ve `StockWidget` sınıfına metot
olarak bağlanır. Yalnızca kullanıcı açtığında çalışır: önbellekteki olayları
anında gösterir, eksik/bayat sembolleri arka planda bloklamadan tazeler.
"""

from __future__ import annotations

import ctypes
from functools import partial
import queue
import sys
import threading
import tkinter as tk
from typing import Any

import catalysts
from data_parse import _to_float
import i18n
import ui_kit


def _swm() -> Any:
    mod = sys.modules.get("stock_widget")
    if mod is None:
        mod = sys.modules.get("__main__")
    return mod


def _collect_symbols(app: Any) -> tuple[list[str], set[str]]:
    """Takip listesi ve elde tutulan pozisyon sembollerini sırasıyla birleştirir."""
    held: set[str] = set()
    positions = app.cfg.get("positions") or {}
    if isinstance(positions, dict):
        for sym, rec in positions.items():
            if not isinstance(rec, dict):
                continue
            qty = _to_float(rec.get("qty"))
            if qty is not None and qty > 0:
                held.add(str(sym).strip().upper())

    ordered: list[str] = []
    seen: set[str] = set()
    for raw in list(app.cfg.get("symbols") or []) + sorted(held):
        sym = str(raw or "").strip().upper()
        if sym and sym not in seen:
            seen.add(sym)
            ordered.append(sym)
    return ordered, held


def open_catalysts_dialog(self: Any) -> tk.Toplevel:
    """Yaklaşan bilanço ve Ex-Div olaylarını gruplanmış zaman çizelgesinde açar."""
    existing = getattr(self, "_catalysts_dlg", None)
    if existing is not None and existing.winfo_exists():
        existing.deiconify()
        existing.lift()
        existing.focus_set()
        return existing

    sw = _swm()
    t = sw.THEME
    s = self.s
    mono = getattr(self, "mono", "Consolas")

    symbols, held_symbols = _collect_symbols(self)
    eligible_symbols = [sym for sym in symbols if catalysts.is_catalyst_eligible(sym)]

    dlg = tk.Toplevel(self.root)
    self._catalysts_dlg = dlg
    dlg.configure(bg=t.card)
    dlg.attributes("-topmost", True)
    dlg.title("Yaklaşan olaylar")
    dlg.resizable(False, False)
    try:
        dlg.iconbitmap(sw.ICON_FILE)
    except tk.TclError:
        pass
    ui_kit.dark_title_bar(dlg)
    dlg.bind("<Escape>", lambda _ev: dlg.destroy())

    res_q: queue.Queue[tuple[int, dict[str, Any]]] = queue.Queue()
    state_box: dict[str, Any] = {
        "req_gen": 0,
        "waiting": False,
        "poll_id": None,
        "closed": False,
        "stop_ev": threading.Event(),
    }

    def _on_destroy(ev: tk.Event) -> None:
        if ev.widget is not dlg:
            return
        state_box["closed"] = True
        state_box["waiting"] = False
        state_box["req_gen"] = int(state_box["req_gen"]) + 1
        stop_ev = state_box.get("stop_ev")
        if isinstance(stop_ev, threading.Event):
            stop_ev.set()
        pid = state_box.get("poll_id")
        if pid is not None:
            state_box["poll_id"] = None
            try:
                dlg.after_cancel(pid)
            except tk.TclError:
                pass
        self._catalysts_dlg = None

    dlg.bind("<Destroy>", _on_destroy)

    head = ui_kit.dialog_header(
        dlg,
        "Yaklaşan olaylar",
        pad=s(16),
        subtitle="Bilanço ve temettü (Ex-Div) takvimi · yalnızca açıldığında sorgulanır.",
        badge="%d" % len(eligible_symbols),
    )

    holder = tk.Frame(dlg, bg=t.card)
    holder.pack(fill="both", expand=True, padx=s(16))
    cv = tk.Canvas(
        holder, bg=t.card, highlightthickness=0, bd=0, width=s(400), height=s(320)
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

    foot = tk.Frame(dlg, bg=t.card)
    foot.pack(fill="x", padx=s(16), pady=(s(8), s(12)))
    status_lbl = tk.Label(
        foot,
        text="",
        bg=t.card,
        fg=t.dim,
        font=ui_kit.ui_font(7),
        anchor="w",
    )
    status_lbl.pack(side="left", fill="x", expand=True)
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

    dlg._catalyst_rows = []  # type: ignore[attr-defined]
    dlg._catalyst_status = status_lbl  # type: ignore[attr-defined]

    def _open_sym(sym: str, _ev: tk.Event | None = None) -> None:
        try:
            self.open_detail(sym)
        except Exception:
            sw.log.exception("katalizör satırından detay açılamadı: %s", sym)

    def _render_timeline(grouped: dict[str, list[dict[str, Any]]]) -> None:
        if state_box.get("closed") or not dlg.winfo_exists():
            return
        for child in inner.winfo_children():
            child.destroy()
        row_refs: list[tuple[str, tk.Frame, dict[str, Any]]] = []
        english = i18n.get_language() == "en"
        total = 0
        sections = (
            ("week", "BU HAFTA"),
            ("month", "BU AY"),
            ("later", "SONRASI"),
        )
        amber_bg = ui_kit.blend_color(t.raised, t.amber, 0.18)
        hover_bg = ui_kit.blend_color(t.raised, t.accent, 0.12)

        for group_key, group_title in sections:
            group_items = grouped.get(group_key) or []
            if not group_items:
                continue
            header_fg = t.amber if group_key == "week" else t.accent
            tk.Label(
                inner,
                text=group_title,
                bg=t.card,
                fg=header_fg,
                font=ui_kit.ui_font(7, "bold"),
                anchor="w",
            ).pack(fill="x", pady=(s(8) if total else 0, s(3)))
            card = ui_kit.modern_card(inner)
            card.pack(fill="x", pady=(0, s(4)))

            for idx, item in enumerate(group_items):
                total += 1
                if idx > 0:
                    tk.Frame(card, bg=t.divider, height=1).pack(fill="x", padx=s(8))
                sym = str(item.get("symbol") or "")
                days = int(item.get("days_away", 0))
                is_soon = days <= 7
                row_bg = amber_bg if is_soon else t.raised
                row = tk.Frame(card, bg=row_bg, cursor="hand2")
                row.pack(fill="x", padx=s(2), pady=1)

                left = tk.Frame(row, bg=row_bg, cursor="hand2")
                left.pack(side="left", fill="x", expand=True, padx=s(8), pady=s(5))
                if sym in held_symbols:
                    tk.Label(
                        left,
                        text="●",
                        bg=row_bg,
                        fg=t.accent,
                        font=ui_kit.ui_font(7, "bold"),
                        cursor="hand2",
                    ).pack(side="left", padx=(0, s(4)))
                tk.Label(
                    left,
                    text=sym,
                    bg=row_bg,
                    fg=t.fg,
                    font=(mono, 9, "bold"),
                    anchor="w",
                    cursor="hand2",
                ).pack(side="left")

                ev_label = str(item.get("label") or "Bilanço")
                tk.Label(
                    left,
                    text=ev_label,
                    bg=row_bg,
                    fg=t.muted,
                    font=ui_kit.ui_font(8),
                    anchor="w",
                    cursor="hand2",
                ).pack(side="left", padx=(s(8), 0))

                eps_est = item.get("eps_est")
                if eps_est is not None:
                    tk.Label(
                        left,
                        text="EPS %.2f" % float(eps_est),
                        bg=row_bg,
                        fg=t.dim,
                        font=(mono, 7),
                        anchor="w",
                        cursor="hand2",
                    ).pack(side="left", padx=(s(6), 0))

                right = tk.Frame(row, bg=row_bg, cursor="hand2")
                right.pack(side="right", padx=s(8), pady=s(5))
                date_str = str(item.get("date_str") or catalysts.format_date_iso(item.get("date_ts")))
                tk.Label(
                    right,
                    text=date_str,
                    bg=row_bg,
                    fg=t.dim,
                    font=(mono, 8),
                    cursor="hand2",
                ).pack(side="left", padx=(0, s(6)))

                cd_text = catalysts.format_countdown(days, english=english)
                pill_bg = ui_kit.blend_color(t.btn, t.amber, 0.25) if is_soon else t.btn
                pill_fg = t.amber if is_soon else t.fg
                pill = tk.Label(
                    right,
                    text=cd_text,
                    bg=pill_bg,
                    fg=pill_fg,
                    font=(mono, 8, "bold"),
                    padx=s(6),
                    pady=s(1),
                    cursor="hand2",
                )
                pill.pack(side="left")

                click_widgets: list[Any] = (
                    [row, left, right]
                    + list(left.winfo_children())
                    + list(right.winfo_children())
                )
                bg_widgets: list[Any] = (
                    [row, left, right]
                    + list(left.winfo_children())
                    + [w for w in right.winfo_children() if w is not pill]
                )

                def _set_bg(widgets: list[Any], col: str, _ev: tk.Event | None = None) -> None:
                    for w in widgets:
                        try:
                            w.configure(bg=col)
                        except tk.TclError:
                            pass

                on_click = partial(_open_sym, sym)
                for w in click_widgets:
                    w.bind("<Button-1>", on_click)
                    w.bind("<Enter>", partial(_set_bg, bg_widgets, hover_bg))
                    w.bind("<Leave>", partial(_set_bg, bg_widgets, row_bg))
                row_refs.append((sym, row, item))

        if total == 0 and not state_box.get("waiting"):
            tk.Label(
                inner,
                text="Yaklaşan bilanço veya temettü olayı bulunamadı.",
                bg=t.card,
                fg=t.dim,
                font=ui_kit.ui_font(8),
                anchor="w",
            ).pack(fill="x", pady=s(14))

        dlg._catalyst_rows = row_refs  # type: ignore[attr-defined]
        cv.yview_moveto(0.0)

    def _poll_queue() -> None:
        state_box["poll_id"] = None
        if state_box.get("closed") or not dlg.winfo_exists():
            return
        latest: dict[str, Any] | None = None
        cur_gen = int(state_box["req_gen"])
        while True:
            try:
                gen, payload = res_q.get_nowait()
            except queue.Empty:
                break
            if gen == cur_gen:
                latest = payload
                state_box["waiting"] = False
        if latest is not None:
            _render_timeline(latest.get("grouped") or {})
            if latest.get("rate_limited"):
                status_lbl.config(
                    text="Yahoo hız sınırı (429); önbellekteki veriler gösteriliyor.",
                    fg=t.amber,
                )
            else:
                status_lbl.config(
                    text="Kaynak Yahoo Finance · önbellek 12 saat",
                    fg=t.dim,
                )
        if not state_box.get("closed") and dlg.winfo_exists() and state_box.get("waiting"):
            try:
                state_box["poll_id"] = dlg.after(40, _poll_queue)
            except tk.TclError:
                state_box["poll_id"] = None

    def _start_refresh(force: bool = False) -> None:
        if state_box.get("closed") or not dlg.winfo_exists():
            return
        prev_ev = state_box.get("stop_ev")
        if isinstance(prev_ev, threading.Event):
            prev_ev.set()
        stop_ev = threading.Event()
        state_box["stop_ev"] = stop_ev
        state_box["req_gen"] = int(state_box["req_gen"]) + 1
        my_gen = int(state_box["req_gen"])
        state_box["waiting"] = True
        status_lbl.config(text="Olaylar sorgulanıyor…", fg=t.dim)

        def _worker() -> None:
            try:
                result = catalysts.fetch_catalysts_for_symbols(
                    eligible_symbols,
                    force=force,
                    stop_event=stop_ev,
                )
            except Exception as exc:
                result = {
                    "items": [],
                    "grouped": {"week": [], "month": [], "later": []},
                    "rate_limited": False,
                    "errors": {"_": str(exc)},
                }
            res_q.put((my_gen, result))

        threading.Thread(target=_worker, daemon=True).start()
        if state_box.get("poll_id") is None:
            try:
                state_box["poll_id"] = dlg.after(30, _poll_queue)
            except tk.TclError:
                state_box["poll_id"] = None

    ui_kit.modern_button(
        head,
        text="⟳",
        bg=t.btn,
        fg=t.fg,
        font=ui_kit.ui_font(9, family="Segoe UI Symbol"),
        padx=s(7),
        pady=s(1),
        command=lambda: _start_refresh(force=True),
    ).pack(side="right", anchor="n")

    cached_items, missing = catalysts.get_cached_catalysts(eligible_symbols)
    _render_timeline(catalysts.group_catalysts(cached_items))
    if missing:
        _start_refresh(force=False)
    else:
        status_lbl.config(
            text="Kaynak Yahoo Finance · önbellek 12 saat",
            fg=t.dim,
        )

    dlg.update_idletasks()
    w = max(s(440), dlg.winfo_reqwidth())
    h = min(s(500), max(s(220), dlg.winfo_reqheight()))
    sm = ctypes.windll.user32.GetSystemMetrics
    dlg.geometry("%dx%d+%d+%d" % (w, h, sm(0) // 2 - w // 2, sm(1) // 2 - h // 2))
    dlg.focus_set()
    return dlg
