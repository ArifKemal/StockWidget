//! GPU-painted row sparkline + mini volume bars matching `tauri/src/canvas/sparkline.ts`.

use gpui_kit::*;
use stock_widget_core::chart_math::volume_spike;

use crate::theme::{mix_hsla, with_alpha, ThemeColors};

/// Precomputed data needed to paint a sparkline on the GPU canvas.
#[derive(Clone)]
pub struct SparklineData {
    pub closes: Vec<f64>,
    pub volumes: Vec<f64>,
    pub up: bool,
    pub show_volume: bool,
    pub width: f32,
    pub height: f32,
    pub colors: ThemeColors,
    pub ui_font: String,
}

/// Maps price values into `(x, y)` points inside a `(width, height)` box.
/// Uses Python/Tauri parity padding (`pad_top=1.2`, `pad_bottom=1.2`, `pad_left=0.5`, `pad_right=2.5`).
pub fn compute_sparkline_points(values: &[f64], width: f32, height: f32) -> Vec<(f32, f32)> {
    let valid: Vec<f64> = values.iter().copied().filter(|v| v.is_finite()).collect();
    if valid.len() < 2 {
        return Vec::new();
    }
    let pad_top = 1.2_f32;
    let pad_bottom = 1.2_f32;
    let pad_left = 0.5_f32;
    let pad_right = 2.5_f32;
    let plot_w = (width - pad_left - pad_right).max(1.0);
    let plot_h = (height - pad_top - pad_bottom).max(1.0);

    let mut min_val = f64::INFINITY;
    let mut max_val = f64::NEG_INFINITY;
    for &v in &valid {
        if v < min_val {
            min_val = v;
        }
        if v > max_val {
            max_val = v;
        }
    }
    let span = (max_val - min_val).max(1e-9);
    let denom = (valid.len() - 1) as f32;

    valid
        .into_iter()
        .enumerate()
        .map(|(i, val)| {
            let x = pad_left + (i as f32 / denom) * plot_w;
            let y = pad_top + (((max_val - val) / span) as f32) * plot_h;
            (x, y)
        })
        .collect()
}

/// Builds a GPUI GPU-painted sparkline element (`72x18px` normal / `64x15px` compact).
pub fn sparkline_element(data: SparklineData) -> impl IntoElement {
    let w = data.width;
    let h = data.height;
    canvas(
        move |_bounds, _window, _cx| data,
        move |bounds, data, window, cx| {
            let valid: Vec<f64> = data
                .closes
                .iter()
                .copied()
                .filter(|v| v.is_finite())
                .collect();
            if valid.len() < 2 {
                // Thin horizontal placeholder divider when no sparkline points exist
                let cy = bounds.origin.y + bounds.size.height * 0.5;
                window.paint_quad(fill(
                    Bounds::new(point(bounds.origin.x, cy), size(bounds.size.width, px(1.0))),
                    data.colors.divider,
                ));
                return;
            }

            let ox = f32::from(bounds.origin.x);
            let oy = f32::from(bounds.origin.y);
            let bw = f32::from(bounds.size.width).max(1.0);
            let bh = f32::from(bounds.size.height).max(1.0);
            let line_color = if data.up {
                data.colors.green
            } else {
                data.colors.red
            };

            // 1. Mini volume bars underneath (max 5px, mix(card, col, 0.55))
            if data.show_volume && !data.volumes.is_empty() && data.volumes.len() == valid.len() {
                let max_vol = data
                    .volumes
                    .iter()
                    .copied()
                    .filter(|v| v.is_finite() && *v > 0.0)
                    .fold(0.0_f64, f64::max);
                if max_vol > 0.0 {
                    let n = data.volumes.len();
                    let step = bw / n as f32;
                    let bar_w = (step * 0.7).max(1.0);
                    let max_bar_h = 5.0_f32.min(bh * 0.35);
                    let bar_color = mix_hsla(data.colors.card, line_color, 0.55);
                    for (i, &vol) in data.volumes.iter().enumerate() {
                        if !vol.is_finite() || vol <= 0.0 {
                            continue;
                        }
                        let bar_h = ((vol / max_vol) as f32 * max_bar_h).round().max(1.0);
                        let x = ox + (i as f32 * step).round();
                        let y = oy + bh - bar_h;
                        window.paint_quad(fill(
                            Bounds::new(point(px(x), px(y)), size(px(bar_w), px(bar_h))),
                            bar_color,
                        ));
                    }
                }
            }

            // 2. Curve coordinates
            let pts = compute_sparkline_points(&valid, bw, bh);
            if pts.len() < 2 {
                return;
            }

            // 3. Soft vertical gradient fill beneath curve (alpha 0.45 -> 0.0)
            let mut fill_pb = PathBuilder::fill();
            fill_pb.move_to(point(px(ox + pts[0].0), px(oy + bh)));
            for &(x, y) in &pts {
                fill_pb.line_to(point(px(ox + x), px(oy + y)));
            }
            fill_pb.line_to(point(px(ox + pts[pts.len() - 1].0), px(oy + bh)));
            fill_pb.close();
            if let Ok(path) = fill_pb.build() {
                window.paint_path(
                    path,
                    linear_gradient(
                        180.0,
                        linear_color_stop(with_alpha(line_color, 0.45), 0.0),
                        linear_color_stop(with_alpha(line_color, 0.0), 1.0),
                    ),
                );
            }

            // 4. Crisp 1.6px smooth stroke
            let mut stroke_pb = PathBuilder::stroke(px(1.6)).with_style(PathStyle::Stroke(
                StrokeOptions {
                    line_width: 1.6,
                    line_cap: LineCap::Round,
                    line_join: LineJoin::Round,
                    miter_limit: 4.0,
                },
            ));
            stroke_pb.move_to(point(px(ox + pts[0].0), px(oy + pts[0].1)));
            for &(x, y) in &pts[1..] {
                stroke_pb.line_to(point(px(ox + x), px(oy + y)));
            }
            if let Ok(path) = stroke_pb.build() {
                window.paint_path(path, line_color);
            }

            // 5. End-point dot (r = 2.0px)
            let (ex, ey) = pts[pts.len() - 1];
            let r = 2.0_f32;
            window.paint_quad(quad(
                Bounds::new(point(px(ox + ex - r), px(oy + ey - r)), size(px(r * 2.0), px(r * 2.0))),
                Corners::all(px(r)),
                line_color,
                Edges::default(),
                transparent_black(),
                BorderStyle::Solid,
            ));

            // 6. Subtle amber "H" volume spike indicator (>= 2.0x avg)
            if data.show_volume {
                if let Some(spike) = volume_spike(&data.volumes, 20) {
                    if spike >= 2.0 {
                        let label: SharedString = "H".into();
                        let font = Font {
                            family: SharedString::from(data.ui_font.clone()),
                            features: FontFeatures::default(),
                            fallbacks: None,
                            weight: FontWeight::BOLD,
                            style: FontStyle::Normal,
                        };
                        let run = TextRun {
                            len: label.len(),
                            font,
                            color: data.colors.amber,
                            background_color: None,
                            underline: None,
                            strikethrough: None,
                        };
                        let shaped = window.text_system().shape_line(label, px(8.0), &[run], None);
                        let tx = ox + bw - f32::from(shaped.width) - 1.0;
                        let ty = oy;
                        let _ = shaped.paint(point(px(tx), px(ty)), px(9.0), TextAlign::Left, None, window, cx);
                    }
                }
            }
        },
    )
    .w(px(w))
    .h(px(h))
    .flex_shrink_0()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[core::prelude::v1::test]
    fn sparkline_points_span_full_height_with_padding() {
        let pts = compute_sparkline_points(&[10.0, 20.0, 15.0], 72.0, 18.0);
        assert_eq!(pts.len(), 3);
        // Min value (10) maps to bottom (18 - 1.2 = 16.8), max (20) maps to top (1.2)
        assert!((pts[0].1 - 16.8).abs() < 1e-3);
        assert!((pts[1].1 - 1.2).abs() < 1e-3);
        assert!((pts[2].1 - 9.0).abs() < 1e-3);
        assert!((pts[0].0 - 0.5).abs() < 1e-3);
        assert!((pts[2].0 - 69.5).abs() < 1e-3);
    }

    #[core::prelude::v1::test]
    fn sparkline_points_handle_short_and_flat_series() {
        assert!(compute_sparkline_points(&[10.0], 72.0, 18.0).is_empty());
        let flat = compute_sparkline_points(&[5.0, 5.0, 5.0], 72.0, 18.0);
        assert_eq!(flat.len(), 3);
        assert!(flat.iter().all(|(_, y)| y.is_finite()));
    }
}
