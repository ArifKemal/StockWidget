"""Yerel gösterge, korelasyon, heatmap ve piyasa sayacı yardımcıları (Tk yok)."""

import datetime
import math
from typing import Any

from data_parse import _to_float
from market_calendar import TR_MARKET_CLOSE, TR_MARKET_OPEN, tr_half_days, tr_holidays
from market_time import ET_TZ, early_closes, is_market_holiday, market_phase

JsonDict = dict[str, Any]


def rsi_series(closes: Any, period: int = 14) -> list[float]:
    """Wilder RSI serisi: ilk `period` değişim ortalaması, sonra üstel yumuşatma.

    İlk RSI değeri `period + 1` kapanışta oluşur. Dönen liste yalnızca
    hesaplanabilen son kısmı kapsar: uzunluğu `len(kapanışlar) - period`'dur
    ve `out[i]` kapanış dizisindeki `period + i` indeksine karşılık gelir.
    """
    vals = [_to_float(v) for v in (closes or [])]
    vals = [v for v in vals if v is not None]
    if period <= 0 or len(vals) <= period:
        return []
    gains, losses = [], []
    for a, b in zip(vals[:-1], vals[1:]):
        diff = b - a
        gains.append(max(0.0, diff))
        losses.append(max(0.0, -diff))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    def rsi_val(ag: float, al: float) -> float:
        if al == 0:
            return 50.0 if ag == 0 else 100.0
        return 100.0 - 100.0 / (1.0 + ag / al)

    out = [rsi_val(avg_gain, avg_loss)]
    for gain, loss in zip(gains[period:], losses[period:]):
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        out.append(rsi_val(avg_gain, avg_loss))
    return out


def rsi(closes: Any, period: int = 14) -> float | None:
    series = rsi_series(closes, period)
    return series[-1] if series else None


def volume_spike(volumes: Any, window: int = 20) -> float | None:
    """Son barın hacmi önceki `window` bar ortalamasının kaç katı.

    Veri yetersizse veya ortalama sıfırsa None döner. Eşik kararı çağıranın
    sorumluluğundadır; bu fonksiyon yalnızca oranı hesaplar.
    """
    vals = [_to_float(v) for v in (volumes or [])]
    vals = [v for v in vals if v is not None and v >= 0]
    if len(vals) < 3:
        return None
    prev = vals[-window - 1:-1] if len(vals) > window else vals[:-1]
    if not prev:
        return None
    mean = sum(prev) / len(prev)
    if mean <= 0:
        return None
    return vals[-1] / mean


def _ema(vals: list[float], period: int) -> list[float]:
    if not vals:
        return []
    k = 2.0 / (period + 1)
    out = [vals[0]]
    for value in vals[1:]:
        out.append(value * k + out[-1] * (1 - k))
    return out


def macd_lines(closes: Any) -> tuple[list[float], list[float], list[float]]:
    """MACD line, signal ve histogram serileri (aynı uzunlukta, sağa hizalı).

    `_ema` ilk değerden tohumlandığı için seriler kapanışla aynı uzunluktadır;
    ilk ~26 bar EMA warmup'tır. Veri yetersizse üç boş liste döner.
    """
    vals = [_to_float(v) for v in (closes or [])]
    vals = [v for v in vals if v is not None]
    if len(vals) < 35:
        return [], [], []
    fast, slow = _ema(vals, 12), _ema(vals, 26)
    line = [f - s for f, s in zip(fast[-len(slow) :], slow)]
    signal = _ema(line, 9)
    hist = [li - si for li, si in zip(line, signal)]
    return line, signal, hist


def macd_series(closes: Any) -> list[float]:
    """MACD histogram serisi (line − signal); veri yetersizse boş liste."""
    return macd_lines(closes)[2]


def macd(closes: Any) -> tuple[float, float, float] | None:
    line, signal, hist = macd_lines(closes)
    if not line:
        return None
    return line[-1], signal[-1], hist[-1]


def vwap_series(ohlc: Any, volumes: Any) -> list[float | None]:
    """Bar-bar kümülatif VWAP serisi (`ohlc` ile aynı uzunlukta).

    Geçerli pozitif hacim görülene kadar `None` döner; sonrasında her bar için
    tipik fiyat ((H+L+C)/3) hacim ağırlıklı ortalaması taşınır.
    """
    rows = list(ohlc or [])
    vols = list(volumes or [])
    out: list[float | None] = []
    total = volume_total = 0.0
    for i, row in enumerate(rows):
        vol_raw = vols[i] if i < len(vols) else None
        if isinstance(row, (list, tuple)) and len(row) >= 4:
            o, h, lo, c = (_to_float(row[k]) for k in range(4))
            vol = _to_float(vol_raw)
            if (
                o is not None
                and h is not None
                and lo is not None
                and c is not None
                and vol is not None
                and vol > 0
            ):
                typical = (h + lo + c) / 3.0
                total += typical * vol
                volume_total += vol
        out.append(total / volume_total if volume_total > 0 else None)
    return out


def vwap(ohlc: Any, volumes: Any) -> float | None:
    series = vwap_series(ohlc, volumes)
    for val in reversed(series):
        if val is not None:
            return val
    return None


def us_session_spans(stamps: Any) -> list[tuple[str, int, int]]:
    """ABD seans dışı (pre/post) bitişik indeks aralıklarını döndürür.

    Her öğe `(phase, start_idx, end_idx)` şeklindedir (`phase` ∈ {'pre', 'post'}).
    Normal seans (`regular`) ve kapalı aralıklar döndürülmez; erken kapanış
    günleri (13:00/17:00 ET) `market_time.market_phase` üzerinden izlenir.
    """
    items = list(stamps or [])
    spans: list[tuple[str, int, int]] = []
    cur_phase: str | None = None
    start_idx = 0
    for idx, raw in enumerate(items):
        ts = _to_float(raw)
        phase: str | None = None
        if ts is not None:
            try:
                et = (
                    datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc)
                    .astimezone(ET_TZ)
                    .replace(tzinfo=None)
                )
                p = market_phase(et)
                if p in ("pre", "post"):
                    phase = p
            except (OverflowError, OSError, ValueError):
                phase = None
        if phase != cur_phase:
            if cur_phase is not None:
                spans.append((cur_phase, start_idx, idx - 1))
            cur_phase = phase
            start_idx = idx
    if cur_phase is not None:
        spans.append((cur_phase, start_idx, len(items) - 1))
    return spans


def atr(ohlc: Any, period: int = 14) -> float | None:
    rows = list(ohlc or [])
    if len(rows) <= period:
        return None
    trs = []
    prev_close = None
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) < 4:
            continue
        _o, h, lo, c = (_to_float(row[i]) for i in range(4))
        if h is None or lo is None or c is None:
            continue
        tr = (
            h - lo
            if prev_close is None
            else max(h - lo, abs(h - prev_close), abs(lo - prev_close))
        )
        trs.append(tr)
        prev_close = c
    return sum(trs[-period:]) / period if len(trs) >= period else None


def returns(closes: Any) -> list[float]:
    vals = [_to_float(v) for v in (closes or [])]
    vals = [v for v in vals if v is not None]
    return [(b / a - 1.0) for a, b in zip(vals[:-1], vals[1:]) if a]


def _corr_from_returns(ra: list[float], rb: list[float]) -> float | None:
    n = min(len(ra), len(rb))
    if n < 3:
        return None
    ra, rb = ra[-n:], rb[-n:]
    ma, mb = sum(ra) / n, sum(rb) / n
    da = [x - ma for x in ra]
    db = [x - mb for x in rb]
    va = sum(x * x for x in da)
    vb = sum(x * x for x in db)
    if not va or not vb:
        return None
    return sum(x * y for x, y in zip(da, db)) / math.sqrt(va * vb)


def correlation(a: Any, b: Any) -> float | None:
    return _corr_from_returns(returns(a), returns(b))


def correlation_matrix(series: dict[str, Any]) -> dict[str, dict[str, float | None]]:
    keys = list(series)
    rets = {sym: returns(series.get(sym)) for sym in keys}
    mat: dict[str, dict[str, float | None]] = {sym: {} for sym in keys}
    for i, a in enumerate(keys):
        ra = rets[a]
        for j in range(i, len(keys)):
            b = keys[j]
            val = _corr_from_returns(ra, rets[b])
            mat[a][b] = val
            if i != j:
                mat[b][a] = val
    return mat


def top_correlations(
    series: dict[str, Any], symbol: str, limit: int = 2
) -> list[tuple[str, float]]:
    if symbol not in series:
        return []
    target_ret = returns(series.get(symbol))
    if len(target_ret) < 3:
        return []
    vals: list[tuple[str, float]] = []
    for sym, raw in series.items():
        if sym == symbol:
            continue
        val = _corr_from_returns(target_ret, returns(raw))
        if val is not None:
            vals.append((sym, val))
    vals.sort(key=lambda item: abs(item[1]), reverse=True)
    return vals[:limit]


def technical_summary(info: JsonDict) -> str:
    parts = []
    r = rsi(info.get("spark"))
    if r is not None:
        parts.append("RSI %.0f" % r)
    m = macd(info.get("spark"))
    if m is not None:
        parts.append("MACD %+.2f" % m[2])
    v = vwap(info.get("spark_ohlc"), info.get("spark_volumes"))
    if v is not None:
        parts.append("VWAP %.2f" % v)
    a = atr(info.get("spark_ohlc"))
    if a is not None:
        parts.append("ATR %.2f" % a)
    return " · ".join(parts)


def heat_color(pct: Any, card: str, green: str, red: str) -> str:
    p = _to_float(pct)
    if p is None:
        return card

    def hexrgb(x):
        return tuple(int(x[i : i + 2], 16) for i in (1, 3, 5))

    def blend(a, b, t):
        aa, bb = hexrgb(a), hexrgb(b)
        return "#%02x%02x%02x" % tuple(
            round(aa[i] + (bb[i] - aa[i]) * t) for i in range(3)
        )

    target = green if p >= 0 else red
    return blend(card, target, min(1.0, abs(p) / 5.0) * 0.55)


SYMBOL_COLOR_PALETTE = (
    "#0095ff",  # elektrik mavi
    "#ffbe0b",  # canlı amber
    "#b44cff",  # elektrik mor
    "#00e8c6",  # canlı turkuaz
    "#ff2a7a",  # neon pembe
    "#22f06a",  # canlı yeşil
)


def symbol_color(symbol: str, group: str = "") -> str:
    key = group or symbol
    return SYMBOL_COLOR_PALETTE[sum(ord(ch) for ch in key) % len(SYMBOL_COLOR_PALETTE)]


def fmt_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    hours, rem = divmod(seconds, 3600)
    minutes = rem // 60
    return "%ds %02ddk" % (hours, minutes) if hours else "%ddk" % minutes


def _next_trading_day(day: datetime.date, holiday_fn) -> datetime.date:
    day += datetime.timedelta(days=1)
    while day.weekday() >= 5 or holiday_fn(day):
        day += datetime.timedelta(days=1)
    return day


def us_countdown(et: datetime.datetime) -> str | None:
    """ABD normal seansına/kapanışa kalan süre (ET naive datetime)."""
    day = et.date()
    close_hour = 13 if day in early_closes(day.year) else 16
    open_dt = datetime.datetime.combine(day, datetime.time(9, 30))
    close_dt = datetime.datetime.combine(day, datetime.time(close_hour, 0))
    tradable = et.weekday() < 5 and not is_market_holiday(day)
    if tradable and et < open_dt:
        return "ABD açılış " + fmt_duration((open_dt - et).total_seconds())
    if tradable and et < close_dt:
        return "ABD kapanış " + fmt_duration((close_dt - et).total_seconds())
    nd = _next_trading_day(day, is_market_holiday)
    target = datetime.datetime.combine(nd, datetime.time(9, 30))
    return "ABD açılış " + fmt_duration((target - et).total_seconds())


def tr_countdown(tr: datetime.datetime) -> str | None:
    """BIST açılışına/kapanışına kalan süre (İstanbul naive datetime)."""
    day = tr.date()
    close_t = (datetime.time(13, 0) if day in tr_half_days(day.year)
               else TR_MARKET_CLOSE)
    open_dt = datetime.datetime.combine(day, TR_MARKET_OPEN)
    close_dt = datetime.datetime.combine(day, close_t)
    tradable = tr.weekday() < 5 and day not in tr_holidays(day.year)
    if tradable and tr < open_dt:
        return "BIST açılış " + fmt_duration((open_dt - tr).total_seconds())
    if tradable and tr < close_dt:
        return "BIST kapanış " + fmt_duration((close_dt - tr).total_seconds())
    nd = _next_trading_day(day, lambda d: d in tr_holidays(d.year))
    target = datetime.datetime.combine(nd, TR_MARKET_OPEN)
    return "BIST açılış " + fmt_duration((target - tr).total_seconds())


def market_countdowns() -> list[str]:
    """ABD ve BIST sayaçları; iki piyasanın saat dilimi ayrı hesaplanır."""
    from market_calendar import tr_now
    from market_time import et_now

    return [text for text in (us_countdown(et_now()), tr_countdown(tr_now()))
            if text]
