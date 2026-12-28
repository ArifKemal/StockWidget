"""Özel tema renk matematiği, şema doğrulama ve kart düzeni şablonları (Tk yok).

6 ana tohum renkten (card, fg, accent, green, red, amber) 20 tokenlık tam bir
`Theme` paletini açık/koyu arka plan duyarlı olarak türetir; WCAG 2.1 kontrast
oranını hesaplar; özel temaları JSON olarak dışa/içe aktarır ve kart düzeni
şablonlarını (`classic`, `minimal`, `trader`) tanımlar.
"""

from __future__ import annotations

import colorsys
import ctypes
import json
import os
import re
from typing import Any

THEME_TOKEN_KEYS: tuple[str, ...] = (
    "card",
    "fg",
    "muted",
    "dim",
    "divider",
    "hover",
    "green",
    "green_dim",
    "red",
    "red_dim",
    "amber",
    "accent",
    "raised",
    "track",
    "menu_bg",
    "menu_active",
    "btn",
    "btn_hover",
    "accent_hover",
    "entry_border",
)

SEED_KEYS: tuple[str, ...] = ("card", "fg", "accent", "green", "red", "amber")

CUSTOM_PREFIX = "custom:"
MAX_CUSTOM_THEMES = 20

_HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")
_SLUG_RE = re.compile(r"[^a-z0-9]+")

DEFAULT_SEEDS: dict[str, str] = {
    "card": "#14161b",
    "fg": "#f2f3f5",
    "accent": "#4c8dff",
    "green": "#3ddc84",
    "red": "#f26464",
    "amber": "#e8b13f",
}

LAYOUT_DEFAULTS: dict[str, Any] = {
    "card_width": 300,
    "badge_style": "pill",
    "corner_radius": 14,
    "ui_font_family": "",
    "mono_font_family": "",
    "show_color_stripe": True,
    "show_sparkline": True,
    "show_spark_volume": True,
    "show_company_name": True,
    "show_row_pl": True,
    "show_portfolio_footer": True,
    "tab_strip_mode": "auto",
}

LAYOUT_PRESETS: dict[str, dict[str, Any]] = {
    "classic": {
        "card_width": 300,
        "badge_style": "pill",
        "corner_radius": 14,
        "density": "normal",
        "show_color_stripe": True,
        "show_sparkline": True,
        "show_spark_volume": True,
        "show_company_name": True,
        "show_row_pl": True,
        "show_portfolio_footer": True,
    },
    "minimal": {
        "card_width": 244,
        "badge_style": "minimal",
        "corner_radius": 10,
        "density": "compact",
        "show_color_stripe": False,
        "show_sparkline": False,
        "show_spark_volume": False,
        "show_company_name": False,
        "show_row_pl": False,
        "show_portfolio_footer": False,
    },
    "trader": {
        "card_width": 352,
        "badge_style": "square",
        "corner_radius": 6,
        "density": "normal",
        "show_color_stripe": True,
        "show_sparkline": True,
        "show_spark_volume": True,
        "show_company_name": True,
        "show_row_pl": True,
        "show_portfolio_footer": True,
    },
}

CURATED_UI_FONTS: tuple[str, ...] = (
    "Segoe UI",
    "Segoe UI Variable",
    "Calibri",
    "Bahnschrift",
    "Verdana",
    "Trebuchet MS",
    "Arial",
    "Tahoma",
)

CURATED_MONO_FONTS: tuple[str, ...] = (
    "Cascadia Mono",
    "Consolas",
    "JetBrains Mono",
    "Fira Code",
    "Lucida Console",
    "Courier New",
)


def normalize_hex(value: Any, fallback: str | None = None) -> str | None:
    """`#rrggbb` biçimine çevirir; geçersizse `fallback` döndürür."""
    if not isinstance(value, str):
        return fallback
    m = _HEX_RE.match(value.strip())
    if not m:
        return fallback
    return "#" + m.group(1).lower()


def is_valid_hex(value: Any) -> bool:
    return normalize_hex(value) is not None


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    norm = normalize_hex(hex_color, "#14161b") or "#14161b"
    return (int(norm[1:3], 16), int(norm[3:5], 16), int(norm[5:7], 16))


def rgb_to_hex(r: float, g: float, b: float) -> str:
    ri = max(0, min(255, int(round(r))))
    gi = max(0, min(255, int(round(g))))
    bi = max(0, min(255, int(round(b))))
    return "#%02x%02x%02x" % (ri, gi, bi)


def mix_hex(a: str, b: str, t: float) -> str:
    """`a` renginden `b` rengine `t` (0..1) oranında doğrusal karışım."""
    t = max(0.0, min(1.0, float(t)))
    ar, ag, ab = hex_to_rgb(a)
    br, bg, bb = hex_to_rgb(b)
    return rgb_to_hex(ar + (br - ar) * t, ag + (bg - ag) * t, ab + (bb - ab) * t)


def relative_luminance(hex_color: str) -> float:
    """WCAG 2.1 göreli parlaklık (0.0 siyah .. 1.0 beyaz)."""
    r, g, b = hex_to_rgb(hex_color)

    def _lin(ch: int) -> float:
        c = ch / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast_ratio(c1: str, c2: str) -> float:
    """İki renk arasındaki WCAG 2.1 kontrast oranı (1.0 .. 21.0)."""
    l1 = relative_luminance(c1)
    l2 = relative_luminance(c2)
    hi, lo = (l1, l2) if l1 >= l2 else (l2, l1)
    return (hi + 0.05) / (lo + 0.05)


def is_light_bg(hex_color: str) -> bool:
    return relative_luminance(hex_color) > 0.36


def wcag_level(fg: str, bg: str) -> tuple[float, str]:
    """(oran, seviye) döndürür; seviye: 'AAA' | 'AA' | 'LOW'."""
    ratio = contrast_ratio(fg, bg)
    if ratio >= 7.0:
        return (ratio, "AAA")
    if ratio >= 4.5:
        return (ratio, "AA")
    return (ratio, "LOW")


def extract_seeds(palette: dict[str, Any] | None) -> dict[str, str]:
    """Tam bir paletten 6 ana tohum rengi çıkarır."""
    src = palette or {}
    return {
        k: (normalize_hex(src.get(k), DEFAULT_SEEDS[k]) or DEFAULT_SEEDS[k])
        for k in SEED_KEYS
    }


def derive_palette(
    seeds: dict[str, Any] | None,
    overrides: dict[str, Any] | None = None,
) -> dict[str, str]:
    """6 tohum renkten açık/koyu duyarlı tam 20 tokenlık Theme sözlüğü türetir."""
    s = extract_seeds(seeds)
    card = s["card"]
    fg = s["fg"]
    accent = s["accent"]
    green = s["green"]
    red = s["red"]
    amber = s["amber"]
    light = is_light_bg(card)

    if light:
        raised = mix_hex(card, "#000000", 0.04)
        hover = mix_hex(card, "#000000", 0.07)
        divider = mix_hex(card, fg, 0.14)
        muted = mix_hex(fg, card, 0.36)
        dim = mix_hex(fg, card, 0.56)
        green_dim = mix_hex(card, green, 0.18)
        red_dim = mix_hex(card, red, 0.15)
        track = mix_hex(card, fg, 0.12)
        menu_bg = mix_hex(card, "#ffffff", 0.60)
        menu_active = mix_hex(card, accent, 0.14)
        btn = mix_hex(card, fg, 0.08)
        btn_hover = mix_hex(card, fg, 0.14)
        accent_hover = mix_hex(accent, "#000000", 0.14)
        entry_border = mix_hex(card, fg, 0.22)
    else:
        raised = mix_hex(card, "#ffffff", 0.045)
        hover = mix_hex(card, "#ffffff", 0.075)
        divider = mix_hex(card, fg, 0.13)
        muted = mix_hex(fg, card, 0.38)
        dim = mix_hex(fg, card, 0.58)
        green_dim = mix_hex(card, green, 0.18)
        red_dim = mix_hex(card, red, 0.18)
        track = mix_hex(card, "#ffffff", 0.10)
        menu_bg = mix_hex(card, "#ffffff", 0.03)
        menu_active = mix_hex(card, accent, 0.22)
        btn = mix_hex(card, "#ffffff", 0.085)
        btn_hover = mix_hex(card, "#ffffff", 0.14)
        accent_hover = mix_hex(accent, "#ffffff", 0.14)
        entry_border = mix_hex(card, fg, 0.20)

    out: dict[str, str] = {
        "card": card,
        "fg": fg,
        "muted": muted,
        "dim": dim,
        "divider": divider,
        "hover": hover,
        "green": green,
        "green_dim": green_dim,
        "red": red,
        "red_dim": red_dim,
        "amber": amber,
        "accent": accent,
        "raised": raised,
        "track": track,
        "menu_bg": menu_bg,
        "menu_active": menu_active,
        "btn": btn,
        "btn_hover": btn_hover,
        "accent_hover": accent_hover,
        "entry_border": entry_border,
    }
    if isinstance(overrides, dict):
        for k, v in overrides.items():
            if k in out:
                norm = normalize_hex(v)
                if norm is not None:
                    out[k] = norm
    return out


def slugify_theme_name(name: str) -> str:
    """Kullanıcı tema adından güvenli `custom:<slug>` anahtarı üretir."""
    raw = (name or "").strip().lower()
    tr_map = str.maketrans("çğıöşü", "cgiosu")
    slug = _SLUG_RE.sub("-", raw.translate(tr_map)).strip("-")
    if not slug:
        slug = "ozel"
    return CUSTOM_PREFIX + slug[:28]


def clean_custom_themes(raw: Any) -> dict[str, dict[str, Any]]:
    """`config.json` içindeki `custom_themes` sözlüğünü doğrular ve normalize eder.

    Dönüş biçimi:
        {"custom:nord": {"label": "Nord", "palette": {20 token}}}
    """
    if not isinstance(raw, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for key, entry in raw.items():
        if len(out) >= MAX_CUSTOM_THEMES:
            break
        if not isinstance(key, str) or not isinstance(entry, dict):
            continue
        label_raw = entry.get("label")
        label = (
            str(label_raw).strip()[:24]
            if isinstance(label_raw, str) and label_raw.strip()
            else key.removeprefix(CUSTOM_PREFIX).replace("-", " ").title()[:24]
        )
        if not label:
            continue
        norm_key = (
            key.strip().lower()
            if key.strip().lower().startswith(CUSTOM_PREFIX)
            else slugify_theme_name(label)
        )
        if len(norm_key) <= len(CUSTOM_PREFIX):
            norm_key = slugify_theme_name(label)
        raw_pal = entry.get("palette")
        if not isinstance(raw_pal, dict):
            # Eski/düz şema uyumluluğu: doğrudan tokenlar entry içinde olabilir
            raw_pal = entry
        seeds = extract_seeds(raw_pal)
        palette = derive_palette(seeds, overrides=raw_pal)
        out[norm_key] = {"label": label, "palette": palette}
    return out


def export_theme_json(label: str, palette: dict[str, Any]) -> str:
    """Özel temayı paylaşılabilir, temiz JSON metni olarak dışa aktarır."""
    clean_label = (label or "Custom Theme").strip()[:24] or "Custom Theme"
    seeds = extract_seeds(palette)
    full = derive_palette(seeds, overrides=palette)
    payload = {
        "stockwidget_theme": 1,
        "label": clean_label,
        "palette": full,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def import_theme_json(text: str) -> tuple[str | None, dict[str, str] | None, str | None]:
    """Paylaşılan tema JSON'unu ayrıştırır.

    Dönüş: `(label, palette_20_tokens, error_msg)`.
    """
    if not isinstance(text, str) or not text.strip():
        return (None, None, "Tema JSON metni boş.")
    try:
        data = json.loads(text)
    except ValueError:
        return (None, None, "Geçersiz JSON biçimi.")
    if not isinstance(data, dict):
        return (None, None, "Tema JSON nesne olmalıdır.")
    pal_candidate = data.get("palette")
    raw_pal: dict[str, Any] = pal_candidate if isinstance(pal_candidate, dict) else data
    valid_count = sum(1 for k in SEED_KEYS if is_valid_hex(raw_pal.get(k)))
    if valid_count < 2:
        return (None, None, "En az arka plan ve metin hex rengi gerekli.")
    label_raw = data.get("label") or data.get("name") or "İçe aktarılan"
    label = str(label_raw).strip()[:24] or "İçe aktarılan"
    seeds = extract_seeds(raw_pal)
    palette = derive_palette(seeds, overrides=raw_pal)
    return (label, palette, None)


def get_windows_wallpaper_path() -> str | None:
    """Aktif Windows masaüstü duvar kağıdının dosya yolunu döndürür (yoksa None)."""
    try:
        buf = ctypes.create_unicode_buffer(520)
        ok = ctypes.windll.user32.SystemParametersInfoW(0x0073, len(buf), buf, 0)
        if ok:
            path = buf.value.strip()
            if path and os.path.isfile(path):
                return path
    except (AttributeError, OSError, ValueError):
        pass
    return None


def _color_saturation(rgb: tuple[int, int, int]) -> float:
    _h, _l, s = colorsys.rgb_to_hls(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
    return s


def _tune_accent_for_bg(accent_hex: str, card_hex: str) -> str:
    """Vurgu rengini arka plan üzerinde okunaklı (kontrast >= 3.2) hale getirir."""
    if contrast_ratio(accent_hex, card_hex) >= 3.2:
        return accent_hex
    r, g, b = hex_to_rgb(accent_hex)
    h, lum, sat = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    light_bg = is_light_bg(card_hex)
    sat = max(sat, 0.55)
    for step in range(1, 14):
        cand_l = max(0.22, lum - step * 0.05) if light_bg else min(0.76, lum + step * 0.05)
        cr, cg, cb = colorsys.hls_to_rgb(h, cand_l, sat)
        cand = rgb_to_hex(cr * 255.0, cg * 255.0, cb * 255.0)
        if contrast_ratio(cand, card_hex) >= 3.4:
            return cand
    return "#1a73e8" if light_bg else "#58a6ff"


def extract_palette_from_image(
    source: str | Any,
) -> tuple[dict[str, str] | None, dict[str, str] | None, str | None]:
    """Bir görselden (yol veya PIL.Image) 6 tohum + 20 tokenlık dengeli tema çıkarır.

    Dönüş: `(seeds, palette_20_tokens, error_msg)`.
    """
    try:
        from PIL import Image
    except Exception:
        return (None, None, "Pillow yüklü değil.")

    img: Any = None
    close_after = False
    try:
        if isinstance(source, str):
            if not source.strip() or not os.path.isfile(source):
                return (None, None, "Görsel dosyası bulunamadı.")
            img = Image.open(source)
            close_after = True
        elif hasattr(source, "convert") and hasattr(source, "resize"):
            img = source
        else:
            return (None, None, "Geçersiz görsel kaynağı.")

        small = img.convert("RGB").resize((96, 96), getattr(Image, "Resampling", Image).BILINEAR)
        quant = small.quantize(colors=12, method=getattr(Image, "Quantize", Image).MEDIANCUT)
        raw_pal = quant.getpalette() or []
        hist = quant.getcolors() or []
        if not hist:
            return (None, None, "Görselden renk çıkarılamadı.")

        ranked: list[tuple[int, tuple[int, int, int]]] = []
        for count, idx in sorted(hist, reverse=True):
            base = int(idx) * 3
            if base + 2 < len(raw_pal):
                ranked.append((int(count), (raw_pal[base], raw_pal[base + 1], raw_pal[base + 2])))
        if not ranked:
            return (None, None, "Görselden renk çıkarılamadı.")

        # 1. Arka plan (card): en baskın renk, göz yormaması için hafif yumuşatılır
        dom_rgb = ranked[0][1]
        dom_hex = rgb_to_hex(*dom_rgb)
        light_mode = relative_luminance(dom_hex) > 0.42
        if light_mode:
            card = mix_hex(dom_hex, "#f6f7fa", 0.62)
            fg = "#161920"
            green, red, amber = "#0f9d58", "#d93025", "#b26a00"
        else:
            card = mix_hex(dom_hex, "#0e1015", 0.52)
            fg = "#f2f4f8"
            green, red, amber = "#3ddc84", "#ff5a5f", "#e8b13f"

        # 2. Vurgu (accent): en doygun ve arka plandan belirgin renk
        best_accent = "#1a73e8" if light_mode else "#4c8dff"
        best_score = -1.0
        for count, rgb in ranked:
            sat = _color_saturation(rgb)
            c_hex = rgb_to_hex(*rgb)
            dist = abs(relative_luminance(c_hex) - relative_luminance(card))
            score = sat * 1.4 + dist * 0.6 + (0.15 if count > 120 else 0.0)
            if sat >= 0.22 and score > best_score:
                best_score = score
                best_accent = c_hex
        accent = _tune_accent_for_bg(best_accent, card)

        seeds = {
            "card": card,
            "fg": fg,
            "accent": accent,
            "green": green,
            "red": red,
            "amber": amber,
        }
        return (seeds, derive_palette(seeds), None)
    except Exception:
        return (None, None, "Görsel okunamadı.")
    finally:
        if close_after and img is not None:
            try:
                img.close()
            except Exception:
                pass

