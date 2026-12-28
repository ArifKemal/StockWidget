"""Sağ tık diyalogları: sembol/grup/liste editörleri ve diyalog cephesi.

Büyük diyaloglar ayrı alt modüllere taşınmıştır (`dialogs_settings`,
`dialogs_portfolio`, `dialogs_alarms`, `dialogs_cashflow`,
`dialogs_allocation`, `dialogs_correlation`, `dialogs_palette`); bu modül
tüm giriş noktalarını geriye dönük uyumluluk için yeniden dışa aktarır.
"""

import ctypes
import logging
import queue
import sys
import threading
import time
import tkinter as tk
from functools import partial
from typing import Any
import ui_kit

from config_store import (
    MAX_SYMBOLS,
    clean_symbol,
    clean_symbol_groups,
    clean_watchlists,
)
from dialogs_alarms import open_alarm_editor  # noqa: F401
from dialogs_allocation import open_portfolio_allocation  # noqa: F401
from dialogs_cashflow import open_portfolio_cashflow_editor  # noqa: F401
from dialogs_catalysts import open_catalysts_dialog  # noqa: F401
from dialogs_correlation import open_correlation_matrix  # noqa: F401
from dialogs_palette import open_shortcuts_dialog, toggle_command_palette  # noqa: F401
from dialogs_portfolio import open_portfolio_editor  # noqa: F401
from dialogs_settings import _build_settings, open_settings_editor  # noqa: F401
from sw_types import QuoteDict

log = logging.getLogger("stockwidget")  # ana modülle aynı logger nesnesi

def _swm() -> Any:
    """Ana modül nesnesi — script modunda __main__ ile aynıdır."""
    mod = sys.modules.get("stock_widget")
    if mod is None:
        mod = sys.modules.get("__main__")
    return mod


def open_symbol_editor(self) -> tk.Toplevel:
    if self._editor is not None and self._editor.winfo_exists():
        self._editor.deiconify()
        self._editor.lift()
        self._editor.focus_set()
        return self._editor
    s = self.s
    dlg = tk.Toplevel(self.root)
    self._editor = dlg
    dlg.configure(bg=_swm().CARD)
    dlg.attributes("-topmost", True)
    dlg.title("Semboller")
    dlg.resizable(False, False)
    dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
    try:
        dlg.iconbitmap(_swm().ICON_FILE)
    except tk.TclError:
        pass
    _swm().dark_title_bar(dlg)

    _swm().dialog_header(
        dlg,
        "Takip listesi",
        pad=s(14),
        badge="%d/%d" % (len(self.cfg.get("symbols") or []), MAX_SYMBOLS),
    )
    listf = tk.Frame(dlg, bg=_swm().CARD)
    listf.pack(fill="both", expand=True, padx=s(14))

    status = tk.Label(
        dlg,
        text="Ticker yazıp Enter'a bas. BIST için .IS (örn. ASELS.IS).",
        bg=_swm().CARD,
        fg=_swm().DIM,
        font=self.f_foot,
        wraplength=s(250),
        justify="left",
        anchor="w",
    )
    status.pack(fill="x", padx=s(14), pady=(s(6), s(2)))

    entry_row = tk.Frame(dlg, bg=_swm().CARD)
    entry_row.pack(fill="x", padx=s(14), pady=(s(2), s(2)))
    entry = _swm().modern_entry(
        entry_row,
        bg=_swm().RAISED,
        fg=_swm().FG,
        insertbackground=_swm().FG,
        relief="flat",
        font=ui_kit.ui_font(10),
        highlightthickness=1,
        highlightbackground=_swm().ENTRY_BORDER,
        highlightcolor=_swm().ACCENT,
        width=10,
    )
    entry.pack(side="left", fill="x", expand=True, ipady=s(4), ipadx=s(6))

    def fit() -> None:
        dlg.update_idletasks()
        dlg.geometry("%dx%d" % (s(300), dlg.winfo_reqheight()))

    def rebuild_list() -> None:
        for w in listf.winfo_children():
            w.destroy()
        if not self.cfg["symbols"]:
            tk.Label(
                listf,
                text="(liste boş)",
                bg=_swm().CARD,
                fg=_swm().MUTED,
                font=self.f_foot,
            ).pack(anchor="w")
        for sym in list(self.cfg["symbols"]):
            r = tk.Frame(listf, bg=_swm().RAISED)
            r.pack(fill="x", pady=1)
            tk.Label(
                r,
                text=sym,
                bg=_swm().RAISED,
                fg=_swm().FG,
                font=self.f_sym,
                width=10,
                anchor="w",
            ).pack(side="left", padx=(s(8), 0), pady=s(4))
            del_btn = _swm().modern_button(
                r,
                text="✕",
                bg=_swm().RAISED,
                fg=_swm().DIM,
                bd=0,
                activebackground=_swm().RED_DIM,
                activeforeground=_swm().RED,
                font=ui_kit.ui_font(9),
                cursor="hand2",
                command=partial(do_remove, sym),
            )
            del_btn.pack(side="right", padx=s(2))

    def do_remove(sym: str) -> None:
        if sym in self.cfg["symbols"]:
            def _after_undo() -> None:
                if dlg.winfo_exists():
                    rebuild_list()
                    status.config(text="%s geri alındı." % sym, fg=_swm().GREEN)
                    fit()

            self.remove_symbol(sym, on_undo_extra=_after_undo)
            rebuild_list()
            status.config(text="%s kaldırıldı." % sym, fg=_swm().MUTED)
            fit()
            self.refresh_now()

    add_results: queue.Queue[tuple[int, str | None, QuoteDict | None, str | None]] = (
        queue.Queue()
    )
    add_seq = {"n": 0, "active": 0}

    def do_add(event: tk.Event | None = None) -> None:
        raw = entry.get()
        sym = clean_symbol(raw)
        if not sym:
            status.config(
                text="Geçerli bir ticker yaz (örn. AAPL, ASELS.IS).", fg=_swm().AMBER
            )
            return
        if sym in self.cfg["symbols"]:
            status.config(text="%s zaten listede." % sym, fg=_swm().AMBER)
            return
        if len(self.cfg["symbols"]) >= MAX_SYMBOLS:
            status.config(
                text="Liste dolu (en fazla %d sembol)." % MAX_SYMBOLS, fg=_swm().AMBER
            )
            return
            # Doğrulama ağ isteği ana thread'i dondurmasın: ayrı thread'de
            # çalışır. Sonuç, Tk'ye dokunmayan bir kuyruğa bırakılır; ana
            # thread `dlg.after` ile toplar (thread'den root.after çağırmak
            # "main thread is not in main loop" hatası verebiliyordu).
        add_btn.config(state="disabled")
        entry.config(state="disabled")
        status.config(text="%s doğrulanıyor…" % sym, fg=_swm().MUTED)
        # Zaman aşımından sonra geciken eski sonuç yeni isteğe karışmasın.
        add_seq["n"] += 1
        my_seq = add_seq["n"]
        add_seq["active"] = my_seq

        def worker() -> None:
            found, info, error = _swm().resolve_symbol(raw)
            add_results.put((my_seq, found, info, error))

        threading.Thread(target=worker, daemon=True).start()
        deadline = time.time() + 90

        def poll_add() -> None:
            if not dlg.winfo_exists():
                return
            if my_seq != add_seq["active"]:
                return  # yeni istek başladı; onun poll'u devraldı
            payload = None
            while True:
                try:
                    item = add_results.get_nowait()
                except queue.Empty:
                    break
                if item[0] == my_seq:
                    payload = item
                    break
            if payload is None:
                if time.time() > deadline:
                    add_btn.config(state="normal")
                    entry.config(state="normal")
                    status.config(text="Zaman aşımı. Tekrar dene.", fg=_swm().RED)
                    return
                dlg.after(120, poll_add)
                return
            _, found, info, error = payload
            add_btn.config(state="normal")
            entry.config(state="normal")
            if error == "network":
                status.config(
                    text="Bağlantı hatası. İnterneti kontrol edip tekrar dene.",
                    fg=_swm().RED,
                )
                return
            if error == "format":
                status.config(
                    text="Geçerli bir ticker yaz (örn. AAPL, ASELS.IS).",
                    fg=_swm().AMBER,
                )
                return
            if error or not found:
                status.config(
                    text="%s bulunamadı. BIST hissesiyse .IS ekle "
                    "(örn. ASELS.IS)." % sym,
                    fg=_swm().RED,
                )
                return
            if found in self.cfg["symbols"]:
                status.config(text="%s zaten listede." % found, fg=_swm().AMBER)
                return
            self.cfg["symbols"].append(found)
            _swm().save_config(self.cfg)
            if info:
                self.last[found] = info
            self.build_ui()
            self._restore_position()
            self.refresh_now()
            rebuild_list()
            entry.delete(0, "end")
            if found != sym:
                status.config(
                    text="%s eklendi (%s olarak bulundu)." % (sym, found),
                    fg=_swm().GREEN,
                )
            else:
                status.config(text="%s eklendi." % found, fg=_swm().GREEN)
            fit()

        poll_add()

    entry.bind("<Return>", do_add)
    add_btn = _swm().modern_button(
        entry_row,
        text="Ekle",
        bg=_swm().ACCENT,
        fg="#ffffff",
        bd=0,
        activebackground=_swm().ACCENT_HOVER,
        activeforeground="#ffffff",
        font=ui_kit.ui_font(9, "bold"),
        cursor="hand2",
        command=do_add,
    )
    add_btn.pack(side="left", padx=(s(6), 0), ipadx=s(10), ipady=s(4))
    _swm().modern_button(
        dlg,
        text="Kapat",
        bg=_swm().BTN,
        fg=_swm().FG,
        bd=0,
        activebackground=_swm().BTN_HOVER,
        activeforeground=_swm().FG,
        font=ui_kit.ui_font(9),
        cursor="hand2",
        command=dlg.destroy,
    ).pack(fill="x", padx=s(14), pady=(s(6), s(14)), ipady=s(3))

    sm = ctypes.windll.user32.GetSystemMetrics
    sw, sh = sm(0), sm(1)
    rebuild_list()
    fit()
    h = dlg.winfo_reqheight()
    w = s(300)
    dlg.geometry("%dx%d+%d+%d" % (w, h, sw // 2 - w // 2, sh // 2 - h // 2))
    entry.focus_set()
    return dlg


def open_group_editor(self) -> tk.Toplevel:
    dlg = getattr(self, "_groups_dlg", None)
    if dlg is not None and dlg.winfo_exists():
        dlg.deiconify()
        dlg.lift()
        dlg.focus_set()
        return dlg
    s = self.s
    dlg = tk.Toplevel(self.root)
    self._groups_dlg = dlg
    dlg.configure(bg=_swm().CARD)
    dlg.attributes("-topmost", True)
    dlg.title("Gruplar")
    dlg.resizable(False, False)
    dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
    try:
        dlg.iconbitmap(_swm().ICON_FILE)
    except tk.TclError:
        pass
    _swm().dark_title_bar(dlg)
    _swm().dialog_header(
        dlg,
        "Sembol grupları",
        pad=s(18),
        subtitle="Grup adı yaz; boş bırakılan sembol grupsuz kalır.",
    )
    holder = tk.Frame(dlg, bg=_swm().CARD)
    holder.pack(fill="both", expand=True, padx=s(18))
    cv = tk.Canvas(holder, bg=_swm().CARD, highlightthickness=0, bd=0, height=s(330))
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
    win = cv.create_window((0, 0), window=table, anchor="nw")
    cv.configure(yscrollcommand=vs.set)
    table.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
    cv.bind("<Configure>", lambda e: cv.itemconfigure(win, width=e.width))
    vs.pack(side="right", fill="y")
    entries = {}
    groups = self.cfg.get("symbol_groups") or {}
    for _idx, sym in enumerate(self.cfg.get("symbols") or []):
        row = tk.Frame(table, bg=_swm().CARD)
        row.pack(fill="x", pady=2)
        tk.Label(
            row,
            text=sym,
            bg=_swm().CARD,
            fg=_swm().FG,
            font=self.f_sym,
            width=10,
            anchor="w",
        ).pack(side="left")
        e = _swm().modern_entry(
            row,
            bg=_swm().RAISED,
            fg=_swm().FG,
            insertbackground=_swm().FG,
            relief="flat",
            font=ui_kit.ui_font(9),
            highlightthickness=1,
            highlightbackground=_swm().ENTRY_BORDER,
            highlightcolor=_swm().ACCENT,
        )
        if groups.get(sym):
            e.insert(0, groups[sym])
        e.pack(side="left", fill="x", expand=True, ipady=s(3), padx=(s(6), 0))
        entries[sym] = e
    dlg.update_idletasks()
    cv.configure(height=min(s(330), table.winfo_reqheight() + s(4)))
    status = tk.Label(
        dlg, text="", bg=_swm().CARD, fg=_swm().DIM, font=self.f_foot, anchor="w"
    )
    status.pack(fill="x", padx=s(18), pady=(s(6), 0))

    def save(event: tk.Event | None = None) -> None:
        out = {}
        for sym, entry in entries.items():
            name = (entry.get() or "").strip()
            if name:
                out[sym] = name[:24]
        self.cfg["symbol_groups"] = clean_symbol_groups(out)
        names = set(self.cfg["symbol_groups"].values())
        if self.cfg.get("group_filter") not in names:
            self.cfg["group_filter"] = ""
            self.group_var.set("")
        _swm().save_config(self.cfg)
        self._refresh_group_menu()
        self.build_ui()
        self._restore_position()
        status.config(text="Kaydedildi · %d grup" % len(names), fg=_swm().GREEN)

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
        lambda e: (setattr(self, "_groups_dlg", None) if e.widget is dlg else None),
    )
    dlg.update_idletasks()
    w = s(360)
    h = min(s(560), dlg.winfo_reqheight())
    sm = ctypes.windll.user32.GetSystemMetrics
    dlg.geometry("%dx%d+%d+%d" % (w, h, sm(0) // 2 - w // 2, sm(1) // 2 - h // 2))
    return dlg


def save_watchlist_dialog(self) -> None:
    """Geçerli sembolleri isimli liste olarak kaydeden küçük diyalog."""
    if not (self.cfg.get("symbols") or []):
        return
    s = self.s
    dlg = tk.Toplevel(self.root)
    dlg.configure(bg=_swm().CARD)
    dlg.attributes("-topmost", True)
    dlg.title("Liste kaydet")
    dlg.resizable(False, False)
    try:
        dlg.iconbitmap(_swm().ICON_FILE)
    except tk.TclError:
        pass
    _swm().dark_title_bar(dlg)
    _swm().dialog_header(
        dlg,
        "Liste kaydet",
        pad=s(14),
        subtitle="Mevcut takip listesini profil olarak sakla.",
    )
    tk.Label(
        dlg, text="Liste adı", bg=_swm().CARD, fg=_swm().MUTED, font=self.f_foot
    ).pack(anchor="w", padx=s(14), pady=(s(2), s(3)))
    entry = _swm().modern_entry(
        dlg,
        width=20,
        bg=_swm().RAISED,
        fg=_swm().FG,
        insertbackground=_swm().FG,
        relief="flat",
        font=(self.mono, 10),
        highlightthickness=1,
        highlightbackground=_swm().ENTRY_BORDER,
        highlightcolor=_swm().ACCENT,
    )
    entry.pack(padx=s(14), ipady=s(3))
    entry.focus_set()
    status = tk.Label(dlg, text="", bg=_swm().CARD, fg=_swm().RED, font=self.f_foot)
    status.pack(anchor="w", padx=s(14), pady=(s(3), 0))

    def save(event: tk.Event | None = None) -> Any:
        name = entry.get().strip()
        if not name or len(name) > 24 or any(ord(ch) < 32 for ch in name):
            status.config(text="1-24 karakter; kontrol karakteri olamaz.")
            return "break"
        lists = dict(self.cfg.get("watchlists") or {})
        if name not in lists and len(lists) >= 10:
            status.config(text="En fazla 10 liste.")
            return "break"
        lists[name] = list(self.cfg.get("symbols") or [])
        self.cfg["watchlists"] = clean_watchlists(lists)
        _swm().save_config(self.cfg)
        self._refresh_watchlist_menu()
        dlg.destroy()
        return "break"

    entry.bind("<Return>", save)
    entry.bind("<Escape>", lambda e: dlg.destroy())
    _swm().modern_button(
        dlg,
        text="Kaydet",
        bg=_swm().ACCENT,
        fg="#ffffff",
        bd=0,
        activebackground=_swm().ACCENT_HOVER,
        activeforeground="#ffffff",
        font=ui_kit.ui_font(9, "bold"),
        cursor="hand2",
        command=save,
    ).pack(pady=s(10), ipadx=s(20), ipady=s(3))
    dlg.update_idletasks()
    x = self.root.winfo_rootx() + self.W // 2 - dlg.winfo_reqwidth() // 2
    y = self.root.winfo_rooty() + s(80)
    dlg.geometry("+%d+%d" % (max(0, x), max(0, y)))
