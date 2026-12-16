"""Yahoo Finance yanıtlarını güvenli iç veriye çeviren saf yardımcılar.

Ağ, Tk ve yapılandırma bağımlılığı yoktur; `stock_widget.py` bu isimleri
yeniden dışa aktarır.
"""
import math

SNAPSHOT_MAX_POINTS = 500


def _to_float(value):
    """Gevşek sayı -> float; geçersiz/sonsuz değerde None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def parse_dividends(events):
    """Yahoo chart `events.dividends` -> [(ts, amount)] (eskiden yeniye)."""
    block = (events or {}).get("dividends") or {}
    out = []
    if isinstance(block, dict):
        for key, item in block.items():
            if not isinstance(item, dict):
                continue
            ts = _to_float(item.get("date")) or _to_float(key)
            amount = _to_float(item.get("amount"))
            if ts is None or amount is None or amount <= 0:
                continue
            out.append((ts, amount))
    out.sort()
    return out[-50:]


def parse_splits(events):
    """Yahoo chart `events.splits` -> [(ts, numerator, denominator)]."""
    block = (events or {}).get("splits") or {}
    out = []
    if isinstance(block, dict):
        for key, item in block.items():
            if not isinstance(item, dict):
                continue
            ts = _to_float(item.get("date")) or _to_float(key)
            num = _to_float(item.get("numerator"))
            den = _to_float(item.get("denominator"))
            if ts is None or not num or not den or num <= 0 or den <= 0:
                continue
            out.append((ts, num, den))
    out.sort()
    return out[-20:]


def _dividend_list(value):
    if not isinstance(value, list):
        return []
    out = []
    for item in value[:50]:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        ts, amount = _to_float(item[0]), _to_float(item[1])
        if ts is not None and amount is not None and amount > 0:
            out.append((ts, amount))
    return out


def _split_list(value):
    if not isinstance(value, list):
        return []
    out = []
    for item in value[:20]:
        if not isinstance(item, (list, tuple)) or len(item) < 3:
            continue
        ts, num, den = (_to_float(item[0]), _to_float(item[1]),
                        _to_float(item[2]))
        if ts is not None and num and den and num > 0 and den > 0:
            out.append((ts, num, den))
    return out


def _num_list(value):
    """JSON listesini sonlu sayılara indirger; bozuk öğeleri atar."""
    if not isinstance(value, list):
        return []
    out = []
    for item in value[:SNAPSHOT_MAX_POINTS]:
        num = _to_float(item)
        if num is not None:
            out.append(num)
    return out


def _ohlc_list(value):
    """[[o, h, l, c], ...] -> geçerli (float, float, float, float) listesi."""
    if not isinstance(value, list):
        return []
    out = []
    for row in value[:SNAPSHOT_MAX_POINTS]:
        if not isinstance(row, (list, tuple)) or len(row) < 4:
            continue
        nums = [_to_float(x) for x in row[:4]]
        if any(x is None for x in nums):
            continue
        out.append(tuple(nums))
    return out


def series_data_clean(data):
    """Diskten/memory'den gelen seriyi çizim için güvenli hale getirir."""
    if not isinstance(data, dict):
        return None
    clean = {
        "closes": _num_list(data.get("closes")),
        "times": _num_list(data.get("times")),
        "volumes": _num_list(data.get("volumes")),
        "ohlc": _ohlc_list(data.get("ohlc")),
        "dividends": _dividend_list(data.get("dividends")),
        "splits": _split_list(data.get("splits")),
    }
    return clean if len(clean["closes"]) >= 2 else None
