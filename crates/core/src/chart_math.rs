//! Pure-Rust chart math, technical indicators, correlation matrix, and
//! squarified treemap layout. Zero Tauri imports.

use serde::{Deserialize, Serialize};
use std::collections::HashMap;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct TreemapRect {
    pub index: usize,
    pub x1: f64,
    pub y1: f64,
    pub x2: f64,
    pub y2: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CorrelationResult {
    pub symbols: Vec<String>,
    pub matrix: HashMap<String, HashMap<String, Option<f64>>>,
    pub top: HashMap<String, Vec<(String, f64)>>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct RangeMeasurement {
    pub i1: usize,
    pub i2: usize,
    pub p1: f64,
    pub p2: f64,
    pub abs_diff: f64,
    pub pct_diff: f64,
    pub bars: usize,
    pub seconds: Option<f64>,
}

pub fn chart_price_at(y: f64, y1: f64, y2: f64, lo: f64, hi: f64, log: bool) -> Option<f64> {
    if y2 <= y1 || hi <= lo || y < y1 || y > y2 {
        return None;
    }
    let ratio = (y - y1) / (y2 - y1);
    if log && lo > 0.0 {
        let llo = lo.log10();
        let lhi = hi.log10();
        Some(10.0_f64.powf(lhi - ratio * (lhi - llo)))
    } else {
        Some(hi - ratio * (hi - lo))
    }
}

pub fn zoom_bounds(count: usize, start_frac: f64, end_frac: f64) -> Option<(usize, usize)> {
    if count < 4 {
        return None;
    }
    let lo = start_frac.min(end_frac).clamp(0.0, 1.0);
    let hi = start_frac.max(end_frac).clamp(0.0, 1.0);
    let first = (lo * (count - 1) as f64).round() as usize;
    let last = (hi * (count - 1) as f64).round() as usize;
    if last.saturating_sub(first) < 3 {
        return None;
    }
    Some((first, last))
}

pub fn sma(values: &[f64], period: usize) -> Vec<Option<f64>> {
    if period == 0 {
        return vec![None; values.len()];
    }
    let mut out = vec![None; values.len()];
    let mut total = 0.0;
    for (idx, &v) in values.iter().enumerate() {
        total += v;
        if idx >= period {
            total -= values[idx - period];
        }
        if idx + 1 >= period {
            out[idx] = Some(total / period as f64);
        }
    }
    out
}

pub fn rsi_series(closes: &[f64], period: usize) -> Vec<f64> {
    let vals: Vec<f64> = closes.iter().copied().filter(|v| v.is_finite()).collect();
    if period == 0 || vals.len() <= period {
        return Vec::new();
    }
    let mut gains = Vec::with_capacity(vals.len() - 1);
    let mut losses = Vec::with_capacity(vals.len() - 1);
    for w in vals.windows(2) {
        let diff = w[1] - w[0];
        gains.push(diff.max(0.0));
        losses.push((-diff).max(0.0));
    }
    let mut avg_gain: f64 = gains[..period].iter().sum::<f64>() / period as f64;
    let mut avg_loss: f64 = losses[..period].iter().sum::<f64>() / period as f64;

    let rsi_val = |ag: f64, al: f64| -> f64 {
        if al == 0.0 {
            if ag == 0.0 { 50.0 } else { 100.0 }
        } else {
            100.0 - 100.0 / (1.0 + ag / al)
        }
    };

    let mut out = Vec::with_capacity(gains.len() - period + 1);
    out.push(rsi_val(avg_gain, avg_loss));
    for i in period..gains.len() {
        avg_gain = (avg_gain * (period - 1) as f64 + gains[i]) / period as f64;
        avg_loss = (avg_loss * (period - 1) as f64 + losses[i]) / period as f64;
        out.push(rsi_val(avg_gain, avg_loss));
    }
    out
}

pub fn rsi(closes: &[f64], period: usize) -> Option<f64> {
    rsi_series(closes, period).last().copied()
}

pub fn volume_spike(volumes: &[f64], window: usize) -> Option<f64> {
    let vals: Vec<f64> = volumes
        .iter()
        .copied()
        .filter(|v| v.is_finite() && *v >= 0.0)
        .collect();
    if vals.len() < 3 {
        return None;
    }
    let prev = if vals.len() > window {
        &vals[vals.len() - window - 1..vals.len() - 1]
    } else {
        &vals[..vals.len() - 1]
    };
    if prev.is_empty() {
        return None;
    }
    let mean = prev.iter().sum::<f64>() / prev.len() as f64;
    if mean <= 0.0 {
        return None;
    }
    Some(*vals.last()? / mean)
}

fn ema(vals: &[f64], period: usize) -> Vec<f64> {
    if vals.is_empty() {
        return Vec::new();
    }
    let k = 2.0 / (period as f64 + 1.0);
    let mut out = Vec::with_capacity(vals.len());
    out.push(vals[0]);
    for &v in &vals[1..] {
        let prev = *out.last().expect("non-empty");
        out.push(v * k + prev * (1.0 - k));
    }
    out
}

pub fn macd_lines(closes: &[f64]) -> (Vec<f64>, Vec<f64>, Vec<f64>) {
    let vals: Vec<f64> = closes.iter().copied().filter(|v| v.is_finite()).collect();
    if vals.len() < 35 {
        return (Vec::new(), Vec::new(), Vec::new());
    }
    let fast = ema(&vals, 12);
    let slow = ema(&vals, 26);
    let line: Vec<f64> = fast.iter().zip(slow.iter()).map(|(f, s)| f - s).collect();
    let signal = ema(&line, 9);
    let hist: Vec<f64> = line.iter().zip(signal.iter()).map(|(l, s)| l - s).collect();
    (line, signal, hist)
}

pub fn macd(closes: &[f64]) -> Option<(f64, f64, f64)> {
    let (line, signal, hist) = macd_lines(closes);
    if line.is_empty() {
        return None;
    }
    Some((*line.last()?, *signal.last()?, *hist.last()?))
}

pub fn vwap_series(ohlc: &[[f64; 4]], volumes: &[f64]) -> Vec<Option<f64>> {
    let mut out = Vec::with_capacity(ohlc.len());
    let mut total = 0.0;
    let mut vol_total = 0.0;
    for (i, row) in ohlc.iter().enumerate() {
        let vol = volumes.get(i).copied().unwrap_or(0.0);
        if row.iter().all(|v| v.is_finite()) && vol.is_finite() && vol > 0.0 {
            let typical = (row[1] + row[2] + row[3]) / 3.0;
            total += typical * vol;
            vol_total += vol;
        }
        out.push(if vol_total > 0.0 {
            Some(total / vol_total)
        } else {
            None
        });
    }
    out
}

pub fn vwap(ohlc: &[[f64; 4]], volumes: &[f64]) -> Option<f64> {
    vwap_series(ohlc, volumes).into_iter().rev().flatten().next()
}

pub fn atr(ohlc: &[[f64; 4]], period: usize) -> Option<f64> {
    if period == 0 || ohlc.len() <= period {
        return None;
    }
    let mut trs = Vec::with_capacity(ohlc.len());
    let mut prev_close: Option<f64> = None;
    for row in ohlc {
        if !row.iter().all(|v| v.is_finite()) {
            continue;
        }
        let h = row[1];
        let lo = row[2];
        let c = row[3];
        let tr = match prev_close {
            None => h - lo,
            Some(pc) => (h - lo).max((h - pc).abs()).max((lo - pc).abs()),
        };
        trs.push(tr);
        prev_close = Some(c);
    }
    if trs.len() < period {
        return None;
    }
    let sum: f64 = trs[trs.len() - period..].iter().sum();
    Some(sum / period as f64)
}

pub fn returns(closes: &[f64]) -> Vec<f64> {
    let vals: Vec<f64> = closes.iter().copied().filter(|v| v.is_finite()).collect();
    vals.windows(2)
        .filter_map(|w| {
            if w[0] != 0.0 {
                Some(w[1] / w[0] - 1.0)
            } else {
                None
            }
        })
        .collect()
}

fn corr_from_returns(ra: &[f64], rb: &[f64]) -> Option<f64> {
    let n = ra.len().min(rb.len());
    if n < 3 {
        return None;
    }
    let a = &ra[ra.len() - n..];
    let b = &rb[rb.len() - n..];
    let ma = a.iter().sum::<f64>() / n as f64;
    let mb = b.iter().sum::<f64>() / n as f64;
    let mut va = 0.0;
    let mut vb = 0.0;
    let mut cov = 0.0;
    for (&x, &y) in a.iter().zip(b.iter()) {
        let dx = x - ma;
        let dy = y - mb;
        va += dx * dx;
        vb += dy * dy;
        cov += dx * dy;
    }
    if va <= 0.0 || vb <= 0.0 {
        return None;
    }
    let r = cov / (va * vb).sqrt();
    if r.is_finite() { Some(r) } else { None }
}

pub fn correlation(a: &[f64], b: &[f64]) -> Option<f64> {
    corr_from_returns(&returns(a), &returns(b))
}

pub fn compute_correlation_result(
    symbols: &[String],
    series: &HashMap<String, Vec<f64>>,
    top_limit: usize,
) -> CorrelationResult {
    let rets: HashMap<&String, Vec<f64>> = symbols
        .iter()
        .map(|s| {
            let r = series.get(s).map(|v| returns(v)).unwrap_or_default();
            (s, r)
        })
        .collect();

    let mut matrix: HashMap<String, HashMap<String, Option<f64>>> = HashMap::new();
    for s in symbols {
        matrix.insert(s.clone(), HashMap::new());
    }
    for (i, a) in symbols.iter().enumerate() {
        let ra = &rets[a];
        for (j, b) in symbols.iter().enumerate().skip(i) {
            let rb = &rets[b];
            let val = corr_from_returns(ra, rb);
            matrix.get_mut(a).unwrap().insert(b.clone(), val);
            if i != j {
                matrix.get_mut(b).unwrap().insert(a.clone(), val);
            }
        }
    }

    let mut top: HashMap<String, Vec<(String, f64)>> = HashMap::new();
    for a in symbols {
        let mut pairs: Vec<(String, f64)> = symbols
            .iter()
            .filter(|b| *b != a)
            .filter_map(|b| {
                matrix
                    .get(a)
                    .and_then(|row| row.get(b))
                    .and_then(|v| *v)
                    .map(|val| (b.clone(), val))
            })
            .collect();
        pairs.sort_by(|x, y| {
            y.1.abs()
                .partial_cmp(&x.1.abs())
                .unwrap_or(std::cmp::Ordering::Equal)
        });
        pairs.truncate(top_limit);
        top.insert(a.clone(), pairs);
    }

    CorrelationResult {
        symbols: symbols.to_vec(),
        matrix,
        top,
    }
}

pub fn benchmark_symbol(profile: &str) -> &'static str {
    match profile {
        "tr" => "XU100.IS",
        "crypto" => "BTC-USD",
        _ => "SPY",
    }
}

pub fn downsample_ohlc(ohlc: &[[f64; 4]], max_n: usize) -> Vec<[f64; 4]> {
    let n = ohlc.len();
    if max_n == 0 || n <= max_n {
        return ohlc.to_vec();
    }
    let mut out = Vec::with_capacity(max_n);
    for k in 0..max_n {
        let a = (k * n) / max_n;
        let b = ((k + 1) * n) / max_n;
        let chunk = &ohlc[a..b];
        if chunk.is_empty() {
            continue;
        }
        let open = chunk[0][0];
        let high = chunk.iter().map(|c| c[1]).fold(f64::NEG_INFINITY, f64::max);
        let low = chunk.iter().map(|c| c[2]).fold(f64::INFINITY, f64::min);
        let close = chunk[chunk.len() - 1][3];
        out.push([open, high, low, close]);
    }
    out
}

pub fn measure_range(
    closes: &[f64],
    times: &[Option<f64>],
    idx1: usize,
    idx2: usize,
) -> Option<RangeMeasurement> {
    let n = closes.len();
    if n < 2 {
        return None;
    }
    let mut a = idx1.min(n - 1);
    let mut b = idx2.min(n - 1);
    if a == b {
        return None;
    }
    if a > b {
        std::mem::swap(&mut a, &mut b);
    }
    let p1 = closes[a];
    let p2 = closes[b];
    if !p1.is_finite() || !p2.is_finite() || p1 == 0.0 {
        return None;
    }
    let abs_diff = p2 - p1;
    let pct_diff = (abs_diff / p1.abs()) * 100.0;
    let seconds = if a < times.len() && b < times.len() {
        match (times[a], times[b]) {
            (Some(t1), Some(t2)) if t1.is_finite() && t2.is_finite() => Some((t2 - t1).max(0.0)),
            _ => None,
        }
    } else {
        None
    };
    Some(RangeMeasurement {
        i1: a,
        i2: b,
        p1,
        p2,
        abs_diff,
        pct_diff,
        bars: b - a,
        seconds,
    })
}

/// Bruls-Huizing-van Wijk squarified treemap layout matching Python `chart_math.py`.
pub fn squarified_treemap(
    weights: &[f64],
    x: f64,
    y: f64,
    w: f64,
    h: f64,
) -> Vec<TreemapRect> {
    if weights.is_empty() || w <= 0.0 || h <= 0.0 || !w.is_finite() || !h.is_finite() {
        return Vec::new();
    }
    let mut indexed: Vec<(usize, f64)> = weights
        .iter()
        .enumerate()
        .filter_map(|(i, &wt)| {
            if wt.is_finite() && wt > 0.0 {
                Some((i, wt))
            } else {
                None
            }
        })
        .collect();
    if indexed.is_empty() {
        return Vec::new();
    }
    indexed.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(std::cmp::Ordering::Equal));
    let total: f64 = indexed.iter().map(|(_, wt)| *wt).sum();
    if total <= 0.0 {
        return Vec::new();
    }
    let scale = (w * h) / total;
    let items: Vec<(usize, f64)> = indexed.into_iter().map(|(i, wt)| (i, wt * scale)).collect();

    let worst = |row: &[(usize, f64)], side: f64| -> f64 {
        if row.is_empty() || side <= 0.0 {
            return f64::INFINITY;
        }
        let s: f64 = row.iter().map(|(_, a)| *a).sum();
        if s <= 0.0 {
            return f64::INFINITY;
        }
        let rmax = row.iter().map(|(_, a)| *a).fold(0.0_f64, f64::max);
        let rmin = row.iter().map(|(_, a)| *a).fold(f64::INFINITY, f64::min);
        let s2 = s * s;
        let w2 = side * side;
        ((w2 * rmax) / s2).max(s2 / (w2 * rmin))
    };

    let mut rects = Vec::with_capacity(items.len());
    let (mut rx, mut ry, mut rw, mut rh) = (x, y, w, h);

    let layout_row = |row: &[(usize, f64)],
                      rx: &mut f64,
                      ry: &mut f64,
                      rw: &mut f64,
                      rh: &mut f64,
                      rects: &mut Vec<TreemapRect>| {
        let row_area: f64 = row.iter().map(|(_, a)| *a).sum();
        if row_area <= 0.0 {
            return;
        }
        if *rw >= *rh {
            let col_w = if *rh > 0.0 { row_area / *rh } else { 0.0 };
            let mut cy = *ry;
            for &(idx, area) in row {
                let ch = if col_w > 0.0 { area / col_w } else { 0.0 };
                rects.push(TreemapRect {
                    index: idx,
                    x1: *rx,
                    y1: cy,
                    x2: *rx + col_w,
                    y2: cy + ch,
                });
                cy += ch;
            }
            *rx += col_w;
            *rw = (*rw - col_w).max(0.0);
        } else {
            let row_h = if *rw > 0.0 { row_area / *rw } else { 0.0 };
            let mut cx = *rx;
            for &(idx, area) in row {
                let cw = if row_h > 0.0 { area / row_h } else { 0.0 };
                rects.push(TreemapRect {
                    index: idx,
                    x1: cx,
                    y1: *ry,
                    x2: cx + cw,
                    y2: *ry + row_h,
                });
                cx += cw;
            }
            *ry += row_h;
            *rh = (*rh - row_h).max(0.0);
        }
    };

    let mut cur_row: Vec<(usize, f64)> = Vec::new();
    for item in items {
        let side = rw.min(rh);
        if cur_row.is_empty() {
            cur_row.push(item);
            continue;
        }
        let mut candidate = cur_row.clone();
        candidate.push(item);
        if worst(&candidate, side) <= worst(&cur_row, side) {
            cur_row.push(item);
        } else {
            layout_row(&cur_row, &mut rx, &mut ry, &mut rw, &mut rh, &mut rects);
            cur_row = vec![item];
        }
    }
    if !cur_row.is_empty() {
        layout_row(&cur_row, &mut rx, &mut ry, &mut rw, &mut rh, &mut rects);
    }
    rects
}

pub fn alarm_hit_count(closes: &[f64], level: f64, kind: &str) -> usize {
    if closes.len() < 2 || !level.is_finite() || level <= 0.0 {
        return 0;
    }
    let mut hits = 0usize;
    let mut prev: Option<f64> = None;
    for &cur in closes {
        if !cur.is_finite() {
            continue;
        }
        if let Some(p) = prev {
            match kind {
                "above" if p < level && cur >= level => hits += 1,
                "below" if p > level && cur <= level => hits += 1,
                "pct" if p != 0.0 && ((cur - p) / p).abs() * 100.0 >= level => hits += 1,
                _ => {}
            }
        }
        prev = Some(cur);
    }
    hits
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sma_and_rsi_and_macd() {
        let vals: Vec<f64> = (1..=50).map(|x| 100.0 + x as f64).collect();
        let s = sma(&vals, 5);
        assert_eq!(s[3], None);
        assert_eq!(s[4], Some(103.0));

        let r = rsi(&vals, 14).unwrap();
        assert!((r - 100.0).abs() < 0.01);

        let m = macd(&vals);
        assert!(m.is_some());
    }

    #[test]
    fn treemap_covers_area_cleanly() {
        let rects = squarified_treemap(&[60.0, 30.0, 10.0], 0.0, 0.0, 200.0, 100.0);
        assert_eq!(rects.len(), 3);
        let area: f64 = rects.iter().map(|r| (r.x2 - r.x1) * (r.y2 - r.y1)).sum();
        assert!((area - 20_000.0).abs() < 1e-6);
        assert_eq!(rects[0].index, 0);
    }

    #[test]
    fn correlation_matrix_perfect_and_inverse() {
        let mut series = HashMap::new();
        series.insert("A".into(), vec![100.0, 110.0, 105.0, 115.0, 120.0]);
        series.insert("B".into(), vec![200.0, 220.0, 210.0, 230.0, 240.0]);
        series.insert("C".into(), vec![100.0, 90.0, 94.5, 85.0, 81.0]);
        let syms = vec!["A".into(), "B".into(), "C".into()];
        let res = compute_correlation_result(&syms, &series, 2);
        let ab = res.matrix["A"]["B"].unwrap();
        assert!((ab - 1.0).abs() < 1e-6);
        let ac = res.matrix["A"]["C"].unwrap();
        assert!(ac < -0.95);
    }

    #[test]
    fn alarm_hits_and_measure() {
        let closes = [95.0, 102.0, 98.0, 105.0];
        assert_eq!(alarm_hit_count(&closes, 100.0, "above"), 2);
        assert_eq!(alarm_hit_count(&closes, 100.0, "below"), 1);
        let m = measure_range(&closes, &[Some(1000.0), Some(1300.0), Some(1600.0), Some(1900.0)], 0, 3).unwrap();
        assert_eq!(m.bars, 3);
        assert!((m.abs_diff - 10.0).abs() < 1e-6);
        assert_eq!(m.seconds, Some(900.0));
    }
}
