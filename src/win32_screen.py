"""Win32 sanal masaüstü ve pencere sınırı yardımcıları."""
import ctypes


def virtual_screen() -> tuple[int, int, int, int]:
    """Sanal masaüstü sınırları: (x, y, genişlik, yükseklik).

    Çoklu monitörde ikincil ekrandaki pencere birincil ekran sınırlarına
    kırpılmasın diye tüm monitörleri kapsayan dikdörtgen döner.
    """
    try:
        sm = ctypes.windll.user32.GetSystemMetrics
        x, y = int(sm(76)), int(sm(77))     # SM_X/YVIRTUALSCREEN
        w, h = int(sm(78)), int(sm(79))     # SM_CX/CYVIRTUALSCREEN
        if w > 0 and h > 0:
            return x, y, w, h
    except (AttributeError, OSError, ValueError):
        pass
    try:
        sm = ctypes.windll.user32.GetSystemMetrics
        return 0, 0, int(sm(0)), int(sm(1))
    except (AttributeError, OSError, ValueError):
        return 0, 0, 1920, 1080


def monitor_work_area(x: int, y: int) -> tuple[int, int, int, int]:
    """Noktanın bulunduğu monitörün çalışma alanı: (x, y, genişlik, yükseklik).

    Görev çubuğu işgal ettiği kenarı dışarıda bırakır. Monitör bilgisi
    alınamazsa sanal masaüstüne düşer.
    """
    try:
        from ctypes import wintypes

        class MONITORINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD),
            ]

        point = wintypes.POINT(int(x), int(y))
        monitor = ctypes.windll.user32.MonitorFromPoint(point, 2)
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(info)
        if ctypes.windll.user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            rc = info.rcWork
            return int(rc.left), int(rc.top), int(rc.right - rc.left), int(rc.bottom - rc.top)
    except (AttributeError, OSError, ValueError):
        pass
    return virtual_screen()


def clamp_to_screen(x: int, y: int, width: int, height: int,
                    margin_x: int = 80, margin_y: int = 40) -> tuple[int, int]:
    """Pencereyi sanal masaüstünün içinde tut (en az bir tutamak görünür)."""
    vx, vy, vw, vh = virtual_screen()
    x = max(vx - (width - margin_x), min(x, vx + vw - margin_x))
    y = max(vy, min(y, vy + vh - margin_y))
    return x, y
