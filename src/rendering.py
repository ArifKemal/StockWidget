"""PIL tabanlı sparkline ve mum grafiği render yardımcıları (Tk yok).

`stock_widget.py`'den ayrılan saf görsel üretim katmanı. Fonksiyonlar PIL
`Image` döndürür; Tk `PhotoImage` dönüşümü çağıran tarafta kalır.
"""

from collections.abc import Sequence
import math
from typing import Any

RESAMPLE_LANCZOS: Any
RESAMPLE_NEAREST: Any
try:
    from PIL import Image, ImageChops, ImageDraw
    try:
        RESAMPLE_LANCZOS = Image.Resampling.LANCZOS
        RESAMPLE_NEAREST = Image.Resampling.NEAREST
    except AttributeError:
        RESAMPLE_LANCZOS = getattr(Image, "LANCZOS")
        RESAMPLE_NEAREST = getattr(Image, "NEAREST")
except ImportError:  # PIL opsiyonel; çağıran taraf PIL_AVAILABLE kontrol eder
    Image = ImageChops = ImageDraw = None  # type: ignore[assignment]
    RESAMPLE_LANCZOS = None
    RESAMPLE_NEAREST = None


def _hex_rgb(color: str) -> tuple[int, int, int]:
    h = (color or "#000000").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    except (ValueError, IndexError):
        return (128, 128, 128)


def _require_pil() -> None:
    if Image is None or ImageDraw is None or ImageChops is None:
        raise RuntimeError("Pillow gerekli")


def render_spark(values: Sequence[float | None], w: float, h: float, color: str, fill: str | None = None,
                 ref: float | None = None, grid: str | None = None, grid_lines: int = 0,
                 volumes: Sequence[float | None] | None = None, ss: int = 4, dot: bool = True,
                 dim_color: str = "#777777") -> Any:
    """PIL ile anti-aliased sparkline (w x h piksel) üretir."""
    _require_pil()
    w, h = max(1, int(w)), max(1, int(h))
    if not values or len(values) < 2:
        return Image.new("RGBA", (w, h), (0, 0, 0, 0))
    vals = [v for v in values if v is not None]
    if len(vals) < 2:
        return Image.new("RGBA", (w, h), (0, 0, 0, 0))
    W, H = w * ss, h * ss
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    bounds = list(vals) + ([ref] if ref is not None else [])
    lo, hi = min(bounds), max(bounds)
    rng = (hi - lo) or 1.0
    n = len(vals)
    rgb = _hex_rgb(color)

    def yy(v: Any) -> Any:
        return (H - 1) - (v - lo) / rng * (H - 1)

    pts = [(i / float(n - 1) * (W - 1), yy(v)) for i, v in enumerate(vals)]

    if fill:
        poly = pts + [(W - 1, H - 1), (0, H - 1)]
        mask = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask).polygon(poly, fill=255)
        grad_bytes = bytes(int(115 * (1.0 - y / float(H))) for y in range(H))
        grad = Image.frombytes("L", (1, H), grad_bytes).resize((W, H), RESAMPLE_NEAREST)
        alpha = ImageChops.multiply(mask, grad)
        layer = Image.new("RGBA", (W, H), _hex_rgb(fill) + (0,))
        layer.putalpha(alpha)
        img = Image.alpha_composite(img, layer)
        d = ImageDraw.Draw(img)

    if grid and grid_lines:
        grgb = _hex_rgb(grid)
        for k in range(1, grid_lines + 1):
            gy = (H - 1) * k / float(grid_lines + 1)
            d.line([(0, gy), (W - 1, gy)], fill=grgb + (60,),
                   width=max(1, ss // 2))

    if volumes:
        vol = list(volumes[:len(vals)])
        vmax = max([v for v in vol if v] or [1.0])
        vb = H * 0.22
        bw = max(1, int(round((W - 1) / float(max(1, n)) * 0.55)))
        vrgb = _hex_rgb(fill or color)
        for i, v in enumerate(vol):
            if not v:
                continue
            x = i / float(n - 1) * (W - 1)
            bh = (v / float(vmax)) * vb
            d.rectangle([x - bw, H - 1 - bh, x + bw, H - 1],
                        fill=vrgb + (55,))

    if ref is not None:
        ry = yy(ref)
        dash, x, drgb = max(2, ss * 2), 0, _hex_rgb(dim_color)
        while x < W:
            d.line([(x, ry), (min(W - 1, x + dash), ry)],
                   fill=drgb + (150,), width=max(1, ss // 2))
            x += dash * 2

    d.line(pts, fill=rgb + (255,), width=max(1, int(round(1.6 * ss))),
           joint="curve")
    if dot:
        r = max(2, int(round(2 * ss)))
        ex, ey = pts[-1]
        d.ellipse([ex - r, ey - r, ex + r, ey + r], fill=rgb + (255,))
    return img.resize((w, h), RESAMPLE_LANCZOS)


def render_candles(ohlc: Sequence[tuple[float, float, float, float]], w: float, h: float,
                   up_color: str, down_color: str, grid: str | None = None,
                   grid_lines: int = 0, ss: int = 4) -> Any:
    """PIL ile anti-aliased mum (candlestick) grafiği."""
    _require_pil()
    w, h = max(1, int(w)), max(1, int(h))
    if not ohlc or len(ohlc) < 2:
        return Image.new("RGBA", (w, h), (0, 0, 0, 0))
    W, H = w * ss, h * ss
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    lo = min(c[2] for c in ohlc)
    hi = max(c[1] for c in ohlc)
    rng = (hi - lo) or 1.0

    def yy(v: Any) -> Any:
        return (H - 1) - (v - lo) / rng * (H - 1)

    if grid and grid_lines:
        grgb = _hex_rgb(grid)
        for k in range(1, grid_lines + 1):
            gy = (H - 1) * k / float(grid_lines + 1)
            d.line([(0, gy), (W - 1, gy)], fill=grgb + (60,),
                   width=max(1, ss // 2))

    n = len(ohlc)
    slot = (W - 1) / float(n)
    bw = max(ss, int(round(slot * 0.6)))
    up = _hex_rgb(up_color)
    down = _hex_rgb(down_color)
    wick = max(1, ss // 2)
    for i, (o, hh, ll, c) in enumerate(ohlc):
        x = (i + 0.5) * slot
        col = up if c >= o else down
        d.line([(x, yy(hh)), (x, yy(ll))], fill=col + (210,), width=wick)
        top = min(yy(o), yy(c))
        bot = max(yy(o), yy(c))
        if bot - top < ss:
            bot = top + ss
        d.rectangle([x - bw / 2.0, top, x + bw / 2.0, bot],
                    fill=col + (230,))
    return img.resize((w, h), RESAMPLE_LANCZOS)


def _draw_dashed_polyline(
    draw: Any,
    pts: Sequence[tuple[float, float]],
    color_rgba: tuple[int, int, int, int],
    width: int,
    dash_on: float,
    dash_off: float,
) -> None:
    """Çoklu çizgi boyunca gerçek mesafe tabanlı kesikli çizgi çizer."""
    if len(pts) < 2:
        return
    on_len = max(1.0, float(dash_on))
    off_len = max(1.0, float(dash_off))
    drawing = True
    rem = on_len
    for idx in range(len(pts) - 1):
        x0, y0 = pts[idx]
        x1, y1 = pts[idx + 1]
        dx = x1 - x0
        dy = y1 - y0
        seg_len = math.hypot(dx, dy)
        if seg_len <= 1e-6:
            continue
        ux, uy = dx / seg_len, dy / seg_len
        pos = 0.0
        while pos < seg_len - 1e-6:
            step = min(rem, seg_len - pos)
            nx0, ny0 = x0 + ux * pos, y0 + uy * pos
            nx1, ny1 = x0 + ux * (pos + step), y0 + uy * (pos + step)
            if drawing:
                draw.line([(nx0, ny0), (nx1, ny1)], fill=color_rgba, width=width)
            pos += step
            rem -= step
            if rem <= 1e-6:
                drawing = not drawing
                rem = on_len if drawing else off_len


def render_polyline_layer(
    w: float,
    h: float,
    series: Sequence[dict[str, Any]],
    ss: int = 4,
) -> Any:
    """Bir veya daha fazla düz/kesikli eğriyi tek şeffaf PIL katmanında 4x anti-aliased çizer.

    Her seri sözlüğü:
      - points: [(x, y), ...] (mantıksal 0..w, 0..h koordinatları)
      - color: "#rrggbb"
      - width: float (varsayılan 1.3)
      - dash: (on, off) | None (mantıksal piksel)
      - alpha: int 0..255 (varsayılan 255)
      - end_dot: float | None (son nokta yarıçapı)
      - end_dot_outline: str | None (son nokta dış halka rengi)
    """
    _require_pil()
    wi, hi = max(1, int(round(w))), max(1, int(round(h)))
    W, H = wi * ss, hi * ss
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for item in series:
        raw_pts = item.get("points") or ()
        if len(raw_pts) < 2:
            continue
        pts = [(float(x) * ss, float(y) * ss) for x, y in raw_pts]
        rgb = _hex_rgb(str(item.get("color") or "#ffffff"))
        alpha = max(0, min(255, int(item.get("alpha", 255))))
        rgba = rgb + (alpha,)
        lw = max(1, int(round(float(item.get("width", 1.3)) * ss)))
        dash = item.get("dash")
        if dash and len(dash) == 2:
            _draw_dashed_polyline(d, pts, rgba, lw, float(dash[0]) * ss, float(dash[1]) * ss)
        else:
            d.line(pts, fill=rgba, width=lw, joint="curve")
        end_dot = item.get("end_dot")
        if end_dot:
            r = max(2.0, float(end_dot) * ss)
            ex, ey = pts[-1]
            outline_hex = item.get("end_dot_outline")
            if outline_hex:
                orad = r + max(1.0, float(ss))
                orgba = _hex_rgb(str(outline_hex)) + (255,)
                d.ellipse([ex - orad, ey - orad, ex + orad, ey + orad], fill=orgba)
            d.ellipse([ex - r, ey - r, ex + r, ey + r], fill=rgba)
    return img.resize((wi, hi), RESAMPLE_LANCZOS)


def render_area_curve(
    w: float,
    h: float,
    pts: Sequence[tuple[float, float]],
    base_y: float,
    line_hex: str,
    bg_hex: str,
    fill: bool = True,
    line_width: float = 1.8,
    dot_radius: float = 2.5,
    ss: int = 4,
) -> Any:
    """PIL ile 4x anti-aliased alan dolgulu eğri + bitiş noktası (portföy/log grafikler)."""
    _require_pil()
    wi, hi = max(1, int(round(w))), max(1, int(round(h)))
    if len(pts) < 2:
        return Image.new("RGBA", (wi, hi), (0, 0, 0, 0))
    W, H = wi * ss, hi * ss
    spts = [(float(x) * ss, float(y) * ss) for x, y in pts]
    sbase = float(base_y) * ss
    lr, lg, lb = _hex_rgb(line_hex)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if fill:
        poly = list(spts) + [(spts[-1][0], sbase), (spts[0][0], sbase)]
        mask = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask).polygon(poly, fill=255)
        min_y = max(0, int(min(y for _x, y in spts)))
        max_y = max(min_y + 1, min(H, int(round(sbase))))
        span = float(max_y - min_y)
        grad = Image.new("RGBA", (1, H), (0, 0, 0, 0))
        px = grad.load()
        if px is not None:
            for y in range(min_y, max_y):
                t = 1.0 - (y - min_y) / span
                alpha = int(round(12 + 78 * (t ** 1.4)))
                px[0, y] = (lr, lg, lb, alpha)
        grad = grad.resize((W, H))
        img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)
    lw = max(1, int(round(line_width * ss)))
    d.line(spts, fill=(lr, lg, lb, 255), width=lw, joint="curve")
    if dot_radius > 0:
        r = max(2.0, dot_radius * ss)
        ex, ey = spts[-1]
        orad = r + max(1.0, float(ss))
        br, bg, bb = _hex_rgb(bg_hex)
        d.ellipse([ex - orad, ey - orad, ex + orad, ey + orad], fill=(br, bg, bb, 255))
        d.ellipse([ex - r, ey - r, ex + r, ey + r], fill=(lr, lg, lb, 255))
    return img.resize((wi, hi), RESAMPLE_LANCZOS)


