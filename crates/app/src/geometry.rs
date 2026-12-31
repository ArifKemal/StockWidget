//! Window geometry, work-area clamping, left/right detail auto-flip,
//! drag position persistence, and Win32 visibility helpers.

use gpui_kit::*;
use serde_json::{json, Map};
use stock_widget_win32::{
    begin_window_drag, bring_to_front, get_dpi_scale, get_monitor_work_area, get_window_rect,
    is_window_visible, set_window_bounds, show_window, NativeHwnd, WinRect,
};

use crate::app::{StockWidgetView, DETAIL_WIDTH, MODAL_MIN_H, MODAL_MIN_W, NEWS_WIDTH, PANEL_GAP};

/// Computed screen-space window placement & detail side.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct WindowLayoutPlan {
    pub x: i32,
    pub y: i32,
    pub width: i32,
    pub height: i32,
    pub detail_left: bool,
}

/// Pure geometry helper computing anchored window bounds and left/right auto-flip.
///
/// Keeps the main card anchored at its current screen X position when opening or
/// closing the detail/news panel, flipping the detail panel to the left of the
/// card if there is insufficient horizontal space on the right.
pub fn compute_window_layout(
    cur_win: WinRect,
    work_area: Option<WinRect>,
    card_w_px: i32,
    extra_w_px: i32,
    desired_h_px: i32,
    currently_detail_left: bool,
) -> WindowLayoutPlan {
    let card_x = if currently_detail_left && cur_win.width > card_w_px + 2 {
        cur_win.right() - card_w_px
    } else {
        cur_win.x
    };
    let card_y = cur_win.y;

    let mut detail_left = false;
    if extra_w_px > 0 {
        if let Some(wa) = work_area {
            let space_right = wa.right() - (card_x + card_w_px);
            let space_left = card_x - wa.x;
            if space_right < extra_w_px && (space_left >= extra_w_px || space_left > space_right) {
                detail_left = true;
            }
        }
    }

    let total_w = card_w_px + extra_w_px;
    let mut x = if detail_left {
        card_x - extra_w_px
    } else {
        card_x
    };
    let mut y = card_y;

    if let Some(wa) = work_area {
        if x + total_w > wa.right() {
            x = (wa.right() - total_w).max(wa.x);
        }
        if x < wa.x {
            x = wa.x;
        }
        if y + desired_h_px > wa.bottom() {
            y = (wa.bottom() - desired_h_px).max(wa.y);
        }
        if y < wa.y {
            y = wa.y;
        }
    }

    WindowLayoutPlan {
        x,
        y,
        width: total_w.max(120),
        height: desired_h_px.max(120),
        detail_left,
    }
}

/// Pure geometry helper computing centered, work-area-clamped modal window bounds.
pub fn compute_modal_window_plan(
    cur_win: WinRect,
    work_area: Option<WinRect>,
    modal_w_px: i32,
    modal_h_px: i32,
) -> WindowLayoutPlan {
    let w = modal_w_px.max(cur_win.width).max(320);
    let h = modal_h_px.max(cur_win.height).max(320);
    let mut x = cur_win.x + (cur_win.width - w) / 2;
    let mut y = cur_win.y + (cur_win.height - h) / 2;

    if let Some(wa) = work_area {
        let clamped_w = w.min(wa.width.max(320));
        let clamped_h = h.min(wa.height.max(320));
        x = cur_win.x + (cur_win.width - clamped_w) / 2;
        y = cur_win.y + (cur_win.height - clamped_h) / 2;
        if x + clamped_w > wa.right() {
            x = wa.right() - clamped_w;
        }
        if x < wa.x {
            x = wa.x;
        }
        if y + clamped_h > wa.bottom() {
            y = wa.bottom() - clamped_h;
        }
        if y < wa.y {
            y = wa.y;
        }
        return WindowLayoutPlan {
            x,
            y,
            width: clamped_w,
            height: clamped_h,
            detail_left: false,
        };
    }

    WindowLayoutPlan {
        x,
        y,
        width: w,
        height: h,
        detail_left: false,
    }
}

/// Computes the logical `(x, y)` origin of the main card to persist in `config.json`.
/// When the detail panel is open on the left, shifts X to the card's actual left edge
/// so reopening on next launch places the card where the user dragged it.
pub fn logical_card_origin(
    win_rect: WinRect,
    card_w_px: i32,
    detail_side_left: bool,
    dpi_scale: f32,
) -> (i32, i32) {
    let scale = dpi_scale.max(0.5);
    let card_x_px = if detail_side_left && win_rect.width > card_w_px + 2 {
        win_rect.right() - card_w_px
    } else {
        win_rect.x
    };
    let lx = (card_x_px as f32 / scale).round() as i32;
    let ly = (win_rect.y as f32 / scale).round() as i32;
    (lx, ly)
}

impl StockWidgetView {
    pub fn estimated_card_height(&self) -> f32 {
        let is_compact = self.cfg_str("density", "normal") == "compact";
        let row_h = if is_compact { 40.0 } else { 46.0 };
        let count = self.visible_symbols().len().clamp(1, 11) as f32;
        let mut h = 34.0; // header
        if self.search_open {
            h += 31.0;
        }
        if !self.group_tabs().is_empty() {
            h += 24.0;
        }
        h += count * row_h;
        if self.cfg_bool("macro_strip", false) {
            h += 22.0;
        }
        if self.cfg_bool("show_portfolio_footer", true) {
            h += 28.0;
        }
        if self.toast.is_some() {
            h += 30.0;
        }
        if self.show_update_banner() {
            h += 30.0;
        }
        h += 30.0; // footer
        h += 2.0; // borders
        h
    }

    pub fn desired_window_height(&self) -> f32 {
        let mut h = self.estimated_card_height();
        if self.detail_open {
            let detail_min = if self.show_rsi && self.show_macd {
                646.0
            } else if self.show_rsi || self.show_macd {
                610.0
            } else {
                572.0
            };
            h = h.max(detail_min);
        }
        if self.context_menu.is_some() {
            h = h.max(480.0);
        }
        h
    }

    pub fn sync_window_geometry(&mut self, window: &mut Window) {
        if let Some(modal) = &self.active_modal {
            let (min_w, min_h) = modal.min_window_size();
            let target_w = min_w.max(MODAL_MIN_W);
            let target_h = min_h.max(MODAL_MIN_H);
            window.resize(size(px(target_w), px(target_h)));
            if let Some(hwnd) = self.hwnd.filter(|h| h.is_valid()) {
                let scale = get_dpi_scale(hwnd).max(0.5);
                let modal_w_px = (target_w * scale).round() as i32;
                let modal_h_px = (target_h * scale).round() as i32;
                if let Some(cur_rect) = get_window_rect(hwnd) {
                    let wa = get_monitor_work_area(hwnd);
                    let plan = compute_modal_window_plan(cur_rect, wa, modal_w_px, modal_h_px);
                    set_window_bounds(hwnd, plan.x, plan.y, plan.width, plan.height);
                }
            }
            return;
        }

        let card_w = self.card_width();
        let extra_w = if self.detail_open {
            let news_w = if self.is_news_rail_visible() {
                NEWS_WIDTH
            } else {
                0.0
            };
            PANEL_GAP + DETAIL_WIDTH + news_w
        } else {
            0.0
        };
        let total_w = card_w + extra_w;
        let desired_h = self.desired_window_height();

        window.resize(size(px(total_w), px(desired_h)));
        if let Some(hwnd) = self.hwnd.filter(|h| h.is_valid()) {
            let scale = get_dpi_scale(hwnd).max(0.5);
            let card_w_px = (card_w * scale).round() as i32;
            let extra_w_px = (extra_w * scale).round() as i32;
            let desired_h_px = (desired_h * scale).round() as i32;
            let anchor_rect = self.pre_modal_rect.take().or_else(|| get_window_rect(hwnd));
            if let Some(cur_rect) = anchor_rect {
                let wa = get_monitor_work_area(hwnd);
                let plan = compute_window_layout(
                    cur_rect,
                    wa,
                    card_w_px,
                    extra_w_px,
                    desired_h_px,
                    self.detail_side_left,
                );
                self.detail_side_left = plan.detail_left;
                set_window_bounds(hwnd, plan.x, plan.y, plan.width, plan.height);
            }
        }
    }

    /// Saves the current card `(x, y)` position to `config.json` immediately after drag.
    pub fn persist_current_window_position(&mut self) {
        let Some(hwnd) = self.hwnd.filter(|h| h.is_valid()) else {
            return;
        };
        let Some(rect) = get_window_rect(hwnd) else {
            return;
        };
        let scale = get_dpi_scale(hwnd).max(0.5);
        let card_w_px = (self.card_width() * scale).round() as i32;
        let (lx, ly) = logical_card_origin(rect, card_w_px, self.detail_side_left, scale);
        let mut p = Map::new();
        p.insert("x".into(), json!(lx));
        p.insert("y".into(), json!(ly));
        self.apply_config_patch(p);
    }

    /// Starts native Win32 caption drag, then clamps on-screen & saves the new position immediately.
    pub fn begin_drag(&mut self, window: &mut Window) {
        if let Some(hwnd) = self.hwnd.or_else(|| NativeHwnd::from_window_handle(window)) {
            begin_window_drag(hwnd);
            self.hwnd = Some(hwnd);
            self.sync_window_geometry(window);
            self.persist_current_window_position();
        }
    }

    pub fn toggle_visibility(&self) {
        if let Some(hwnd) = self.hwnd.filter(|h| h.is_valid()) {
            if is_window_visible(hwnd) {
                show_window(hwnd, false);
            } else {
                bring_to_front(hwnd);
            }
        }
    }

    pub fn hide_to_tray(&self) {
        if let Some(hwnd) = self.hwnd.filter(|h| h.is_valid()) {
            show_window(hwnd, false);
        }
    }

    pub fn quit_app(&self, cx: &mut App) {
        self.engine.save_snapshot();
        cx.quit();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[core::prelude::v1::test]
    fn layout_keeps_card_anchored_right_when_space_available() {
        let wa = WinRect {
            x: 0,
            y: 0,
            width: 1920,
            height: 1040,
        };
        let cur = WinRect {
            x: 100,
            y: 100,
            width: 300,
            height: 360,
        };
        let plan = compute_window_layout(cur, Some(wa), 300, 648, 484, false);
        assert!(!plan.detail_left);
        assert_eq!(plan.x, 100);
        assert_eq!(plan.y, 100);
        assert_eq!(plan.width, 948);
        assert_eq!(plan.height, 484);
    }

    #[core::prelude::v1::test]
    fn layout_flips_detail_left_near_right_edge() {
        let wa = WinRect {
            x: 0,
            y: 0,
            width: 1920,
            height: 1040,
        };
        let cur = WinRect {
            x: 1580,
            y: 100,
            width: 300,
            height: 360,
        };
        let plan = compute_window_layout(cur, Some(wa), 300, 648, 484, false);
        assert!(plan.detail_left);
        // Right edge of card remains anchored at 1580 + 300 = 1880
        assert_eq!(plan.x + plan.width, 1880);
    }

    #[core::prelude::v1::test]
    fn layout_restores_card_anchor_when_closing_from_left_mode() {
        let wa = WinRect {
            x: 0,
            y: 0,
            width: 1920,
            height: 1040,
        };
        let cur = WinRect {
            x: 932,
            y: 100,
            width: 948,
            height: 484,
        };
        let plan = compute_window_layout(cur, Some(wa), 300, 0, 360, true);
        assert!(!plan.detail_left);
        assert_eq!(plan.x, 1580);
        assert_eq!(plan.width, 300);
    }

    #[core::prelude::v1::test]
    fn modal_layout_expands_centered_and_clamps_to_work_area() {
        let wa = WinRect {
            x: 0,
            y: 0,
            width: 1920,
            height: 1040,
        };
        let cur = WinRect {
            x: 1700,
            y: 700,
            width: 300,
            height: 360,
        };
        let plan = compute_modal_window_plan(cur, Some(wa), 540, 520);
        assert_eq!(plan.width, 540);
        assert_eq!(plan.height, 520);
        assert!(plan.x + plan.width <= wa.right());
        assert!(plan.y + plan.height <= wa.bottom());
        assert!(plan.x >= wa.x && plan.y >= wa.y);
    }

    #[core::prelude::v1::test]
    fn logical_card_origin_accounts_for_left_detail_and_dpi() {
        let rect = WinRect {
            x: 600,
            y: 150,
            width: 900,
            height: 500,
        };
        // Normal right-anchored mode at 150% DPI
        assert_eq!(logical_card_origin(rect, 450, false, 1.5), (400, 100));
        // Left-detail mode: card left edge is 600 + 900 - 450 = 1050 px -> 700 logical px
        assert_eq!(logical_card_origin(rect, 450, true, 1.5), (700, 100));
    }
}
