"""Uygulama içi SHA-256 doğrulamalı tek tıkla güncelleme penceresi.

`StockWidget.open_update_dialog` olarak ana sınıfa bağlanır. Tema renklerini
doğrudan tipli `Theme` nesnesinden (`sw.THEME`) okur.
"""
from __future__ import annotations

import ctypes
from functools import partial
import sys
import threading
import tkinter as tk
from typing import Any

import ui_kit
import updater as _updater


def _swm() -> Any:
    return sys.modules["stock_widget"]


def open_update_dialog(
    self: Any, info: dict[str, Any] | None = None
) -> tk.Toplevel | None:
    """Yeni sürüm için SHA-256 doğrulamalı tek tıkla güncelleme penceresi."""
    sw = _swm()
    t = sw.THEME
    data = info if isinstance(info, dict) else getattr(self, "_available_update", None)
    if not isinstance(data, dict) or not data.get("version"):
        self._open_available_update(data)
        return None
    existing = getattr(self, "_update_dlg", None)
    if existing is not None and existing.winfo_exists():
        existing.deiconify()
        existing.lift()
        existing.focus_set()
        return existing

    ver = str(data["version"]).strip()
    mode = _updater.detect_install_mode()
    s = self.s
    dlg = tk.Toplevel(self.root)
    self._update_dlg = dlg
    dlg.configure(bg=t.card)
    dlg.attributes("-topmost", True)
    dlg.title("Güncelleme · v%s" % ver)
    dlg.resizable(False, False)
    try:
        dlg.iconbitmap(sw.ICON_FILE)
    except tk.TclError:
        pass
    ui_kit.dark_title_bar(dlg)
    dlg.bind("<Escape>", lambda _ev: dlg.destroy())
    dlg.bind(
        "<Destroy>",
        lambda ev: setattr(self, "_update_dlg", None) if ev.widget is dlg else None,
    )

    ui_kit.dialog_header(
        dlg,
        "Yeni sürüm hazır",
        pad=s(16),
        subtitle="Mevcut sürüm: v%s → Yeni sürüm: v%s" % (sw.APP_VERSION, ver),
        badge="v%s" % ver,
    )

    card = ui_kit.modern_card(dlg)
    card.pack(fill="x", padx=s(16), pady=(0, s(10)))
    if mode == "setup":
        mode_note = (
            "Kurulum paketi indirilecek, SHA-256 ile doğrulanacak ve "
            "uygulama kapatılıp sessizce güncellenecektir."
        )
    elif mode == "onefile":
        mode_note = (
            "Yeni tek dosya StockWidget.exe indirilecek, SHA-256 ile "
            "doğrulanacak, mevcut dosyanın yerine yazılıp yeniden başlatılacaktır."
        )
    elif mode == "scoop":
        mode_note = (
            "Scoop kurulumu algılandı. Terminalden 'scoop update stockwidget' "
            "komutuyla güncelleyebilir ya da GitHub sayfasını açabilirsin."
        )
    else:
        mode_note = (
            "Kaynak koddan çalıştırılıyor; yerinde exe güncellemesi yerine "
            "GitHub Releases sayfasını açabilirsin."
        )

    tk.Label(
        card,
        text=mode_note,
        bg=t.raised,
        fg=t.muted,
        font=ui_kit.ui_font(8),
        justify="left",
        wraplength=s(320),
        anchor="w",
    ).pack(fill="x", padx=s(10), pady=(s(8), s(6)))

    bar_w = s(320)
    bar_h = s(6)
    pbar = tk.Canvas(
        card, width=bar_w, height=bar_h, bg=t.raised, highlightthickness=0, bd=0
    )
    pbar.pack(fill="x", padx=s(10), pady=(0, s(4)))
    ui_kit.round_rect(pbar, 0, 0, bar_w, bar_h, s(3), fill=t.track)

    status_lbl = tk.Label(
        card,
        text="Hazır · SHA-256 doğrulaması zorunludur.",
        bg=t.raised,
        fg=t.dim,
        font=ui_kit.ui_font(7),
        anchor="w",
    )
    status_lbl.pack(fill="x", padx=s(10), pady=(0, s(8)))

    btn_row = tk.Frame(dlg, bg=t.card)
    btn_row.pack(fill="x", padx=s(16), pady=(0, s(14)))
    can_auto = mode in ("setup", "onefile")
    busy = {"on": False}

    def set_progress(frac: float, text: str, fg_col: str | None = None) -> None:
        if not dlg.winfo_exists():
            return
        pbar.delete("fill")
        fw = max(0.0, min(1.0, frac)) * bar_w
        if fw >= s(4):
            ui_kit.round_rect(pbar, 0, 0, fw, bar_h, s(3), fill=t.accent, tags=("fill",))
        status_lbl.config(text=text, fg=fg_col or t.muted)

    def start_download() -> None:
        if busy["on"] or not can_auto:
            return
        busy["on"] = True
        install_btn.config(state="disabled", text="İndiriliyor…")
        set_progress(0.05, "SHA256SUMS.txt alınıyor ve indirme başlıyor…")

        def _progress(done: int, total: int) -> None:
            if total > 0:
                frac = done / float(total)
                mb_d = done / 1048576.0
                mb_t = total / 1048576.0
                txt = "İndiriliyor… %.1f / %.1f MB (%%%d)" % (
                    mb_d, mb_t, int(round(frac * 100))
                )
            else:
                frac = 0.5
                txt = "İndiriliyor… %.1f MB" % (done / 1048576.0)
            try:
                self.root.after(0, partial(set_progress, frac, txt))
            except (tk.TclError, RuntimeError):
                pass

        def _worker() -> None:
            try:
                path = _updater.download_verified_release(
                    ver, mode, progress_cb=_progress
                )
            except Exception as exc:
                err = str(exc)

                def _fail() -> None:
                    busy["on"] = False
                    if dlg.winfo_exists():
                        install_btn.config(state="normal", text="Tekrar dene")
                        set_progress(0.0, "Hata: %s" % err, t.red)

                try:
                    self.root.after(0, _fail)
                except (tk.TclError, RuntimeError):
                    pass
                return

            def _apply() -> None:
                set_progress(1.0, "SHA-256 doğrulandı. Güncelleme başlatılıyor…", t.green)
                try:
                    if mode == "setup":
                        _updater.launch_installer_update(path)
                    else:
                        _updater.launch_onefile_replace(path)
                except Exception as exc:
                    busy["on"] = False
                    if dlg.winfo_exists():
                        install_btn.config(state="normal", text="Tekrar dene")
                        set_progress(0.0, "Başlatılamadı: %s" % exc, t.red)
                    return
                self.root.after(250, self.exit_app)

            try:
                self.root.after(0, _apply)
            except (tk.TclError, RuntimeError):
                pass

        threading.Thread(target=_worker, daemon=True).start()

    install_btn = ui_kit.modern_button(
        btn_row,
        text="İndir ve Güncelle",
        bg=t.accent if can_auto else t.btn,
        fg="#ffffff" if can_auto else t.dim,
        font=ui_kit.ui_font(8, "bold"),
        padx=s(12),
        pady=s(4),
        state="normal" if can_auto else "disabled",
        command=start_download,
    )
    install_btn.pack(side="left")

    ui_kit.modern_button(
        btn_row,
        text="GitHub'da aç",
        bg=t.btn,
        fg=t.fg,
        font=ui_kit.ui_font(8),
        padx=s(10),
        pady=s(4),
        command=lambda: self._open_available_update(data),
    ).pack(side="left", padx=(s(6), 0))

    ui_kit.modern_button(
        btn_row,
        text="Kapat",
        bg=t.btn,
        fg=t.muted,
        font=ui_kit.ui_font(8),
        padx=s(10),
        pady=s(4),
        command=dlg.destroy,
    ).pack(side="right")

    dlg.update_idletasks()
    w = max(s(360), dlg.winfo_reqwidth())
    h = dlg.winfo_reqheight()
    sm = ctypes.windll.user32.GetSystemMetrics
    dlg.geometry("%dx%d+%d+%d" % (w, h, sm(0) // 2 - w // 2, sm(1) // 2 - h // 2))
    return dlg


def open_whats_new_dialog(self: Any) -> tk.Toplevel:
    """Sürüm yükseltmesi sonrası tek seferlik (veya Ctrl+K'dan) Neler Yeni? kartı."""
    existing = getattr(self, "_whats_new_dlg", None)
    if existing is not None and existing.winfo_exists():
        existing.deiconify()
        existing.lift()
        existing.focus_set()
        return existing
    sw = _swm()
    t = sw.THEME
    s = self.s
    dlg = tk.Toplevel(self.root)
    self._whats_new_dlg = dlg
    dlg.configure(bg=t.card)
    dlg.attributes("-topmost", True)
    dlg.title("Neler yeni?")
    dlg.resizable(False, False)
    try:
        dlg.iconbitmap(sw.ICON_FILE)
    except tk.TclError:
        pass
    ui_kit.dark_title_bar(dlg)

    def _ack_and_close() -> None:
        if self.cfg.get("last_seen_version") != sw.APP_VERSION:
            self.cfg["last_seen_version"] = sw.APP_VERSION
            sw.save_config(self.cfg)
        try:
            dlg.destroy()
        except tk.TclError:
            pass

    dlg.protocol("WM_DELETE_WINDOW", _ack_and_close)
    dlg.bind("<Escape>", lambda _e: _ack_and_close())
    dlg._whats_new_ack = _ack_and_close  # type: ignore[attr-defined]
    dlg.bind(
        "<Destroy>",
        lambda e: setattr(self, "_whats_new_dlg", None) if e.widget is dlg else None,
    )

    ui_kit.dialog_header(
        dlg,
        "Neler yeni?",
        pad=s(16),
        subtitle="Bu sürümde öne çıkan yenilikler.",
        badge="v" + str(sw.APP_VERSION),
    )

    body = ui_kit.modern_card(dlg)
    body.pack(fill="x", padx=s(16), pady=(0, s(10)))
    for idx, (title, desc) in enumerate(_updater.WHATS_NEW_ITEMS):
        if idx > 0:
            tk.Frame(body, bg=t.divider, height=1).pack(fill="x", padx=s(10))
        row = tk.Frame(body, bg=t.raised)
        row.pack(fill="x", padx=s(10), pady=s(6))
        tk.Label(
            row,
            text="✦ " + title,
            bg=t.raised,
            fg=t.accent,
            font=ui_kit.ui_font(8, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            row,
            text=desc,
            bg=t.raised,
            fg=t.muted,
            font=ui_kit.ui_font(7),
            anchor="w",
            justify="left",
            wraplength=s(350),
        ).pack(fill="x", pady=(s(2), 0))

    foot = tk.Frame(dlg, bg=t.card)
    foot.pack(fill="x", padx=s(16), pady=(0, s(12)))
    ui_kit.modern_button(
        foot,
        text="Anladım",
        bg=t.accent,
        fg=ui_kit.contrast_fg(t.accent),
        font=ui_kit.ui_font(8, "bold"),
        padx=s(16),
        pady=s(4),
        command=_ack_and_close,
    ).pack(side="right")

    dlg.update_idletasks()
    w = max(s(390), dlg.winfo_reqwidth())
    h = dlg.winfo_reqheight()
    sm = ctypes.windll.user32.GetSystemMetrics
    dlg.geometry("%dx%d+%d+%d" % (w, h, sm(0) // 2 - w // 2, sm(1) // 2 - h // 2))
    return dlg
