"""Paylaşılan modern Tkinter UI bileşenleri, DWM başlık çubuğu, renk ve animasyon yardımcıları.

Tema renkleri `sync_theme(Theme)` çağrısıyla `stock_widget.apply_palette` tarafından
güncellenir; böylece modül `stock_widget`'a döngüsel bağımlılık kurmadan her zaman
etkin tema paletiyle çalışır.
"""
from __future__ import annotations

import ctypes
import re
import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
import types
from typing import Any

from sw_types import Theme

# Varsayılan başlangıç paleti; `stock_widget.apply_palette` açılışta günceller.
_THEME: Theme = Theme(
    card="#14181f",
    fg="#f2f5fa",
    muted="#8b95a5",
    dim="#5c6675",
    divider="#222936",
    hover="#1d2430",
    green="#3ddc84",
    green_dim="#1c4a35",
    red="#ff5f56",
    red_dim="#4f2224",
    amber="#e8b13f",
    accent="#4c8dff",
    raised="#1c222d",
    track="#263042",
    menu_bg="#181e28",
    menu_active="#242e3e",
    btn="#222a38",
    btn_hover="#2d384b",
    accent_hover="#639cff",
    entry_border="#2a3444",
)

_TTK_READY = False
_UI_FONT = "Segoe UI"
_MONO_FONT = "Consolas"
_FONT_BOOST = 0

FONT_ROLES: dict[str, tuple[int, str, bool]] = {
    "micro": (6, "", False),
    "micro_b": (6, "bold", False),
    "caption": (7, "", False),
    "caption_b": (7, "bold", False),
    "body": (8, "", False),
    "body_b": (8, "bold", False),
    "label": (9, "", False),
    "label_b": (9, "bold", False),
    "subhead": (10, "bold", False),
    "title": (11, "bold", False),
    "heading": (12, "bold", False),
    "mono_micro": (6, "", True),
    "mono_caption": (7, "", True),
    "mono_caption_b": (7, "bold", True),
    "mono_body": (8, "", True),
    "mono_body_b": (8, "bold", True),
    "mono_price": (11, "bold", True),
}


def sync_fonts(
    mono: str | None = None,
    boost: int | None = None,
    ui_family: str | None = None,
) -> None:
    """Etkin UI/monospace yazı tipini ve erişilebilirlik ölçek artışını senkronlar."""
    global _UI_FONT, _MONO_FONT, _FONT_BOOST
    if mono is not None:
        _MONO_FONT = mono or "Consolas"
    if boost is not None:
        _FONT_BOOST = max(0, int(boost))
    if ui_family is not None:
        _UI_FONT = ui_family.strip() or "Segoe UI"


def ui_font(
    size: int,
    weight: str = "",
    *,
    mono: bool = False,
    scalable: bool = True,
    family: str | None = None,
) -> tuple[Any, ...]:
    """Merkezi tipografi yardımcısı: tutarlı aile + isteğe bağlı ölçek artışı."""
    fam = family or (_MONO_FONT if mono else _UI_FONT)
    pt = max(6, int(size) + (_FONT_BOOST if scalable else 0))
    if weight:
        return (fam, pt, weight)
    return (fam, pt)


def font_role(role: str, *, scalable: bool = True) -> tuple[Any, ...]:
    """Anlamsal rol adından (micro/caption/body/title/mono_...) font tuple üretir."""
    size, weight, is_mono = FONT_ROLES.get(role, (8, "", False))
    return ui_font(size, weight, mono=is_mono, scalable=scalable)

# Dağılım grafiği kategorik paleti — satır/ticker renklerinden bağımsız.
# Koyu zeminde ayırt edilebilir, doygun tonlar; dilim sayısı kadar döngülenir.
CHART_PALETTE = (
    "#4c8dff",  # mavi (accent)
    "#3ddc84",  # yeşil
    "#e8b13f",  # amber
    "#b57bff",  # mor
    "#39c5cf",  # turkuaz
    "#ff7a59",  # mercan
    "#f0609e",  # pembe
    "#a3c94f",  # limon yeşili
)

# ---- kısa geçiş animasyonları ----
ANIM_MS = 130            # panel açılışı / sekme kayması
ANIM_CLOSE_MS = 90       # panel kapanışı
ANIM_HOVER_MS = 90       # satır vurgusu
ANIM_FRAME_MS = 16       # ~60 fps
ANIM_SLIDE = 10          # açılışta yukarı kayma (ölçeklenmemiş piksel)


def sync_theme(theme: Theme) -> None:
    """Etkin tema paletini UI kit'e aktarır ve ttk stil önbelleğini sıfırlar."""
    global _THEME, _TTK_READY
    _THEME = theme
    _TTK_READY = False


def _hex_rgb(color: str) -> tuple[int, int, int]:
    h = (color or "#000000").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except (ValueError, IndexError):
        return (128, 128, 128)


def _hex_to_colorref(color: str) -> int:
    r, g, b = _hex_rgb(color)
    return (b << 16) | (g << 8) | r


def is_light_color(hex_color: str) -> bool:
    """Algılanan parlaklığa göre rengin açık ton olup olmadığını döndürür."""
    r, g, b = _hex_rgb(hex_color)
    return (0.299 * r + 0.587 * g + 0.114 * b) >= 150.0


def contrast_fg(bg_hex: str) -> str:
    """Verilen zemin rengi üzerinde yüksek kontrastlı metin rengi döndürür."""
    return "#111111" if is_light_color(bg_hex) else "#ffffff"


def is_win11() -> bool:
    """Windows 11+ (build >= 22000) kontrolü; native DWM köşe ve çerçeve için."""
    if sys.platform != "win32":
        return False
    try:
        return int(sys.getwindowsversion().build) >= 22000
    except (AttributeError, OSError, ValueError):
        return False


def _window_hwnd(win: tk.Misc) -> int:
    """Tk/Toplevel (overrideredirect dahil) için gerçek üst seviye Win32 HWND."""
    win.update_idletasks()
    wid = int(win.winfo_id())
    user32 = ctypes.windll.user32
    hwnd = int(user32.GetAncestor(wid, 2) or user32.GetParent(wid) or wid)
    return hwnd


def apply_borderless_dwm(
    win: tk.Misc,
    border_color: str | None = None,
    small_round: bool = False,
) -> bool:
    """Windows 11'de çerçevesiz pencerelere native DWM yuvarlak köşe, gölge ve çerçeve uygular.

    Windows 10 ve diğer platformlarda False döner; çağıran taraf mevcut
    `-transparentcolor` + `round_rect` yolunu kullanmaya devam eder.
    """
    if not is_win11():
        return False
    try:
        hwnd = _window_hwnd(win)
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        pref = ctypes.c_int(3 if small_round else 2)  # DWMWCP_ROUNDSMALL / DWMWCP_ROUND
        if dwm(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref)) != 0:
            return False
        border = ctypes.c_int(_hex_to_colorref(border_color or _THEME.divider))
        dwm(hwnd, 34, ctypes.byref(border), ctypes.sizeof(border))
        return True
    except (AttributeError, OSError, tk.TclError, ValueError):
        return False


def update_borderless_dwm_border(
    win: tk.Misc,
    border_color: str | None = None,
    corner_radius: int | None = None,
) -> None:
    """Tema/köşe değişiminde Windows 11 native DWM çerçevesini günceller."""
    if not is_win11():
        return
    try:
        hwnd = _window_hwnd(win)
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        if corner_radius is not None:
            r = int(corner_radius)
            # DWMWCP_DONOTROUND=1, DWMWCP_ROUND=2, DWMWCP_ROUNDSMALL=3
            pref = ctypes.c_int(1 if r <= 0 else (3 if r <= 8 else 2))
            dwm(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
        border = ctypes.c_int(_hex_to_colorref(border_color or _THEME.divider))
        dwm(hwnd, 34, ctypes.byref(border), ctypes.sizeof(border))
    except (AttributeError, OSError, tk.TclError, ValueError):
        pass


def apply_win10_round_region(
    win: tk.Misc,
    width: int,
    height: int,
    radius: int,
) -> bool:
    """Windows 10'da çerçevesiz pencereyi Win32 yuvarlak dikdörtgenle keser.

    `-transparentcolor` renk anahtarı halesini (halo) önler. Windows 11'de
    native DWM kullanıldığı için False döner.
    """
    if sys.platform != "win32" or is_win11():
        return False
    w, h, r = int(width), int(height), max(0, int(radius))
    if w <= 0 or h <= 0:
        return False
    try:
        from ctypes import wintypes

        hwnd = _window_hwnd(win)
        gdi32 = ctypes.windll.gdi32
        user32 = ctypes.windll.user32
        create_rgn = gdi32.CreateRoundRectRgn
        create_rgn.argtypes = (
            ctypes.c_int, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, ctypes.c_int,
        )
        create_rgn.restype = wintypes.HRGN
        set_rgn = user32.SetWindowRgn
        set_rgn.argtypes = (wintypes.HWND, wintypes.HRGN, wintypes.BOOL)
        set_rgn.restype = ctypes.c_int
        del_obj = gdi32.DeleteObject
        del_obj.argtypes = (wintypes.HGDIOBJ,)
        del_obj.restype = wintypes.BOOL

        hrgn = create_rgn(0, 0, w + 1, h + 1, r * 2, r * 2)
        if not hrgn:
            return False
        if not set_rgn(hwnd, hrgn, True):
            del_obj(hrgn)
            return False
        return True
    except (AttributeError, OSError, tk.TclError, ValueError):
        return False


def dark_title_bar(win: tk.Toplevel) -> None:
    """Başlık çubuğunu etkin temaya uyarlar (Win10 koyu mod + Win11 renk/köşe)."""
    t = _THEME
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        r, g, b = _hex_rgb(t.card)
        is_dark = 1 if (0.299 * r + 0.587 * g + 0.114 * b) < 128 else 0
        dark_val = ctypes.c_int(is_dark)
        for attr in (20, 19):
            if dwm(hwnd, attr, ctypes.byref(dark_val), ctypes.sizeof(dark_val)) == 0:
                break
        # Windows 11 DWM: yuvarlak köşe (33), çerçeve (34), başlık zemini (35), metin (36)
        for attr, val in (
            (33, 2),
            (34, _hex_to_colorref(t.divider)),
            (35, _hex_to_colorref(t.card)),
            (36, _hex_to_colorref(t.fg)),
        ):
            cval = ctypes.c_int(val)
            dwm(hwnd, attr, ctypes.byref(cval), ctypes.sizeof(cval))
    except (AttributeError, OSError, tk.TclError, ValueError):
        pass


def _shade(hex_color: str, factor: float) -> str:
    """hex rengi açar (factor>1) ya da koyulaştırır; modern hover için."""
    hex_color = hex_color.lstrip("#")
    if len(hex_color) != 6:
        return "#" + hex_color
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
    if factor > 1.0:
        lift = max(10, int((factor - 1.0) * 60))
        r = max(0, min(255, max(int(r * factor), r + lift)))
        g = max(0, min(255, max(int(g * factor), g + lift)))
        b = max(0, min(255, max(int(b * factor), b + lift)))
    else:
        r = max(0, min(255, int(r * factor)))
        g = max(0, min(255, int(g * factor)))
        b = max(0, min(255, int(b * factor)))
    return "#%02x%02x%02x" % (r, g, b)


def modern_button(parent: tk.Misc, *args: Any, **kwargs: Any) -> tk.Button:
    """tk.Button sarmalayıcı: düz görünüm + ince çerçeve + hover vurgusu.

    Mevcut tk.Button argümanları aynen geçer; verilmezse modern varsayılanlar
    uygulanır. Hover'da renk belirgin biçimde aydınlanır.
    """
    t = _THEME
    kw = dict(kwargs)
    kw.setdefault("relief", "flat")
    kw.setdefault("bd", 0)
    kw.setdefault("cursor", "hand2")
    kw.setdefault("padx", 10)
    kw.setdefault("pady", 4)
    btn = tk.Button(parent, *args, **kw)
    base = str(btn.cget("bg"))
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", base):
        # sistem rengi adı (#SystemButtonFace gibi) hex değil; koyu varsayılana çek
        base = t.btn
        btn.configure(bg=base)
    if "highlightthickness" not in kwargs:
        is_flat_surface = base.lower() in (t.card.lower(), t.raised.lower())
        if not is_flat_surface:
            border = t.accent if base.lower() == t.accent.lower() else t.divider
            btn.configure(highlightthickness=1, highlightbackground=border,
                          highlightcolor=t.accent)
        else:
            btn.configure(highlightthickness=0)
    try:
        if base.lower() == t.accent.lower():
            hover = t.accent_hover
        else:
            hover = _shade(base, 0.92 if is_light_color(base) else 1.18)
    except (ValueError, TypeError):
        hover = base
    btn.configure(activebackground=hover,
                  activeforeground=str(btn.cget("fg")))

    def _enter(_ev: tk.Event, b: tk.Button = btn, h: str = hover) -> None:
        b.configure(bg=h)

    def _leave(_ev: tk.Event, b: tk.Button = btn, c: str = base) -> None:
        b.configure(bg=c)

    btn.bind("<Enter>", _enter, add="+")
    btn.bind("<Leave>", _leave, add="+")
    return btn


def modern_entry(parent: tk.Misc, *args: Any, **kwargs: Any) -> tk.Entry:
    """tk.Entry sarmalayıcı: ince çerçeve + odakta accent kenarlık."""
    t = _THEME
    kw = dict(kwargs)
    kw.setdefault("bd", 0)
    kw.setdefault("relief", "flat")
    kw.setdefault("highlightthickness", 1)
    kw.setdefault("highlightbackground", t.entry_border)
    kw.setdefault("highlightcolor", t.accent)
    kw.setdefault("insertbackground", t.fg)
    return tk.Entry(parent, *args, **kw)


def modern_checkbutton(parent: tk.Misc, *args: Any,
                       **kwargs: Any) -> tk.Checkbutton:
    """Koyu temalı düz onay kutusu.

    Klasik tk.Checkbutton selectcolor'u Windows'ta doğru uygular;
    ttk+clam gösterge rengini beyaz bıraktığı için tercih edilmez.
    """
    t = _THEME
    kw = dict(kwargs)
    kw.setdefault("bg", t.card)
    kw.setdefault("fg", t.fg)
    kw.setdefault("selectcolor", t.raised)
    kw.setdefault("activebackground", t.card)
    kw.setdefault("activeforeground", t.fg)
    kw.setdefault("bd", 0)
    kw.setdefault("highlightthickness", 0)
    return tk.Checkbutton(parent, *args, **kw)


def _ensure_ttk_style() -> None:
    """clam teması + koyu kaydırma çubuğu stili; tek sefer kurulur."""
    global _TTK_READY
    if _TTK_READY:
        return
    t = _THEME
    try:
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Modern.Vertical.TScrollbar",
            background=t.track, troughcolor=t.card, bordercolor=t.card,
            arrowcolor=t.muted, darkcolor=t.card, lightcolor=t.card,
            gripcount=0, width=10)
        style.map("Modern.Vertical.TScrollbar",
                  background=[("active", t.btn_hover)])
    except tk.TclError:
        pass
    _TTK_READY = True


def modern_scrollbar(parent: tk.Misc, *args: Any,
                     **kwargs: Any) -> ttk.Scrollbar:
    """İnce, koyu, çerçevesiz kaydırma çubuğu — beyaz natif yerine.

    Windows'ta klasik tk.Scrollbar natif tema ile çizildiği için renk
    seçeneklerini yok sayar; ttk + clam teması renkleri uygular.
    """
    _ensure_ttk_style()
    kwargs.pop("bg", None)
    kwargs.pop("troughcolor", None)
    kwargs.pop("activebackground", None)
    kwargs.pop("bd", None)
    kwargs.pop("highlightthickness", None)
    kwargs.pop("relief", None)
    kwargs.pop("width", None)
    kwargs["style"] = "Modern.Vertical.TScrollbar"
    return ttk.Scrollbar(parent, *args, **kwargs)


def modern_card(parent: tk.Misc, **kwargs: Any) -> tk.Frame:
    """Modern yükseltilmiş kart çerçevesi: RAISED zemin + 1px DIVIDER kenarlık."""
    t = _THEME
    kw = dict(kwargs)
    kw.setdefault("bg", t.raised)
    kw.setdefault("highlightthickness", 1)
    kw.setdefault("highlightbackground", t.divider)
    return tk.Frame(parent, **kw)


def dialog_header(
    dlg: tk.Toplevel,
    title: str,
    pad: int = 12,
    subtitle: str | None = None,
    badge: str | None = None,
) -> tk.Frame:
    """Modern diyalog başlığı: dikey accent şeridi + kalın başlık + isteğe bağlı rozet/alt başlık."""
    t = _THEME
    head = tk.Frame(dlg, bg=t.card)
    head.pack(fill="x", padx=pad, pady=(pad, 4))
    tk.Frame(head, bg=t.accent, width=3).pack(side="left", fill="y", padx=(0, 8), pady=1)
    title_col = tk.Frame(head, bg=t.card)
    title_col.pack(side="left", fill="x", expand=True)
    top_row = tk.Frame(title_col, bg=t.card)
    top_row.pack(fill="x")
    tk.Label(
        top_row,
        text=title,
        bg=t.card,
        fg=t.fg,
        font=font_role("heading"),
        anchor="w",
    ).pack(side="left")
    if badge:
        tk.Label(
            top_row,
            text=badge,
            bg=t.raised,
            fg=t.accent,
            font=font_role("caption_b"),
            highlightthickness=1,
            highlightbackground=t.divider,
        ).pack(side="left", padx=(8, 0), ipadx=5, ipady=1)
    if subtitle:
        tk.Label(
            title_col,
            text=subtitle,
            bg=t.card,
            fg=t.dim,
            font=font_role("body"),
            anchor="w",
            justify="left",
        ).pack(anchor="w", pady=(2, 0))
    tk.Frame(dlg, bg=t.divider, height=1).pack(fill="x", padx=pad, pady=(4, 8))
    return head


def round_rect(
    c: Any,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    r: float,
    fill: str | None = None,
    outline: str | None = None,
    tags: Any = None,
) -> None:
    tags = tags or ()
    if fill:
        c.create_rectangle(x1 + r, y1, x2 - r, y2, fill=fill, outline="",
                           tags=tags)
        c.create_rectangle(x1, y1 + r, x2, y2 - r, fill=fill, outline="",
                           tags=tags)
        for ax, ay, start in ((x1, y1, 90), (x2 - 2 * r, y1, 0),
                              (x2 - 2 * r, y2 - 2 * r, 270),
                              (x1, y2 - 2 * r, 180)):
            c.create_arc(ax, ay, ax + 2 * r, ay + 2 * r, start=start,
                         extent=90, style="pieslice", fill=fill, outline=fill,
                         tags=tags)
    if outline:
        c.create_line(x1 + r, y1, x2 - r, y1, fill=outline, tags=tags)
        c.create_line(x1 + r, y2, x2 - r, y2, fill=outline, tags=tags)
        c.create_line(x1, y1 + r, x1, y2 - r, fill=outline, tags=tags)
        c.create_line(x2, y1 + r, x2, y2 - r, fill=outline, tags=tags)
        for ax, ay, start in ((x1, y1, 90), (x2 - 2 * r, y1, 0),
                              (x2 - 2 * r, y2 - 2 * r, 270),
                              (x1, y2 - 2 * r, 180)):
            c.create_arc(ax, ay, ax + 2 * r, ay + 2 * r, start=start,
                         extent=90, style="arc", outline=outline, tags=tags)


def anim_enabled() -> bool:
    """Windows'ta 'animasyonları göster' kapalıysa False döner."""
    try:
        value = ctypes.c_int(1)
        ok = ctypes.windll.user32.SystemParametersInfoW(
            0x1042, 0, ctypes.byref(value), 0)   # SPI_GETCLIENTAREAANIMATION
        return bool(ok and value.value)
    except Exception:
        return True


def ease_out(t: float) -> float:
    """0→1 arası hızlı başlayıp yavaşlayan yumuşatma."""
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    return 1.0 - (1.0 - t) ** 3


def blend_color(src: str, dst: str, t: float) -> str:
    """İki renk arasında `t` (0→1) oranında geçiş yapar."""
    a, b = _hex_rgb(src), _hex_rgb(dst)
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    return "#%02x%02x%02x" % tuple(
        int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def release_tk_variables(owner: Any) -> None:
    """Kapanışta sahip nesne ağacındaki Tk Variable referanslarını bırakır.

    Variable nesneleri root destroy edildikten sonra GC'ye kalırsa Tkinter
    `main thread is not in main loop` gürültüsü üretebilir. DetailPanel gibi
    yardımcı nesneler de Variable tuttuğu için doğrudan özniteliklerle sınırlı
    kalmaz; yalnızca küçük özel nesne ağacında, derinlik sınırlı dolaşır.
    Root hâlâ canlıyken referansı None yapmak Variable yıkıcısının temiz
    çalışmasını sağlar. Yalnızca uygulama/test kapanışında çağrılmalı.
    """
    def walk(obj: Any, depth: int, seen: set[int]) -> None:
        if obj is None or id(obj) in seen or depth > 5:
            return
        seen.add(id(obj))
        try:
            attrs = list(vars(obj).items())
        except TypeError:
            return
        for name, value in attrs:
            if isinstance(value, tk.Variable):
                try:
                    setattr(obj, name, None)
                except (AttributeError, tk.TclError):
                    pass
                continue
            if isinstance(value, (types.ModuleType, type, types.FunctionType,
                                  types.MethodType)):
                continue
            module = getattr(type(value), "__module__", "")
            if hasattr(value, "__dict__") and module not in ("builtins", "tkinter"):
                walk(value, depth + 1, seen)

    walk(owner, 0, set())


def cancel_after_events(widget: tk.Misc) -> None:
    """Widget interpreter'ındaki bekleyen `after` kayıtlarını iptal eder.

    Tkinter'da zamanlayıcıya bağlı Python callable, root destroy edildiğinde
    Tcl tarafından silinir; kuyrukta kalan olay sonra "invalid command name"
    gürültüsü üretir. Çıkış/test teardown öncesi olayları iptal etmek bunu
    önler. Geç kalmış veya zaten ateşlenmiş kayıtlar sessizce atlanır.
    """
    try:
        timer_ids = widget.tk.call("after", "info")
    except tk.TclError:
        return
    for timer_id in timer_ids or ():
        try:
            widget.after_cancel(timer_id)
        except tk.TclError:
            pass


def run_anim(
    widget: tk.Misc,
    ms: int,
    apply_fn: Any,
    done: Any = None,
    alive: Any = None,
) -> None:
    """`apply_fn(p)` çağrısını 0→1 arası karelerle yapar (p yumuşatılmış).

    Widget yok edilirse ya da `alive()` False dönerse sessizce durur.
    Animasyon kapalıysa tek karede son duruma atlar.
    """
    sw_mod = sys.modules.get("stock_widget")
    check_anim = getattr(sw_mod, "anim_enabled", anim_enabled) if sw_mod is not None else anim_enabled
    if ms <= 0 or not check_anim():
        try:
            apply_fn(1.0)
            if done:
                done()
        except tk.TclError:
            pass
        return

    frames = max(4, int(round(ms / float(ANIM_FRAME_MS))))
    state = {"n": 0}

    def tick() -> None:
        if alive is not None and not alive():
            return
        state["n"] += 1
        p = ease_out(min(1.0, state["n"] / float(frames)))
        try:
            apply_fn(p)
            if state["n"] < frames:
                widget.after(ANIM_FRAME_MS, tick)
            elif done:
                done()
        except tk.TclError:
            return

    tick()


def fade(
    win: tk.Tk | tk.Toplevel,
    start: float,
    end: float,
    ms: int,
    done: Any = None,
    alive: Any = None,
) -> None:
    """Pencere opaklığını `start`tan `end`e kaydırır."""
    run_anim(win, ms,
             lambda p: win.attributes("-alpha", start + (end - start) * p),
             done=done, alive=alive)


def pick_mono(root: tk.Tk) -> str:
    """Fiyatlar için sabit genişlikli (tabular) bir yazı tipi seçer."""
    try:
        fams = set(tkfont.families(root))
    except tk.TclError:
        return "Segoe UI"
    for f in ("Cascadia Mono", "Cascadia Code", "Consolas", "Courier New"):
        if f in fams:
            return f
    return "Segoe UI"


def show_undo_toast(
    owner: tk.Misc,
    message: str,
    on_undo: Any,
    *,
    scale: float = 1.0,
    duration_ms: int = 5000,
    width: int | None = None,
) -> tk.Toplevel:
    """Hover'da duraklayan geri sayımlı Geri Al (Undo) şeridi gösterir."""
    def s(v: float) -> int:
        return max(1, int(round(v * scale)))

    t = _THEME
    win = tk.Toplevel(owner)
    win.overrideredirect(True)
    win.attributes("-topmost", True)
    win.configure(bg=t.raised)
    native = apply_borderless_dwm(win, border_color=t.accent, small_round=True)
    if not native:
        win.configure(highlightthickness=1, highlightbackground=t.accent)

    body = tk.Frame(win, bg=t.raised)
    body.pack(fill="both", expand=True, padx=s(10), pady=(s(6), s(5)))
    tk.Label(
        body,
        text=message,
        bg=t.raised,
        fg=t.fg,
        font=ui_font(8),
        anchor="w",
    ).pack(side="left", fill="x", expand=True, padx=(0, s(6)))

    state: dict[str, Any] = {
        "remaining": float(max(500, duration_ms)),
        "total": float(max(500, duration_ms)),
        "paused": False,
        "after_id": None,
        "closed": False,
    }

    def close() -> None:
        if state["closed"]:
            return
        state["closed"] = True
        aid = state.get("after_id")
        if aid is not None:
            try:
                win.after_cancel(aid)
            except tk.TclError:
                pass
            state["after_id"] = None
        try:
            if win.winfo_exists():
                win.destroy()
        except tk.TclError:
            pass

    def trigger_undo() -> None:
        close()
        if callable(on_undo):
            on_undo()

    modern_button(
        body,
        text="Geri Al",
        bg=t.accent,
        fg=contrast_fg(t.accent),
        font=ui_font(7, "bold"),
        padx=s(8),
        pady=s(2),
        command=trigger_undo,
    ).pack(side="right", padx=(0, s(4)))

    close_lbl = tk.Label(
        body,
        text="✕",
        bg=t.raised,
        fg=t.dim,
        font=ui_font(8),
        cursor="hand2",
    )
    close_lbl.pack(side="right")
    close_lbl.bind("<Button-1>", lambda _e: close())

    bar_h = max(2, s(3))
    bar = tk.Canvas(win, height=bar_h, bg=t.track, highlightthickness=0, bd=0)
    bar.pack(fill="x")
    fill_id = bar.create_rectangle(0, 0, 1, bar_h, fill=t.accent, outline="")

    def _on_enter(_ev: Any = None) -> None:
        state["paused"] = True

    def _on_leave(_ev: Any = None) -> None:
        # Çocuk widget'a (örn. Geri Al butonu) geçerken Tk üst pencerede <Leave>
        # üretebilir; yalnızca imleç gerçekten pencere dışına çıktıysa devam ettir.
        try:
            px, py = win.winfo_pointerxy()
            wx, wy = win.winfo_rootx(), win.winfo_rooty()
            ww, wh = win.winfo_width(), win.winfo_height()
            if wx <= px < wx + ww and wy <= py < wy + wh:
                return
        except tk.TclError:
            pass
        state["paused"] = False

    win.bind("<Enter>", _on_enter)
    win.bind("<Leave>", _on_leave)
    win.bind("<Escape>", lambda _e: close())

    win.update_idletasks()
    ow = width or max(s(260), owner.winfo_width())
    oh = win.winfo_reqheight()
    ox = owner.winfo_rootx()
    oy = owner.winfo_rooty()
    o_height = owner.winfo_height()
    try:
        from win32_screen import monitor_work_area

        mx, my, mw, mh = monitor_work_area(ox + ow // 2, oy + o_height // 2)
    except Exception:
        mx, my, mw, mh = 0, 0, owner.winfo_screenwidth(), owner.winfo_screenheight()
    ox = max(mx + s(4), min(ox, mx + mw - ow - s(4)))
    ty = oy + o_height + s(6)
    if ty + oh > my + mh - s(6):
        ty = max(my + s(6), oy - oh - s(6))
    win.geometry("%dx%d+%d+%d" % (ow, oh, ox, ty))
    bar.coords(fill_id, 0, 0, ow, bar_h)

    step_ms = 50

    def _tick() -> None:
        if state["closed"] or not win.winfo_exists():
            return
        if not state["paused"]:
            state["remaining"] -= step_ms
            if state["remaining"] <= 0:
                close()
                return
            frac = max(0.0, state["remaining"] / state["total"])
            bw = max(1, bar.winfo_width() or ow)
            try:
                bar.coords(fill_id, 0, 0, int(round(bw * frac)), bar_h)
            except tk.TclError:
                return
        try:
            state["after_id"] = win.after(step_ms, _tick)
        except tk.TclError:
            pass

    state["after_id"] = win.after(step_ms, _tick)
    win._undo_state = state  # type: ignore[attr-defined]
    win._undo_trigger = trigger_undo  # type: ignore[attr-defined]
    win._undo_close = close  # type: ignore[attr-defined]
    return win
