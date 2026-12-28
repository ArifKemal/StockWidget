"""Detay panelinin temel veri penceresi.

Implementasyon DetailPanel'den ayrıldı; fonksiyonlar ilk parametre olarak panel
örneğini alır. Böylece Yahoo/crumb/cache istemcisi ve Tk davranışı ayrı test
edilebilir bir modülde kalır.
"""

from __future__ import annotations

import sys
import threading
import tkinter as tk
from typing import Any

import catalysts
import ui_kit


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
    mono = getattr(self.app, "mono", "Consolas")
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

    head = _swm().dialog_header(
        dlg,
        "Temel veriler",
        pad=s(16),
        subtitle="Yahoo verisi; yalnızca bu panel açıldığında istenir, 6 saat önbelleklenir.",
        badge=self.symbol,
    )

    def _reload() -> None:
        for k, lbl in self._fund_rows.items():
            if k == "status":
                lbl.config(text="Yenileniyor…", fg=_swm().DIM)
            else:
                lbl.config(text="…", fg=_swm().DIM)
        threading.Thread(
            target=fetch_fundamentals_worker, args=(self,), daemon=True
        ).start()

    _swm().modern_button(
        head,
        text="⟳",
        bg=_swm().BTN,
        fg=_swm().FG,
        font=ui_kit.ui_font(9, family="Segoe UI Symbol"),
        padx=s(7),
        pady=s(1),
        command=_reload,
    ).pack(side="right", anchor="n")

    self._fund_rows = {}
    self._fund_event_rows = {}

    # Üst 3 kompakt KPI kartı: Piyasa değeri · F/K · Temettü
    kpi_row = tk.Frame(dlg, bg=_swm().CARD)
    kpi_row.pack(fill="x", padx=s(16), pady=(s(2), s(8)))
    for idx, (key, label) in enumerate(
        (
            ("market_cap", "PİYASA DEĞERİ"),
            ("pe", "F/K"),
            ("dividend_yield", "TEMETTÜ"),
        )
    ):
        kpi_row.grid_columnconfigure(idx, weight=1, uniform="kpi")
        card = _swm().modern_card(kpi_row)
        card.grid(
            row=0,
            column=idx,
            sticky="nsew",
            padx=(0 if idx == 0 else s(4), 0 if idx == 2 else s(4)),
        )
        tk.Label(
            card,
            text=label,
            bg=_swm().RAISED,
            fg=_swm().DIM,
            font=ui_kit.ui_font(6, "bold"),
            anchor="w",
        ).pack(fill="x", padx=s(8), pady=(s(6), s(1)))
        val = tk.Label(
            card,
            text="yükleniyor…",
            bg=_swm().RAISED,
            fg=_swm().FG,
            font=(mono, 10, "bold"),
            anchor="w",
        )
        val.pack(fill="x", padx=s(8), pady=(0, s(7)))
        self._fund_rows[key] = val

    # Alt detay kartı: İleri F/K · Beta · Sektör · Endüstri
    body = _swm().modern_card(dlg)
    body.pack(fill="x", padx=s(16), pady=(0, s(8)))
    detail_rows = (
        ("forward_pe", "İleri F/K"),
        ("beta", "Beta"),
        ("sector", "Sektör"),
        ("industry", "Endüstri"),
    )
    for idx, (key, label) in enumerate(detail_rows):
        if idx > 0:
            tk.Frame(body, bg=_swm().DIVIDER, height=1).pack(
                fill="x", padx=s(10)
            )
        row_f = tk.Frame(body, bg=_swm().RAISED)
        row_f.pack(fill="x", padx=s(10), pady=s(6))
        tk.Label(
            row_f,
            text=label,
            bg=_swm().RAISED,
            fg=_swm().MUTED,
            font=ui_kit.ui_font(8),
            anchor="w",
        ).pack(side="left")
        value = tk.Label(
            row_f,
            text="yükleniyor…",
            bg=_swm().RAISED,
            fg=_swm().FG,
            font=(mono if key in ("forward_pe", "beta") else "Segoe UI", 8, "bold"),
            anchor="e",
        )
        value.pack(side="right", padx=(s(18), 0))
        self._fund_rows[key] = value

    # Opsiyonel takvim satırları: yalnızca veri varsa görünür
    for key, label in (
        ("earnings_date", "Sonraki bilanço"),
        ("ex_dividend_date", "Ex-Div tarihi"),
    ):
        sep = tk.Frame(body, bg=_swm().DIVIDER, height=1)
        row_f = tk.Frame(body, bg=_swm().RAISED)
        tk.Label(
            row_f,
            text=label,
            bg=_swm().RAISED,
            fg=_swm().MUTED,
            font=ui_kit.ui_font(8),
            anchor="w",
        ).pack(side="left")
        value = tk.Label(
            row_f,
            text="—",
            bg=_swm().RAISED,
            fg=_swm().DIM,
            font=(mono, 8, "bold"),
            anchor="e",
        )
        value.pack(side="right", padx=(s(18), 0))
        self._fund_rows[key] = value
        self._fund_event_rows[key] = (sep, row_f)

    foot = tk.Label(
        dlg, text="", bg=_swm().CARD, fg=_swm().DIM, font=self.app.f_foot, anchor="w"
    )
    foot.pack(fill="x", padx=s(16), pady=(0, s(12)))
    self._fund_rows["status"] = foot
    threading.Thread(
        target=fetch_fundamentals_worker, args=(self,), daemon=True
    ).start()
    dlg.bind("<Escape>", lambda ev: dlg.destroy())
    dlg.bind(
        "<Destroy>",
        lambda ev: setattr(self, "_fund_dialog", None) if ev.widget is dlg else None,
    )
    dlg.update_idletasks()
    w = max(s(340), dlg.winfo_reqwidth())
    h = dlg.winfo_reqheight()
    x = self.win.winfo_rootx() + self.s(24)
    y = self.win.winfo_rooty() + self.s(40)
    dlg.geometry("%dx%d+%d+%d" % (w, h, x, y))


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
    event_rows = getattr(self, "_fund_event_rows", {})
    s = self.s

    def _hide_events() -> None:
        for sep, row_f in event_rows.values():
            sep.pack_forget()
            row_f.pack_forget()

    try:
        if not isinstance(data, dict):
            _hide_events()
            for key, label in rows.items():
                if key != "status":
                    label.config(text="—", fg=_swm().DIM)
            rows["status"].config(
                text="Temel veri alınamadı; Yahoo bu sembol/oturum için veri vermedi.",
                fg=_swm().RED,
            )
            dlg = getattr(self, "_fund_dialog", None)
            if dlg is not None and dlg.winfo_exists():
                dlg.update_idletasks()
                dlg.geometry("%dx%d" % (max(s(340), dlg.winfo_reqwidth()), dlg.winfo_reqheight()))
            return
        currency = data.get("currency") or ""
        beta = data.get("beta")
        div_y = data.get("dividend_yield")
        values = {
            "pe": "—" if data.get("pe") is None else "%.2f" % data["pe"],
            "forward_pe": (
                "—" if data.get("forward_pe") is None else "%.2f" % data["forward_pe"]
            ),
            "market_cap": _swm().compact_number(data.get("market_cap"), currency),
            "dividend_yield": (
                "—" if div_y is None else "%.2f%%" % (div_y * 100.0)
            ),
            "beta": "—" if beta is None else "%.2f" % beta,
            "sector": data.get("sector") or "—",
            "industry": data.get("industry") or "—",
        }
        for key, text in values.items():
            fg = _swm().FG
            if text == "—":
                fg = _swm().DIM
            elif key == "dividend_yield" and div_y is not None and div_y > 0:
                fg = _swm().GREEN
            elif key == "beta" and beta is not None:
                fg = _swm().AMBER if beta >= 1.5 else (_swm().GREEN if beta <= 0.8 else _swm().FG)
            rows[key].config(text=text, fg=fg)

        # Takvim olayları: yalnızca mevcut olduğunda göster
        _hide_events()
        earnings_iso = catalysts.format_date_iso(data.get("earnings_date"))
        if earnings_iso and "earnings_date" in event_rows:
            eps_val = data.get("earnings_eps")
            e_txt = (
                "%s · EPS %.2f" % (earnings_iso, float(eps_val))
                if isinstance(eps_val, (int, float))
                else earnings_iso
            )
            rows["earnings_date"].config(text=e_txt, fg=_swm().AMBER)
            sep, row_f = event_rows["earnings_date"]
            sep.pack(fill="x", padx=s(10))
            row_f.pack(fill="x", padx=s(10), pady=s(6))
        elif "earnings_date" in rows:
            rows["earnings_date"].config(text="—", fg=_swm().DIM)

        ex_div_iso = catalysts.format_date_iso(data.get("ex_dividend_date"))
        if ex_div_iso and "ex_dividend_date" in event_rows:
            rows["ex_dividend_date"].config(text=ex_div_iso, fg=_swm().FG)
            sep, row_f = event_rows["ex_dividend_date"]
            sep.pack(fill="x", padx=s(10))
            row_f.pack(fill="x", padx=s(10), pady=s(6))
        elif "ex_dividend_date" in rows:
            rows["ex_dividend_date"].config(text="—", fg=_swm().DIM)

        rows["status"].config(
            text="Kaynak Yahoo Finance · önbellek 6 saat", fg=_swm().DIM
        )
        dlg = getattr(self, "_fund_dialog", None)
        if dlg is not None and dlg.winfo_exists():
            dlg.update_idletasks()
            dlg.geometry("%dx%d" % (max(s(340), dlg.winfo_reqwidth()), dlg.winfo_reqheight()))
    except tk.TclError:
        pass
