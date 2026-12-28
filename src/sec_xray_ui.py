"""SEC EDGAR '5 Saniyelik Röntgen' penceresi.

`DetailPanel` veya doğrudan `StockWidget` (satır menüsü / komut paleti) üzerinden
açılır; yalnızca kullanıcı istediğinde istek atar ve sonucu 24 saat önbellekler.
"""

from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
from typing import Any
import webbrowser

import sec_xray
import ui_kit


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

    sw = _swm()
    t = sw.THEME
    s = app.s
    mono = getattr(app, "mono", "Consolas")
    owner = parent if parent is not None else app.root
    dlg = tk.Toplevel(owner)
    app._xray_dialog = dlg
    app._xray_symbol = sym
    dlg.configure(bg=t.card)
    dlg.attributes("-topmost", True)
    dlg.title("SEC Röntgen · " + sym)
    dlg.resizable(False, False)
    try:
        dlg.iconbitmap(sw.ICON_FILE)
    except tk.TclError:
        pass
    ui_kit.dark_title_bar(dlg)
    dlg.bind("<Escape>", lambda _ev: dlg.destroy())
    rows: dict[str, Any] = {}
    res_q: queue.Queue[tuple[int, dict[str, Any]]] = queue.Queue()
    state_box: dict[str, Any] = {
        "url": "",
        "data": None,
        "req_gen": 0,
        "waiting": False,
        "poll_id": None,
        "closed": False,
    }

    def _on_destroy(ev: tk.Event) -> None:
        if ev.widget is not dlg:
            return
        state_box["closed"] = True
        state_box["waiting"] = False
        state_box["req_gen"] += 1
        pid = state_box.get("poll_id")
        if pid is not None:
            state_box["poll_id"] = None
            try:
                dlg.after_cancel(pid)
            except tk.TclError:
                pass
        app._xray_dialog = None

    dlg.bind("<Destroy>", _on_destroy)

    head = ui_kit.dialog_header(
        dlg,
        "SEC Röntgen",
        pad=s(16),
        subtitle="Resmi SEC EDGAR verisi · yalnızca açıldığında istenir, 24 saat önbelleklenir.",
        badge=sym,
    )

    def _copy_summary() -> None:
        data = state_box.get("data")
        summary = sec_xray.format_xray_summary(data) if isinstance(data, dict) else ""
        if not summary:
            return
        try:
            dlg.clipboard_clear()
            dlg.clipboard_append(summary)
            rows["status"].config(text="Özet panoya kopyalandı.", fg=t.green)
        except tk.TclError:
            pass

    quote_info = (getattr(app, "last", None) or {}).get(sym) or {}
    instrument_type = str(quote_info.get("instrument_type") or "")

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
            _fill(latest, gen=cur_gen)
        if not state_box.get("closed") and dlg.winfo_exists() and state_box.get("waiting"):
            try:
                state_box["poll_id"] = dlg.after(30, _poll_queue)
            except tk.TclError:
                state_box["poll_id"] = None

    def _start_fetch(force: bool = False) -> None:
        if state_box.get("closed") or not dlg.winfo_exists():
            return
        state_box["req_gen"] = int(state_box["req_gen"]) + 1
        my_gen = int(state_box["req_gen"])
        state_box["waiting"] = True
        state_box["data"] = None
        for key in ("cash", "runway", "dilution", "s3", "c8k", "ocf", "insider", "trend_cash", "trend_shares"):
            if key in rows:
                rows[key].config(text="…", fg=t.dim)
        warn_card.pack_forget()
        rows["status"].config(text="SEC EDGAR sorgulanıyor…", fg=t.dim)
        for child in filings_box.winfo_children():
            child.destroy()

        def _worker() -> None:
            try:
                data = sec_xray.fetch_sec_xray(
                    sym, force=force, instrument_type=instrument_type
                )
            except Exception as exc:
                data = {"status": "error", "symbol": sym, "message": str(exc)}
            res_q.put((my_gen, data))

        threading.Thread(target=_worker, daemon=True).start()
        if state_box.get("poll_id") is None:
            try:
                state_box["poll_id"] = dlg.after(20, _poll_queue)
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
        command=lambda: _start_fetch(force=True),
    ).pack(side="right", anchor="n")

    ui_kit.modern_button(
        head,
        text="Kopyala",
        bg=t.btn,
        fg=t.muted,
        font=ui_kit.ui_font(7, "bold"),
        padx=s(7),
        pady=s(2),
        command=_copy_summary,
    ).pack(side="right", anchor="n", padx=(0, s(4)))

    # ETF / ETN / XBRL'siz ihraççı uyarı bandı (yalnızca gerektiğinde görünür)
    warn_card = tk.Frame(
        dlg, bg=t.raised, highlightbackground=t.amber, highlightthickness=1
    )
    warn_lbl = tk.Label(
        warn_card,
        text="",
        bg=t.raised,
        fg=t.amber,
        font=ui_kit.ui_font(7),
        anchor="w",
        justify="left",
        wraplength=s(430),
    )
    warn_lbl.pack(fill="x", padx=s(8), pady=s(5))
    rows["warning"] = warn_lbl

    # Üst 3 KPI kartı: Nakit · Runway · 1Y Seyreltme
    kpi_row = tk.Frame(dlg, bg=t.card)
    kpi_row.pack(fill="x", padx=s(16), pady=(s(2), s(8)))
    for idx, (key, label) in enumerate(
        (
            ("cash", "NAKİT / BORÇ"),
            ("runway", "RUNWAY"),
            ("dilution", "1Y SEYRELTME"),
        )
    ):
        kpi_row.grid_columnconfigure(idx, weight=1, uniform="xray_kpi")
        card = ui_kit.modern_card(kpi_row)
        card.grid(
            row=0,
            column=idx,
            sticky="nsew",
            padx=(0 if idx == 0 else s(4), 0 if idx == 2 else s(4)),
        )
        tk.Label(
            card,
            text=label,
            bg=t.raised,
            fg=t.dim,
            font=ui_kit.ui_font(6, "bold"),
            anchor="w",
        ).pack(fill="x", padx=s(8), pady=(s(6), s(1)))
        val = tk.Label(
            card,
            text="yükleniyor…",
            bg=t.raised,
            fg=t.fg,
            font=(mono, 9, "bold"),
            anchor="w",
        )
        val.pack(fill="x", padx=s(8), pady=(0, s(7)))
        rows[key] = val

    # Orta sinyal kartı: S-3/424B · Kritik 8-K · Aylık Nakit Akışı · Insider (90g)
    sig_card = ui_kit.modern_card(dlg)
    sig_card.pack(fill="x", padx=s(16), pady=(0, s(8)))
    for idx, (key, label) in enumerate(
        (
            ("s3", "S-3 / 424B (180g)"),
            ("c8k", "Kritik 8-K (90g)"),
            ("ocf", "Aylık nakit akışı"),
            ("insider", "Insider (90g)"),
        )
    ):
        if idx > 0:
            tk.Frame(sig_card, bg=t.divider, height=1).pack(fill="x", padx=s(10))
        rf = tk.Frame(sig_card, bg=t.raised)
        rf.pack(fill="x", padx=s(10), pady=s(4))
        tk.Label(
            rf,
            text=label,
            bg=t.raised,
            fg=t.muted,
            font=ui_kit.ui_font(8),
            anchor="w",
        ).pack(side="left")
        v = tk.Label(
            rf,
            text="…",
            bg=t.raised,
            fg=t.fg,
            font=(mono, 8, "bold"),
            anchor="e",
        )
        v.pack(side="right", padx=(s(12), 0))
        rows[key] = v

    # 4 Çeyrek Trend kartı: Nakit & Hisse adedi yönü
    trend_card = ui_kit.modern_card(dlg)
    trend_card.pack(fill="x", padx=s(16), pady=(0, s(8)))
    tk.Label(
        trend_card,
        text="SON 4 ÇEYREK TRENDİ",
        bg=t.raised,
        fg=t.dim,
        font=ui_kit.ui_font(6, "bold"),
        anchor="w",
    ).pack(fill="x", padx=s(10), pady=(s(6), s(2)))
    for key, label in (("trend_cash", "Nakit"), ("trend_shares", "Hisse")):
        tf = tk.Frame(trend_card, bg=t.raised)
        tf.pack(fill="x", padx=s(10), pady=(0, s(4)))
        tk.Label(
            tf,
            text=label,
            bg=t.raised,
            fg=t.muted,
            font=ui_kit.ui_font(7),
            width=6,
            anchor="w",
        ).pack(side="left")
        tv = tk.Label(
            tf,
            text="…",
            bg=t.raised,
            fg=t.dim,
            font=(mono, 7, "bold"),
            anchor="e",
        )
        tv.pack(side="right")
        rows[key] = tv

    # Alt kart: Son önemli SEC bildirimleri (tıklanabilir)
    filings_card = ui_kit.modern_card(dlg)
    filings_card.pack(fill="x", padx=s(16), pady=(0, s(8)))
    fhead = tk.Frame(filings_card, bg=t.raised)
    fhead.pack(fill="x", padx=s(10), pady=(s(6), s(3)))
    tk.Label(
        fhead,
        text="SON SEC BİLDİRİMLERİ",
        bg=t.raised,
        fg=t.dim,
        font=ui_kit.ui_font(6, "bold"),
        anchor="w",
    ).pack(side="left")
    edgar_btn = ui_kit.modern_button(
        fhead,
        text="EDGAR'da aç ↗",
        bg=t.btn,
        fg=t.accent,
        font=ui_kit.ui_font(6, "bold"),
        padx=s(6),
        pady=s(1),
        command=lambda: _open_sec_url(str(state_box["url"])),
    )
    edgar_btn.pack(side="right")

    filings_box = tk.Frame(filings_card, bg=t.raised)
    filings_box.pack(fill="x", padx=s(10), pady=(0, s(7)))

    foot = tk.Label(
        dlg,
        text="",
        bg=t.card,
        fg=t.dim,
        font=app.f_foot,
        anchor="w",
        justify="left",
        wraplength=s(450),
    )
    foot.pack(fill="x", padx=s(16), pady=(0, s(12)))
    rows["status"] = foot

    def _fit_dialog(reposition: bool = False) -> None:
        if not dlg.winfo_exists():
            return
        dlg.update_idletasks()
        scr_w = max(s(640), dlg.winfo_screenwidth())
        scr_h = max(s(480), dlg.winfo_screenheight())
        w = min(max(s(420), dlg.winfo_reqwidth()), scr_w - s(32))
        h = min(max(s(360), dlg.winfo_reqheight()), scr_h - s(64))
        if reposition:
            try:
                x = owner.winfo_rootx() + s(24)
                y = owner.winfo_rooty() + s(40)
            except tk.TclError:
                x, y = 120, 120
        else:
            try:
                x = dlg.winfo_x()
                y = dlg.winfo_y()
            except tk.TclError:
                x, y = 120, 120
        x = max(s(8), min(x, scr_w - w - s(8)))
        y = max(s(8), min(y, scr_h - h - s(40)))
        dlg.geometry("%dx%d+%d+%d" % (w, h, x, y))

    _WARN_TEXTS = {
        "etf_etn": "⚠ ETF / ETN kaydı algılandı: SEC seyreltme ve 424B sayıları hisse değil fon/ihraççı bildirimlerini yansıtabilir.",
        "etn_issuer": "⚠ Bu kod çoklu ETN ihraç eden bir banka CIK'ine eşleşiyor; 424B ve hisse verileri ana ihraççıya aittir.",
        "no_xbrl": "⚠ XBRL bilanço verisi bulunamadı (özel şirket, Form D veya yabancı ihraççı olabilir).",
    }

    def _fill(data: dict[str, Any], gen: int | None = None) -> None:
        if state_box.get("closed") or not dlg.winfo_exists():
            return
        if gen is not None and gen != int(state_box["req_gen"]):
            return
        st = (data or {}).get("status")
        if st != "ok":
            warn_card.pack_forget()
            for k in ("cash", "runway", "dilution", "s3", "c8k", "ocf", "insider", "trend_cash", "trend_shares"):
                rows[k].config(text="—", fg=t.dim)
            if st == "unsupported":
                msg = "SEC Röntgen yalnızca ABD borsasındaki şirketler için geçerlidir."
                col = t.muted
            elif st == "not_found":
                msg = "SEC EDGAR kaydı bulunamadı (ETF veya yabancı kod olabilir)."
                col = t.muted
            else:
                msg = "SEC EDGAR verisi alınamadı; biraz sonra yeniden dene."
                col = t.red
            rows["status"].config(text=msg, fg=col)
            _fit_dialog(reposition=False)
            return

        state_box["url"] = str(data.get("edgar_url") or "")
        state_box["data"] = data

        warn_code = str(data.get("non_operating_warning") or "")
        if not warn_code and instrument_type.upper() in ("ETF", "MUTUALFUND", "INDEX"):
            warn_code = "etf_etn"
        if warn_code in _WARN_TEXTS:
            warn_lbl.config(text=_WARN_TEXTS[warn_code])
            if not warn_card.winfo_ismapped():
                warn_card.pack(fill="x", padx=s(16), pady=(0, s(8)), before=kpi_row)
        else:
            warn_card.pack_forget()

        # 1. Nakit / Borç
        cash = data.get("cash")
        debt = data.get("debt")
        cash_s = sw.compact_number(cash, "USD") if cash is not None else "—"
        debt_s = sw.compact_number(debt, "USD") if debt is not None else "—"
        rows["cash"].config(
            text="%s / %s" % (cash_s, debt_s),
            fg=t.fg if cash is not None else t.dim,
        )

        # 2. Runway
        if data.get("cash_positive"):
            rows["runway"].config(text="Nakit üretiyor", fg=t.green)
        elif data.get("runway_months") is not None:
            rm = float(data["runway_months"])
            r_col = t.red if rm < 6.0 else (t.amber if rm < 15.0 else t.green)
            rows["runway"].config(text="%.1f ay" % rm, fg=r_col)
        else:
            rows["runway"].config(text="—", fg=t.dim)

        is_non_op = warn_code in _WARN_TEXTS

        # 3. 1Y Seyreltme
        dil = data.get("dilution_1y_pct")
        if dil is not None:
            d_col = (
                t.dim
                if is_non_op
                else (t.red if dil > 10.0 else (t.amber if dil > 2.0 else t.green))
            )
            rows["dilution"].config(text="%+.1f%%" % dil, fg=d_col)
        else:
            rows["dilution"].config(text="—", fg=t.dim)

        # 4. S-3 / 424B (180g)
        d_cnt = int(data.get("dilution_count_180d") or 0)
        d_list = data.get("dilution_filings") or []
        if d_cnt > 0:
            last_f = d_list[0]
            if is_non_op:
                rows["s3"].config(
                    text="%d başvuru (ihraççı) · %s" % (d_cnt, last_f["form"]),
                    fg=t.dim,
                )
            else:
                rows["s3"].config(
                    text="%d başvuru · %s (%s)" % (d_cnt, last_f["form"], last_f["date"]),
                    fg=t.red,
                )
        else:
            rows["s3"].config(text="Temiz (0)", fg=t.dim if is_non_op else t.green)

        # 5. Kritik 8-K (90g)
        c8k_cnt = int(data.get("critical_8k_count_90d") or 0)
        c8k_list = data.get("critical_8k_90d") or []
        if c8k_cnt > 0 and c8k_list:
            top8 = c8k_list[0]
            lbl8 = top8.get("items_label") or top8.get("form", "8-K")
            rows["c8k"].config(
                text="%d kayıt · %s" % (c8k_cnt, lbl8),
                fg=t.dim if is_non_op else t.red,
            )
        else:
            rows["c8k"].config(text="Temiz (0)", fg=t.dim if is_non_op else t.green)

        # 6. Aylık nakit akışı
        mocf = data.get("monthly_ocf")
        if mocf is not None:
            sign = "+" if mocf >= 0 else "-"
            rows["ocf"].config(
                text="%s%s / ay" % (sign, sw.compact_number(abs(mocf), "USD")),
                fg=t.green if mocf >= 0 else t.red,
            )
        else:
            rows["ocf"].config(text="—", fg=t.dim)

        # 7. Insider (90g) + Form 4 açık piyasa net alım/satım özeti
        f4 = int(data.get("form4_90d") or 0)
        r144 = int(data.get("rule144_90d") or 0)
        buy_usd = float(data.get("insider_buy_usd_90d") or 0.0)
        sell_usd = float(data.get("insider_sell_usd_90d") or 0.0)
        if buy_usd > 0 or sell_usd > 0:
            net_parts = []
            if buy_usd > 0:
                net_parts.append("+%s" % sec_xray._compact_num(buy_usd))
            if sell_usd > 0:
                net_parts.append("-%s" % sec_xray._compact_num(sell_usd))
            ins_txt = "%d Form 4 (%s) · %d R144" % (f4, " / ".join(net_parts), r144)
            if buy_usd > 0 and buy_usd >= sell_usd and r144 == 0:
                ins_col = t.green
            elif sell_usd > buy_usd and buy_usd == 0:
                ins_col = t.red
            else:
                ins_col = t.amber
        else:
            ins_txt = "%d Form 4 · %d Rule 144" % (f4, r144)
            ins_col = t.amber if r144 > 0 else (t.fg if f4 > 0 else t.dim)
        rows["insider"].config(text=ins_txt, fg=ins_col)

        # 8. Son 4 Çeyrek Trendi
        ch = data.get("cash_history") or []
        if len(ch) >= 2:
            c_txt = " → ".join(sw.compact_number(p["value"], "USD") for p in ch)
            first_c, last_c = float(ch[0]["value"]), float(ch[-1]["value"])
            c_col = (
                t.green if last_c >= first_c
                else (t.red if first_c > 0 and last_c < first_c * 0.8 else t.amber)
            )
            rows["trend_cash"].config(text=c_txt, fg=c_col)
        else:
            rows["trend_cash"].config(text="Yeterli veri yok", fg=t.dim)

        sh = data.get("shares_history") or []
        if len(sh) >= 2:
            s_txt = " → ".join(sec_xray._compact_num(p["value"], prefix="") for p in sh)
            first_s, last_s = float(sh[0]["value"]), float(sh[-1]["value"])
            s_col = (
                t.green if last_s <= first_s * 1.01
                else (t.red if first_s > 0 and last_s > first_s * 1.1 else t.amber)
            )
            rows["trend_shares"].config(text=s_txt, fg=s_col)
        else:
            rows["trend_shares"].config(text="Yeterli veri yok", fg=t.dim)

        # 9. Son bildirim satırları (tıklanabilir)
        for child in filings_box.winfo_children():
            child.destroy()
        recents = data.get("recent_filings") or []
        if not recents:
            tk.Label(
                filings_box,
                text="Son 1 yılda özet bildirim yok.",
                bg=t.raised,
                fg=t.dim,
                font=ui_kit.ui_font(7),
                anchor="w",
            ).pack(fill="x")
        else:
            for item in recents[:5]:
                frm = item.get("form", "")
                dt = item.get("date", "")
                url = item.get("url", "")
                items_lbl = item.get("items_label", "")
                is_warn = frm in sec_xray.DILUTION_FORMS or bool(item.get("critical"))
                line = tk.Frame(filings_box, bg=t.raised, cursor="hand2")
                line.pack(fill="x", pady=1)
                lbl_f = tk.Label(
                    line,
                    text=frm,
                    bg=t.raised,
                    fg=t.red if is_warn else t.accent,
                    font=(mono, 7, "bold"),
                    anchor="w",
                    width=8,
                    cursor="hand2",
                )
                lbl_f.pack(side="left")
                lbl_d = tk.Label(
                    line,
                    text=dt,
                    bg=t.raised,
                    fg=t.muted,
                    font=(mono, 7),
                    anchor="w",
                    cursor="hand2",
                )
                lbl_d.pack(side="left", padx=(s(6), 0))
                widgets: list[tk.Widget] = [line, lbl_f, lbl_d]
                if items_lbl:
                    lbl_i = tk.Label(
                        line,
                        text=items_lbl,
                        bg=t.raised,
                        fg=t.amber if item.get("critical") else t.dim,
                        font=ui_kit.ui_font(7),
                        anchor="w",
                        cursor="hand2",
                    )
                    lbl_i.pack(side="left", padx=(s(6), 0))
                    widgets.append(lbl_i)
                lbl_go = tk.Label(
                    line,
                    text="↗",
                    bg=t.raised,
                    fg=t.dim,
                    font=ui_kit.ui_font(7),
                    anchor="e",
                    cursor="hand2",
                )
                lbl_go.pack(side="right")
                widgets.append(lbl_go)

                def _click(_e: tk.Event, u: str = url) -> None:
                    _open_sec_url(u)

                for w in widgets:
                    w.bind("<Button-1>", _click)

        cname = data.get("company_name") or sym
        cdate = data.get("cash_date") or "—"
        rows["status"].config(
            text="%s · Bilanço: %s · SEC EDGAR" % (cname, cdate),
            fg=t.dim,
        )
        _fit_dialog(reposition=False)

    dlg._xray_rows = rows  # type: ignore[attr-defined]
    dlg._xray_fill = _fill  # type: ignore[attr-defined]
    dlg._xray_start_fetch = _start_fetch  # type: ignore[attr-defined]
    dlg._xray_poll = _poll_queue  # type: ignore[attr-defined]
    dlg._xray_state = state_box  # type: ignore[attr-defined]
    dlg._xray_queue = res_q  # type: ignore[attr-defined]

    _fit_dialog(reposition=True)

    _start_fetch(force=False)
    return dlg
