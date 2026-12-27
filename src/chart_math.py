"""Saf grafik hesapları.

Bu modül Tk, PIL veya ağ bağımlılığı taşımaz; grafik paneli ve testler
tarafından paylaşılır. `stock_widget.py` eski API'yi yeniden dışa aktarır.
"""
import math


def chart_price_at(y, y1, y2, lo, hi, log=False):
    """Grafikteki Y koordinatını fiyata çevirir; aralık dışında None."""
    if y2 <= y1 or hi <= lo or y < y1 or y > y2:
        return None
    ratio = (y - y1) / float(y2 - y1)
    if log and lo > 0:
        llo, lhi = math.log10(lo), math.log10(hi)
        return 10 ** (lhi - ratio * (lhi - llo))
    return hi - ratio * (hi - lo)


def zoom_bounds(count, start_frac, end_frac):
    """Grafik seçim oranlarını (dahil) indeks aralığına çevirir."""
    if count < 4:
        return None
    lo = max(0.0, min(1.0, min(start_frac, end_frac)))
    hi = max(0.0, min(1.0, max(start_frac, end_frac)))
    first = int(round(lo * (count - 1)))
    last = int(round(hi * (count - 1)))
    if last - first < 3:
        return None
    return first, last


def sma(values, period=20):
    """Basit hareketli ortalama; ilk `period-1` nokta None."""
    if period <= 0:
        return [None] * len(values)
    out = [None] * len(values)
    total = 0.0
    for index, value in enumerate(values):
        total += value
        if index >= period:
            total -= values[index - period]
        if index >= period - 1:
            out[index] = total / period
    return out


def benchmark_symbol(profile):
    """Profil için karşılaştırma sembolü."""
    return {"tr": "XU100.IS", "crypto": "BTC-USD"}.get(profile or "", "SPY")


def downsample_ohlc(ohlc, max_n=70):
    """Mum grafiği için OHLC listesini max_n kovaya indirger."""
    n = len(ohlc)
    if n <= max_n:
        return list(ohlc)
    out = []
    for k in range(max_n):
        a = int(k * n / float(max_n))
        b = int((k + 1) * n / float(max_n))
        chunk = ohlc[a:b]
        if not chunk:
            continue
        out.append((chunk[0][0], max(x[1] for x in chunk),
                    min(x[2] for x in chunk), chunk[-1][3]))
    return out


def downsample_ohlc_with_times(ohlc, times, max_n=70):
    """OHLC listesini indirgerken paralel zaman damgalarını da korur.

    Her kovanın zamanı ilk elemanın damgasıdır; kova boşsa atlanır.
    `times` kısaysa eksik damgalar eklenmez — çağıran indeks üstünü
    kendisi denetler.
    """
    n = len(ohlc)
    if n <= max_n:
        return list(ohlc), list(times)
    candles = []
    stamps = []
    for k in range(max_n):
        a = int(k * n / float(max_n))
        b = int((k + 1) * n / float(max_n))
        chunk = ohlc[a:b]
        if not chunk:
            continue
        candles.append((chunk[0][0], max(x[1] for x in chunk),
                        min(x[2] for x in chunk), chunk[-1][3]))
        if a < len(times):
            stamps.append(times[a])
    return candles, stamps


def measure_range(closes, times, idx1, idx2):
    """İki grafik noktası arasındaki fiyat değişimi ve süre ölçümü.

    Dönüş: `{"i1", "i2", "p1", "p2", "abs_diff", "pct_diff", "bars", "seconds"}`
    veya geçersizse None.
    """
    n = len(closes or ())
    if n < 2:
        return None
    a = max(0, min(n - 1, int(idx1)))
    b = max(0, min(n - 1, int(idx2)))
    if a == b:
        return None
    if a > b:
        a, b = b, a
    try:
        p1 = float(closes[a])
        p2 = float(closes[b])
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(p1) and math.isfinite(p2)) or p1 == 0.0:
        return None
    abs_diff = p2 - p1
    pct_diff = (abs_diff / abs(p1)) * 100.0
    seconds = None
    if times and a < len(times) and b < len(times):
        t1, t2 = times[a], times[b]
        if t1 is not None and t2 is not None:
            try:
                seconds = max(0.0, float(t2) - float(t1))
            except (TypeError, ValueError):
                seconds = None
    return {
        "i1": a,
        "i2": b,
        "p1": p1,
        "p2": p2,
        "abs_diff": abs_diff,
        "pct_diff": pct_diff,
        "bars": b - a,
        "seconds": seconds,
    }


def format_span(seconds, bars, english=False):
    """Ölçüm aralığı için kısa süre metni (örn. `12g` / `12d`, `2s 15dk` / `2h 15m`)."""
    if seconds is not None and seconds >= 60:
        mins = int(round(seconds / 60.0))
        if mins < 60:
            return "%d%s" % (mins, "m" if english else "dk")
        hours = mins // 60
        rem_m = mins % 60
        if hours < 36:
            if rem_m:
                return "%d%s %d%s" % (
                    hours, "h" if english else "sa", rem_m, "m" if english else "dk"
                )
            return "%d%s" % (hours, "h" if english else "sa")
        days = int(round(seconds / 86400.0))
        return "%d%s" % (max(1, days), "d" if english else "g")
    return "%d bar" % int(bars)


def squarified_treemap(weights, x, y, w, h):
    """Bruls-Huizing-van Wijk squarified treemap yerleşimi.

    `weights`: pozitif ağırlık listesi (orijinal indeks sırası korunur).
    Dönüş: `[(orig_index, x1, y1, x2, y2), ...]`
    """
    if not weights or w <= 0 or h <= 0:
        return []
    indexed = [
        (i, float(wt))
        for i, wt in enumerate(weights)
        if wt is not None and float(wt) > 0
    ]
    if not indexed:
        return []
    indexed.sort(key=lambda item: item[1], reverse=True)
    total = sum(wt for _, wt in indexed)
    if total <= 0:
        return []
    scale = (float(w) * float(h)) / total
    items = [(i, wt * scale) for i, wt in indexed]

    rects = []
    rx, ry, rw, rh = float(x), float(y), float(w), float(h)

    def _worst(row, side):
        if not row or side <= 0:
            return float("inf")
        s = sum(a for _, a in row)
        if s <= 0:
            return float("inf")
        rmax = max(a for _, a in row)
        rmin = min(a for _, a in row)
        s2 = s * s
        w2 = side * side
        return max((w2 * rmax) / s2, s2 / (w2 * rmin))

    def _layout_row(row):
        nonlocal rx, ry, rw, rh
        row_area = sum(a for _, a in row)
        if row_area <= 0:
            return
        if rw >= rh:
            col_w = row_area / rh if rh > 0 else 0.0
            cy = ry
            for idx, area in row:
                ch = area / col_w if col_w > 0 else 0.0
                rects.append((idx, rx, cy, rx + col_w, cy + ch))
                cy += ch
            rx += col_w
            rw = max(0.0, rw - col_w)
        else:
            row_h = row_area / rw if rw > 0 else 0.0
            cx = rx
            for idx, area in row:
                cw = area / row_h if row_h > 0 else 0.0
                rects.append((idx, cx, ry, cx + cw, ry + row_h))
                cx += cw
            ry += row_h
            rh = max(0.0, rh - row_h)

    cur_row: list[tuple[int, float]] = []
    for item in items:
        side = min(rw, rh)
        if not cur_row:
            cur_row.append(item)
            continue
        if _worst(cur_row + [item], side) <= _worst(cur_row, side):
            cur_row.append(item)
        else:
            _layout_row(cur_row)
            cur_row = [item]
    if cur_row:
        _layout_row(cur_row)
    return rects


def alarm_hit_count(closes, level, kind="above"):
    """Verilen fiyat serisinde alarm seviyesinin kaç kez tetikleneceğini hesaplar.

    `kind`: `"above"` (yukarı kesişim), `"below"` (aşağı kesişim), `"pct"` (bar
    arası yüzde hareketi `>= level`).
    """
    if not closes or len(closes) < 2 or level is None:
        return 0
    try:
        lvl = float(level)
    except (TypeError, ValueError):
        return 0
    if not math.isfinite(lvl) or lvl <= 0:
        return 0
    hits = 0
    prev = None
    for raw in closes:
        try:
            cur = float(raw)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(cur):
            continue
        if prev is not None:
            if kind == "above":
                if prev < lvl <= cur:
                    hits += 1
            elif kind == "below":
                if prev > lvl >= cur:
                    hits += 1
            elif kind == "pct":
                if prev != 0.0 and abs((cur - prev) / prev) * 100.0 >= lvl:
                    hits += 1
        prev = cur
    return hits
