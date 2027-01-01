//! Main floating watchlist card renderer matching Python/Tauri 1:1.

use gpui_kit::prelude::FluentBuilder;
use gpui_kit::*;
use serde_json::Value;
use stock_widget_core::config::clean_positions;
use stock_widget_core::format::{
    display_change_pct, display_price, fmt_age, fmt_money, fmt_pct, row_stripe_color,
};
use stock_widget_core::{tr, Quote, MACRO_SYMBOLS};

use crate::app::{ContextMenuState, StockWidgetView};
use crate::modals::ActiveModal;
use crate::sparkline::{sparkline_element, SparklineData};
use crate::theme::{hex_to_hsla, with_alpha, ThemeColors};

/// Renders the main StockWidget watchlist card (`cfg.card_width`, default `300px`).
pub fn render_card(
    view: &StockWidgetView,
    colors: &ThemeColors,
    ui_font: &str,
    mono_font: &str,
    lang: &str,
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let cfg = &view.cfg;
    let card_w = view.card_width();
    let radius = view.corner_radius();
    let is_compact = view.cfg_str("density", "normal") == "compact";
    let extended = view.cfg_bool("extended_hours", true);
    let show_stripe = view.cfg_bool("show_color_stripe", true);
    let show_spark = view.cfg_bool("show_sparkline", true);
    let show_spark_vol = view.cfg_bool("show_spark_volume", true);
    let show_company = view.cfg_bool("show_company_name", true);
    let show_row_pl = view.cfg_bool("show_row_pl", true);
    let show_macro = view.cfg_bool("macro_strip", false);
    let show_pf_footer = view.cfg_bool("show_portfolio_footer", true);
    let hide_pf_amount = view.privacy_mode;
    let badge_style = view.cfg_str("badge_style", "pill");
    let positions = clean_positions(cfg.get("positions"));
    let alarms = cfg.get("alarms").and_then(Value::as_object);
    let symbol_groups = cfg.get("symbol_groups").and_then(Value::as_object);

    // Header title (focus / active group / TAKİP LİSTESİ)
    let title_text = if !view.active_group.is_empty() {
        view.active_group.to_uppercase()
    } else if view.cfg_bool("focus_mode", false) {
        let fsym = view.cfg_str("focus_symbol", "");
        if !fsym.is_empty() {
            fsym
        } else {
            tr(lang, "TAKİP LİSTESİ")
        }
    } else {
        tr(lang, "TAKİP LİSTESİ")
    };

    let ms = &view.market_summary;
    let (phase_label, phase_color, dot_kind) = market_phase_visual(&ms.phase, &ms.label, colors);
    let visible_symbols = view.visible_symbols();
    let group_tabs = view.group_tabs();

    // Right-click on card opens general context menu
    let mut card = div()
        .id("sw-main-card")
        .w(px(card_w))
        .min_w(px(card_w))
        .flex_shrink_0()
        .bg(view.card_bg())
        .rounded(px(radius))
        .border_1()
        .border_color(with_alpha(colors.divider, 0.85))
        .overflow_hidden()
        .flex()
        .flex_col()
        .font_family(SharedString::from(ui_font.to_string()))
        .on_mouse_down(
            MouseButton::Right,
            cx.listener(|this, ev: &MouseDownEvent, _window, cx| {
                this.open_context_menu(
                    ContextMenuState {
                        x: f32::from(ev.position.x),
                        y: f32::from(ev.position.y),
                        symbol: None,
                    },
                    cx,
                );
                cx.stop_propagation();
            }),
        );

    // 1. Header (`34px` tall, full-width native Win32 drag handle on non-button area)
    card = card.child(
        div()
            .id("sw-header")
            .h(px(34.0))
            .px(px(12.0))
            .pl(px(16.0))
            .flex()
            .items_center()
            .justify_between()
            .gap(px(4.0))
            .flex_shrink_0()
            .cursor_grab()
            .on_mouse_down(
                MouseButton::Left,
                cx.listener(|this, _ev: &MouseDownEvent, window, _cx| {
                    this.begin_drag(window);
                }),
            )
            .child(
                div()
                    .flex_1()
                    .min_w_0()
                    .truncate()
                    .text_size(px(10.0))
                    .font_weight(FontWeight::BOLD)
                    .text_color(colors.muted)
                    .child(title_text),
            )
            .child(
                div()
                    .flex()
                    .items_center()
                    .gap(px(5.0))
                    .flex_shrink_0()
                    // Market phase label + status dot
                    .child(
                        div()
                            .flex()
                            .items_center()
                            .gap(px(4.0))
                            .child(
                                div()
                                    .text_size(px(8.5))
                                    .font_weight(FontWeight::BOLD)
                                    .text_color(phase_color)
                                    .child(phase_label),
                            )
                            .child(status_dot(dot_kind, colors)),
                    )
                    // Clock
                    .child(
                        div()
                            .text_size(px(9.5))
                            .text_color(colors.muted)
                            .child(ms.clock.clone()),
                    )
                    // Update-available badge button in header (always visible when an update exists)
                    .when(view.available_update.is_some(), |el| {
                        el.child(
                            div()
                                .id("hdr-update")
                                .w(px(20.0))
                                .h(px(20.0))
                                .rounded(px(5.0))
                                .bg(with_alpha(colors.green, 0.18))
                                .border_1()
                                .border_color(with_alpha(colors.green, 0.55))
                                .flex()
                                .items_center()
                                .justify_center()
                                .cursor_pointer()
                                .text_size(px(11.0))
                                .font_weight(FontWeight::BOLD)
                                .text_color(colors.green)
                                .hover(|s| s.bg(with_alpha(colors.green, 0.30)))
                                .on_click(cx.listener(|this, _, window, cx| {
                                    if this.update_dismissed {
                                        this.update_dismissed = false;
                                        this.sync_window_geometry(window);
                                        cx.notify();
                                    } else {
                                        this.trigger_install_update(cx);
                                    }
                                }))
                                .child("↑"),
                        )
                    })
                    // Search / Quick Preview toggle button
                    .child(header_icon_btn(
                        "hdr-search",
                        "⌕",
                        colors,
                        cx.listener(|this, _, window, cx| {
                            this.toggle_quick_search(window, cx);
                        }),
                    ))
                    // Privacy toggle button
                    .child(header_icon_btn(
                        "hdr-privacy",
                        if view.privacy_mode { "◉" } else { "◌" },
                        colors,
                        cx.listener(|this, _, _, cx| {
                            this.toggle_privacy(cx);
                        }),
                    ))
                    // Refresh button
                    .child(header_icon_btn(
                        "hdr-refresh",
                        if view.refreshing { "⋯" } else { "⟳" },
                        colors,
                        cx.listener(|this, _, _, cx| {
                            this.trigger_refresh(true, cx);
                        }),
                    ))
                    // Close / Hide button
                    .child(header_icon_btn(
                        "hdr-close",
                        "✕",
                        colors,
                        cx.listener(|this, _, _, cx| {
                            if this.cfg_bool("close_to_tray", true) {
                                this.hide_to_tray();
                            } else {
                                this.quit_app(cx);
                            }
                        }),
                    )),
            ),
    );

    // 2. Optional Quick Search Bar (`Ctrl+F`)
    if view.search_open {
        let placeholder = if stock_widget_core::is_en(lang) {
            "Search or preview symbol… (Enter)"
        } else {
            "Sembol ara veya önizle… (Enter)"
        };
        let has_query = !view.search_query.is_empty();
        card = card.child(
            div()
                .px(px(12.0))
                .pb(px(6.0))
                .flex()
                .items_center()
                .gap(px(5.0))
                .child(
                    div()
                        .flex_1()
                        .h(px(25.0))
                        .px(px(8.0))
                        .rounded(px(7.0))
                        .bg(colors.raised)
                        .border_1()
                        .border_color(colors.accent)
                        .flex()
                        .items_center()
                        .justify_between()
                        .gap(px(4.0))
                        .child(
                            div()
                                .flex_1()
                                .truncate()
                                .text_size(px(11.0))
                                .text_color(if has_query { colors.fg } else { colors.dim })
                                .child(if has_query {
                                    format!("{}▏", view.search_query)
                                } else {
                                    placeholder.to_string()
                                }),
                        )
                        .when(has_query, |d| {
                            d.child(
                                div()
                                    .id("search-clear")
                                    .text_size(px(10.0))
                                    .text_color(colors.muted)
                                    .cursor_pointer()
                                    .on_click(cx.listener(|this, _, _, cx| {
                                        this.search_query.clear();
                                        this.kbd_index = None;
                                        cx.notify();
                                    }))
                                    .child("✕"),
                            )
                        }),
                ),
        );
    }

    // 3. Header Quick-Tab Strip (when groups exist)
    if !group_tabs.is_empty() {
        let mut strip = div()
            .flex()
            .items_center()
            .gap(px(4.0))
            .px(px(12.0))
            .pb(px(6.0))
            .overflow_hidden();
        for (gid, label) in group_tabs.into_iter().take(6) {
            let active = view.active_group == gid;
            let gid_click = gid.clone();
            strip = strip.child(
                div()
                    .id(SharedString::from(format!("grp-tab-{gid}")))
                    .px(px(8.0))
                    .py(px(2.0))
                    .rounded(px(999.0))
                    .text_size(px(9.5))
                    .max_w(px(96.0))
                    .truncate()
                    .cursor_pointer()
                    .bg(if active { colors.accent } else { colors.raised })
                    .text_color(if active {
                        hsla(0.0, 0.0, 1.0, 1.0)
                    } else {
                        colors.muted
                    })
                    .when(active, |d| d.font_weight(FontWeight::BOLD))
                    .hover(|s| {
                        s.bg(if active {
                            colors.accent_hover
                        } else {
                            colors.btn_hover
                        })
                    })
                    .on_click(cx.listener(move |this, _, window, cx| {
                        this.set_active_group(gid_click.clone(), window, cx);
                    }))
                    .child(label),
            );
        }
        card = card.child(strip);
    }

    // 4. Symbol rows
    let mut rows_wrap = div()
        .id("sw-rows")
        .flex()
        .flex_col()
        .max_h(px(520.0))
        .overflow_y_scroll();

    if visible_symbols.is_empty() {
        let q_trimmed = view.search_query.trim().to_string();
        if view.search_open && !q_trimmed.is_empty() {
            let en = stock_widget_core::is_en(lang);
            let loading = view.preview_loading.is_some();
            let q_disp = q_trimmed.to_uppercase();
            let q_click = q_trimmed.clone();
            rows_wrap = rows_wrap.child(
                div()
                    .p(px(10.0))
                    .child(
                        div()
                            .id("search-preview-btn")
                            .px(px(10.0))
                            .py(px(8.0))
                            .rounded(px(8.0))
                            .bg(with_alpha(colors.accent, 0.14))
                            .border_1()
                            .border_color(with_alpha(colors.accent, 0.45))
                            .flex()
                            .items_center()
                            .justify_between()
                            .gap(px(6.0))
                            .cursor_pointer()
                            .hover(|s| s.bg(with_alpha(colors.accent, 0.24)))
                            .on_click(cx.listener(move |this, _, window, cx| {
                                this.open_quick_preview(q_click.clone(), window, cx);
                            }))
                            .child(
                                div()
                                    .flex()
                                    .flex_col()
                                    .min_w_0()
                                    .child(
                                        div()
                                            .text_size(px(11.0))
                                            .font_weight(FontWeight::BOLD)
                                            .text_color(colors.fg)
                                            .truncate()
                                            .child(if loading {
                                                if en {
                                                    format!("Loading {q_disp}…")
                                                } else {
                                                    format!("{q_disp} yükleniyor…")
                                                }
                                            } else if en {
                                                format!("Overview: {q_disp} →")
                                            } else {
                                                format!("Önizle: {q_disp} →")
                                            }),
                                    )
                                    .child(
                                        div()
                                            .text_size(px(9.0))
                                            .text_color(colors.muted)
                                            .child(if en {
                                                "Press Enter to inspect without adding"
                                            } else {
                                                "Takibe almadan incelemek için Enter"
                                            }),
                                    ),
                            ),
                    ),
            );
        } else {
            rows_wrap = rows_wrap.child(
                div()
                    .py(px(18.0))
                    .px(px(14.0))
                    .flex()
                    .items_center()
                    .justify_center()
                    .text_size(px(11.0))
                    .text_color(colors.muted)
                    .child(tr(lang, "Sembol bulunamadı")),
            );
        }
    } else {
        let row_h = if is_compact { 40.0 } else { 46.0 };
        let stripe_h = if is_compact { 24.0 } else { 28.0 };
        let spark_w = if is_compact { 64.0 } else { 72.0 };
        let spark_h = if is_compact { 15.0 } else { 18.0 };

        for (idx, sym) in visible_symbols.iter().enumerate() {
            let q = view.quotes.get(sym);
            let stripe_hex = row_stripe_color(sym, idx, cfg);
            let stripe_col = hex_to_hsla(&stripe_hex, colors.accent);

            let is_detail_selected =
                view.detail_open && view.selected_symbol.as_deref() == Some(sym.as_str());
            let is_kbd_selected = view.kbd_index == Some(idx);
            let highlighted = is_detail_selected || is_kbd_selected;

            let has_alarm = alarms
                .and_then(|m| m.get(sym))
                .and_then(Value::as_object)
                .is_some_and(|rule| {
                    rule.get("above").and_then(Value::as_f64).is_some()
                        || rule.get("below").and_then(Value::as_f64).is_some()
                        || rule.get("pct").and_then(Value::as_f64).is_some()
                });
            let group_pill = if view.active_group.is_empty() {
                symbol_groups
                    .and_then(|m| m.get(sym))
                    .and_then(Value::as_str)
                    .map(str::trim)
                    .filter(|s| !s.is_empty())
                    .map(String::from)
            } else {
                None
            };

            let (price_text, chg_pct, ext_pfx, company, currency, closes, volumes) = if let Some(quote) = q {
                let px_val = display_price(quote, extended);
                let pct = display_change_pct(quote, extended);
                let pfx = if extended {
                    match quote.ext_session.as_deref() {
                        Some("pre") => Some(if stock_widget_core::is_en(lang) { "PM" } else { "PÖ" }),
                        Some("post") => Some(if stock_widget_core::is_en(lang) { "AH" } else { "PS" }),
                        _ => None,
                    }
                } else {
                    None
                };
                let cur = if quote.currency.is_empty() {
                    "USD"
                } else {
                    &quote.currency
                };
                (
                    fmt_money(px_val, cur),
                    Some(pct),
                    pfx,
                    quote.name.clone(),
                    cur.to_string(),
                    quote.spark.clone(),
                    quote.spark_volumes.clone(),
                )
            } else {
                ("—".to_string(), None, None, String::new(), "USD".to_string(), Vec::new(), Vec::new())
            };
            let _ = currency;

            let up = chg_pct.unwrap_or(0.0) >= 0.0;
            let row_pl = if show_row_pl && !view.privacy_mode {
                positions.get(sym).and_then(|pos| {
                    let quote = q?;
                    if pos.qty <= 0.0 || pos.avg <= 0.0 {
                        return None;
                    }
                    let px_val = display_price(quote, extended);
                    Some((px_val - pos.avg) / pos.avg * 100.0)
                })
            } else {
                None
            };

            let sym_click = sym.clone();
            let sym_ctx = sym.clone();

            let row = div()
                .id(SharedString::from(format!("row-{sym}")))
                .relative()
                .h(px(row_h))
                .pl(px(9.0))
                .pr(px(14.0))
                .flex()
                .items_center()
                .gap(px(6.0))
                .cursor_pointer()
                .when(highlighted, |d| {
                    d.bg(colors.hover)
                        .border_1()
                        .border_color(with_alpha(colors.accent, 0.45))
                })
                .when(!highlighted, |d| d.hover(|s| s.bg(colors.hover)))
                .on_click(cx.listener(move |this, _, window, cx| {
                    this.kbd_index = Some(idx);
                    this.toggle_detail_for(sym_click.clone(), window, cx);
                }))
                .on_mouse_down(
                    MouseButton::Right,
                    cx.listener(move |this, ev: &MouseDownEvent, _window, cx| {
                        this.open_context_menu(
                            ContextMenuState {
                                x: f32::from(ev.position.x),
                                y: f32::from(ev.position.y),
                                symbol: Some(sym_ctx.clone()),
                            },
                            cx,
                        );
                        cx.stop_propagation();
                    }),
                )
                // Inset 1px divider between rows
                .when(idx > 0, |d| {
                    d.child(
                        div()
                            .absolute()
                            .top_0()
                            .left(px(16.0))
                            .right(px(14.0))
                            .h(px(1.0))
                            .bg(colors.divider),
                    )
                })
                // Left vivid 3x28px color stripe
                .when(show_stripe, |d| {
                    d.child(
                        div()
                            .w(px(3.0))
                            .h(px(stripe_h))
                            .rounded(px(1.5))
                            .bg(stripe_col)
                            .flex_shrink_0(),
                    )
                })
                // Center column: symbol line + sub-line (sparkline, company, P/L%)
                .child(
                    div()
                        .flex_1()
                        .min_w_0()
                        .flex()
                        .flex_col()
                        .justify_center()
                        .gap(px(2.0))
                        .child(
                            div()
                                .flex()
                                .items_center()
                                .gap(px(4.0))
                                .min_w_0()
                                .child(
                                    div()
                                        .text_size(if is_compact { px(12.0) } else { px(13.0) })
                                        .font_weight(FontWeight::BOLD)
                                        .text_color(colors.fg)
                                        .line_height(px(14.0))
                                        .child(sym.clone()),
                                )
                                .when(has_alarm, |d| {
                                    d.child(
                                        div()
                                            .text_size(px(8.0))
                                            .text_color(colors.amber)
                                            .child("◆"),
                                    )
                                })
                                .when_some(group_pill, |d, grp| {
                                    d.child(
                                        div()
                                            .px(px(4.0))
                                            .py(px(1.0))
                                            .rounded(px(4.0))
                                            .bg(colors.raised)
                                            .text_size(px(8.0))
                                            .font_weight(FontWeight::BOLD)
                                            .text_color(colors.muted)
                                            .max_w(px(60.0))
                                            .truncate()
                                            .child(grp),
                                    )
                                }),
                        )
                        .child(
                            div()
                                .flex()
                                .items_center()
                                .gap(px(6.0))
                                .min_w_0()
                                .when(show_spark, |d| {
                                    d.child(sparkline_element(SparklineData {
                                        closes,
                                        volumes,
                                        up,
                                        show_volume: show_spark_vol,
                                        width: spark_w,
                                        height: spark_h,
                                        colors: *colors,
                                        ui_font: ui_font.to_string(),
                                    }))
                                })
                                .when(show_company && !company.is_empty(), |d| {
                                    d.child(
                                        div()
                                            .flex_1()
                                            .min_w_0()
                                            .truncate()
                                            .text_size(px(8.5))
                                            .text_color(colors.dim)
                                            .child(company),
                                    )
                                })
                                .when_some(row_pl, |d, pl| {
                                    let pl_col = if pl >= 0.0 { colors.green } else { colors.red };
                                    d.child(
                                        div()
                                            .flex_shrink_0()
                                            .text_size(px(8.5))
                                            .font_weight(FontWeight::BOLD)
                                            .text_color(pl_col)
                                            .child(fmt_pct(pl, 1, true)),
                                    )
                                }),
                        ),
                )
                // Right column: mono price + change badge
                .child(
                    div()
                        .flex_shrink_0()
                        .flex()
                        .flex_col()
                        .items_end()
                        .justify_center()
                        .gap(px(2.0))
                        .child(
                            div()
                                .font_family(SharedString::from(mono_font.to_string()))
                                .text_size(if is_compact { px(13.0) } else { px(14.0) })
                                .font_weight(FontWeight::BOLD)
                                .text_color(colors.fg)
                                .line_height(px(15.0))
                                .child(price_text),
                        )
                        .child(render_change_badge(chg_pct, ext_pfx, &badge_style, colors)),
                );

            rows_wrap = rows_wrap.child(row);
        }
    }
    card = card.child(rows_wrap);

    // 5. Macro strip (`22px`, BELOW rows & ABOVE portfolio bar)
    if show_macro {
        let mut strip = div()
            .h(px(22.0))
            .px(px(12.0))
            .border_t_1()
            .border_color(colors.divider)
            .flex()
            .items_center()
            .justify_between()
            .gap(px(4.0))
            .flex_shrink_0();
        for msym in MACRO_SYMBOLS {
            let (lbl, is_level) = macro_display_label(msym);
            let mq: Option<&Quote> = view.macro_quotes.get(*msym);
            let (val_text, pct_col) = if let Some(q) = mq {
                let col = if q.change_pct >= 0.0 {
                    colors.green
                } else {
                    colors.red
                };
                let vtxt = if is_level {
                    format!("{:.1}", q.price)
                } else {
                    fmt_pct(q.change_pct, 1, true)
                };
                (vtxt, col)
            } else {
                ("—".to_string(), colors.dim)
            };
            strip = strip.child(
                div()
                    .flex()
                    .items_center()
                    .gap(px(3.0))
                    .text_size(px(9.0))
                    .font_weight(FontWeight::BOLD)
                    .child(div().text_color(colors.muted).child(lbl))
                    .child(div().text_color(pct_col).child(val_text)),
            );
        }
        card = card.child(strip);
    }

    // 6. Portfolio summary bar (`26px`, clickable -> opens ActiveModal::Portfolio)
    if show_pf_footer {
        let pf = &view.portfolio_summary;
        let bucket = pf.unified.as_ref().or_else(|| pf.buckets.first());
        let (amount_text, pct_opt) = if let Some(b) = bucket {
            let amt = if hide_pf_amount {
                "••••".to_string()
            } else {
                fmt_money(b.value, &b.currency)
            };
            (amt, Some(b.day_pct))
        } else {
            (
                if hide_pf_amount {
                    "••••".to_string()
                } else {
                    tr(lang, "adet gir")
                },
                None,
            )
        };

        card = card.child(
            div()
                .h(px(28.0))
                .px(px(12.0))
                .py(px(3.0))
                .border_t_1()
                .border_color(colors.divider)
                .flex()
                .items_center()
                .flex_shrink_0()
                .child(
                    div()
                        .id("sw-pf-bar")
                        .w_full()
                        .h(px(22.0))
                        .px(px(7.0))
                        .rounded(px(6.0))
                        .bg(colors.raised)
                        .flex()
                        .items_center()
                        .justify_between()
                        .gap(px(6.0))
                        .cursor_pointer()
                        .hover(|s| s.bg(colors.hover))
                        .on_click(cx.listener(|this, _, window, cx| {
                            this.open_modal(ActiveModal::Portfolio, window, cx);
                        }))
                        .child(
                            div()
                                .text_size(px(9.5))
                                .text_color(colors.muted)
                                .child(tr(lang, "Portföy")),
                        )
                        .child(
                            div()
                                .flex()
                                .items_center()
                                .gap(px(6.0))
                                .min_w_0()
                                .child(
                                    div()
                                        .font_family(SharedString::from(mono_font.to_string()))
                                        .text_size(px(10.5))
                                        .font_weight(FontWeight::BOLD)
                                        .text_color(colors.fg)
                                        .truncate()
                                        .child(amount_text),
                                )
                                .when_some(pct_opt, |d, pct| {
                                    let up = pct >= 0.0;
                                    d.child(
                                        div()
                                            .px(px(6.0))
                                            .h(px(16.0))
                                            .rounded(px(999.0))
                                            .bg(if up { colors.green_dim } else { colors.red_dim })
                                            .flex()
                                            .items_center()
                                            .text_size(px(9.0))
                                            .font_weight(FontWeight::BOLD)
                                            .text_color(if up { colors.green } else { colors.red })
                                            .child(fmt_pct(pct, 1, true)),
                                    )
                                }),
                        ),
                ),
        );
    }

    // 7. Optional lightweight status toast banner (with [Geri Al] / [Undo] for symbol removal)
    if let Some((msg, _)) = &view.toast {
        let has_undo = view.undo_removed_symbol.is_some();
        card = card.child(
            div()
                .mx(px(10.0))
                .mb(px(6.0))
                .px(px(8.0))
                .py(px(4.0))
                .rounded(px(6.0))
                .bg(colors.raised)
                .border_1()
                .border_color(colors.accent)
                .flex()
                .items_center()
                .justify_between()
                .gap(px(6.0))
                .child(
                    div()
                        .text_size(px(10.0))
                        .text_color(colors.fg)
                        .truncate()
                        .child(msg.clone()),
                )
                .when(has_undo, |d| {
                    d.child(
                        div()
                            .id("toast-undo-btn")
                            .px(px(6.0))
                            .py(px(2.0))
                            .rounded(px(4.0))
                            .bg(colors.accent)
                            .text_size(px(9.0))
                            .font_weight(FontWeight::BOLD)
                            .text_color(hsla(0.0, 0.0, 1.0, 1.0))
                            .cursor_pointer()
                            .hover(|s| s.bg(colors.accent_hover))
                            .on_click(cx.listener(|this, _, window, cx| {
                                this.undo_remove_symbol(window, cx);
                            }))
                            .child(if stock_widget_core::is_en(lang) {
                                "Undo"
                            } else {
                                "Geri Al"
                            }),
                    )
                }),
        );
    }

    // 7b. Optional In-App Update Banner (`30px` tall)
    if let Some(ref upd) = view.available_update {
        if !view.update_dismissed {
            let en = stock_widget_core::is_en(lang);
            let downloading = view.update_downloading;
            let ver_label = if downloading {
                if en {
                    format!("Updating to v{}…", upd.version)
                } else {
                    format!("v{} indiriliyor…", upd.version)
                }
            } else if en {
                format!("↑ v{} available", upd.version)
            } else {
                format!("↑ v{} hazır", upd.version)
            };
            card = card.child(
                div()
                    .h(px(30.0))
                    .px(px(12.0))
                    .border_t_1()
                    .border_color(with_alpha(colors.accent, 0.35))
                    .bg(with_alpha(colors.accent, 0.12))
                    .flex()
                    .items_center()
                    .justify_between()
                    .gap(px(6.0))
                    .flex_shrink_0()
                    .child(
                        div()
                            .flex_1()
                            .min_w_0()
                            .truncate()
                            .text_size(px(9.5))
                            .font_weight(FontWeight::SEMIBOLD)
                            .text_color(colors.fg)
                            .child(ver_label),
                    )
                    .child(
                        div()
                            .flex()
                            .items_center()
                            .gap(px(4.0))
                            .flex_shrink_0()
                            .when(!downloading, |el| {
                                el.child(
                                    div()
                                        .id("card-upd-install")
                                        .px(px(7.0))
                                        .py(px(2.0))
                                        .rounded(px(4.0))
                                        .bg(colors.accent)
                                        .text_size(px(9.0))
                                        .font_weight(FontWeight::BOLD)
                                        .text_color(hsla(0.0, 0.0, 1.0, 1.0))
                                        .cursor_pointer()
                                        .hover(|s| s.bg(colors.accent_hover))
                                        .on_click(cx.listener(|this, _, _, cx| {
                                            this.trigger_install_update(cx);
                                        }))
                                        .child(if en { "Update" } else { "Güncelle" }),
                                )
                            })
                            .child(
                                div()
                                    .id("card-upd-dismiss")
                                    .w(px(18.0))
                                    .h(px(18.0))
                                    .rounded(px(4.0))
                                    .flex()
                                    .items_center()
                                    .justify_center()
                                    .text_size(px(9.0))
                                    .text_color(colors.muted)
                                    .cursor_pointer()
                                    .hover(|s| s.bg(colors.hover).text_color(colors.fg))
                                    .on_click(cx.listener(|this, _, window, cx| {
                                        this.dismiss_update_banner(window, cx);
                                    }))
                                    .child("✕"),
                            ),
                    ),
            );
        }
    }

    // 8. Footer (`30px` tall): Yahoo Finance + relative update age
    let age_text = if view.refreshing {
        tr(lang, "güncelleniyor…")
    } else {
        format!(
            "{} {}",
            tr(lang, "son güncelleme"),
            fmt_age(view.last_updated_ts, lang)
        )
    };
    card = card.child(
        div()
            .h(px(30.0))
            .px(px(16.0))
            .border_t_1()
            .border_color(colors.divider)
            .flex()
            .items_center()
            .justify_between()
            .flex_shrink_0()
            .text_size(px(9.0))
            .text_color(colors.dim)
            .child("Yahoo Finance")
            .child(age_text),
    );

    card.into_any_element()
}

fn header_icon_btn(
    id: &'static str,
    glyph: &'static str,
    colors: &ThemeColors,
    on_click: impl Fn(&ClickEvent, &mut Window, &mut App) + 'static,
) -> impl IntoElement {
    div()
        .id(id)
        .w(px(20.0))
        .h(px(20.0))
        .rounded(px(6.0))
        .flex()
        .items_center()
        .justify_center()
        .cursor_pointer()
        .text_size(px(11.0))
        .text_color(colors.muted)
        .hover(|s| s.bg(colors.hover).text_color(colors.fg))
        .on_mouse_down(MouseButton::Left, |_, _, cx| {
            // Prevent header window drag when pressing icon buttons
            cx.stop_propagation();
        })
        .on_click(on_click)
        .child(glyph)
}

#[derive(Clone, Copy)]
enum DotKind {
    Open,
    Ext,
    Closed,
}

fn market_phase_visual(phase: &str, label: &str, colors: &ThemeColors) -> (String, Hsla, DotKind) {
    match phase {
        "open" | "regular" => (label.to_string(), colors.green, DotKind::Open),
        "pre" | "post" | "ext" => (label.to_string(), colors.amber, DotKind::Ext),
        _ => (label.to_string(), colors.amber, DotKind::Closed),
    }
}

fn status_dot(kind: DotKind, colors: &ThemeColors) -> impl IntoElement {
    match kind {
        DotKind::Open => div()
            .w(px(6.0))
            .h(px(6.0))
            .rounded(px(999.0))
            .bg(colors.green)
            .into_any_element(),
        DotKind::Ext => div()
            .text_size(px(7.0))
            .text_color(colors.amber)
            .line_height(px(7.0))
            .child("◆")
            .into_any_element(),
        DotKind::Closed => div()
            .w(px(6.0))
            .h(px(6.0))
            .rounded(px(999.0))
            .bg(colors.dim)
            .into_any_element(),
    }
}

pub fn render_change_badge(
    pct: Option<f64>,
    ext_pfx: Option<&str>,
    style: &str,
    colors: &ThemeColors,
) -> AnyElement {
    let (bg, fg, label) = match pct {
        Some(v) if v.is_finite() => {
            let is_up = v > 0.0001;
            let is_down = v < -0.0001;
            let arrow = if is_up {
                "▲"
            } else if is_down {
                "▼"
            } else {
                ""
            };
            let bg = if style == "minimal" {
                transparent_black()
            } else if is_up {
                colors.green_dim
            } else if is_down {
                colors.red_dim
            } else {
                colors.raised
            };
            let fg = if is_up {
                colors.green
            } else if is_down {
                colors.red
            } else {
                colors.muted
            };
            let pfx = ext_pfx.map(|p| format!("{p} ")).unwrap_or_default();
            let text = if arrow.is_empty() {
                format!("{pfx}{}", fmt_pct(v, 2, true))
            } else {
                format!("{pfx}{arrow} {}", fmt_pct(v, 2, true))
            };
            (bg, fg, text)
        }
        _ => (
            if style == "minimal" {
                transparent_black()
            } else {
                colors.raised
            },
            colors.muted,
            "—".to_string(),
        ),
    };
    let radius = match style {
        "square" => 4.0,
        _ => 999.0,
    };
    let pad_x = if style == "minimal" { 2.0 } else { 7.0 };

    div()
        .h(px(17.0))
        .px(px(pad_x))
        .rounded(px(radius))
        .bg(bg)
        .flex()
        .items_center()
        .text_size(px(10.0))
        .font_weight(FontWeight::BOLD)
        .text_color(fg)
        .child(label)
        .into_any_element()
}

fn macro_display_label(sym: &str) -> (&'static str, bool) {
    match sym {
        "SPY" => ("SPY", false),
        "QQQ" => ("QQQ", false),
        "^VIX" => ("VIX", true),
        "USDTRY=X" => ("USD/TRY", true),
        _ => ("?", false),
    }
}
