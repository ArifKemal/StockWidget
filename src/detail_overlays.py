"""Detay paneli grafik katmanları ve osilatör alt panelleri.

`DetailPanel` sınıfına metot olarak bağlanır. Tema renklerini tipli
`stock_widget.THEME` nesnesinden okur.
"""
from __future__ import annotations

import bisect
import math
import sys
from typing import Any, cast

from chart_math import sma, zoom_bounds
from data_parse import _to_float
from formatting import fmt_money
from market_calendar import exchange_profile
from market_time import SESSION_LABEL
import ui_kit
import widget_features


def _swm() -> Any:
    return sys.modules["stock_widget"]


def draw_oscillators(self: Any, pad: float, x2: float, y0: float) -> None:
    """RSI ve MACD osilatör alt panelleri; fiyat grafiğiyle x-hizalı.

    Göstergeler zoom/downsample öncesi tam kapanış serisi (`src_closes`)
    üzerinden hesaplanır; yalnızca görünen noktalar `src_idx` eşlemesiyle
    örneklenip çizilir. Böylece zoom seviyesi gösterge değerini değiştirmez
    ve kısa zoomlarda MACD yok olmaz.
    """
    p = self._plot
    if not p or p["n"] < 2:
        return
    t = _swm().THEME
    c, s = self.canvas, self.s
    n = p["n"]
    src_closes = p.get("src_closes") or []
    src_idx = p.get("src_idx") or []
    if len(src_idx) != n or any(
        not isinstance(v, (int, float)) or not math.isfinite(v)
        for v in src_closes
    ):
        return
    closes = list(src_closes)
    step = (x2 - pad) / float(max(1, n - 1))
    h = s(26)
    y = float(y0)
    font6 = ("Segoe UI", 6)
    rsi_period = 14

    def xat(i: int) -> float:
        return pad + step * i

    if self.osc_rsi_var.get():
        series = widget_features.rsi_series(closes, rsi_period)
        c.create_rectangle(pad, y, x2, y + h, fill=t.raised, outline=t.divider)
        c.create_text(pad + s(3), y + h - s(1), text="RSI", anchor="sw", fill=t.dim, font=font6)

        def rsi_y(v: float) -> float:
            return y + h - min(100.0, max(0.0, v)) / 100.0 * h

        for level in (70.0, 30.0):
            ly = rsi_y(level)
            c.create_line(pad, ly, x2, ly, fill=t.dim, dash=(2, 3))
        if series:
            pts: list[float] = []
            cur = None
            for i in range(n):
                si = src_idx[i] - rsi_period
                if 0 <= si < len(series):
                    pts.extend((xat(i), rsi_y(series[si])))
                    if i == n - 1:
                        cur = series[si]
            if len(pts) >= 4:
                c.create_line(*cast(Any, pts), fill=t.accent, width=max(1, int(round(self.app.S))))
            if cur is not None:
                ncol = t.green if cur <= 30 else t.red if cur >= 70 else t.fg
                c.create_text(x2 + s(4), y + h / 2.0, text="%.0f" % cur, anchor="w", fill=ncol, font=("Segoe UI", 6, "bold"))
        y += h + s(6)

    if self.osc_macd_var.get():
        line, signal, hist = widget_features.macd_lines(closes)
        c.create_rectangle(pad, y, x2, y + h, fill=t.raised, outline=t.divider)
        c.create_text(pad + s(3), y + h - s(1), text="MACD", anchor="sw", fill=t.dim, font=font6)
        mid = y + h / 2.0
        c.create_line(pad, mid, x2, mid, fill=t.dim, dash=(1, 3))
        if line and len(line) == len(closes):
            vis_line = [line[src_idx[i]] for i in range(n)]
            vis_sig = [signal[src_idx[i]] for i in range(n)]
            vis_hist = [hist[src_idx[i]] for i in range(n)]
            peak = max(
                [abs(v) for v in vis_line]
                + [abs(v) for v in vis_sig]
                + [abs(v) * 2 for v in vis_hist]
            ) or 1.0

            def macd_y(v: float) -> float:
                return mid - v / peak * (h / 2.0 - s(1))

            bw = max(1.0, step * 0.55)
            for i, val in enumerate(vis_hist):
                bx = xat(i)
                col = t.green if val >= 0 else t.red
                yv = macd_y(val * 2)
                c.create_rectangle(bx - bw / 2.0, min(yv, mid), bx + bw / 2.0, max(yv, mid), fill=col, outline="")
            for series, colr, is_signal in ((vis_line, t.fg, False), (vis_sig, t.amber, True)):
                pts2: list[float] = []
                for i, val in enumerate(series):
                    pts2.extend((xat(i), macd_y(val)))
                if len(pts2) >= 4:
                    kw: dict[str, Any] = {"dash": (3, 2)} if is_signal else {}
                    c.create_line(*cast(Any, pts2), fill=colr, width=max(1, int(round(self.app.S))), **kw)
            last = vis_hist[-1]
            ncol = t.green if last >= 0 else t.red
            c.create_text(x2 + s(4), mid, text="%+.2f" % last, anchor="w", fill=ncol, font=("Segoe UI", 6, "bold"))


def draw_session_bands(
    self: Any,
    pad: float,
    x2: float,
    y1: float,
    y2: float,
    info: dict[str, Any],
    stamps: Any,
    n: int,
) -> None:
    """ABD 1G grafiğinde piyasa öncesi/sonrası arka plan bantları."""
    if n < 2 or not stamps or exchange_profile(info, self.symbol) != "us":
        return
    spans = widget_features.us_session_spans(stamps[:n])
    if not spans:
        return
    t = _swm().THEME
    c, s = self.canvas, self.s
    step = (x2 - pad) / float(max(1, n - 1))
    pre_fill = ui_kit.blend_color(t.amber, t.card, 0.88)
    post_fill = ui_kit.blend_color(t.accent, t.card, 0.88)
    for phase, start_i, end_i in spans:
        bx1 = max(pad, pad + (start_i - 0.5) * step)
        bx2 = min(x2, pad + (end_i + 0.5) * step)
        if bx2 <= bx1:
            continue
        fill = pre_fill if phase == "pre" else post_fill
        c.create_rectangle(
            bx1, y1, bx2, y2, fill=fill, outline="", tags=("sessionband",)
        )
        if bx2 - bx1 >= s(16):
            c.create_text(
                bx1 + s(3),
                y2 - s(2),
                text=SESSION_LABEL.get(phase, phase.upper()),
                anchor="sw",
                fill=t.dim,
                font=("Segoe UI", 6),
                tags=("sessionband",),
            )


def draw_vwap(self: Any, pad: float, x2: float, y1: float, y2: float) -> None:
    """Gün içi kümülatif VWAP eğrisi; tam seriden hesaplanıp zoom'a örneklenir."""
    p = self._plot
    if not p or p["n"] < 2:
        return
    src_ohlc = p.get("src_ohlc") or []
    src_vols = p.get("src_vols") or []
    src_idx = p.get("src_idx") or []
    n = p["n"]
    if not src_ohlc or len(src_idx) != n:
        return
    series = widget_features.vwap_series(src_ohlc, src_vols)
    if not series:
        return
    t = _swm().THEME
    step = (x2 - pad) / float(max(1, n - 1))
    points: list[float] = []
    for i in range(n):
        si = src_idx[i]
        if not (0 <= si < len(series)):
            continue
        val = series[si]
        if val is None:
            continue
        y = self._chart_y(val)
        if y is None or not (y1 <= y <= y2):
            continue
        points.extend((pad + step * i, y))
    if len(points) >= 4:
        self.canvas.create_line(
            *points,
            fill=t.amber,
            width=max(1, int(round(self.app.S))),
            dash=(3, 2),
            tags=("vwapline",),
        )
        lbl_x = pad + self.s(36 if self.sma_var.get() else 2)
        self.canvas.create_text(
            lbl_x,
            y1 + self.s(4),
            text="VWAP",
            anchor="w",
            fill=t.amber,
            font=("Segoe UI", 6, "bold"),
            tags=("vwapline",),
        )


def draw_sma(self: Any, pad: float, x2: float, y1: float, y2: float) -> None:
    """SMA(20) çizgisi; çizgi/mum ve log ölçekte tam seriden hesaplanır."""
    p = self._plot
    if not p or p["n"] < 2:
        return
    n = p["n"]
    src_closes = p.get("src_closes") or p["spark"]
    src_idx = p.get("src_idx") or list(range(n))
    if len(src_closes) < 20 or len(src_idx) != n:
        return
    t = _swm().THEME
    full_sma = sma(src_closes, 20)
    points: list[float] = []
    step = (x2 - pad) / float(max(1, n - 1))
    for index in range(n):
        si = src_idx[index]
        if not (0 <= si < len(full_sma)):
            continue
        value = full_sma[si]
        if value is None:
            continue
        y = self._chart_y(value)
        if y is None or not (y1 <= y <= y2):
            continue
        points.extend((pad + step * index, y))
    if len(points) >= 4:
        self.canvas.create_line(
            *points,
            fill=t.accent_hover,
            width=max(1, int(round(self.app.S))),
            dash=(4, 2),
            tags=("smaline",),
        )
        self.canvas.create_text(
            pad + self.s(2),
            y1 + self.s(4),
            text="SMA20",
            anchor="w",
            fill=t.accent_hover,
            font=("Segoe UI", 6, "bold"),
            tags=("smaline",),
        )


def draw_benchmark(self: Any, pad: float, x2: float, y1: float, y2: float) -> None:
    """Karşılaştırma endeksini % değişim olarak ikincil ölçekte çiz."""
    p = self._plot
    key = "%s:%s" % (self._compare_target(), self.tf)
    data = self.bench.get(key)
    if not p or not data:
        return
    closes = [v for v in (data.get("closes") or []) if v is not None]
    zoom = self.zoom.get(self.tf)
    if zoom and len(closes) > 3:
        bounds = zoom_bounds(len(closes), zoom[0], zoom[1])
        if bounds:
            closes = closes[bounds[0] : bounds[1] + 1]
    if len(closes) < 2 or not closes[0]:
        return
    t = _swm().THEME
    pct = [(value / closes[0] - 1.0) * 100.0 for value in closes]
    low, high = min(pct), max(pct)
    spread = (high - low) or 1.0
    step = (x2 - pad) / float(len(pct) - 1)
    points: list[float] = []
    for index, value in enumerate(pct):
        points.extend((pad + step * index, y2 - (value - low) / spread * (y2 - y1)))
    self.canvas.create_line(
        *points,
        fill=t.amber,
        width=max(1, int(round(self.app.S))),
        dash=(2, 3),
    )
    label = "%s %+.2f%%" % (self._compare_target(), pct[-1])
    self.canvas.create_text(
        x2 - self.s(2),
        y1 + self.s(4),
        text=label,
        anchor="e",
        fill=t.amber,
        font=("Segoe UI", 6, "bold"),
    )


def draw_event_markers(
    self: Any, data: dict[str, Any], pad: float, x2: float, y1: float, y2: float
) -> None:
    """Grafik aralığındaki temettü (T) ve bölünme (B) işaretleri."""
    plot = self._plot
    if plot is None:
        return
    stamps = plot.get("stamps") or []
    if not stamps or plot.get("candle"):
        return
    if self.tf == "1D":
        tolerance = 3 * 3600
    elif self.tf == "1H":
        tolerance = 12 * 3600
    elif self.tf == "1A":
        tolerance = 3 * 86400
    else:
        tolerance = 12 * 86400
    t = _swm().THEME
    lo_ts, hi_ts = min(stamps), max(stamps)
    markers = [("T", ts, t.amber) for ts, _ in data.get("dividends") or []]
    markers += [("B", ts, t.accent) for ts, _n, _d in data.get("splits") or []]
    if not markers:
        return
    drawn = 0
    for label, ts, color in sorted(markers, key=lambda item: item[1]):
        if ts < lo_ts - tolerance or ts > hi_ts + tolerance:
            continue
        pos = bisect.bisect_left(stamps, ts)
        nearest = [i for i in (pos, pos - 1) if 0 <= i < len(stamps)]
        idx = min(nearest, key=lambda i: abs(stamps[i] - ts))
        if abs(stamps[idx] - ts) > tolerance:
            continue
        x = pad + (x2 - pad) * idx / float(max(1, len(stamps) - 1))
        self.canvas.create_text(
            x, y1 + self.s(5), text=label, fill=color, font=("Segoe UI", 6, "bold")
        )
        self.canvas.create_line(
            x, y1 + self.s(9), x, y2 - self.s(2), fill=color, dash=(1, 4)
        )
        drawn += 1
        if drawn >= 8:
            break


def draw_alarm_lines(
    self: Any,
    info: dict[str, Any],
    lo: float,
    hi: float,
    rng: float,
    pad: float,
    x2: float,
    y1: float,
    y2: float,
) -> None:
    """Grafikte kayıtlı üst/alt alarm seviyelerini çiz."""
    rules = (self.app.cfg.get("alarms") or {}).get(self.symbol) or {}
    cur = info.get("currency") or "USD"
    t = _swm().THEME
    p = getattr(self, "_plot", None)
    raw_lo = p.get("raw_lo", lo) if p else lo
    raw_hi = p.get("raw_hi", hi) if p else hi
    for kind, label in (("above", "üst alarm"), ("below", "alt alarm")):
        value = _to_float(rules.get(kind))
        if value is None or raw_hi <= raw_lo:
            continue
        if value > raw_hi:
            self.canvas.create_text(
                pad + self.s(2),
                y1 + self.s(4),
                text="↑ %s" % fmt_money(value, cur),
                anchor="w",
                fill=t.amber,
                font=("Segoe UI", 6, "bold"),
            )
            continue
        if value < raw_lo:
            self.canvas.create_text(
                pad + self.s(2),
                y2 - self.s(4),
                text="↓ %s" % fmt_money(value, cur),
                anchor="w",
                fill=t.amber,
                font=("Segoe UI", 6, "bold"),
            )
            continue
        y = self._chart_y(value)
        if y is None:
            y = y2 - (value - raw_lo) / ((raw_hi - raw_lo) or 1.0) * (y2 - y1)
        self.canvas.create_line(pad, y, x2, y, fill=t.amber, dash=(2, 3))
        self.canvas.create_text(
            pad + self.s(2),
            y - self.s(4),
            text=label,
            anchor="w",
            fill=t.amber,
            font=("Segoe UI", 6, "bold"),
        )


def draw_position_lines(
    self: Any,
    info: dict[str, Any],
    lo: float,
    hi: float,
    rng: float,
    pad: float,
    x2: float,
    y1: float,
    y2: float,
) -> None:
    """Portföyde hedef ve ortalama maliyet varsa grafikte çizgi (dışındaysa ok) göster."""
    rec = (self.app.cfg.get("positions") or {}).get(self.symbol) or {}
    cur = info.get("currency") or "USD"
    t = _swm().THEME
    p = getattr(self, "_plot", None)
    raw_lo = p.get("raw_lo", lo) if p else lo
    raw_hi = p.get("raw_hi", hi) if p else hi
    top_slot = 1 if self.compare_var.get() else 0
    bot_slot = 0
    for key, label, color in (
        ("target", "hedef", t.accent),
        ("avg", "maliyet", t.dim),
    ):
        value = _to_float(rec.get(key))
        if value is None or raw_hi <= raw_lo:
            continue
        if value > raw_hi:
            self.canvas.create_text(
                x2 - self.s(2),
                y1 + self.s(4 + top_slot * 9),
                text="↑ %s %s" % (label, fmt_money(value, cur)),
                anchor="e",
                fill=color,
                font=("Segoe UI", 6, "bold"),
                tags=("posline",),
            )
            top_slot += 1
            continue
        if value < raw_lo:
            self.canvas.create_text(
                x2 - self.s(2),
                y2 - self.s(4 + bot_slot * 9),
                text="↓ %s %s" % (label, fmt_money(value, cur)),
                anchor="e",
                fill=color,
                font=("Segoe UI", 6, "bold"),
                tags=("posline",),
            )
            bot_slot += 1
            continue
        y = self._chart_y(value)
        if y is None:
            y = y2 - (value - raw_lo) / ((raw_hi - raw_lo) or 1.0) * (y2 - y1)
        self.canvas.create_line(
            pad, y, x2, y, fill=color, dash=(3, 4), tags=("posline",)
        )
        self.canvas.create_text(
            pad + self.s(2),
            y - self.s(4),
            text=label,
            anchor="w",
            fill=color,
            font=("Segoe UI", 6),
            tags=("posline",),
        )
