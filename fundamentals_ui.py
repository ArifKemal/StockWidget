"""Detay panelinin temel veri penceresi.

Implementasyon DetailPanel'den ayrıldı; fonksiyonlar ilk parametre olarak panel
örneğini alır. Böylece Yahoo/crumb/cache istemcisi ve Tk davranışı ayrı test
edilebilir bir modülde kalır.
"""

import threading
import sys
import tkinter as tk
from typing import Any


def _swm() -> Any:
    mod = sys.modules.get("stock_widget")
    if mod is None:
        mod = sys.modules.get("__main__")
    return mod


def open_fundamentals_panel(self) -> None:
    """Kullanıcı isteğiyle temel veri panelini açar ve tek istek başlatır."""
    dlg = getattr(self, "_fund_dialog", None)
    if dlg is not None and dlg.winfo_exists():
        dlg.deiconify()
        dlg.lift()
        dlg.focus_set()
        return
    s = self.s
    dlg = tk.Toplevel(self.win)
    self._fund_dialog = dlg
    dlg.configure(bg=_swm().CARD)
    dlg.attributes("-topmost", True)
    dlg.title("Temel veriler · " + self.symbol)
    dlg.resizable(False, False)
    try:
        dlg.iconbitmap(_swm().ICON_FILE)
    except tk.TclError:
        pass
    _swm().dark_title_bar(dlg)
    _swm().dialog_header(dlg, "Temel veriler · " + self.symbol, pad=s(18))
    tk.Label(
        dlg,
        text="Yahoo verisi; yalnızca bu panel açıldığında istenir, 6 saat önbelleklenir.",
        bg=_swm().CARD, fg=_swm().DIM, font=self.app.f_foot,
    ).pack(anchor="w", padx=s(18), pady=(s(2), s(8)))
    body = tk.Frame(dlg, bg=_swm().RAISED, highlightthickness=1,
                    highlightbackground=_swm().DIVIDER)
    body.pack(fill="x", padx=s(18), pady=(0, s(8)))
    rows = (
        ("pe", "F/K"), ("forward_pe", "İleri F/K"),
        ("market_cap", "Piyasa değeri"), ("dividend_yield", "Temettü verimi"),
        ("beta", "Beta"), ("sector", "Sektör"), ("industry", "Endüstri"),
    )
    self._fund_rows = {}
    for idx, (key, label) in enumerate(rows):
        tk.Label(body, text=label, bg=_swm().RAISED, fg=_swm().MUTED,
                 font=("Segoe UI", 8), anchor="w").grid(
            row=idx, column=0, sticky="ew", padx=(s(10), s(20)), pady=s(4))
        value = tk.Label(body, text="yükleniyor…", bg=_swm().RAISED,
                         fg=_swm().FG, font=("Segoe UI", 8, "bold"), anchor="e")
        value.grid(row=idx, column=1, sticky="ew", padx=(0, s(10)), pady=s(4))
        self._fund_rows[key] = value
    body.grid_columnconfigure(1, weight=1)
    foot = tk.Label(dlg, text="", bg=_swm().CARD, fg=_swm().DIM,
                    font=self.app.f_foot, anchor="w")
    foot.pack(fill="x", padx=s(18), pady=(0, s(12)))
    self._fund_rows["status"] = foot
    threading.Thread(target=fetch_fundamentals_worker, args=(self,), daemon=True).start()
    dlg.bind("<Escape>", lambda ev: dlg.destroy())
    dlg.bind("<Destroy>", lambda ev: setattr(self, "_fund_dialog", None)
             if ev.widget is dlg else None)
    dlg.update_idletasks()
    x = self.win.winfo_rootx() + self.s(24)
    y = self.win.winfo_rooty() + self.s(40)
    dlg.geometry("+%d+%d" % (x, y))

def fetch_fundamentals_worker(self) -> None:
    try:
        data = _swm().fetch_fundamentals(self.symbol)
    except Exception:
        data = None
    try:
        self._res.put(("fundamentals", data))
    except Exception:
        pass

def fill_fundamentals_panel(self, data: Any) -> None:
    rows = getattr(self, "_fund_rows", {})
    if not rows:
        return
    try:
        if not isinstance(data, dict):
            for key, label in rows.items():
                if key != "status":
                    label.config(text="—", fg=_swm().DIM)
            rows["status"].config(
                text="Temel veri alınamadı; Yahoo bu sembol/oturum için veri vermedi.",
                fg=_swm().RED)
            return
        currency = data.get("currency") or ""
        values = {
            "pe": "—" if data.get("pe") is None else "%.2f" % data["pe"],
            "forward_pe": ("—" if data.get("forward_pe") is None
                           else "%.2f" % data["forward_pe"]),
            "market_cap": _swm().compact_number(data.get("market_cap"), currency),
            "dividend_yield": ("—" if data.get("dividend_yield") is None
                               else "%.2f%%" % (data["dividend_yield"] * 100.0)),
            "beta": "—" if data.get("beta") is None else "%.2f" % data["beta"],
            "sector": data.get("sector") or "—",
            "industry": data.get("industry") or "—",
        }
        for key, text in values.items():
            rows[key].config(text=text, fg=_swm().FG)
        rows["status"].config(
            text="Kaynak Yahoo Finance · önbellek 6 saat", fg=_swm().DIM)
    except tk.TclError:
        pass

