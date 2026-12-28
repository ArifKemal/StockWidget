"""Sistem tepsisi simgesi ve pencere göster/gizle solma (fade) yaşam döngüsü.

`StockWidget` sınıfına metot olarak bağlanır. Test kancalarını korumak için
`pystray`, `Image`, `startup_enabled`, `fade` vb. bağımlılıkları `stock_widget`
modülünden okur.
"""
from __future__ import annotations

import os
import sys
import threading
import tkinter as tk
from typing import Any


def _swm() -> Any:
    return sys.modules["stock_widget"]


def _patch_tray_message_filter() -> None:
    """Frozen exe'de pystray'in mesaj filtresi çağrısı WinError 5 veriyor.

    ChangeWindowMessageFilterEx yalnızca explorer yeniden başladığında
    simgenin geri gelmesini sağlar; başarısız olursa tepsi simgesi yine
    çalışır (Shell_NotifyIcon etkilenmez). Bu yüzden hatayı yutuyoruz.
    """
    sw = _swm()
    try:
        from pystray._util import win32 as pystray_win32
    except ImportError:
        return
    original = pystray_win32.ChangeWindowMessageFilterEx
    state = {"warned": False}

    def tolerant(*args: Any, **kwargs: Any) -> Any:
        try:
            return original(*args, **kwargs)
        except OSError:
            if not state["warned"]:
                state["warned"] = True
                sw.log.info("tepsi mesaj filtresi uygulanamadı (önemsiz)")
            return 0

    pystray_win32.ChangeWindowMessageFilterEx = tolerant


def _tray_image(self: Any) -> Any:
    sw = _swm()
    img = sw.Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = sw.ImageDraw.Draw(img)
    d.rounded_rectangle([2, 2, 62, 62], radius=14, fill=(20, 22, 27, 255))
    for x, top, bot, col in (
        (16, 26, 46, (61, 220, 132, 255)),
        (30, 18, 40, (61, 220, 132, 255)),
        (44, 22, 48, (255, 90, 95, 255)),
    ):
        d.line([x, top - 5, x, bot + 5], fill=col, width=2)
        d.rounded_rectangle([x - 4, top, x + 4, bot], radius=2, fill=col)
    return img


def _create_tray_icon(self: Any) -> Any:
    sw = _swm()
    pystray = sw.pystray
    T = sw.T
    menu = pystray.Menu(
        pystray.MenuItem(
            T("Göster / Gizle"),
            lambda *a: self.root.after(0, self.toggle_visibility),
            default=True,
        ),
        pystray.MenuItem(T("Yenile"), lambda *a: self.refresh_now()),
        pystray.MenuItem(
            T("Ayarlar…"), lambda *a: self.root.after(0, self.open_settings_editor)
        ),
        pystray.MenuItem(
            T("Semboller…"), lambda *a: self.root.after(0, self.open_symbol_editor)
        ),
        pystray.MenuItem(
            T("Alarmlar…"), lambda *a: self.root.after(0, self.open_alarm_editor)
        ),
        pystray.MenuItem(
            T("Portföy…"), lambda *a: self.root.after(0, self.open_portfolio_editor)
        ),
        pystray.MenuItem(
            T("Gruplar…"), lambda *a: self.root.after(0, self.open_group_editor)
        ),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(
            T("Odak modu"),
            lambda *a: self.root.after(0, self.toggle_focus),
            checked=lambda item: bool(self.cfg.get("focus_mode")),
        ),
        pystray.MenuItem(
            T("Önceki sembol"),
            lambda *a: self.root.after(0, lambda: self._focus_step(-1)),
        ),
        pystray.MenuItem(
            T("Sonraki sembol"),
            lambda *a: self.root.after(0, lambda: self._focus_step(1)),
        ),
        pystray.MenuItem(
            T("Alarmları 1 saat sustur"),
            lambda *a: self.root.after(0, lambda: self.mute_alarms(60)),
        ),
        pystray.MenuItem(
            T("Alarm susturmayı kaldır"),
            lambda *a: self.root.after(0, self.unmute_alarms),
        ),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(
            T("Windows'ta otomatik başlat"),
            lambda *a: self.root.after(0, self._tray_toggle_startup),
            checked=lambda item: sw.startup_enabled(),
        ),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(T("Çıkış"), lambda *a: self.root.after(0, self.exit_app)),
    )
    return pystray.Icon(
        "StockWidget",
        self._tray_image(),
        "%s %s" % (sw.APP_NAME, sw.APP_VERSION),
        menu,
    )


def _tray_toggle_startup(self: Any) -> None:
    sw = _swm()
    sw.set_startup(not sw.startup_enabled())
    if self.tray_icon:
        try:
            self.tray_icon.update_menu()
        except Exception:
            pass
    self._refresh_settings()


def _setup_tray(self: Any) -> None:
    sw = _swm()
    if os.environ.get("SW_DISABLE_TRAY"):
        return
    if not (sw.TRAY_AVAILABLE and sw.PIL_AVAILABLE):
        return
    self._patch_tray_message_filter()
    self.tray_icon = self._create_tray_icon()
    threading.Thread(target=self._tray_run, daemon=True).start()
    self.root.after(1500, self._log_tray_state)


def _log_tray_state(self: Any) -> None:
    """Tanı: tepsi simgesi bildirim alanına eklendi mi?"""
    sw = _swm()
    if not self.tray_icon:
        return
    try:
        visible = bool(self.tray_icon.visible)
    except Exception:
        visible = False
    sw.log.info("tepsi simgesi: %s", "hazır" if visible else "görünür değil")


def _tray_run(self: Any) -> None:
    sw = _swm()
    if self.tray_icon is None:
        return
    try:
        self.tray_icon.run()
    except Exception:
        self._tray_ok = False
        sw.log.exception("tepsi simgesi başlatılamadı")


def toggle_visibility(self: Any, icon: Any = None, item: Any = None) -> None:
    if self.root.winfo_viewable():
        self.hide_window()
    else:
        self.show_window()


def show_window(self: Any) -> None:
    """Kartı kısa bir solmayla göster."""
    sw = _swm()
    self._fade_gen = getattr(self, "_fade_gen", 0) + 1
    gen = self._fade_gen
    self.root.deiconify()
    self.root.lift()
    root = self.root
    if not sw.anim_enabled():
        root.attributes("-alpha", self.alpha)
        return
    root.attributes("-alpha", 0.0)
    sw.fade(
        root,
        0.0,
        self.alpha,
        sw.ANIM_MS,
        done=lambda: self._end_fade(gen),
        alive=lambda: gen == self._fade_gen,
    )


def _end_fade(self: Any, gen: Any) -> None:
    if gen != getattr(self, "_fade_gen", 0):
        return
    try:
        self.root.attributes("-alpha", self.alpha)
    except tk.TclError:
        pass


def hide_window(self: Any) -> None:
    sw = _swm()
    self.close_detail(animate=False)
    self._hide_market_tip()
    for attr in (
        "_settings_dlg",
        "_portfolio_dlg",
        "_editor",
        "_alarms_dlg",
        "_groups_dlg",
        "_xray_dialog",
        "_studio_dlg",
        "_undo_toast",
        "_whats_new_dlg",
        "_shortcuts_dlg",
        "_catalysts_dlg",
    ):
        dlg = getattr(self, attr, None)
        if dlg is None:
            continue
        try:
            dlg.destroy()
        except tk.TclError:
            pass
    if not sw.anim_enabled() or not self.root.winfo_viewable():
        self.root.withdraw()
        return
    self._fade_gen = getattr(self, "_fade_gen", 0) + 1
    gen = self._fade_gen
    sw.fade(
        self.root,
        self.alpha,
        0.0,
        sw.ANIM_CLOSE_MS,
        done=lambda: self._finish_hide(gen),
        alive=lambda: gen == self._fade_gen,
    )


def _finish_hide(self: Any, gen: Any) -> None:
    if gen != getattr(self, "_fade_gen", 0):
        return
    try:
        self.root.attributes("-alpha", self.alpha)
        self.root.withdraw()
    except tk.TclError:
        pass


def close_window(self: Any) -> None:
    """✕ / Alt+F4: tercihe göre tepsiye gizle ya da tamamen çık."""
    can_restore = bool(self._tray_ok or self.hotkey_ok is True)
    if self.cfg.get("close_to_tray", True) and can_restore:
        self.hide_window()
    else:
        self.exit_app()
