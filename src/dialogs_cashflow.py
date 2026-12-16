"""Nakit ve portföy hareketleri diyaloğu.

`dialogs.py`'den ayrılan bağımsız editor. İlk parametre StockWidget örneğidir;
modül fonksiyonu ana sınıfa metot olarak bağlanır. Renk ve ortak yardımcılar
çağrı anında ana modülden okunur.
"""

import ctypes
import datetime
import math
import sys
import tkinter as tk
from typing import Any

from config_store import clean_cash, clean_cashflow_entries, clean_currency, clean_symbol
from formatting import fmt_money


def _swm() -> Any:
    """Ana modül nesnesi — script modunda __main__ ile aynıdır."""
    mod = sys.modules.get("stock_widget")
    if mod is None:
        mod = sys.modules.get("__main__")
    return mod


def open_portfolio_cashflow_editor(self) -> tk.Toplevel:
    """Nakit bakiyeleri ile temettü/realize k-z defterini düzenler."""
    dlg = getattr(self, "_cashflow_dlg", None)
    if dlg is not None and dlg.winfo_exists():
        dlg.deiconify()
        dlg.lift()
        dlg.focus_set()
        return dlg
    s = self.s
    dlg = tk.Toplevel(self.root)
    self._cashflow_dlg = dlg
    dlg.configure(bg=_swm().CARD)
    dlg.attributes("-topmost", True)
    dlg.title("Nakit ve hareketler")
    dlg.resizable(False, False)
    dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
    try:
        dlg.iconbitmap(_swm().ICON_FILE)
    except tk.TclError:
        pass
    _swm().dark_title_bar(dlg)
    _swm().dialog_header(dlg, "Nakit ve hareketler", pad=s(18))
    tk.Label(dlg, text="Kur çevirisi yapılmaz; para birimleri ayrı kovada toplanır.",
             bg=_swm().CARD, fg=_swm().DIM, font=self.f_foot).pack(
        anchor="w", padx=s(18), pady=(s(2), s(8)))

    def parse_amount(widget: tk.Entry) -> float | None:
        text = (widget.get() or "").strip().replace(",", ".")
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            return None
        return value if math.isfinite(value) else None

    def entry(parent: Any, width: float=8, justify: Any="left") -> Any:
        return _swm().modern_entry(
            parent, bg=_swm().CARD, fg=_swm().FG, insertbackground=_swm().FG,
            relief="flat", width=width, font=(self.mono, 8), justify=justify,
            highlightthickness=1, highlightbackground=_swm().ENTRY_BORDER,
            highlightcolor=_swm().ACCENT)

    def small(text: str, command: Any, parent: Any, danger: bool=False) -> Any:
        return _swm().modern_button(
            parent, text=text, bg=_swm().BTN, fg=_swm().FG, bd=0,
            activebackground=_swm().BTN_HOVER,
            activeforeground=_swm().RED if danger else _swm().FG,
            font=("Segoe UI", 8), cursor="hand2", command=command)

    totals_lbl = tk.Label(dlg, text="", bg=_swm().RAISED, fg=_swm().MUTED,
                          font=("Segoe UI", 8), anchor="w", justify="left",
                          padx=s(10), pady=s(7))
    totals_lbl.pack(fill="x", padx=s(18), pady=(0, s(8)))

    flows: list[dict[str, Any]] = []
    for kind, key in (("dividend", "dividends"), ("realized", "realized")):
        for rec in self.cfg.get(key) or []:
            item = dict(rec)
            item["kind"] = kind
            flows.append(item)
    flows.sort(key=lambda item: (item.get("date") or "", item.get("symbol") or ""),
               reverse=True)

    # Nakit bakiyeleri
    cash_card = tk.Frame(dlg, bg=_swm().RAISED, highlightthickness=1,
                         highlightbackground=_swm().DIVIDER)
    cash_card.pack(fill="x", padx=s(18), pady=(0, s(8)))
    tk.Label(cash_card, text="NAKİT", bg=_swm().RAISED, fg=_swm().DIM,
             font=("Segoe UI", 6, "bold")).pack(anchor="w", padx=s(10), pady=(s(7), s(3)))
    cash_host = tk.Frame(cash_card, bg=_swm().RAISED)
    cash_host.pack(fill="x", padx=s(8))
    cash_rows: list[dict[str, Any]] = []

    def remove_cash(rowinfo: dict[str, Any]) -> None:
        rowinfo["frame"].destroy()
        if rowinfo in cash_rows:
            cash_rows.remove(rowinfo)

    def add_cash(cur: str = "", amount: str = "") -> None:
        frame = tk.Frame(cash_host, bg=_swm().RAISED)
        frame.pack(fill="x", pady=s(2))
        rowinfo = {"frame": frame}
        cur_e = entry(frame, 7)
        cur_e.insert(0, cur)
        cur_e.pack(side="left", padx=(s(2), s(4)), ipady=s(2))
        amount_e = entry(frame, 12, "right")
        amount_e.insert(0, amount)
        amount_e.pack(side="left", padx=(0, s(4)), ipady=s(2))
        small("×", lambda: remove_cash(rowinfo), frame, True).pack(
            side="right", ipadx=s(5), ipady=s(1))
        rowinfo.update({"currency": cur_e, "amount": amount_e})
        cash_rows.append(rowinfo)

    existing_cash = self.cfg.get("cash") or {}
    if existing_cash:
        for cur, amount in sorted(existing_cash.items()):
            add_cash(cur, ("%.6g" % amount).replace(".", ","))
    else:
        add_cash("USD", "")
    cash_footer = tk.Frame(cash_card, bg=_swm().RAISED)
    cash_footer.pack(fill="x", padx=s(8), pady=(s(3), s(8)))
    small("+ Nakit satırı", lambda: add_cash(), cash_footer).pack(
        side="left", ipadx=s(8), ipady=s(3))

    # Hareket ekleme formu
    form = tk.Frame(dlg, bg=_swm().RAISED, highlightthickness=1,
                    highlightbackground=_swm().DIVIDER)
    form.pack(fill="x", padx=s(18), pady=(0, s(8)))
    tk.Label(form, text="TEMETTÜ / REALİZE K-Z EKLE", bg=_swm().RAISED,
             fg=_swm().DIM, font=("Segoe UI", 6, "bold")).grid(
        row=0, column=0, columnspan=7, sticky="w", padx=s(10), pady=(s(7), s(4)))
    type_var = tk.StringVar(value="dividend")
    for col, (text, value) in enumerate((("Temettü", "dividend"), ("Realize K/Z", "realized"))):
        tk.Radiobutton(form, text=text, variable=type_var, value=value,
                       bg=_swm().RAISED, fg=_swm().FG, selectcolor=_swm().CARD,
                       activebackground=_swm().RAISED, font=("Segoe UI", 8), bd=0,
                       highlightthickness=0).grid(row=1, column=col, sticky="w", padx=(s(10) if col == 0 else s(4), 0))
    date_e = entry(form, 10)
    date_e.insert(0, datetime.date.today().isoformat())
    sym_e = entry(form, 8)
    amount_e = entry(form, 9, "right")
    cur_e = entry(form, 6)
    cur_e.insert(0, next(iter(existing_cash), "USD"))
    note_e = entry(form, 14)
    for widget, col in ((date_e, 0), (sym_e, 1), (amount_e, 2), (cur_e, 3), (note_e, 4)):
        widget.grid(row=2, column=col, sticky="w", padx=(s(10) if col == 0 else s(4), 0),
                    pady=(s(3), s(5)), ipady=s(2))
    status = tk.Label(form, text="Tarih yyyy-aa-gg; tutar sıfır olamaz.",
                      bg=_swm().RAISED, fg=_swm().DIM, font=self.f_foot, anchor="w")
    status.grid(row=3, column=0, columnspan=7, sticky="ew", padx=s(10), pady=(0, s(5)))

    def update_totals() -> None:
        cash_draft: dict[str, float] = {}
        for row in cash_rows:
            cur = clean_currency(row["currency"].get())
            amount = parse_amount(row["amount"])
            if cur and amount:
                cash_draft[cur] = cash_draft.get(cur, 0.0) + amount
        divs = [dict(rec) for rec in flows if rec.get("kind") == "dividend"]
        reals = [dict(rec) for rec in flows if rec.get("kind") == "realized"]
        totals = _swm().portfolio_extras_totals(cash_draft, divs, reals)
        if not totals:
            totals_lbl.config(text="Henüz nakit veya hareket yok.")
            return
        totals_lbl.config(text="\n".join(
            "%s  nakit %s · temettü %s · realize %s" % (
                cur, fmt_money(rec["cash"], cur), fmt_money(rec["dividends"], cur),
                fmt_money(rec["realized"], cur))
            for cur, rec in sorted(totals.items())[:4]))

    # Hareket listesi: Listbox, sıra `flows` ile birebir aynı tutulur.
    list_frame = tk.Frame(dlg, bg=_swm().RAISED, highlightthickness=1,
                          highlightbackground=_swm().DIVIDER)
    list_frame.pack(fill="x", padx=s(18), pady=(0, s(8)))
    tk.Label(list_frame, text="HAREKETLER", bg=_swm().RAISED, fg=_swm().DIM,
             font=("Segoe UI", 6, "bold")).pack(anchor="w", padx=s(10), pady=(s(7), s(2)))
    lb_holder = tk.Frame(list_frame, bg=_swm().RAISED)
    lb_holder.pack(fill="x", padx=s(8), pady=(0, s(8)))
    flow_list = tk.Listbox(lb_holder, height=7, bg=_swm().CARD, fg=_swm().FG,
                           selectbackground=_swm().ACCENT, selectforeground="#ffffff",
                           highlightthickness=1, highlightbackground=_swm().ENTRY_BORDER,
                           bd=0, font=("Segoe UI", 8), activestyle="none")
    flow_vs = _swm().modern_scrollbar(lb_holder, orient="vertical", command=flow_list.yview,
                                      width=s(8), bg=_swm().RAISED, troughcolor=_swm().RAISED,
                                      bd=0, relief="flat", activebackground=_swm().BTN,
                                      highlightthickness=0)
    flow_list.configure(yscrollcommand=flow_vs.set)
    flow_list.pack(side="left", fill="both", expand=True)
    flow_vs.pack(side="right", fill="y")

    def flow_text(rec: dict[str, Any]) -> Any:
        kind = "TEMETTÜ" if rec.get("kind") == "dividend" else "REALİZE"
        amount = fmt_money(float(rec.get("amount") or 0.0), rec.get("currency"))
        text = "%s · %s · %s · %s" % (rec.get("date"), kind, rec.get("symbol") or "—", amount)
        if rec.get("note"):
            text += " · " + str(rec["note"])[:28]
        return text

    def render_flows() -> None:
        flow_list.delete(0, "end")
        for rec in flows:
            flow_list.insert("end", flow_text(rec))
        update_totals()

    def add_flow() -> None:
        try:
            day = datetime.date.fromisoformat(date_e.get().strip())
        except ValueError:
            status.config(text="Geçerli tarih: yyyy-aa-gg", fg=_swm().RED)
            return
        amount = parse_amount(amount_e)
        cur = clean_currency(cur_e.get())
        kind = type_var.get()
        if amount is None or amount == 0 or abs(amount) > 1e12:
            status.config(text="Geçerli sıfır olmayan tutar gir.", fg=_swm().RED)
            return
        if not cur:
            status.config(text="Geçerli para birimi gir (USD, TRY…).", fg=_swm().RED)
            return
        if kind == "dividend" and amount < 0:
            status.config(text="Temettü tutarı negatif olamaz.", fg=_swm().RED)
            return
        rec: dict[str, Any] = {"date": day.isoformat(), "amount": amount,
                               "currency": cur, "kind": kind}
        sym = clean_symbol(sym_e.get())
        if sym:
            rec["symbol"] = sym
        note = " ".join((note_e.get() or "").split())[:120]
        if note:
            rec["note"] = note
        flows.insert(0, rec)
        amount_e.delete(0, "end")
        note_e.delete(0, "end")
        status.config(text="Hareket eklendi; Kaydet ile uygulanır.", fg=_swm().GREEN)
        render_flows()

    def delete_selected() -> None:
        selection = flow_list.curselection()
        if not selection:
            status.config(text="Silmek için hareket seç.", fg=_swm().DIM)
            return
        flows.pop(int(selection[0]))
        status.config(text="Hareket silindi; Kaydet ile uygulanır.", fg=_swm().AMBER)
        render_flows()

    _swm().modern_button(form, text="Ekle", bg=_swm().ACCENT, fg="#ffffff", bd=0,
                         activebackground=_swm().ACCENT_HOVER, activeforeground="#ffffff",
                         font=("Segoe UI", 8, "bold"), cursor="hand2", command=add_flow).grid(
        row=2, column=5, sticky="e", padx=(s(4), s(8)), ipadx=s(10), ipady=s(3))
    small("Seçili hareketi sil", delete_selected, list_frame, True).pack(
        anchor="e", padx=s(8), pady=(0, s(7)), ipadx=s(8), ipady=s(3))

    def save() -> None:
        cash: dict[str, float] = {}
        for row in cash_rows:
            cur = clean_currency(row["currency"].get())
            raw = (row["amount"].get() or "").strip()
            if not raw:
                continue
            amount = parse_amount(row["amount"])
            if not cur or amount is None or abs(amount) > 1e12:
                status.config(text="Nakit satırlarını kontrol et.", fg=_swm().RED)
                return
            if cur in cash:
                status.config(text="%s nakit satırı yineleniyor." % cur, fg=_swm().RED)
                return
            if amount:
                cash[cur] = amount
        divs: list[dict[str, Any]] = []
        reals: list[dict[str, Any]] = []
        for rec in flows:
            clean = {key: rec[key] for key in ("date", "amount", "currency", "symbol", "note")
                     if key in rec}
            (divs if rec.get("kind") == "dividend" else reals).append(clean)
        self.cfg["cash"] = clean_cash(cash)
        self.cfg["dividends"] = clean_cashflow_entries(divs, False)
        self.cfg["realized"] = clean_cashflow_entries(reals, True)
        _swm().save_config(self.cfg)
        status.config(text="Kaydedildi.", fg=_swm().GREEN)
        update_totals()

    footer = tk.Frame(dlg, bg=_swm().CARD)
    footer.pack(fill="x", padx=s(18), pady=(s(4), s(14)))
    _swm().modern_button(footer, text="Kapat", bg=_swm().BTN, fg=_swm().FG, bd=0,
                         activebackground=_swm().BTN_HOVER, activeforeground=_swm().FG,
                         font=("Segoe UI", 9), cursor="hand2", command=dlg.destroy).pack(
        side="right", ipadx=s(16), ipady=s(5))
    _swm().modern_button(footer, text="Kaydet", bg=_swm().ACCENT, fg="#ffffff", bd=0,
                         activebackground=_swm().ACCENT_HOVER, activeforeground="#ffffff",
                         font=("Segoe UI", 9, "bold"), cursor="hand2", command=save).pack(
        side="right", padx=(0, s(6)), ipadx=s(24), ipady=s(5))
    dlg.bind("<Escape>", lambda ev: dlg.destroy())
    dlg.bind("<Destroy>", lambda ev: setattr(self, "_cashflow_dlg", None)
             if ev.widget is dlg else None)
    render_flows()
    dlg.update_idletasks()
    sm = ctypes.windll.user32.GetSystemMetrics
    sw_, sh_ = sm(0), sm(1)
    w = max(s(560), dlg.winfo_reqwidth())
    h = dlg.winfo_reqheight()
    dlg.geometry("%dx%d+%d+%d" % (w, h, max(0, sw_ // 2 - w // 2), max(0, sh_ // 2 - h // 2)))
    return dlg


