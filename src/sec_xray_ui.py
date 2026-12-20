"""SEC EDGAR '5 Saniyelik Röntgen' penceresi.

`DetailPanel` veya doğrudan `StockWidget` (satır menüsü / komut paleti) üzerinden
açılır; yalnızca kullanıcı istediğinde istek atar ve sonucu 24 saat önbellekler.
"""

from __future__ import annotations

import sys
import threading
import tkinter as tk
import webbrowser
from functools import partial
from typing import Any

import sec_xray


def _swm() -> Any:
    mod = sys.modules.get("stock_widget")
    if mod is None:
        mod = sys.modules.get("__main__")
    return mod


def _open_sec_url(url: str) -> None:
    if isinstance(url, str) and url.startswith("https://www.sec.gov/"):
        webbrowser.open(url)


def open_sec_xray_panel(app: Any, symbol: str, parent: tk.Misc | None = None) -> tk.Toplevel:
    """Seçili sembol için SEC Röntgen penceresini açar."""
    sym = (symbol or "").strip().upper()
    existing = getattr(app, "_xray_dialog", None)
    if existing is not None and existing.winfo_exists():
        if getattr(app, "_xray_symbol", None) == sym:
            existing.deiconify()
            existing.lift()
            existing.focus_set()
            return existing
        existing.destroy()

    s = app.s
    mono = getattr(app, "mono", "Consolas")
    owner = parent if parent is not None else app.root
    dlg = tk.Toplevel(owner)
    app._xray_dialog = dlg
    app._xray_symbol = sym
    dlg.configure(bg=_swm().CARD)
    dlg.attributes("-topmost", True)
    dlg.title("SEC Röntgen · " + sym)
    dlg.resizable(False, False)
    try:
        dlg.iconbitmap(_swm().ICON_FILE)
    except tk.TclError:
        pass
    _swm().dark_title_bar(dlg)
    dlg.bind("<Escape>", lambda _ev: dlg.destroy())
    dlg.bind(
        "<Destroy>",
        lambda ev: setattr(app, "_xray_dialog", None) if ev.widget is dlg else None,
    )

    head = _swm().dialog_header(
        dlg,
        "SEC Röntgen",
        pad=s(16),
        subtitle="Resmi SEC EDGAR verisi · yalnızca açıldığında istenir, 24 saat önbelleklenir.",
        badge=sym,
    )

    rows: dict[str, Any] = {}
    edgar_url_box: dict[str, str] = {"url": ""}

    def _start_fetch(force: bool = False) -> None:
        for key in ("cash", "runway", "dilution", "s3", "ocf", "insider"):
            if key in rows:
                rows[key].config(text="…", fg=_swm().DIM)
        rows["status"].config(text="SEC EDGAR sorgulanıyor…", fg=_swm().DIM)
        for child in filings_box.winfo_children():
            child.destroy()

        def _worker() -> None:
            data = sec_xray.fetch_sec_xray(sym, force=force)
            try:
                dlg.after(0, partial(_fill, data))
            except (tk.TclError, RuntimeError):
                pass

        threading.Thread(target=_worker, daemon=True).start()

    _swm().modern_button(
        head,
        text="⟳",
        bg=_swm().BTN,
        fg=_swm().FG,
        font=("Segoe UI Symbol", 9),
        padx=s(7),
        pady=s(1),
        command=lambda: _start_fetch(force=True),
    ).pack(side="right", anchor="n")

    # Üst 3 KPI kartı: Nakit · Runway · 1Y Seyreltme
    kpi_row = tk.Frame(dlg, bg=_swm().CARD)
    kpi_row.pack(fill="x", padx=s(16), pady=(s(2), s(8)))
    for idx, (key, label) in enumerate(
        (
            ("cash", "NAKİT / BORÇ"),
            ("runway", "RUNWAY"),
            ("dilution", "1Y SEYRELTME"),
        )
    ):
        kpi_row.grid_columnconfigure(idx, weight=1, uniform="xray_kpi")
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
            font=("Segoe UI", 6, "bold"),
            anchor="w",
        ).pack(fill="x", padx=s(8), pady=(s(6), s(1)))
        val = tk.Label(
            card,
            text="yükleniyor…",
            bg=_swm().RAISED,
            fg=_swm().FG,
            font=(mono, 9, "bold"),
            anchor="w",
        )
        val.pack(fill="x", padx=s(8), pady=(0, s(7)))
        rows[key] = val

    # Orta sinyal kartı: S-3/424B · Aylık Nakit Akışı · Insider (90g)
    sig_card = _swm().modern_card(dlg)
    sig_card.pack(fill="x", padx=s(16), pady=(0, s(8)))
    for idx, (key, label) in enumerate(
        (
            ("s3", "S-3 / 424B (180g)"),
            ("ocf", "Aylık nakit akışı"),
            ("insider", "Insider (90g)"),
        )
    ):
        if idx > 0:
            tk.Frame(sig_card, bg=_swm().DIVIDER, height=1).pack(fill="x", padx=s(10))
        rf = tk.Frame(sig_card, bg=_swm().RAISED)
        rf.pack(fill="x", padx=s(10), pady=s(5))
        tk.Label(
            rf,
            text=label,
            bg=_swm().RAISED,
            fg=_swm().MUTED,
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(side="left")
        v = tk.Label(
            rf,
            text="…",
            bg=_swm().RAISED,
            fg=_swm().FG,
            font=(mono, 8, "bold"),
            anchor="e",
        )
        v.pack(side="right", padx=(s(12), 0))
        rows[key] = v

    # Alt kart: Son önemli SEC bildirimleri (tıklanabilir)
    filings_card = _swm().modern_card(dlg)
    filings_card.pack(fill="x", padx=s(16), pady=(0, s(8)))
    fhead = tk.Frame(filings_card, bg=_swm().RAISED)
    fhead.pack(fill="x", padx=s(10), pady=(s(6), s(3)))
    tk.Label(
        fhead,
        text="SON SEC BİLDİRİMLERİ",
        bg=_swm().RAISED,
        fg=_swm().DIM,
        font=("Segoe UI", 6, "bold"),
        anchor="w",
    ).pack(side="left")
    edgar_btn = _swm().modern_button(
        fhead,
        text="EDGAR'da aç ↗",
        bg=_swm().BTN,
        fg=_swm().ACCENT,
        font=("Segoe UI", 6, "bold"),
        padx=s(6),
        pady=s(1),
        command=lambda: _open_sec_url(edgar_url_box["url"]),
    )
    edgar_btn.pack(side="right")

    filings_box = tk.Frame(filings_card, bg=_swm().RAISED)
    filings_box.pack(fill="x", padx=s(10), pady=(0, s(7)))

    foot = tk.Label(
        dlg, text="", bg=_swm().CARD, fg=_swm().DIM, font=app.f_foot, anchor="w"
    )
    foot.pack(fill="x", padx=s(16), pady=(0, s(12)))
    rows["status"] = foot

    def _fill(data: dict[str, Any]) -> None:
        if not dlg.winfo_exists():
            return
        st = (data or {}).get("status")
        if st != "ok":
            for k in ("cash", "runway", "dilution", "s3", "ocf", "insider"):
                rows[k].config(text="—", fg=_swm().DIM)
            if st == "unsupported":
                msg = "SEC Röntgen yalnızca ABD borsasındaki şirketler için geçerlidir."
                col = _swm().MUTED
            elif st == "not_found":
                msg = "SEC EDGAR kaydı bulunamadı (ETF veya yabancı kod olabilir)."
                col = _swm().MUTED
            else:
                msg = "SEC EDGAR verisi alınamadı; biraz sonra yeniden dene."
                col = _swm().RED
            rows["status"].config(text=msg, fg=col)
            return

        edgar_url_box["url"] = str(data.get("edgar_url") or "")

        # 1. Nakit / Borç
        cash = data.get("cash")
        debt = data.get("debt")
        cash_s = _swm().compact_number(cash, "USD") if cash is not None else "—"
        debt_s = _swm().compact_number(debt, "USD") if debt is not None else "—"
        rows["cash"].config(
            text="%s / %s" % (cash_s, debt_s),
            fg=_swm().FG if cash is not None else _swm().DIM,
        )

        # 2. Runway
        if data.get("cash_positive"):
            rows["runway"].config(text="Nakit üretiyor", fg=_swm().GREEN)
        elif data.get("runway_months") is not None:
            rm = float(data["runway_months"])
            r_col = (
                _swm().RED if rm < 6.0 else (_swm().AMBER if rm < 15.0 else _swm().GREEN)
            )
            rows["runway"].config(text="%.1f ay" % rm, fg=r_col)
        else:
            rows["runway"].config(text="—", fg=_swm().DIM)

        # 3. 1Y Seyreltme
        dil = data.get("dilution_1y_pct")
        if dil is not None:
            d_col = (
                _swm().RED if dil > 10.0 else (_swm().AMBER if dil > 2.0 else _swm().GREEN)
            )
            rows["dilution"].config(text="%+.1f%%" % dil, fg=d_col)
        else:
            rows["dilution"].config(text="—", fg=_swm().DIM)

        # 4. S-3 / 424B (180g)
        d_cnt = int(data.get("dilution_count_180d") or 0)
        d_list = data.get("dilution_filings") or []
        if d_cnt > 0:
            last_f = d_list[0]
            rows["s3"].config(
                text="%d başvuru · %s (%s)" % (d_cnt, last_f["form"], last_f["date"]),
                fg=_swm().RED,
            )
        else:
            rows["s3"].config(text="Temiz (0)", fg=_swm().GREEN)

        # 5. Aylık nakit akışı
        mocf = data.get("monthly_ocf")
        if mocf is not None:
            sign = "+" if mocf >= 0 else "-"
            rows["ocf"].config(
                text="%s%s / ay" % (sign, _swm().compact_number(abs(mocf), "USD")),
                fg=_swm().GREEN if mocf >= 0 else _swm().RED,
            )
        else:
            rows["ocf"].config(text="—", fg=_swm().DIM)

        # 6. Insider (90g)
        f4 = int(data.get("form4_90d") or 0)
        r144 = int(data.get("rule144_90d") or 0)
        ins_col = _swm().AMBER if r144 > 0 else (_swm().FG if f4 > 0 else _swm().DIM)
        rows["insider"].config(
            text="%d Form 4 · %d Rule 144" % (f4, r144),
            fg=ins_col,
        )

        # 7. Son bildirim satırları (tıklanabilir)
        for child in filings_box.winfo_children():
            child.destroy()
        recents = data.get("recent_filings") or []
        if not recents:
            tk.Label(
                filings_box,
                text="Son 1 yılda özet bildirim yok.",
                bg=_swm().RAISED,
                fg=_swm().DIM,
                font=("Segoe UI", 7),
                anchor="w",
            ).pack(fill="x")
        else:
            for item in recents[:5]:
                frm = item.get("form", "")
                dt = item.get("date", "")
                url = item.get("url", "")
                is_warn = frm in sec_xray.DILUTION_FORMS
                line = tk.Frame(filings_box, bg=_swm().RAISED, cursor="hand2")
                line.pack(fill="x", pady=1)
                lbl_f = tk.Label(
                    line,
                    text=frm,
                    bg=_swm().RAISED,
                    fg=_swm().RED if is_warn else _swm().ACCENT,
                    font=(mono, 7, "bold"),
                    anchor="w",
                    width=8,
                    cursor="hand2",
                )
                lbl_f.pack(side="left")
                lbl_d = tk.Label(
                    line,
                    text=dt,
                    bg=_swm().RAISED,
                    fg=_swm().MUTED,
                    font=(mono, 7),
                    anchor="w",
                    cursor="hand2",
                )
                lbl_d.pack(side="left", padx=(s(6), 0))
                lbl_go = tk.Label(
                    line,
                    text="↗",
                    bg=_swm().RAISED,
                    fg=_swm().DIM,
                    font=("Segoe UI", 7),
                    anchor="e",
                    cursor="hand2",
                )
                lbl_go.pack(side="right")

                def _click(_e: tk.Event, u: str = url) -> None:
                    _open_sec_url(u)

                for w in (line, lbl_f, lbl_d, lbl_go):
                    w.bind("<Button-1>", _click)

        cname = data.get("company_name") or sym
        cdate = data.get("cash_date") or "—"
        rows["status"].config(
            text="%s · Bilanço: %s · SEC EDGAR" % (cname, cdate),
            fg=_swm().DIM,
        )

    dlg._xray_rows = rows  # type: ignore[attr-defined]
    dlg._xray_fill = _fill  # type: ignore[attr-defined]

    dlg.update_idletasks()
    w = max(s(390), dlg.winfo_reqwidth())
    h = max(s(340), dlg.winfo_reqheight())
    try:
        x = owner.winfo_rootx() + s(24)
        y = owner.winfo_rooty() + s(40)
    except tk.TclError:
        x, y = 120, 120
    dlg.geometry("%dx%d+%d+%d" % (w, h, x, y))

    _start_fetch(force=False)
    return dlg
