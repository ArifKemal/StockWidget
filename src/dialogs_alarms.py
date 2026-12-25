"""Alarm editörü diyaloğu (`dialogs.py` alt modülü)."""

from __future__ import annotations

import ctypes
import datetime
import math
import sys
import tkinter as tk
from typing import TYPE_CHECKING, Any
import ui_kit

if TYPE_CHECKING:
    from stock_widget import TkAnchor

from config_store import clean_alarms


def _swm() -> Any:
    """Ana modül nesnesi — script modunda __main__ ile aynıdır."""
    mod = sys.modules.get("stock_widget")
    if mod is None:
        mod = sys.modules.get("__main__")
    return mod


def open_alarm_editor(self, focus_sym: Any=None) -> tk.Toplevel:
    dlg = getattr(self, "_alarms_dlg", None)
    if dlg is not None and dlg.winfo_exists():
        dlg.deiconify()
        dlg.lift()
        dlg.focus_set()
        return dlg
    s = self.s
    dlg = tk.Toplevel(self.root)
    self._alarms_dlg = dlg
    dlg.configure(bg=_swm().CARD)
    dlg.attributes("-topmost", True)
    dlg.title("Alarmlar")
    dlg.resizable(False, False)
    dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
    try:
        dlg.iconbitmap(_swm().ICON_FILE)
    except tk.TclError:
        pass
    _swm().dark_title_bar(dlg)

    _swm().dialog_header(
        dlg,
        "Alarmlar",
        pad=s(18),
        subtitle="Fiyat, değişim %, K/Z %, HACIM×, RSI (1–99) ve SMA20 kesişimi.",
    )
    tk.Label(
        dlg,
        text="Boş alan alarm yok demektir. Eşik aşıldığında bir kez "
        "tepsi bildirimi gelir; fiyat geri dönünce alarm yeniden kurulur.",
        bg=_swm().CARD,
        fg=_swm().DIM,
        font=self.f_foot,
        justify="left",
        wraplength=s(620),
    ).pack(anchor="w", padx=s(18), pady=(0, s(6)))

    quiet_card = _swm().modern_card(dlg)
    quiet_card.pack(fill="x", padx=s(18), pady=(0, s(8)))
    quiet_row = tk.Frame(quiet_card, bg=_swm().RAISED)
    quiet_row.pack(fill="x", padx=s(10), pady=s(6))
    quiet_on = tk.BooleanVar(value=bool(self.cfg.get("quiet_enabled")))
    _swm().modern_checkbutton(
        quiet_row,
        text="Sessiz saat",
        variable=quiet_on,
        bg=_swm().RAISED,
        fg=_swm().FG,
        activebackground=_swm().RAISED,
        activeforeground=_swm().FG,
        selectcolor=_swm().CARD,
        bd=0,
        highlightthickness=0,
        font=ui_kit.ui_font(8),
        cursor="hand2",
    ).pack(side="left")
    q_start = _swm().modern_entry(
        quiet_row,
        width=3,
        bg=_swm().CARD,
        fg=_swm().FG,
        insertbackground=_swm().FG,
        relief="flat",
        justify="center",
        font=(self.mono, 8),
        highlightthickness=1,
        highlightbackground=_swm().ENTRY_BORDER,
    )
    q_start.insert(0, str(self.cfg.get("quiet_start", 23)))
    q_start.pack(side="left", padx=(s(6), 0), ipady=s(2))
    tk.Label(
        quiet_row, text="–", bg=_swm().RAISED, fg=_swm().MUTED, font=ui_kit.ui_font(8)
    ).pack(side="left", padx=s(3))
    q_end = _swm().modern_entry(
        quiet_row,
        width=3,
        bg=_swm().CARD,
        fg=_swm().FG,
        insertbackground=_swm().FG,
        relief="flat",
        justify="center",
        font=(self.mono, 8),
        highlightthickness=1,
        highlightbackground=_swm().ENTRY_BORDER,
    )
    q_end.insert(0, str(self.cfg.get("quiet_end", 8)))
    q_end.pack(side="left", ipady=s(2))
    tk.Label(
        quiet_row, text="(0–23)", bg=_swm().RAISED, fg=_swm().DIM, font=ui_kit.ui_font(6)
    ).pack(side="left", padx=(s(4), 0))

    sound_on = tk.BooleanVar(value=bool(self.cfg.get("alarm_sound")))
    _swm().modern_checkbutton(
        quiet_row,
        text="Ses",
        variable=sound_on,
        bg=_swm().RAISED,
        fg=_swm().FG,
        activebackground=_swm().RAISED,
        activeforeground=_swm().FG,
        selectcolor=_swm().CARD,
        bd=0,
        highlightthickness=0,
        font=ui_kit.ui_font(8),
        cursor="hand2",
    ).pack(side="left", padx=(s(12), 0))

    holder = tk.Frame(dlg, bg=_swm().CARD)
    holder.pack(fill="both", expand=True, padx=s(18))
    cv = tk.Canvas(holder, bg=_swm().CARD, highlightthickness=0, bd=0, height=s(360))
    cv.pack(side="left", fill="both", expand=True)
    vs = _swm().modern_scrollbar(
        holder,
        orient="vertical",
        command=cv.yview,
        width=s(9),
        bg=_swm().CARD,
        troughcolor=_swm().CARD,
        bd=0,
        relief="flat",
        activebackground=_swm().BTN,
        highlightthickness=0,
    )
    table = tk.Frame(cv, bg=_swm().CARD)
    win_id = cv.create_window((0, 0), window=table, anchor="nw")
    cv.configure(yscrollcommand=vs.set)
    table.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
    cv.bind("<Configure>", lambda e: cv.itemconfigure(win_id, width=e.width))
    vs.pack(side="right", fill="y")

    cols: tuple[tuple[int, int, str, TkAnchor], ...] = (
        (0, s(62), "SEMBOL", "w"),
        (1, s(58), "ÜSTÜNDE", "e"),
        (2, s(58), "ALTINDA", "e"),
        (3, s(52), "DEĞİŞİM %", "e"),
        (4, s(52), "KÂR %", "e"),
        (5, s(52), "ZARAR %", "e"),
        (6, s(40), "PÖ/PS", "center"),
        (7, s(44), "HACIM×", "e"),
        (8, s(40), "RSI▲", "e"),
        (9, s(40), "RSI▼", "e"),
        (10, s(30), "SMA", "center"),
        (11, s(20), "", "center"),
    )
    for col, width, label, anchor in cols:
        table.grid_columnconfigure(col, minsize=width)
        tk.Label(
            table,
            text=label,
            bg=_swm().CARD,
            fg=_swm().DIM,
            font=ui_kit.ui_font(6, "bold"),
            anchor=anchor,
        ).grid(row=0, column=col, sticky="ew", padx=(0, s(4)), pady=(0, s(4)))

    def mk_num(parent: Any) -> Any:
        e = _swm().modern_entry(
            parent,
            bg=_swm().RAISED,
            fg=_swm().FG,
            insertbackground=_swm().FG,
            relief="flat",
            width=6,
            font=(self.mono, 9),
            justify="right",
            highlightthickness=1,
            highlightbackground=_swm().ENTRY_BORDER,
            highlightcolor=_swm().ACCENT,
        )
        e.pack(fill="x", ipady=s(3))
        return e

    rows = {}
    alarms = self.cfg.get("alarms") or {}
    for idx, sym in enumerate(self.cfg.get("symbols") or []):
        rule = alarms.get(sym) or {}
        r = idx + 1
        tk.Label(
            table, text=sym, bg=_swm().CARD, fg=_swm().FG, font=self.f_sym, anchor="w"
        ).grid(row=r, column=0, sticky="w", pady=s(4))
        cells = {}
        for col, field in enumerate(
            ("above", "below", "pct", "profit", "loss"), start=1
        ):
            box = tk.Frame(table, bg=_swm().CARD)
            box.grid(row=r, column=col, sticky="ew", padx=(0, s(3)), pady=s(2))
            e = mk_num(box)
            if field in rule:
                e.insert(0, ("%.6g" % rule[field]).replace(".", ","))
            cells[field] = e
        ext = tk.BooleanVar(value=bool(rule.get("extended")))
        chk = _swm().modern_checkbutton(
            table,
            variable=ext,
            bg=_swm().CARD,
            fg=_swm().MUTED,
            activebackground=_swm().CARD,
            activeforeground=_swm().FG,
            selectcolor=_swm().RAISED,
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )
        chk.grid(row=r, column=6, pady=s(2))
        extra_cells = {}
        for col, field in ((7, "vol_spike"), (8, "rsi_above"), (9, "rsi_below")):
            box = tk.Frame(table, bg=_swm().CARD)
            box.grid(row=r, column=col, sticky="ew", padx=(0, s(3)), pady=s(2))
            e = mk_num(box)
            if field in rule:
                e.insert(0, ("%.6g" % rule[field]).replace(".", ","))
            extra_cells[field] = e
        sma_var = tk.BooleanVar(value=bool(rule.get("sma_cross")))
        sma_chk = _swm().modern_checkbutton(
            table,
            variable=sma_var,
            bg=_swm().CARD,
            fg=_swm().MUTED,
            activebackground=_swm().CARD,
            activeforeground=_swm().FG,
            selectcolor=_swm().RAISED,
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )
        sma_chk.grid(row=r, column=10, pady=s(2))
        clear = _swm().modern_button(
            table,
            text="✕",
            bg=_swm().CARD,
            fg=_swm().DIM,
            bd=0,
            activebackground=_swm().RED_DIM,
            activeforeground=_swm().RED,
            font=ui_kit.ui_font(8),
            cursor="hand2",
            command=lambda: clear_row(sym),
        )
        clear.grid(row=r, column=11, pady=s(2))
        rows[sym] = {
            "above": cells["above"],
            "below": cells["below"],
            "pct": cells["pct"],
            "profit": cells["profit"],
            "loss": cells["loss"],
            "extended": ext,
            "vol_spike": extra_cells["vol_spike"],
            "rsi_above": extra_cells["rsi_above"],
            "rsi_below": extra_cells["rsi_below"],
            "sma_cross": sma_var,
        }

    if not rows:
        tk.Label(
            table,
            text="Takip listesi boş.",
            bg=_swm().CARD,
            fg=_swm().MUTED,
            font=self.f_foot,
        ).grid(row=1, column=0, columnspan=12, pady=s(20))

    def clear_row(sym: str) -> None:
        rec = rows.get(sym)
        if not rec:
            return
        for key in (
            "above",
            "below",
            "pct",
            "profit",
            "loss",
            "vol_spike",
            "rsi_above",
            "rsi_below",
        ):
            rec[key].delete(0, "end")
        rec["extended"].set(False)
        rec["sma_cross"].set(False)

    def parse(widget: tk.Entry) -> Any:
        txt = (widget.get() or "").strip().replace(",", ".")
        if not txt:
            return None
        try:
            value = float(txt)
        except ValueError:
            return False
        return value if math.isfinite(value) and value > 0 else False

    dlg.update_idletasks()
    cv.configure(height=min(s(360), table.winfo_reqheight() + s(4)))
    status = tk.Label(
        dlg, text="", bg=_swm().CARD, fg=_swm().DIM, font=self.f_foot, anchor="w"
    )
    status.pack(fill="x", padx=s(18), pady=(s(6), 0))

    def save(event: tk.Event | None = None) -> None:
        out = {}
        for sym, rec in rows.items():
            values = {}
            for key in ("above", "below", "pct", "profit", "loss"):
                value = parse(rec[key])
                rec[key].config(
                    highlightbackground=(
                        _swm().ENTRY_BORDER if value is not False else _swm().RED
                    )
                )
                if value is False:
                    status.config(
                        text="%s: geçerli, pozitif sayı gir." % sym, fg=_swm().RED
                    )
                    rec[key].focus_set()
                    return
                if value is not None:
                    values[key] = value
            for key in ("vol_spike", "rsi_above", "rsi_below"):
                value = parse(rec[key])
                rec[key].config(
                    highlightbackground=(
                        _swm().ENTRY_BORDER if value is not False else _swm().RED
                    )
                )
                if value is False:
                    status.config(
                        text="%s: geçerli, pozitif sayı gir." % sym, fg=_swm().RED
                    )
                    rec[key].focus_set()
                    return
                if value is not None:
                    if key == "vol_spike" and value <= 1:
                        status.config(
                            text="%s: hacim katı 1'den büyük olmalı." % sym,
                            fg=_swm().RED,
                        )
                        rec[key].focus_set()
                        return
                    if key.startswith("rsi") and not (1 <= value <= 99):
                        status.config(
                            text="%s: RSI eşiği 1-99 arası olmalı." % sym, fg=_swm().RED
                        )
                        rec[key].focus_set()
                        return
                    values[key] = value
            if rec["sma_cross"].get():
                values["sma_cross"] = True
            if values:
                values["extended"] = bool(rec["extended"].get())
                out[sym] = values
        try:
            qs = int(q_start.get())
            qe = int(q_end.get())
        except ValueError:
            status.config(text="Sessiz saat 0–23 arası tam sayı olmalı.", fg=_swm().RED)
            return
        if not (0 <= qs <= 23 and 0 <= qe <= 23):
            status.config(text="Sessiz saat 0–23 arası olmalı.", fg=_swm().RED)
            return
        self.cfg["alarm_sound"] = bool(sound_on.get())
        self.cfg["quiet_enabled"] = bool(quiet_on.get())
        self.cfg["quiet_start"] = qs
        self.cfg["quiet_end"] = qe
        self.cfg["alarms"] = clean_alarms(out)
        _swm().save_config(self.cfg)
        self._alarm_state.clear()
        self.build_ui()
        status.config(
            text="Kaydedildi · %d sembolde alarm" % len(self.cfg["alarms"]),
            fg=_swm().GREEN,
        )

    hist = getattr(self, "alarm_history", [])[-3:]
    if hist:
        lines = [
            datetime.datetime.fromtimestamp(item["ts"]).strftime("%d.%m %H:%M")
            + " · "
            + item["message"]
            for item in hist
        ]
        tk.Label(
            dlg,
            text="Son alarmlar:\n" + "\n".join(lines),
            bg=_swm().CARD,
            fg=_swm().DIM,
            font=ui_kit.ui_font(6),
            justify="left",
            anchor="w",
            wraplength=s(450),
        ).pack(fill="x", padx=s(18), pady=(s(2), 0))

    footer = tk.Frame(dlg, bg=_swm().CARD)
    footer.pack(fill="x", padx=s(18), pady=(s(6), s(12)))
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
    ).pack(side="right", ipadx=s(22), ipady=s(4))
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
    ).pack(side="right", padx=(0, s(6)), ipadx=s(14), ipady=s(4))
    dlg.bind("<Escape>", lambda e: dlg.destroy())
    def save_break(_event: tk.Event) -> str:
        save()
        return "break"

    dlg.bind("<Control-s>", save_break)
    dlg.bind(
        "<Destroy>",
        lambda e: (setattr(self, "_alarms_dlg", None) if e.widget is dlg else None),
    )
    table.update_idletasks()
    w = s(680)
    h = min(s(620), dlg.winfo_reqheight())
    sm = ctypes.windll.user32.GetSystemMetrics
    dlg.geometry("%dx%d+%d+%d" % (w, h, sm(0) // 2 - w // 2, sm(1) // 2 - h // 2))
    if focus_sym in rows:
        rows[focus_sym]["above"].focus_set()
        dlg.after(
            200,
            lambda: cv.yview_moveto(
                max(0.0, (list(rows).index(focus_sym)) / float(max(1, len(rows))))
            ),
        )
    return dlg


