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
