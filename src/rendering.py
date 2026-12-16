"""PIL tabanlı sparkline ve mum grafiği render yardımcıları (Tk yok).

`stock_widget.py`'den ayrılan saf görsel üretim katmanı. Fonksiyonlar PIL
`Image` döndürür; Tk `PhotoImage` dönüşümü çağıran tarafta kalır.
"""

from collections.abc import Sequence
from typing import Any

RESAMPLE_LANCZOS: Any
try:
    from PIL import Image, ImageChops, ImageDraw
    try:
        RESAMPLE_LANCZOS = Image.Resampling.LANCZOS
    except AttributeError:
        RESAMPLE_LANCZOS = getattr(Image, "LANCZOS")
except ImportError:  # PIL opsiyonel; çağıran taraf PIL_AVAILABLE kontrol eder
    Image = ImageChops = ImageDraw = None  # type: ignore[assignment]
    RESAMPLE_LANCZOS = None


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
        grad = Image.new("L", (W, H))
        gd = ImageDraw.Draw(grad)
        for y in range(H):
            gd.line([(0, y), (W, y)], fill=int(115 * (1.0 - y / float(H))))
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


