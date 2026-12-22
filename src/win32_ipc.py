"""Win32 tek örnek, sinyal/IPC, global kısayol, otomatik başlatma ve _MEI temizliği.

Saf Windows sistem kancaları; Tk widget'larına dokunmaz. Test uyumluluğu için
çalışma zamanı sabitlerini (FROZEN, RUN_KEY, _INSTANCE_TAG vb.) yüklüyse
`stock_widget` modülünden okur.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes
import logging
import os
import shutil
import sys
import time
from typing import Any

log = logging.getLogger("stock_widget")


def _swm() -> Any:
    return sys.modules.get("stock_widget")


def _compiled_info() -> Any:
    """Nuitka'nın modül seviyesinde enjekte ettiği `__compiled__` nesnesini döndürür."""
    comp = globals().get("__compiled__")
    if comp is not None:
        return comp
    for name in ("stock_widget", "__main__"):
        mod = sys.modules.get(name)
        if mod is not None:
            comp = getattr(mod, "__compiled__", None)
            if comp is not None:
                return comp
    return None


def is_frozen() -> bool:
    """PyInstaller (`sys.frozen`) veya Nuitka (`__compiled__`) ikilisi mi?"""
    return bool(getattr(sys, "frozen", False) or _compiled_info() is not None)


def real_executable_path() -> str:
    """Nuitka `--onefile` kipinde `%TEMP%` yerine gerçek dış `.exe` yolunu döndürür.

    Nuitka 4.x dış ikilinin klasörünü `__compiled__.containing_dir` alanına yazar;
    dosya adını `sys.argv[0]` üzerinden okuyarak `StockWidget-1.9.0.exe` gibi
    yeniden adlandırılmış dosya adlarını da korur.
    """
    comp = _compiled_info()
    containing_dir = getattr(comp, "containing_dir", None) if comp is not None else None
    if isinstance(containing_dir, str) and containing_dir.strip():
        argv0 = (sys.argv[0] if sys.argv else "") or ""
        base = os.path.basename(argv0)
        if not base or not base.lower().endswith(".exe"):
            base = os.path.basename(sys.executable) or "StockWidget.exe"
        candidate = os.path.join(os.path.abspath(containing_dir), base)
        # 1) Nuitka --onefile: containing_dir dış .exe klasörüdür (candidate mevcuttur).
        if os.path.isfile(candidate):
            return candidate
        # 2) Nuitka --standalone (onedir): sys.executable sahte "<dist>/python.exe"
        # döndürür; gerçek ikili yolu sys.argv[0] üzerindedir.
        if argv0:
            argv0_abs = os.path.abspath(argv0)
            if argv0_abs.lower().endswith(".exe") and os.path.isfile(argv0_abs):
                return argv0_abs
    return sys.executable


def cleanup_stale_mei(max_age: int = 7 * 24 * 3600) -> None:
    """Çökmelerden kalan eski PyInstaller `_MEIxxxx` klasörlerini siler.

    Yalnızca bir haftadan eski klasörlere dokunur: aynı anda çalışan başka
    bir onefile uygulamasının dizinini yanlışlıkla silmemek için.
    """
    sw = _swm()
    frozen = bool(getattr(sw, "FROZEN", is_frozen()))
    if not frozen:
        return
    current = os.path.normcase(getattr(sys, "_MEIPASS", "") or "")
    temp = os.environ.get("TEMP") or os.environ.get("TMP")
    if not temp or not os.path.isdir(temp):
        return
    now = time.time()
    try:
        names = os.listdir(temp)
    except OSError:
        return
    for name in names:
        if not name.startswith("_MEI"):
            continue
        path = os.path.join(temp, name)
        if os.path.normcase(path) == current or not os.path.isdir(path):
            continue
        try:
            if now - os.path.getmtime(path) < max_age:
                continue
            shutil.rmtree(path, ignore_errors=True)
            log.info("eski onefile klasörü silindi: %s", name)
        except OSError:
            pass


def startup_enabled() -> Any:
    sw = _swm()
    run_key = getattr(sw, "RUN_KEY", r"Software\Microsoft\Windows\CurrentVersion\Run")
    run_name = getattr(sw, "RUN_NAME", "StockWidget")
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key) as k:
            winreg.QueryValueEx(k, run_name)
        return True
    except (OSError, ImportError):
        return False


def app_launch_command() -> Any:
    """Otomatik başlatma için komut: exe ise exe, kaynak ise pythonw + script."""
    sw = _swm()
    frozen = bool(getattr(sw, "FROZEN", is_frozen()))
    base_dir = getattr(sw, "BASE_DIR", os.path.dirname(os.path.abspath(__file__)))
    if frozen:
        return '"%s"' % real_executable_path()
    pyw = sys.executable
    if pyw.lower().endswith("python.exe"):
        pyw = pyw[:-10] + "pythonw.exe"
    return '"%s" "%s"' % (pyw, os.path.join(base_dir, "stock_widget.py"))


def set_startup(enabled: bool) -> Any:
    sw = _swm()
    run_key = getattr(sw, "RUN_KEY", r"Software\Microsoft\Windows\CurrentVersion\Run")
    run_name = getattr(sw, "RUN_NAME", "StockWidget")
    launch_fn = getattr(sw, "app_launch_command", app_launch_command)
    try:
        import winreg
        if enabled:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, run_key) as k:
                winreg.SetValueEx(k, run_name, 0, winreg.REG_SZ, launch_fn())
        else:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key, 0,
                                winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, run_name)
        return True
    except (OSError, ImportError):
        return False


def repair_startup_if_stale() -> bool:
    """Otomatik başlatma açıksa ve kayıtlı komut mevcut ikiliyle uyuşmuyorsa onarır.

    Örneğin v1.8.0 Nuitka `--onefile` sürümünde `%TEMP%` geçici yolunu kaydetmiş
    olan kullanıcıların başlangıç kaydını açılışta sessizce gerçek yola günceller.
    """
    sw = _swm()
    frozen = bool(getattr(sw, "FROZEN", is_frozen()))
    if not frozen:
        return False
    run_key = getattr(sw, "RUN_KEY", r"Software\Microsoft\Windows\CurrentVersion\Run")
    run_name = getattr(sw, "RUN_NAME", "StockWidget")
    launch_fn = getattr(sw, "app_launch_command", app_launch_command)
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key) as k:
            current, _ = winreg.QueryValueEx(k, run_name)
    except (OSError, ImportError):
        return False
    expected = launch_fn()
    if isinstance(current, str) and current.strip().lower() == expected.strip().lower():
        return False
    if set_startup(True):
        log.info("otomatik başlatma yolu güncellendi: %s", expected)
        return True
    return False


def acquire_single_instance() -> Any:
    sw = _swm()
    tag = getattr(sw, "_INSTANCE_TAG", "")
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool,
                                          ctypes.c_wchar_p]
        handle = kernel32.CreateMutexW(
            None, False, "Local\\StockWidgetDesktopInstance" + tag)
        if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            return None
        return handle
    except Exception:
        return 1


def create_signal_event(name: str) -> Any:
    """Çalışan kopyanın dinleyeceği isimli olayı oluşturur."""
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateEventW.restype = ctypes.c_void_p
        kernel32.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_bool,
                                          ctypes.c_bool, ctypes.c_wchar_p]
        return kernel32.CreateEventW(None, False, False, name)
    except Exception:
        return None


def request_signal(name: str, retries: int = 20) -> Any:
    """Çalışan kopyaya sinyal gönderir; olay yoksa False döner."""
    sw = _swm()
    ev_mod = getattr(sw, "EVENT_MODIFY_STATE", 0x0002)
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.OpenEventW.restype = ctypes.c_void_p
        kernel32.OpenEventW.argtypes = [ctypes.c_uint32, ctypes.c_bool,
                                        ctypes.c_wchar_p]
        kernel32.SetEvent.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        for _ in range(retries):
            handle = kernel32.OpenEventW(ev_mod, False, name)
            if handle:
                try:
                    kernel32.SetEvent(ctypes.c_void_p(handle))
                    return True
                finally:
                    kernel32.CloseHandle(ctypes.c_void_p(handle))
            time.sleep(0.1)
    except Exception:
        pass
    return False


def request_toggle(retries: int = 20) -> Any:
    """Çalışan kopyaya göster/gizle sinyali gönder (yoksa False)."""
    sw = _swm()
    ev_name = getattr(sw, "TOGGLE_EVENT", "Local\\StockWidgetDesktopToggle")
    return request_signal(ev_name, retries)


def request_quit(retries: int = 20) -> Any:
    """Çalışan kopyaya temiz çıkış sinyali gönder (yoksa False)."""
    sw = _swm()
    ev_name = getattr(sw, "QUIT_EVENT", "Local\\StockWidgetDesktopQuit")
    return request_signal(ev_name, retries)


def signal_watch_loop(targets: Any, events: Any, stop_flag: Any) -> None:
    """Ana kopyada çalışır; olayları ('toggle'/'quit') kuyruğa aktarır.

    targets: [(handle, "toggle"), (handle, "quit")] — None handle'lar atlanır.
    """
    pairs = [(h, n) for h, n in targets if h]
    if not pairs:
        return
    kernel32 = ctypes.windll.kernel32
    handles = (ctypes.c_void_p * len(pairs))(
        *[ctypes.c_void_p(h) for h, _ in pairs])
    kernel32.WaitForMultipleObjects.argtypes = [
        ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p), ctypes.c_bool,
        ctypes.c_uint32]
    kernel32.WaitForMultipleObjects.restype = ctypes.c_uint32
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    try:
        while not stop_flag.is_set():
            res = kernel32.WaitForMultipleObjects(len(pairs), handles, False,
                                                  500)
            if res == 258:  # WAIT_TIMEOUT
                continue
            if res == 0xFFFFFFFF:  # WAIT_FAILED
                return
            index = res  # WAIT_OBJECT_0 + i
            if index >= len(pairs):
                continue  # WAIT_ABANDONED: döngü devam etsin
            name = pairs[index][1]
            events.put(name)
            if name == "quit":
                return
    finally:
        for h, _ in pairs:
            kernel32.CloseHandle(ctypes.c_void_p(h))


def hotkey_loop(events: Any, stop_flag: Any) -> None:
    """Ctrl+Alt+S'yi sistem genelinde dinler, basılınca kuyruğa 'toggle' yazar."""
    sw = _swm()
    hotkey_id = getattr(sw, "HOTKEY_ID", 1)
    hotkey_mods = getattr(sw, "HOTKEY_MODS", 0x0002 | 0x0001)
    hotkey_norepeat = getattr(sw, "HOTKEY_NOREPEAT", 0x4000)
    hotkey_vk = getattr(sw, "HOTKEY_VK", ord("S"))
    wm_hotkey = getattr(sw, "WM_HOTKEY", 0x0312)
    try:
        user32 = ctypes.windll.user32
        msg = ctypes.wintypes.MSG()
        registered = user32.RegisterHotKey(
            None, hotkey_id, hotkey_mods | hotkey_norepeat, hotkey_vk)
        if not registered:
            registered = user32.RegisterHotKey(
                None, hotkey_id, hotkey_mods, hotkey_vk)
        if not registered:
            events.put("unavailable")
            return
        events.put("registered")
        try:
            while not stop_flag.is_set():
                if user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    if msg.message == wm_hotkey:
                        events.put("toggle")
                time.sleep(0.05)
        finally:
            user32.UnregisterHotKey(None, hotkey_id)
    except Exception:
        events.put("unavailable")
