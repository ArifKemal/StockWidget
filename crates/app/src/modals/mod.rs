//! Modal dialogs, Theme & Layout Studio, Command Palette (`Ctrl+K`), and Shortcuts (`F1`).
//!
//! All modals render inside a spacious GPU-accelerated overlay card (`>= 540x520` window
//! bounds while open) and share a unified text input + keyboard navigation state.

pub mod analytics;
pub mod palette;
pub mod portfolio;
pub mod settings;
pub mod studio;
pub mod symbols;

use std::collections::HashMap;

use gpui_kit::prelude::FluentBuilder;
use gpui_kit::*;
use stock_widget_core::{
    tr, CatalystItem, ExtractedTheme, FundamentalsData,
};

use crate::app::StockWidgetView;
use crate::theme::{with_alpha, ThemeColors};

pub const MODAL_MIN_W: f32 = 540.0;
pub const MODAL_MIN_H: f32 = 520.0;

/// Active modal dialog variant held by `StockWidgetView`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ActiveModal {
    Symbols,
    Portfolio,
    Alarms { symbol: Option<String> },
    Settings,
    Studio,
    Groups,
    Fundamentals { symbol: String },
    SecXray { symbol: String },
    Correlation,
    Catalysts,
    CommandPalette,
    Shortcuts,
}

impl ActiveModal {
    pub fn title(&self, lang: &str) -> String {
        let en = stock_widget_core::is_en(lang);
        match self {
            Self::Symbols => tr(lang, "Sembol ekle / çıkar"),
            Self::Portfolio => tr(lang, "Portföy"),
            Self::Alarms { symbol: Some(sym) } => format!("{} · {}", tr(lang, "Alarmlar"), sym),
            Self::Alarms { symbol: None } => tr(lang, "Alarmlar"),
            Self::Settings => tr(lang, "Ayarlar"),
            Self::Studio => tr(lang, "Tema Stüdyosu"),
            Self::Groups => tr(lang, "Gruplar"),
            Self::Fundamentals { symbol } => format!("{symbol} · {}", tr(lang, "Temel veriler")),
            Self::SecXray { symbol } => format!("{symbol} · SEC Röntgen"),
            Self::Correlation => tr(lang, "Korelasyon"),
            Self::Catalysts => tr(lang, "Katalizörler"),
            Self::CommandPalette => {
                if en {
                    "Command Palette".to_string()
                } else {
                    "Komut Paleti".to_string()
                }
            }
            Self::Shortcuts => {
                if en {
                    "Keyboard Shortcuts".to_string()
                } else {
                    "Klavye Kısayolları".to_string()
                }
            }
        }
    }

    /// Logical modal content minimum window dimensions `(w, h)`.
    pub fn min_window_size(&self) -> (f32, f32) {
        match self {
            Self::CommandPalette => (MODAL_MIN_W, 460.0_f32.max(MODAL_MIN_H)),
            Self::Shortcuts => (MODAL_MIN_W, MODAL_MIN_H),
            _ => (MODAL_MIN_W, MODAL_MIN_H),
        }
    }
}

/// Identifies whichever text field inside an open modal currently owns keyboard input.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ModalField {
    SymbolAdd,
    WatchlistName,
    PosSymbol,
    PosQty,
    PosAvg,
    AlarmAbove,
    AlarmBelow,
    AlarmPct,
    AlarmProfit,
    AlarmLoss,
    GroupName,
    PaletteQuery,
}

impl ModalField {
    pub fn cycle_order(modal: &ActiveModal, state: &ModalState) -> &'static [ModalField] {
        match modal {
            ActiveModal::Symbols => &[Self::SymbolAdd, Self::WatchlistName],
            ActiveModal::Portfolio if state.portfolio_tab == PortfolioTab::Positions => {
                &[Self::PosSymbol, Self::PosQty, Self::PosAvg]
            }
            ActiveModal::Alarms { .. } if state.alarms_tab == AlarmsTab::Rules => &[
                Self::AlarmAbove,
                Self::AlarmBelow,
                Self::AlarmPct,
                Self::AlarmProfit,
                Self::AlarmLoss,
            ],
            ActiveModal::Groups => &[Self::GroupName],
            ActiveModal::CommandPalette => &[Self::PaletteQuery],
            _ => &[],
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum PortfolioTab {
    #[default]
    Positions,
    Allocation,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum AllocChartMode {
    Bar,
    Donut,
    #[default]
    Treemap,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum AlarmsTab {
    #[default]
    Rules,
    History,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum StudioTab {
    #[default]
    Themes,
    Layout,
}

/// Transient modal UI state owned by `StockWidgetView`.
#[derive(Debug, Default)]
pub struct ModalState {
    pub focused_field: Option<ModalField>,

    // Symbols modal
    pub symbol_input: String,
    pub symbol_resolving: bool,
    pub symbol_status: Option<(bool, String)>, // (is_error, message)
    pub watchlist_name_input: String,

    // Portfolio modal
    pub portfolio_tab: PortfolioTab,
    pub alloc_mode: AllocChartMode,
    pub pos_symbol: String,
    pub pos_qty: String,
    pub pos_avg: String,
    pub pos_editing: Option<String>,
    pub pos_status: Option<(bool, String)>,

    // Alarms modal
    pub alarms_tab: AlarmsTab,
    pub alarm_symbol: String,
    pub alarm_above: String,
    pub alarm_below: String,
    pub alarm_pct: String,
    pub alarm_profit: String,
    pub alarm_loss: String,
    pub alarm_extended: bool,
    pub alarm_status: Option<(bool, String)>,

    // Analytics async caches & states
    pub fundamentals_cache: HashMap<String, Result<FundamentalsData, String>>,
    pub fundamentals_loading: Option<String>,
    pub sec_xray_cache: HashMap<String, serde_json::Value>,
    pub sec_xray_loading: Option<String>,
    pub catalysts: Option<Vec<CatalystItem>>,
    pub catalysts_loading: bool,
    pub correlations_loading: bool,

    // Studio modal
    pub studio_tab: StudioTab,
    pub wallpaper_preview: Option<ExtractedTheme>,
    pub wallpaper_status: Option<(bool, String)>,

    // Settings modal
    pub backup_status: Option<(bool, String)>,
    pub autostart_enabled: bool,

    // Groups modal
    pub group_name_input: String,

    // Command palette
    pub palette_query: String,
    pub palette_index: usize,
}

impl ModalState {
    pub fn field_mut(&mut self, field: ModalField) -> &mut String {
        match field {
            ModalField::SymbolAdd => &mut self.symbol_input,
            ModalField::WatchlistName => &mut self.watchlist_name_input,
            ModalField::PosSymbol => &mut self.pos_symbol,
            ModalField::PosQty => &mut self.pos_qty,
            ModalField::PosAvg => &mut self.pos_avg,
            ModalField::AlarmAbove => &mut self.alarm_above,
            ModalField::AlarmBelow => &mut self.alarm_below,
            ModalField::AlarmPct => &mut self.alarm_pct,
            ModalField::AlarmProfit => &mut self.alarm_profit,
            ModalField::AlarmLoss => &mut self.alarm_loss,
            ModalField::GroupName => &mut self.group_name_input,
            ModalField::PaletteQuery => &mut self.palette_query,
        }
    }

    pub fn cycle_focus(&mut self, modal: &ActiveModal, reverse: bool) {
        let order = ModalField::cycle_order(modal, self);
        if order.is_empty() {
            self.focused_field = None;
            return;
        }
        let next_idx = match self.focused_field.and_then(|f| order.iter().position(|&x| x == f)) {
            Some(i) => {
                if reverse {
                    if i == 0 { order.len() - 1 } else { i - 1 }
                } else {
                    (i + 1) % order.len()
                }
            }
            None => 0,
        };
        self.focused_field = Some(order[next_idx]);
    }
}

/// Top-level keyboard event router for open modals. Returns `true` if the event was consumed.
pub fn handle_modal_key_down(
    view: &mut StockWidgetView,
    modal: &ActiveModal,
    ev: &KeyDownEvent,
    window: &mut Window,
    cx: &mut Context<StockWidgetView>,
) -> bool {
    let key = ev.keystroke.key.as_str();
    let ctrl = ev.keystroke.modifiers.control;
    let alt = ev.keystroke.modifiers.alt;
    let shift = ev.keystroke.modifiers.shift;

    // Tab cycling between text inputs
    if key.eq_ignore_ascii_case("tab") {
        view.modal_state.cycle_focus(modal, shift);
        cx.notify();
        return true;
    }

    // Command palette arrow navigation + Enter execute
    if matches!(modal, ActiveModal::CommandPalette) {
        let items = palette::filtered_palette_items(view, &view.modal_state.palette_query, &view.lang());
        if key.eq_ignore_ascii_case("down") {
            if !items.is_empty() {
                view.modal_state.palette_index =
                    (view.modal_state.palette_index + 1).min(items.len() - 1);
                cx.notify();
            }
            return true;
        }
        if key.eq_ignore_ascii_case("up") {
            view.modal_state.palette_index = view.modal_state.palette_index.saturating_sub(1);
            cx.notify();
            return true;
        }
        if key.eq_ignore_ascii_case("enter") {
            if let Some(item) = items.get(view.modal_state.palette_index).or_else(|| items.first()) {
                palette::execute_palette_action(item.action.clone(), view, window, cx);
            }
            return true;
        }
    }

    // Paste into focused field (`Ctrl+V`)
    if ctrl && key.eq_ignore_ascii_case("v") {
        if let Some(field) = view.modal_state.focused_field {
            if let Some(clip) = cx.read_from_clipboard().and_then(|c| c.text()) {
                let sanitized = sanitize_input_text(&clip, is_numeric_field(field));
                if !sanitized.is_empty() {
                    view.modal_state.field_mut(field).push_str(&sanitized);
                    if field == ModalField::PaletteQuery {
                        view.modal_state.palette_index = 0;
                    }
                    cx.notify();
                }
            }
            return true;
        }
    }

    // Enter submits focused modal form
    if key.eq_ignore_ascii_case("enter") {
        match modal {
            ActiveModal::Symbols => match view.modal_state.focused_field {
                Some(ModalField::WatchlistName) => {
                    symbols::save_current_watchlist(view, cx);
                    return true;
                }
                _ => {
                    symbols::submit_add_symbol(view, cx);
                    return true;
                }
            },
            ActiveModal::Portfolio => {
                if view.modal_state.portfolio_tab == PortfolioTab::Positions {
                    portfolio::submit_position_form(view, cx);
                    return true;
                }
            }
            ActiveModal::Alarms { .. } if view.modal_state.alarms_tab == AlarmsTab::Rules => {
                analytics::save_alarm_form(view, cx);
                return true;
            }
            ActiveModal::Groups => {
                if let Some(sym) = view.selected_symbol.clone() {
                    let grp = view.modal_state.group_name_input.clone();
                    if !grp.trim().is_empty() {
                        settings::assign_symbol_group(view, &sym, Some(&grp), cx);
                        return true;
                    }
                }
            }
            _ => {}
        }
    }

    // Backspace & printable characters for focused field
    if let Some(field) = view.modal_state.focused_field {
        if !ctrl && !alt {
            if key.eq_ignore_ascii_case("backspace") {
                view.modal_state.field_mut(field).pop();
                if field == ModalField::PaletteQuery {
                    view.modal_state.palette_index = 0;
                }
                cx.notify();
                return true;
            }
            if let Some(ch) = ev.keystroke.key_char.as_deref() {
                let sanitized = sanitize_input_text(ch, is_numeric_field(field));
                if !sanitized.is_empty() {
                    view.modal_state.field_mut(field).push_str(&sanitized);
                    if field == ModalField::PaletteQuery {
                        view.modal_state.palette_index = 0;
                    }
                    cx.notify();
                    return true;
                }
            }
        }
    }

    false
}

fn is_numeric_field(field: ModalField) -> bool {
    matches!(
        field,
        ModalField::PosQty
            | ModalField::PosAvg
            | ModalField::AlarmAbove
            | ModalField::AlarmBelow
            | ModalField::AlarmPct
            | ModalField::AlarmProfit
            | ModalField::AlarmLoss
    )
}

/// Sanitizes typed or pasted text for modal inputs (single line, no control chars).
pub fn sanitize_input_text(raw: &str, numeric_only: bool) -> String {
    raw.chars()
        .filter(|&c| {
            if c.is_control() {
                return false;
            }
            if numeric_only {
                c.is_ascii_digit() || c == '.' || c == ','
            } else {
                true
            }
        })
        .collect()
}

/// Parses a user-entered number accepting either `.` or `,` decimal separator.
pub fn parse_user_number(raw: &str) -> Option<f64> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return None;
    }
    let normalized = trimmed.replace(',', ".");
    normalized.parse::<f64>().ok().filter(|v| v.is_finite())
}

/// Renders the active modal inside a full-window translucent backdrop.
#[allow(clippy::too_many_arguments)]
pub fn render_modal_overlay(
    modal: &ActiveModal,
    view: &StockWidgetView,
    colors: &ThemeColors,
    ui_font: &str,
    mono_font: &str,
    lang: &str,
    corner_radius: f32,
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let title = modal.title(lang);
    let body = match modal {
        ActiveModal::Symbols => symbols::render_symbols_modal(view, colors, mono_font, lang, cx),
        ActiveModal::Portfolio => {
            portfolio::render_portfolio_modal(view, colors, ui_font, mono_font, lang, cx)
        }
        ActiveModal::Alarms { symbol } => {
            analytics::render_alarms_modal(symbol.as_deref(), view, colors, mono_font, lang, cx)
        }
        ActiveModal::Fundamentals { symbol } => {
            analytics::render_fundamentals_modal(symbol, view, colors, mono_font, lang, cx)
        }
        ActiveModal::SecXray { symbol } => {
            analytics::render_sec_xray_modal(symbol, view, colors, mono_font, lang, cx)
        }
        ActiveModal::Correlation => {
            analytics::render_correlation_modal(view, colors, mono_font, lang, cx)
        }
        ActiveModal::Catalysts => {
            analytics::render_catalysts_modal(view, colors, mono_font, lang, cx)
        }
        ActiveModal::Studio => studio::render_studio_modal(view, colors, mono_font, lang, cx),
        ActiveModal::Settings => settings::render_settings_modal(view, colors, mono_font, lang, cx),
        ActiveModal::Groups => settings::render_groups_modal(view, colors, lang, cx),
        ActiveModal::CommandPalette => {
            palette::render_command_palette(view, colors, mono_font, lang, cx)
        }
        ActiveModal::Shortcuts => palette::render_shortcuts_modal(colors, mono_font, lang),
    };

    let (modal_max_w, modal_max_h) = (520.0_f32, 496.0_f32);

    div()
        .id("modal-backdrop")
        .absolute()
        .top_0()
        .left_0()
        .right_0()
        .bottom_0()
        .flex()
        .items_center()
        .justify_center()
        .p(px(10.0))
        .bg(with_alpha(rgb(0x05070c).into(), 0.72))
        .rounded(px(corner_radius))
        .on_mouse_down(
            MouseButton::Left,
            cx.listener(|this, _, window, cx| {
                this.close_modal(window, cx);
            }),
        )
        .child(
            div()
                .id("modal-card")
                .w_full()
                .max_w(px(modal_max_w))
                .h_full()
                .max_h(px(modal_max_h))
                .rounded(px(12.0))
                .bg(colors.card)
                .border_1()
                .border_color(colors.entry_border)
                .shadow_lg()
                .overflow_hidden()
                .flex()
                .flex_col()
                .font_family(SharedString::from(ui_font.to_string()))
                .on_mouse_down(MouseButton::Left, |_, _, cx| {
                    cx.stop_propagation();
                })
                .on_mouse_down(MouseButton::Right, |_, _, cx| {
                    cx.stop_propagation();
                })
                // Header
                .child(
                    div()
                        .h(px(38.0))
                        .px(px(14.0))
                        .flex()
                        .items_center()
                        .justify_between()
                        .gap(px(8.0))
                        .flex_shrink_0()
                        .border_b_1()
                        .border_color(colors.divider)
                        .child(
                            div()
                                .flex_1()
                                .min_w_0()
                                .text_size(px(12.5))
                                .font_weight(FontWeight::BOLD)
                                .text_color(colors.fg)
                                .truncate()
                                .child(title),
                        )
                        .child(
                            div()
                                .flex()
                                .items_center()
                                .gap(px(6.0))
                                .child(
                                    div()
                                        .text_size(px(9.0))
                                        .text_color(colors.dim)
                                        .child("Esc"),
                                )
                                .child(
                                    div()
                                        .id("modal-close-btn")
                                        .w(px(22.0))
                                        .h(px(22.0))
                                        .rounded(px(6.0))
                                        .flex()
                                        .items_center()
                                        .justify_center()
                                        .cursor_pointer()
                                        .text_size(px(11.0))
                                        .text_color(colors.muted)
                                        .hover(|s| s.bg(colors.hover).text_color(colors.fg))
                                        .on_click(cx.listener(|this, _, window, cx| {
                                            this.close_modal(window, cx);
                                        }))
                                        .child("✕"),
                                ),
                        ),
                )
                // Scrollable Body
                .child(
                    div()
                        .id("modal-body-scroll")
                        .flex_1()
                        .min_h_0()
                        .overflow_y_scroll()
                        .p(px(12.0))
                        .flex()
                        .flex_col()
                        .gap(px(10.0))
                        .child(body),
                ),
        )
        .into_any_element()
}

// --- Shared Modal UI Primitives ---

pub fn modal_section_title(text: impl Into<String>, colors: &ThemeColors) -> impl IntoElement {
    div()
        .text_size(px(9.5))
        .font_weight(FontWeight::BOLD)
        .text_color(colors.dim)
        .child(text.into().to_uppercase())
}

pub fn modal_status_banner(status: &Option<(bool, String)>, colors: &ThemeColors) -> AnyElement {
    if let Some((is_err, msg)) = status {
        let fg = if *is_err { colors.red } else { colors.green };
        let bg = if *is_err {
            colors.red_dim
        } else {
            colors.green_dim
        };
        div()
            .px(px(9.0))
            .py(px(5.0))
            .rounded(px(6.0))
            .bg(bg)
            .border_1()
            .border_color(with_alpha(fg, 0.4))
            .text_size(px(10.0))
            .text_color(fg)
            .child(msg.clone())
            .into_any_element()
    } else {
        div().into_any_element()
    }
}

#[allow(clippy::too_many_arguments)]
pub fn modal_input_box(
    id: impl Into<ElementId>,
    field: ModalField,
    value: &str,
    placeholder: &str,
    focused: bool,
    mono_font: Option<&str>,
    colors: &ThemeColors,
    cx: &mut Context<StockWidgetView>,
) -> impl IntoElement {
    let empty = value.is_empty();
    let display = if focused {
        if empty {
            format!("▏{placeholder}")
        } else {
            format!("{value}▏")
        }
    } else if empty {
        placeholder.to_string()
    } else {
        value.to_string()
    };
    let text_color = if empty { colors.dim } else { colors.fg };
    let border_color = if focused {
        colors.accent
    } else {
        colors.entry_border
    };
    div()
        .id(id)
        .flex_1()
        .min_w_0()
        .h(px(28.0))
        .px(px(8.0))
        .rounded(px(6.0))
        .bg(colors.raised)
        .border_1()
        .border_color(border_color)
        .flex()
        .items_center()
        .cursor_text()
        .text_size(px(11.0))
        .text_color(text_color)
        .when_some(mono_font, |d, f| d.font_family(SharedString::from(f.to_string())))
        .on_mouse_down(
            MouseButton::Left,
            cx.listener(move |this, _, _, cx| {
                this.modal_state.focused_field = Some(field);
                cx.stop_propagation();
                cx.notify();
            }),
        )
        .child(div().truncate().child(display))
}

pub fn modal_btn(
    id: impl Into<ElementId>,
    label: impl Into<String>,
    colors: &ThemeColors,
    on_click: impl Fn(&ClickEvent, &mut Window, &mut App) + 'static,
) -> impl IntoElement {
    div()
        .id(id)
        .h(px(28.0))
        .px(px(10.0))
        .rounded(px(6.0))
        .bg(colors.btn)
        .border_1()
        .border_color(colors.entry_border)
        .flex()
        .items_center()
        .justify_center()
        .flex_shrink_0()
        .cursor_pointer()
        .text_size(px(10.5))
        .font_weight(FontWeight::BOLD)
        .text_color(colors.fg)
        .hover(|s| s.bg(colors.btn_hover))
        .on_click(on_click)
        .child(label.into())
}

pub fn modal_primary_btn(
    id: impl Into<ElementId>,
    label: impl Into<String>,
    colors: &ThemeColors,
    on_click: impl Fn(&ClickEvent, &mut Window, &mut App) + 'static,
) -> impl IntoElement {
    div()
        .id(id)
        .h(px(28.0))
        .px(px(11.0))
        .rounded(px(6.0))
        .bg(colors.accent)
        .flex()
        .items_center()
        .justify_center()
        .flex_shrink_0()
        .cursor_pointer()
        .text_size(px(10.5))
        .font_weight(FontWeight::BOLD)
        .text_color(hsla(0.0, 0.0, 1.0, 1.0))
        .hover(|s| s.bg(colors.accent_hover))
        .on_click(on_click)
        .child(label.into())
}

pub fn modal_chip(
    id: impl Into<ElementId>,
    label: impl Into<String>,
    active: bool,
    colors: &ThemeColors,
    on_click: impl Fn(&ClickEvent, &mut Window, &mut App) + 'static,
) -> impl IntoElement {
    div()
        .id(id)
        .px(px(9.0))
        .py(px(4.0))
        .rounded(px(999.0))
        .flex_shrink_0()
        .cursor_pointer()
        .text_size(px(10.0))
        .when(active, |d| d.font_weight(FontWeight::BOLD))
        .bg(if active { colors.accent } else { colors.raised })
        .border_1()
        .border_color(if active {
            colors.accent
        } else {
            colors.entry_border
        })
        .text_color(if active {
            hsla(0.0, 0.0, 1.0, 1.0)
        } else {
            colors.muted
        })
        .hover(|s| {
            s.bg(if active {
                colors.accent_hover
            } else {
                colors.btn_hover
            })
            .text_color(if active {
                hsla(0.0, 0.0, 1.0, 1.0)
            } else {
                colors.fg
            })
        })
        .on_click(on_click)
        .child(label.into())
}

pub fn modal_toggle_row(
    id: impl Into<ElementId>,
    label: impl Into<String>,
    desc: Option<String>,
    on: bool,
    colors: &ThemeColors,
    on_click: impl Fn(&ClickEvent, &mut Window, &mut App) + 'static,
) -> impl IntoElement {
    div()
        .id(id)
        .w_full()
        .px(px(10.0))
        .py(px(6.0))
        .rounded(px(8.0))
        .bg(colors.raised)
        .border_1()
        .border_color(colors.divider)
        .flex()
        .items_center()
        .justify_between()
        .gap(px(10.0))
        .cursor_pointer()
        .hover(|s| s.bg(colors.hover))
        .on_click(on_click)
        .child(
            div()
                .flex_1()
                .min_w_0()
                .flex()
                .flex_col()
                .gap(px(1.0))
                .child(
                    div()
                        .text_size(px(10.5))
                        .font_weight(FontWeight::MEDIUM)
                        .text_color(colors.fg)
                        .child(label.into()),
                )
                .when_some(desc, |d, t| {
                    d.child(div().text_size(px(9.0)).text_color(colors.dim).child(t))
                }),
        )
        .child(
            div()
                .w(px(30.0))
                .h(px(16.0))
                .rounded(px(999.0))
                .p(px(2.0))
                .flex()
                .items_center()
                .when(on, |d| d.justify_end().bg(colors.accent))
                .when(!on, |d| d.justify_start().bg(colors.track))
                .child(
                    div()
                        .w(px(12.0))
                        .h(px(12.0))
                        .rounded(px(999.0))
                        .bg(hsla(0.0, 0.0, 1.0, 0.96)),
                ),
        )
}

pub fn modal_stat_tile(
    label: impl Into<String>,
    value: impl Into<String>,
    val_color: Option<Hsla>,
    mono_font: &str,
    colors: &ThemeColors,
) -> impl IntoElement {
    div()
        .flex_1()
        .min_w(px(108.0))
        .px(px(9.0))
        .py(px(7.0))
        .rounded(px(7.0))
        .bg(colors.raised)
        .border_1()
        .border_color(colors.divider)
        .flex()
        .flex_col()
        .gap(px(2.0))
        .child(
            div()
                .text_size(px(9.0))
                .text_color(colors.dim)
                .child(label.into()),
        )
        .child(
            div()
                .font_family(SharedString::from(mono_font.to_string()))
                .text_size(px(12.0))
                .font_weight(FontWeight::BOLD)
                .text_color(val_color.unwrap_or(colors.fg))
                .truncate()
                .child(value.into()),
        )
}

pub fn modal_empty_or_loading(text: impl Into<String>, colors: &ThemeColors) -> AnyElement {
    div()
        .w_full()
        .py(px(28.0))
        .flex()
        .items_center()
        .justify_center()
        .text_size(px(11.0))
        .text_color(colors.muted)
        .child(text.into())
        .into_any_element()
}

pub fn modal_mini_icon_btn(
    id: impl Into<ElementId>,
    glyph: &'static str,
    danger: bool,
    colors: &ThemeColors,
    on_click: impl Fn(&ClickEvent, &mut Window, &mut App) + 'static,
) -> impl IntoElement {
    let fg = if danger { colors.red } else { colors.muted };
    div()
        .id(id)
        .w(px(22.0))
        .h(px(22.0))
        .rounded(px(5.0))
        .bg(colors.btn)
        .flex()
        .items_center()
        .justify_center()
        .cursor_pointer()
        .text_size(px(10.0))
        .text_color(fg)
        .hover(|s| s.bg(colors.btn_hover).text_color(if danger { colors.red } else { colors.fg }))
        .on_click(on_click)
        .child(glyph)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[core::prelude::v1::test]
    fn sanitize_and_parse_user_numbers() {
        assert_eq!(sanitize_input_text("AAPL\n\t", false), "AAPL");
        assert_eq!(sanitize_input_text("12,34abc", true), "12,34");
        assert_eq!(parse_user_number("12,5"), Some(12.5));
        assert_eq!(parse_user_number(" 100.25 "), Some(100.25));
        assert_eq!(parse_user_number(""), None);
        assert_eq!(parse_user_number("xyz"), None);
    }

    #[core::prelude::v1::test]
    fn modal_focus_cycles_forward_and_reverse() {
        let mut st = ModalState::default();
        let modal = ActiveModal::Portfolio;
        st.cycle_focus(&modal, false);
        assert_eq!(st.focused_field, Some(ModalField::PosSymbol));
        st.cycle_focus(&modal, false);
        assert_eq!(st.focused_field, Some(ModalField::PosQty));
        st.cycle_focus(&modal, true);
        assert_eq!(st.focused_field, Some(ModalField::PosSymbol));
        st.cycle_focus(&modal, true);
        assert_eq!(st.focused_field, Some(ModalField::PosAvg));
    }
}
