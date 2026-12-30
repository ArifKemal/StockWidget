//! Interactive GPU detail chart matching `tauri/src/canvas/chart.ts`.
//!
//! Renders line/candle series, VWAP overlay, optional RSI & MACD oscillator sub-panels,
//! cost basis & alarm/level lines, right-side price axis, hover crosshair with floating
//! accent-bordered time pill + bottom readout bar, and Shift+Drag range measurement.

use gpui_kit::*;
use stock_widget_core::chart_math::{macd_lines, rsi_series, vwap_series};
use stock_widget_core::format::{fmt_chart_time, fmt_money, fmt_pct};
use stock_widget_core::{tr, SeriesData};

use crate::theme::{hex_to_hsla, with_alpha, ThemeColors};

/// Interactive pointer state owned by `StockWidgetView` and passed into the chart.
#[derive(Debug, Clone, Default)]
pub struct ChartInteractionState {
    /// Cursor position local to the chart element, in logical pixels.
    pub hover_local: Option<(f32, f32)>,
    /// Shift+Drag start X (local to chart element).
    pub measure_start_x: Option<f32>,
    /// Shift+Drag current X (local to chart element).
    pub measure_cur_x: Option<f32>,
}

impl ChartInteractionState {
    pub fn reset(&mut self) {
        self.hover_local = None;
        self.measure_start_x = None;
        self.measure_cur_x = None;
    }

    pub fn is_measuring(&self) -> bool {
        self.measure_start_x.is_some() && self.measure_cur_x.is_some()
    }
}

/// Complete rendering payload for one frame of the detail chart.
#[derive(Clone)]
pub struct DetailChartPayload {
    #[allow(dead_code)]
    pub symbol: String,
    pub currency: String,
    pub tf: String,
    pub lang: String,
    pub series: SeriesData,
    pub candle_mode: bool,
    pub show_vwap: bool,
    pub show_rsi: bool,
    pub show_macd: bool,
    pub cost_basis: Option<f64>,
    pub alarm_above: Option<f64>,
    pub alarm_below: Option<f64>,
    pub levels: Vec<(f64, String, String)>, // (price, label, hex_color)
    pub up_hint: bool,
    pub height: f32,
    pub colors: ThemeColors,
    pub ui_font: String,
    pub mono_font: String,
    pub interaction: ChartInteractionState,
}

/// Plot geometry computed from widget dimensions & enabled oscillator panels.
#[derive(Debug, Clone, Copy)]
pub struct ChartRects {
    pub x1: f32,
    pub x2: f32,
    pub price_y1: f32,
    pub price_y2: f32,
    pub rsi_rect: Option<(f32, f32)>,
    pub macd_rect: Option<(f32, f32)>,
}

pub fn compute_chart_rects(w: f32, h: f32, show_rsi: bool, show_macd: bool) -> ChartRects {
    let x1 = 4.0_f32;
    let axis_w = 50.0_f32;
    let x2 = (w - axis_w).max(x1 + 20.0);
    let top_pad = 16.0_f32;
    let bottom_pad = 22.0_f32; // space for bottom readout pill

    let osc_h = 34.0_f32;
    let osc_gap = 6.0_f32;
    let mut bottom = h - bottom_pad;

    let macd_rect = if show_macd && bottom - osc_h > top_pad + 60.0 {
        let y2 = bottom;
        let y1 = y2 - osc_h;
        bottom = y1 - osc_gap;
        Some((y1, y2))
    } else {
        None
    };

    let rsi_rect = if show_rsi && bottom - osc_h > top_pad + 60.0 {
        let y2 = bottom;
        let y1 = y2 - osc_h;
        bottom = y1 - osc_gap;
        Some((y1, y2))
    } else {
        None
    };

    ChartRects {
        x1,
        x2,
        price_y1: top_pad,
        price_y2: bottom.max(top_pad + 30.0),
        rsi_rect,
        macd_rect,
    }
}

/// Maps a local X pixel coordinate to the nearest data index in `0..count`.
pub fn index_at_x(local_x: f32, x1: f32, x2: f32, count: usize) -> usize {
    if count <= 1 {
        return 0;
    }
    let frac = ((local_x - x1) / (x2 - x1).max(1.0)).clamp(0.0, 1.0);
    (frac * (count - 1) as f32).round() as usize
}

/// Formats a duration in seconds as compact Turkish/English text for Shift+Drag overlay.
pub fn fmt_duration_compact(seconds: f64, lang: &str) -> String {
    let en = stock_widget_core::is_en(lang);
    let s = seconds.abs().round() as u64;
    if s < 3600 {
        let m = (s / 60).max(1);
        format!("{m}{}", if en { "m" } else { "dk" })
    } else if s < 86_400 {
        let h = s / 3600;
        let m = (s % 3600) / 60;
        if m > 0 {
            format!("{h}{} {m}{}", if en { "h" } else { "sa" }, if en { "m" } else { "dk" })
        } else {
            format!("{h}{}", if en { "h" } else { "sa" })
        }
    } else {
        let d = s / 86_400;
        format!("{d}{}", if en { "d" } else { "g" })
    }
}

/// Builds a GPUI canvas element rendering the interactive detail chart.
///
/// The `on_bounds` callback stores the painted window-space origin & size so
/// mouse move/down/up handlers on the wrapping `div` compute exact local coordinates.
pub fn detail_chart_canvas(
    payload: DetailChartPayload,
    on_bounds: impl Fn((f32, f32), (f32, f32)) + 'static,
) -> impl IntoElement {
    let h = payload.height;
    canvas(
        move |bounds, _window, _cx| {
            on_bounds(
                (f32::from(bounds.origin.x), f32::from(bounds.origin.y)),
                (f32::from(bounds.size.width), f32::from(bounds.size.height)),
            );
            payload
        },
        move |bounds, p, window, cx| {
            paint_detail_chart(bounds, &p, window, cx);
        },
    )
    .w_full()
    .h(px(h))
}

#[derive(Clone, Copy)]
enum TextHAlign {
    Left,
    Center,
}

#[derive(Clone, Copy)]
struct TextStyleSpec<'a> {
    size: f32,
    family: &'a str,
    weight: FontWeight,
    color: Hsla,
    align: TextHAlign,
}

fn paint_text(
    window: &mut Window,
    cx: &mut App,
    text: &str,
    pos: (f32, f32),
    style: TextStyleSpec<'_>,
) -> f32 {
    if text.is_empty() {
        return 0.0;
    }
    let shared: SharedString = text.to_string().into();
    let run = TextRun {
        len: shared.len(),
        font: Font {
            family: SharedString::from(style.family.to_string()),
            features: FontFeatures::default(),
            fallbacks: None,
            weight: style.weight,
            style: FontStyle::Normal,
        },
        color: style.color,
        background_color: None,
        underline: None,
        strikethrough: None,
    };
    let shaped = window
        .text_system()
        .shape_line(shared, px(style.size), &[run], None);
    let tw = f32::from(shaped.width);
    let draw_x = match style.align {
        TextHAlign::Center => pos.0 - tw * 0.5,
        TextHAlign::Left => pos.0,
    };
    let _ = shaped.paint(
        point(px(draw_x), px(pos.1)),
        px(style.size + 3.0),
        TextAlign::Left,
        None,
        window,
        cx,
    );
    tw
}

fn measure_text_width(window: &Window, text: &str, font_size: f32, family: &str, weight: FontWeight) -> f32 {
    let shared: SharedString = text.to_string().into();
    let run = TextRun {
        len: shared.len(),
        font: Font {
            family: SharedString::from(family.to_string()),
            features: FontFeatures::default(),
            fallbacks: None,
            weight,
            style: FontStyle::Normal,
        },
        color: white(),
        background_color: None,
        underline: None,
        strikethrough: None,
    };
    f32::from(window.text_system().shape_line(shared, px(font_size), &[run], None).width)
}

fn paint_dashed_line(
    window: &mut Window,
    from: (f32, f32),
    to: (f32, f32),
    width: f32,
    dash_gap: (f32, f32),
    color: Hsla,
) {
    let mut pb = PathBuilder::stroke(px(width)).dash_array(&[px(dash_gap.0), px(dash_gap.1)]);
    pb.move_to(point(px(from.0), px(from.1)));
    pb.line_to(point(px(to.0), px(to.1)));
    if let Ok(path) = pb.build() {
        window.paint_path(path, color);
    }
}

fn paint_detail_chart(
    bounds: Bounds<Pixels>,
    p: &DetailChartPayload,
    window: &mut Window,
    cx: &mut App,
) {
    let ox = f32::from(bounds.origin.x);
    let oy = f32::from(bounds.origin.y);
    let bw = f32::from(bounds.size.width).max(40.0);
    let bh = f32::from(bounds.size.height).max(40.0);

    // Subtle chart background container
    window.paint_quad(quad(
        bounds,
        Corners::all(px(8.0)),
        with_alpha(p.colors.raised, 0.35),
        Edges::all(px(1.0)),
        with_alpha(p.colors.divider, 0.7),
        BorderStyle::Solid,
    ));

    let closes: Vec<f64> = p
        .series
        .closes
        .iter()
        .copied()
        .filter(|v| v.is_finite())
        .collect();
    if closes.len() < 2 {
        paint_text(
            window,
            cx,
            &tr(&p.lang, "veri yok"),
            (ox + bw * 0.5, oy + bh * 0.45),
            TextStyleSpec {
                size: 11.0,
                family: &p.ui_font,
                weight: FontWeight::NORMAL,
                color: p.colors.dim,
                align: TextHAlign::Center,
            },
        );
        return;
    }

    let rects = compute_chart_rects(bw, bh, p.show_rsi, p.show_macd);
    let x1 = ox + rects.x1;
    let x2 = ox + rects.x2;
    let y1 = oy + rects.price_y1;
    let y2 = oy + rects.price_y2;
    let plot_w = (x2 - x1).max(1.0);
    let plot_h = (y2 - y1).max(1.0);

    // Determine Y bounds across closes, OHLC (if candle mode), cost basis, alarms, levels
    let mut lo = f64::INFINITY;
    let mut hi = f64::NEG_INFINITY;
    let use_candles = p.candle_mode && p.series.ohlc.len() == p.series.closes.len();
    if use_candles {
        for row in &p.series.ohlc {
            if row.iter().all(|v| v.is_finite()) {
                lo = lo.min(row[2]);
                hi = hi.max(row[1]);
            }
        }
    } else {
        for &c in &closes {
            lo = lo.min(c);
            hi = hi.max(c);
        }
    }
    let is_intraday = p.tf == "1G" || p.tf == "1D";
    if let Some(a) = p.alarm_above.filter(|v| v.is_finite() && *v > 0.0) {
        if a >= lo * 0.92 && a <= hi * 1.08 {
            lo = lo.min(a);
            hi = hi.max(a);
        }
    }
    if let Some(b) = p.alarm_below.filter(|v| v.is_finite() && *v > 0.0) {
        if b >= lo * 0.92 && b <= hi * 1.08 {
            lo = lo.min(b);
            hi = hi.max(b);
        }
    }
    for (lvl, _, _) in &p.levels {
        if lvl.is_finite() && *lvl >= lo * 0.92 && *lvl <= hi * 1.08 {
            lo = lo.min(*lvl);
            hi = hi.max(*lvl);
        }
    }

    if !lo.is_finite() || !hi.is_finite() {
        return;
    }
    let raw_span = (hi - lo).max(hi.abs() * 0.002).max(1e-6);
    lo -= raw_span * 0.06;
    hi += raw_span * 0.06;
    let span = (hi - lo).max(1e-6);

    let y_of = |price: f64| -> f32 {
        y1 + (((hi - price) / span) as f32).clamp(0.0, 1.0) * plot_h
    };
    let x_of = |idx: usize, count: usize| -> f32 {
        if count <= 1 {
            x1
        } else {
            x1 + (idx as f32 / (count - 1) as f32) * plot_w
        }
    };

    // 1. Horizontal grid lines + right-side price axis labels
    let grid_levels = 4;
    for i in 0..=grid_levels {
        let frac = i as f32 / grid_levels as f32;
        let gy = y1 + frac * plot_h;
        let gval = hi - (frac as f64) * span;
        window.paint_quad(fill(
            Bounds::new(point(px(x1), px(gy)), size(px(plot_w), px(1.0))),
            with_alpha(p.colors.divider, 0.55),
        ));
        let lbl = format!("{gval:.2}");
        paint_text(
            window,
            cx,
            &lbl,
            (x2 + 4.0, gy - 5.5),
            TextStyleSpec {
                size: 9.0,
                family: &p.mono_font,
                weight: FontWeight::NORMAL,
                color: p.colors.dim,
                align: TextHAlign::Left,
            },
        );
    }

    // 2. Previous close reference dashed line (1G/1D only, when inside visible Y range)
    if is_intraday {
        if let Some(prev) = p
            .series
            .prev_close
            .filter(|v| v.is_finite() && *v > 0.0 && *v >= lo && *v <= hi)
        {
            let py = y_of(prev);
            paint_dashed_line(
                window,
                (x1, py),
                (x2, py),
                1.0,
                (3.0, 3.0),
                with_alpha(p.colors.muted, 0.55),
            );
        }
    }

    // 3. Price curve or candlesticks
    let ref_val = if is_intraday {
        p.series.prev_close.unwrap_or(closes[0])
    } else {
        closes[0]
    };
    let up = if is_intraday {
        p.up_hint
    } else if let (Some(&first), Some(&last)) = (closes.first(), closes.last()) {
        last >= first
    } else {
        p.up_hint
    };
    let main_color = if up { p.colors.green } else { p.colors.red };
    let n = p.series.closes.len();

    if use_candles {
        let step = plot_w / n.max(1) as f32;
        let body_w = (step * 0.64).clamp(1.5, 8.0);
        for (i, row) in p.series.ohlc.iter().enumerate() {
            if !row.iter().all(|v| v.is_finite()) {
                continue;
            }
            let [o, h_val, l_val, c] = *row;
            let col = if c >= o { p.colors.green } else { p.colors.red };
            let cx_pt = x_of(i, n);
            let wy1 = y_of(h_val);
            let wy2 = y_of(l_val);
            let by1 = y_of(o.max(c));
            let by2 = y_of(o.min(c));
            let bh_px = (by2 - by1).max(1.0);
            // Wick
            window.paint_quad(fill(
                Bounds::new(point(px(cx_pt - 0.5), px(wy1)), size(px(1.0), px((wy2 - wy1).max(1.0)))),
                col,
            ));
            // Body
            window.paint_quad(fill(
                Bounds::new(point(px(cx_pt - body_w * 0.5), px(by1)), size(px(body_w), px(bh_px))),
                col,
            ));
        }
    } else {
        let pts: Vec<(f32, f32)> = p
            .series
            .closes
            .iter()
            .enumerate()
            .filter(|&(_, &val)| val.is_finite())
            .map(|(i, &val)| (x_of(i, n), y_of(val)))
            .collect();
        if pts.len() >= 2 {
            // Soft gradient fill
            let mut fill_pb = PathBuilder::fill();
            fill_pb.move_to(point(px(pts[0].0), px(y2)));
            for &(px_i, py_i) in &pts {
                fill_pb.line_to(point(px(px_i), px(py_i)));
            }
            fill_pb.line_to(point(px(pts[pts.len() - 1].0), px(y2)));
            fill_pb.close();
            if let Ok(path) = fill_pb.build() {
                window.paint_path(
                    path,
                    linear_gradient(
                        180.0,
                        linear_color_stop(with_alpha(main_color, 0.34), 0.0),
                        linear_color_stop(with_alpha(main_color, 0.0), 1.0),
                    ),
                );
            }

            // Line stroke
            let mut line_pb = PathBuilder::stroke(px(1.8)).with_style(PathStyle::Stroke(
                StrokeOptions {
                    line_width: 1.8,
                    line_cap: LineCap::Round,
                    line_join: LineJoin::Round,
                    miter_limit: 4.0,
                },
            ));
            line_pb.move_to(point(px(pts[0].0), px(pts[0].1)));
            for &(px_i, py_i) in &pts[1..] {
                line_pb.line_to(point(px(px_i), px(py_i)));
            }
            if let Ok(path) = line_pb.build() {
                window.paint_path(path, main_color);
            }

            // Last price dot
            let (ex, ey) = pts[pts.len() - 1];
            window.paint_quad(quad(
                Bounds::new(point(px(ex - 2.5), px(ey - 2.5)), size(px(5.0), px(5.0))),
                Corners::all(px(2.5)),
                main_color,
                Edges::default(),
                transparent_black(),
                BorderStyle::Solid,
            ));
        }
    }

    // 4. VWAP overlay
    if p.show_vwap && p.series.ohlc.len() == n && p.series.volumes.len() == n {
        let vwap_vals = vwap_series(&p.series.ohlc, &p.series.volumes);
        let mut pb = PathBuilder::stroke(px(1.2));
        let mut started = false;
        for (i, opt_v) in vwap_vals.into_iter().enumerate() {
            if let Some(v) = opt_v.filter(|v| v.is_finite()) {
                let pt = point(px(x_of(i, n)), px(y_of(v)));
                if !started {
                    pb.move_to(pt);
                    started = true;
                } else {
                    pb.line_to(pt);
                }
            }
        }
        if started {
            if let Ok(path) = pb.build() {
                window.paint_path(path, with_alpha(p.colors.amber, 0.85));
            }
        }
    }

    // 5. Cost basis dashed line (in-range) or off-scale ↑/↓ indicator (matches Python/Tauri)
    if let Some(cost) = p.cost_basis.filter(|v| v.is_finite() && *v > 0.0) {
        let col = p.colors.accent;
        if cost >= lo && cost <= hi {
            let cy = y_of(cost);
            paint_dashed_line(window, (x1, cy), (x2, cy), 1.1, (4.0, 3.0), col);
            let lbl = format!("{} {}", tr(&p.lang, "maliyet"), fmt_money(cost, &p.currency));
            let tw = measure_text_width(window, &lbl, 8.5, &p.ui_font, FontWeight::BOLD);
            window.paint_quad(quad(
                Bounds::new(point(px(x1 + 2.0), px(cy - 12.0)), size(px(tw + 8.0), px(12.0))),
                Corners::all(px(3.0)),
                with_alpha(p.colors.card, 0.9),
                Edges::all(px(0.8)),
                with_alpha(col, 0.7),
                BorderStyle::Solid,
            ));
            paint_text(
                window,
                cx,
                &lbl,
                (x1 + 6.0, cy - 11.0),
                TextStyleSpec {
                    size: 8.5,
                    family: &p.ui_font,
                    weight: FontWeight::BOLD,
                    color: col,
                    align: TextHAlign::Left,
                },
            );
        } else {
            let arrow = if cost > hi { "↑" } else { "↓" };
            let lbl = format!("{arrow} {} {}", tr(&p.lang, "maliyet"), fmt_money(cost, &p.currency));
            let tw = measure_text_width(window, &lbl, 8.5, &p.mono_font, FontWeight::NORMAL);
            let ly = if cost > hi { y1 + 1.0 } else { y2 - 12.0 };
            paint_text(
                window,
                cx,
                &lbl,
                ((x2 - tw - 4.0).max(x1 + 2.0), ly),
                TextStyleSpec {
                    size: 8.5,
                    family: &p.mono_font,
                    weight: FontWeight::NORMAL,
                    color: p.colors.muted,
                    align: TextHAlign::Left,
                },
            );
        }
    }

    // 6. Alarm lines (above/below)
    if let Some(above) = p.alarm_above.filter(|v| v.is_finite() && *v > 0.0 && *v >= lo && *v <= hi) {
        let ay = y_of(above);
        paint_dashed_line(window, (x1, ay), (x2, ay), 1.0, (3.0, 2.0), p.colors.green);
    }
    if let Some(below) = p.alarm_below.filter(|v| v.is_finite() && *v > 0.0 && *v >= lo && *v <= hi) {
        let by = y_of(below);
        paint_dashed_line(window, (x1, by), (x2, by), 1.0, (3.0, 2.0), p.colors.red);
    }

    // 7. Custom chart levels
    for (lvl_price, _lbl, hex) in &p.levels {
        if *lvl_price >= lo && *lvl_price <= hi {
            let ly = y_of(*lvl_price);
            let lc = hex_to_hsla(hex, p.colors.amber);
            paint_dashed_line(window, (x1, ly), (x2, ly), 1.0, (2.0, 2.0), with_alpha(lc, 0.9));
        }
    }

    // 8. Optional RSI sub-panel
    if let Some((ry1_local, ry2_local)) = rects.rsi_rect {
        let ry1 = oy + ry1_local;
        let ry2 = oy + ry2_local;
        let rh = (ry2 - ry1).max(1.0);
        window.paint_quad(fill(
            Bounds::new(point(px(x1), px(ry1)), size(px(plot_w), px(rh))),
            with_alpha(p.colors.card, 0.45),
        ));
        paint_dashed_line(window, (x1, ry1 + rh * 0.3), (x2, ry1 + rh * 0.3), 0.8, (2.0, 2.0), with_alpha(p.colors.red, 0.45));
        paint_dashed_line(window, (x1, ry1 + rh * 0.7), (x2, ry1 + rh * 0.7), 0.8, (2.0, 2.0), with_alpha(p.colors.green, 0.45));
        paint_text(
            window,
            cx,
            "RSI",
            (x2 + 4.0, ry1 + 2.0),
            TextStyleSpec {
                size: 8.5,
                family: &p.ui_font,
                weight: FontWeight::BOLD,
                color: p.colors.muted,
                align: TextHAlign::Left,
            },
        );

        let rvals = rsi_series(&closes, 14);
        if rvals.len() >= 2 {
            let mut pb = PathBuilder::stroke(px(1.2));
            let offset = n.saturating_sub(rvals.len());
            for (i, &rv) in rvals.iter().enumerate() {
                let rx = x_of(offset + i, n);
                let ry = ry1 + (1.0 - (rv as f32 / 100.0).clamp(0.0, 1.0)) * rh;
                if i == 0 {
                    pb.move_to(point(px(rx), px(ry)));
                } else {
                    pb.line_to(point(px(rx), px(ry)));
                }
            }
            if let Ok(path) = pb.build() {
                window.paint_path(path, p.colors.accent);
            }
            if let Some(&last_rsi) = rvals.last() {
                paint_text(
                    window,
                    cx,
                    &format!("{last_rsi:.0}"),
                    (x2 + 4.0, ry1 + 14.0),
                    TextStyleSpec {
                        size: 8.5,
                        family: &p.mono_font,
                        weight: FontWeight::NORMAL,
                        color: if last_rsi >= 70.0 {
                            p.colors.red
                        } else if last_rsi <= 30.0 {
                            p.colors.green
                        } else {
                            p.colors.fg
                        },
                        align: TextHAlign::Left,
                    },
                );
            }
        }
    }

    // 9. Optional MACD sub-panel
    if let Some((my1_local, my2_local)) = rects.macd_rect {
        let my1 = oy + my1_local;
        let my2 = oy + my2_local;
        let mh = (my2 - my1).max(1.0);
        let mid_y = my1 + mh * 0.5;
        window.paint_quad(fill(
            Bounds::new(point(px(x1), px(my1)), size(px(plot_w), px(mh))),
            with_alpha(p.colors.card, 0.45),
        ));
        window.paint_quad(fill(
            Bounds::new(point(px(x1), px(mid_y)), size(px(plot_w), px(1.0))),
            with_alpha(p.colors.divider, 0.7),
        ));
        paint_text(
            window,
            cx,
            "MACD",
            (x2 + 4.0, my1 + 2.0),
            TextStyleSpec {
                size: 8.5,
                family: &p.ui_font,
                weight: FontWeight::BOLD,
                color: p.colors.muted,
                align: TextHAlign::Left,
            },
        );

        let (line, signal, hist) = macd_lines(&closes);
        if !hist.is_empty() {
            let max_abs = line
                .iter()
                .chain(signal.iter())
                .chain(hist.iter())
                .fold(0.0_f64, |acc, v| acc.max(v.abs()))
                .max(1e-6);
            let offset = n.saturating_sub(hist.len());
            let bw_bar = (plot_w / hist.len().max(1) as f32 * 0.65).max(1.0);
            for (i, &hv) in hist.iter().enumerate() {
                let hx = x_of(offset + i, n);
                let bh_bar = ((hv.abs() / max_abs) as f32 * (mh * 0.44)).max(1.0);
                let hy = if hv >= 0.0 { mid_y - bh_bar } else { mid_y };
                let col = if hv >= 0.0 {
                    with_alpha(p.colors.green, 0.65)
                } else {
                    with_alpha(p.colors.red, 0.65)
                };
                window.paint_quad(fill(
                    Bounds::new(point(px(hx - bw_bar * 0.5), px(hy)), size(px(bw_bar), px(bh_bar))),
                    col,
                ));
            }
            let draw_osc_line = |window: &mut Window, vals: &[f64], col: Hsla| {
                let mut pb = PathBuilder::stroke(px(1.0));
                for (i, &v) in vals.iter().enumerate() {
                    let lx = x_of(offset + i, n);
                    let ly = mid_y - ((v / max_abs) as f32 * (mh * 0.44));
                    if i == 0 {
                        pb.move_to(point(px(lx), px(ly)));
                    } else {
                        pb.line_to(point(px(lx), px(ly)));
                    }
                }
                if let Ok(path) = pb.build() {
                    window.paint_path(path, col);
                }
            };
            draw_osc_line(window, &line, p.colors.accent);
            draw_osc_line(window, &signal, p.colors.amber);
        }
    }

    // 10. Shift+Drag Range Measurement Overlay
    if let (Some(sx_local), Some(cx_local)) = (p.interaction.measure_start_x, p.interaction.measure_cur_x) {
        let i1 = index_at_x(sx_local, rects.x1, rects.x2, n);
        let i2 = index_at_x(cx_local, rects.x1, rects.x2, n);
        if i1 != i2 {
            let (lo_i, hi_i) = (i1.min(i2), i1.max(i2));
            let mx1 = x_of(lo_i, n);
            let mx2 = x_of(hi_i, n);
            let p1 = p.series.closes.get(i1).copied().unwrap_or(0.0);
            let p2 = p.series.closes.get(i2).copied().unwrap_or(0.0);
            let diff = p2 - p1;
            let pct = if p1.abs() > 1e-9 { (diff / p1) * 100.0 } else { 0.0 };
            let m_col = if diff >= 0.0 { p.colors.green } else { p.colors.red };

            window.paint_quad(fill(
                Bounds::new(point(px(mx1), px(y1)), size(px((mx2 - mx1).max(1.0)), px(plot_h))),
                with_alpha(m_col, 0.14),
            ));
            paint_dashed_line(window, (mx1, y1), (mx1, y2), 1.0, (3.0, 2.0), with_alpha(m_col, 0.85));
            paint_dashed_line(window, (mx2, y1), (mx2, y2), 1.0, (3.0, 2.0), with_alpha(m_col, 0.85));

            let dur = match (p.series.times.get(lo_i), p.series.times.get(hi_i)) {
                (Some(&t1), Some(&t2)) if t2 > t1 => format!(" · {}", fmt_duration_compact(t2 - t1, &p.lang)),
                _ => String::new(),
            };
            let sign = if diff >= 0.0 { "+" } else { "" };
            let label = format!("{}  ({}{:.2}){}", fmt_pct(pct, 2, true), sign, diff, dur);
            let tw = measure_text_width(window, &label, 9.5, &p.mono_font, FontWeight::BOLD);
            let box_w = tw + 12.0;
            let box_x = ((mx1 + mx2) * 0.5 - box_w * 0.5).clamp(x1, (x2 - box_w).max(x1));
            let box_y = y1 + 4.0;
            window.paint_quad(quad(
                Bounds::new(point(px(box_x), px(box_y)), size(px(box_w), px(18.0))),
                Corners::all(px(6.0)),
                with_alpha(p.colors.card, 0.94),
                Edges::all(px(1.0)),
                with_alpha(m_col, 0.8),
                BorderStyle::Solid,
            ));
            paint_text(
                window,
                cx,
                &label,
                (box_x + 6.0, box_y + 3.0),
                TextStyleSpec {
                    size: 9.5,
                    family: &p.mono_font,
                    weight: FontWeight::BOLD,
                    color: m_col,
                    align: TextHAlign::Left,
                },
            );
        }
    } else if let Some((hx_local, _hy_local)) = p.interaction.hover_local {
        // 11. Hover crosshair + floating accent-bordered time pill above + bottom readout bar
        if hx_local >= rects.x1 - 4.0 && hx_local <= rects.x2 + 4.0 {
            let idx = index_at_x(hx_local, rects.x1, rects.x2, n);
            if let Some(&val) = p.series.closes.get(idx).filter(|v| v.is_finite()) {
                let cx_pt = x_of(idx, n);
                let cy_pt = y_of(val);
                let cross_col = with_alpha(p.colors.muted, 0.65);

                // Vertical & horizontal crosshair lines
                paint_dashed_line(window, (cx_pt, y1), (cx_pt, y2), 1.0, (3.0, 3.0), cross_col);
                paint_dashed_line(window, (x1, cy_pt), (x2, cy_pt), 1.0, (3.0, 3.0), with_alpha(p.colors.muted, 0.4));

                // Highlight dot
                window.paint_quad(quad(
                    Bounds::new(point(px(cx_pt - 3.5), px(cy_pt - 3.5)), size(px(7.0), px(7.0))),
                    Corners::all(px(3.5)),
                    main_color,
                    Edges::all(px(1.5)),
                    p.colors.card,
                    BorderStyle::Solid,
                ));

                let time_str = p
                    .series
                    .times
                    .get(idx)
                    .map(|&ts| fmt_chart_time(ts, &p.tf, &p.lang))
                    .unwrap_or_default();
                let pct_vs_ref = if ref_val.abs() > 1e-9 {
                    (val - ref_val) / ref_val * 100.0
                } else {
                    0.0
                };
                let pct_col = if pct_vs_ref >= 0.0 {
                    p.colors.green
                } else {
                    p.colors.red
                };

                // Top floating accent-bordered time pill
                if !time_str.is_empty() {
                    let tw = measure_text_width(window, &time_str, 9.0, &p.ui_font, FontWeight::BOLD);
                    let pw = tw + 10.0;
                    let px_left = (cx_pt - pw * 0.5).clamp(x1, (x2 - pw).max(x1));
                    let py_top = oy + 1.5;
                    window.paint_quad(quad(
                        Bounds::new(point(px(px_left), px(py_top)), size(px(pw), px(14.0))),
                        Corners::all(px(4.0)),
                        p.colors.card,
                        Edges::all(px(1.0)),
                        p.colors.accent,
                        BorderStyle::Solid,
                    ));
                    paint_text(
                        window,
                        cx,
                        &time_str,
                        (px_left + 5.0, py_top + 1.5),
                        TextStyleSpec {
                            size: 9.0,
                            family: &p.ui_font,
                            weight: FontWeight::BOLD,
                            color: p.colors.fg,
                            align: TextHAlign::Left,
                        },
                    );
                }

                // Bottom rounded [ time | $price | +% ] readout bar
                let price_str = fmt_money(val, &p.currency);
                let pct_str = fmt_pct(pct_vs_ref, 2, true);
                let bar_h = 17.0_f32;
                let bar_y = oy + bh - bar_h - 2.0;
                let sep_str = " | ";
                let w_time = if time_str.is_empty() {
                    0.0
                } else {
                    measure_text_width(window, &time_str, 9.0, &p.ui_font, FontWeight::NORMAL)
                };
                let w_sep = measure_text_width(window, sep_str, 9.0, &p.ui_font, FontWeight::NORMAL);
                let w_price = measure_text_width(window, &price_str, 9.0, &p.mono_font, FontWeight::BOLD);
                let w_pct = measure_text_width(window, &pct_str, 9.0, &p.ui_font, FontWeight::BOLD);
                let total_w = 14.0 + if w_time > 0.0 { w_time + w_sep } else { 0.0 } + w_price + w_sep + w_pct;
                let bar_x = ox + (bw - total_w) * 0.5;

                window.paint_quad(quad(
                    Bounds::new(point(px(bar_x), px(bar_y)), size(px(total_w), px(bar_h))),
                    Corners::all(px(8.5)),
                    p.colors.raised,
                    Edges::all(px(1.0)),
                    p.colors.entry_border,
                    BorderStyle::Solid,
                ));
                let mut cur_x = bar_x + 7.0;
                let text_y = bar_y + 2.5;
                if w_time > 0.0 {
                    cur_x += paint_text(window, cx, &time_str, (cur_x, text_y), TextStyleSpec { size: 9.0, family: &p.ui_font, weight: FontWeight::NORMAL, color: p.colors.muted, align: TextHAlign::Left });
                    cur_x += paint_text(window, cx, sep_str, (cur_x, text_y), TextStyleSpec { size: 9.0, family: &p.ui_font, weight: FontWeight::NORMAL, color: p.colors.dim, align: TextHAlign::Left });
                }
                cur_x += paint_text(window, cx, &price_str, (cur_x, text_y), TextStyleSpec { size: 9.0, family: &p.mono_font, weight: FontWeight::BOLD, color: p.colors.fg, align: TextHAlign::Left });
                cur_x += paint_text(window, cx, sep_str, (cur_x, text_y), TextStyleSpec { size: 9.0, family: &p.ui_font, weight: FontWeight::NORMAL, color: p.colors.dim, align: TextHAlign::Left });
                paint_text(window, cx, &pct_str, (cur_x, text_y), TextStyleSpec { size: 9.0, family: &p.ui_font, weight: FontWeight::BOLD, color: pct_col, align: TextHAlign::Left });
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[core::prelude::v1::test]
    fn chart_rects_carve_oscillators_cleanly() {
        let base = compute_chart_rects(276.0, 156.0, false, false);
        assert!(base.rsi_rect.is_none());
        assert!(base.macd_rect.is_none());
        assert!(base.price_y2 > base.price_y1 + 80.0);

        let both = compute_chart_rects(276.0, 224.0, true, true);
        let (ry1, ry2) = both.rsi_rect.expect("rsi panel");
        let (my1, my2) = both.macd_rect.expect("macd panel");
        assert!(both.price_y2 < ry1);
        assert!(ry2 < my1);
        assert!(my2 <= 224.0);
    }

    #[core::prelude::v1::test]
    fn index_mapping_clamps_bounds() {
        assert_eq!(index_at_x(-10.0, 4.0, 204.0, 11), 0);
        assert_eq!(index_at_x(104.0, 4.0, 204.0, 11), 5);
        assert_eq!(index_at_x(500.0, 4.0, 204.0, 11), 10);
        assert_eq!(index_at_x(50.0, 4.0, 204.0, 1), 0);
    }

    #[core::prelude::v1::test]
    fn duration_formatting_tr_en() {
        assert_eq!(fmt_duration_compact(1800.0, "tr"), "30dk");
        assert_eq!(fmt_duration_compact(1800.0, "en"), "30m");
        assert_eq!(fmt_duration_compact(5400.0, "tr"), "1sa 30dk");
        assert_eq!(fmt_duration_compact(172_800.0, "en"), "2d");
    }
}
