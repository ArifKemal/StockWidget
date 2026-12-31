//! Side-by-side Detail (`300px`) + News (`340px`) panel matching `tauri/src/views/detail.ts`.

use gpui_kit::prelude::FluentBuilder;
use gpui_kit::*;
use serde_json::Value;
use stock_widget_core::chart_math::{macd, rsi};
use stock_widget_core::config::clean_positions;
use stock_widget_core::format::{
    display_change_pct, display_price, fmt_age, fmt_money, fmt_money_opt, fmt_vol_opt,
    previous_close_value,
};
use stock_widget_core::tr;

use crate::app::{StockWidgetView, DETAIL_WIDTH, NEWS_WIDTH};
use crate::card::render_change_badge;
use crate::chart::{detail_chart_canvas, DetailChartPayload};
use crate::modals::ActiveModal;
use crate::theme::{with_alpha, ThemeColors};

const TIMEFRAMES: &[&str] = &["1G", "1H", "1A", "1Y"];
const NEWS_BADGE_COLORS: &[u32] = &[0x3ddc84, 0xe8b13f, 0xff5a5f, 0x4c8dff, 0xa855f7];

/// Renders the combined Detail + optional News panel.
pub fn render_detail_panel(
    sym: &str,
    view: &StockWidgetView,
    colors: &ThemeColors,
    ui_font: &str,
    mono_font: &str,
    lang: &str,
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let q = view.quotes.get(sym);
    let extended = view.cfg_bool("extended_hours", true);
    let badge_style = view.cfg_str("badge_style", "pill");
    let show_news = view.is_news_rail_visible();
    let news_on_left = view.detail_side_left || view.cfg_str("news_side", "right") == "left";
    let radius = view.corner_radius();

    let (name, currency, price_opt, chg_pct, prev_close, open_val, day_lo, day_hi, lo_52, hi_52, vol, exchange, data_age) =
        if let Some(quote) = q {
            let cur = if quote.currency.is_empty() {
                "USD"
            } else {
                &quote.currency
            };
            (
                quote.name.clone(),
                cur.to_string(),
                Some(display_price(quote, extended)),
                Some(display_change_pct(quote, extended)),
                Some(previous_close_value(quote, extended)),
                quote.open,
                quote.day_low,
                quote.day_high,
                quote.low_52w,
                quote.high_52w,
                quote.volume,
                if quote.exchange.is_empty() {
                    quote.exchange_code.clone()
                } else {
                    quote.exchange.clone()
                },
                fmt_age(quote.quote_ts.or(quote.bar_ts), lang),
            )
        } else {
            (
                String::new(),
                "USD".to_string(),
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                String::new(),
                "—".to_string(),
            )
        };

    // Active series (cached fetch or quote spark fallback)
    let series = view.active_series_for(sym);
    let positions = clean_positions(view.cfg.get("positions"));
    let cost_basis = positions
        .get(sym)
        .filter(|p| p.qty > 0.0 && p.avg > 0.0)
        .map(|p| p.avg);

    let (alarm_above, alarm_below) = view
        .cfg
        .get("alarms")
        .and_then(Value::as_object)
        .and_then(|m| m.get(sym))
        .and_then(Value::as_object)
        .map(|r| {
            (
                r.get("above").and_then(Value::as_f64),
                r.get("below").and_then(Value::as_f64),
            )
        })
        .unwrap_or((None, None));

    let levels: Vec<(f64, String, String)> = view
        .cfg
        .get("chart_levels")
        .and_then(Value::as_object)
        .and_then(|m| m.get(sym))
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(|item| {
                    let obj = item.as_object()?;
                    let price = obj.get("price")?.as_f64()?;
                    let label = obj
                        .get("label")
                        .and_then(Value::as_str)
                        .unwrap_or("")
                        .to_string();
                    let color = obj
                        .get("color")
                        .and_then(Value::as_str)
                        .unwrap_or("#e8b13f")
                        .to_string();
                    Some((price, label, color))
                })
                .collect()
        })
        .unwrap_or_default();

    let chart_h = if view.show_rsi && view.show_macd {
        220.0
    } else if view.show_rsi || view.show_macd {
        186.0
    } else {
        148.0
    };

    let chart_bounds_slot = view.chart_bounds_cell.clone();
    let chart_el = detail_chart_canvas(
        DetailChartPayload {
            symbol: sym.to_string(),
            currency: currency.clone(),
            tf: view.detail_tf.clone(),
            lang: lang.to_string(),
            series: series.clone(),
            candle_mode: view.candle_mode,
            show_vwap: view.show_vwap,
            show_rsi: view.show_rsi,
            show_macd: view.show_macd,
            cost_basis,
            alarm_above,
            alarm_below,
            levels,
            up_hint: chg_pct.unwrap_or(0.0) >= 0.0,
            height: chart_h,
            colors: *colors,
            ui_font: ui_font.to_string(),
            mono_font: mono_font.to_string(),
            interaction: view.chart_interaction.clone(),
        },
        move |origin, size| {
            let mut slot = chart_bounds_slot.borrow_mut();
            slot.0 = origin;
            slot.1 = size;
        },
    );

    // Technical summary line (RSI / MACD)
    let tech_rsi = rsi(&series.closes, 14);
    let tech_macd = macd(&series.closes);

    // Correlation top entries for this symbol
    let top_corrs: Vec<(String, f64)> = view
        .correlations
        .as_ref()
        .and_then(|c| c.top.get(sym))
        .cloned()
        .unwrap_or_default();

    let sym_fund = sym.to_string();
    let sym_sec = sym.to_string();
    let sym_add = sym.to_string();
    let in_watchlist = view.is_symbol_in_watchlist(sym);

    let detail_main = div()
        .id("sw-detail-main")
        .w(px(DETAIL_WIDTH))
        .h_full()
        .p(px(10.0))
        .flex()
        .flex_col()
        .gap(px(4.5))
        .flex_shrink_0()
        .overflow_y_scroll()
        // Header: Symbol, company name, optional "+ Watchlist" pill (for quick previews), close button
        .child(
            div()
                .flex()
                .items_start()
                .justify_between()
                .gap(px(6.0))
                .child(
                    div()
                        .min_w_0()
                        .flex_1()
                        .child(
                            div()
                                .text_size(px(15.0))
                                .font_weight(FontWeight::BOLD)
                                .text_color(colors.fg)
                                .line_height(px(17.0))
                                .child(sym.to_string()),
                        )
                        .when(!name.is_empty(), |d| {
                            d.child(
                                div()
                                    .text_size(px(9.5))
                                    .text_color(colors.muted)
                                    .truncate()
                                    .child(name),
                            )
                        }),
                )
                .child(
                    div()
                        .flex()
                        .items_center()
                        .gap(px(3.0))
                        .when(!in_watchlist, |d| {
                            let en = stock_widget_core::is_en(lang);
                            let s_add = sym_add.clone();
                            d.child(
                                div()
                                    .id("detail-add-watchlist")
                                    .px(px(7.0))
                                    .py(px(3.0))
                                    .rounded(px(5.0))
                                    .bg(colors.accent)
                                    .text_size(px(9.0))
                                    .font_weight(FontWeight::BOLD)
                                    .text_color(hsla(0.0, 0.0, 1.0, 1.0))
                                    .cursor_pointer()
                                    .hover(|s| s.bg(colors.accent_hover))
                                    .on_click(cx.listener(move |this, _, _, cx| {
                                        this.add_preview_to_watchlist(s_add.clone(), cx);
                                    }))
                                    .child(if en { "+ Watchlist" } else { "+ Takibe Al" }),
                            )
                        })
                        .when(!show_news && view.cfg_bool("news_enabled", true), |d| {
                            d.child(
                                div()
                                    .id("detail-expand-news")
                                    .w(px(20.0))
                                    .h(px(20.0))
                                    .rounded(px(5.0))
                                    .flex()
                                    .items_center()
                                    .justify_center()
                                    .cursor_pointer()
                                    .text_size(px(11.0))
                                    .text_color(colors.muted)
                                    .hover(|s| s.bg(colors.hover).text_color(colors.fg))
                                    .on_click(cx.listener(|this, _, window, cx| {
                                        this.set_news_collapsed(false, window, cx);
                                    }))
                                    .child(if news_on_left { "›" } else { "‹" }),
                            )
                        })
                        .child(
                            div()
                                .id("detail-close-btn")
                                .w(px(20.0))
                                .h(px(20.0))
                                .rounded(px(5.0))
                                .flex()
                                .items_center()
                                .justify_center()
                                .cursor_pointer()
                                .text_size(px(11.0))
                                .text_color(colors.muted)
                                .hover(|s| s.bg(colors.hover).text_color(colors.fg))
                                .on_click(cx.listener(|this, _, window, cx| {
                                    this.close_detail(window, cx);
                                }))
                                .child("✕"),
                        ),
                ),
        )
        // Large price + change badge
        .child(
            div()
                .flex()
                .items_center()
                .justify_between()
                .gap(px(6.0))
                .child(
                    div()
                        .font_family(SharedString::from(mono_font.to_string()))
                        .text_size(px(22.0))
                        .font_weight(FontWeight::BOLD)
                        .text_color(colors.fg)
                        .line_height(px(24.0))
                        .child(fmt_money_opt(price_opt, &currency)),
                )
                .child(render_change_badge(chg_pct, None, &badge_style, colors)),
        )
        // Prev close sub-line
        .child(
            div()
                .text_size(px(9.5))
                .text_color(colors.dim)
                .child(format!(
                    "{}: {}",
                    tr(lang, "son kapanış"),
                    fmt_money_opt(prev_close, &currency)
                )),
        )
        // Timeframe selector + line/candle + indicator toggles
        .child(
            div()
                .flex()
                .items_center()
                .justify_between()
                .gap(px(4.0))
                .child(
                    div().flex().gap(px(2.0)).children(TIMEFRAMES.iter().map(|&tf| {
                        let active = view.detail_tf == tf;
                        let tf_label = if stock_widget_core::is_en(lang) {
                            match tf {
                                "1G" => "1D",
                                "1H" => "1W",
                                "1A" => "1M",
                                other => other,
                            }
                        } else {
                            tf
                        };
                        let tf_owned = tf.to_string();
                        div()
                            .id(SharedString::from(format!("tf-{tf}")))
                            .px(px(7.0))
                            .py(px(2.0))
                            .rounded(px(5.0))
                            .cursor_pointer()
                            .text_size(px(10.0))
                            .bg(if active {
                                with_alpha(colors.accent, 0.22)
                            } else {
                                transparent_black()
                            })
                            .text_color(if active { colors.accent } else { colors.muted })
                            .when(active, |d| d.font_weight(FontWeight::BOLD))
                            .hover(|s| s.bg(colors.hover).text_color(colors.fg))
                            .on_click(cx.listener(move |this, _, _, cx| {
                                this.set_detail_timeframe(tf_owned.clone(), cx);
                            }))
                            .child(tf_label)
                    })),
                )
                .child(
                    div().flex().gap(px(2.0)).child(
                        div()
                            .id("chart-mode-toggle")
                            .px(px(6.0))
                            .py(px(2.0))
                            .rounded(px(5.0))
                            .cursor_pointer()
                            .text_size(px(9.5))
                            .bg(colors.raised)
                            .text_color(colors.muted)
                            .hover(|s| s.bg(colors.btn_hover).text_color(colors.fg))
                            .on_click(cx.listener(|this, _, _, cx| {
                                this.candle_mode = !this.candle_mode;
                                cx.notify();
                            }))
                            .child(if view.candle_mode {
                                tr(lang, "mum")
                            } else {
                                tr(lang, "çizgi")
                            }),
                    ),
                ),
        )
        // Indicator toggle pills (VWAP / RSI / MACD)
        .child(
            div()
                .flex()
                .items_center()
                .gap(px(4.0))
                .child(ind_chip("ind-vwap", "VWAP", view.show_vwap, colors, cx.listener(
                    |this, _, _, cx| {
                        this.show_vwap = !this.show_vwap;
                        cx.notify();
                    },
                )))
                .child(ind_chip("ind-rsi", "RSI", view.show_rsi, colors, cx.listener(
                    |this, _, _, cx| {
                        this.show_rsi = !this.show_rsi;
                        cx.notify();
                    },
                )))
                .child(ind_chip("ind-macd", "MACD", view.show_macd, colors, cx.listener(
                    |this, _, _, cx| {
                        this.show_macd = !this.show_macd;
                        cx.notify();
                    },
                )))
                .when(view.loading_series, |d| {
                    d.child(
                        div()
                            .ml_auto()
                            .text_size(px(8.5))
                            .text_color(colors.dim)
                            .child(tr(lang, "yükleniyor…")),
                    )
                }),
        )
        // Interactive GPU Chart container with mouse events
        .child(
            div()
                .id("detail-chart-host")
                .w_full()
                .cursor_crosshair()
                .on_mouse_move(cx.listener(|this, ev: &MouseMoveEvent, _, cx| {
                    let (origin, size) = *this.chart_bounds_cell.borrow();
                    if size.0 <= 1.0 || size.1 <= 1.0 {
                        return;
                    }
                    let lx = f32::from(ev.position.x) - origin.0;
                    let ly = f32::from(ev.position.y) - origin.1;
                    if lx >= 0.0 && lx <= size.0 && ly >= 0.0 && ly <= size.1 {
                        this.chart_interaction.hover_local = Some((lx, ly));
                        if this.chart_interaction.measure_start_x.is_some() {
                            this.chart_interaction.measure_cur_x = Some(lx);
                        }
                        cx.notify();
                    } else if this.chart_interaction.hover_local.is_some()
                        && !this.chart_interaction.is_measuring()
                    {
                        this.chart_interaction.hover_local = None;
                        cx.notify();
                    }
                }))
                .on_mouse_down(
                    MouseButton::Left,
                    cx.listener(|this, ev: &MouseDownEvent, _, cx| {
                        if ev.modifiers.shift {
                            let (origin, _) = *this.chart_bounds_cell.borrow();
                            let lx = f32::from(ev.position.x) - origin.0;
                            this.chart_interaction.measure_start_x = Some(lx);
                            this.chart_interaction.measure_cur_x = Some(lx);
                            cx.notify();
                        }
                    }),
                )
                .on_mouse_up(
                    MouseButton::Left,
                    cx.listener(|this, _ev: &MouseUpEvent, _, cx| {
                        if this.chart_interaction.is_measuring() {
                            this.chart_interaction.measure_start_x = None;
                            this.chart_interaction.measure_cur_x = None;
                            cx.notify();
                        }
                    }),
                )
                .child(chart_el),
        )
        // Day Range bar
        .child(range_bar_block(
            tr(lang, "Gün aralığı"),
            day_lo,
            day_hi,
            price_opt,
            None,
            &currency,
            colors,
        ))
        // Open / Prev Close / Volume stat rows
        .child(stat_row(tr(lang, "Açılış"), fmt_money_opt(open_val, &currency), colors, mono_font))
        .child(stat_row(
            tr(lang, "Önceki kapanış"),
            fmt_money_opt(prev_close, &currency),
            colors,
            mono_font,
        ))
        .child(stat_row(tr(lang, "Hacim"), fmt_vol_opt(vol), colors, mono_font))
        // 52W Range bar (with amber analyst target tick if present)
        .child(range_bar_block(
            tr(lang, "52H aralık"),
            lo_52,
            hi_52,
            price_opt,
            view.analyst_target.get(sym).copied(),
            &currency,
            colors,
        ))
        // Exchange / Currency / Time meta row
        .child(
            div()
                .flex()
                .items_center()
                .justify_between()
                .text_size(px(9.0))
                .text_color(colors.dim)
                .pt(px(2.0))
                .child(format!("{exchange} · {currency}"))
                .child(data_age),
        )
        // RSI / MACD summary row
        .when(tech_rsi.is_some() || tech_macd.is_some(), |d| {
            d.child(
                div()
                    .pt(px(4.0))
                    .border_t_1()
                    .border_color(colors.divider)
                    .flex()
                    .items_center()
                    .gap(px(10.0))
                    .text_size(px(9.5))
                    .when_some(tech_rsi, |el, r| {
                        let rcol = if r >= 70.0 {
                            colors.red
                        } else if r <= 30.0 {
                            colors.green
                        } else {
                            colors.fg
                        };
                        el.child(
                            div()
                                .flex()
                                .gap(px(3.0))
                                .child(div().text_color(colors.muted).child("RSI"))
                                .child(
                                    div()
                                        .font_family(SharedString::from(mono_font.to_string()))
                                        .font_weight(FontWeight::BOLD)
                                        .text_color(rcol)
                                        .child(format!("{r:.1}")),
                                ),
                        )
                    })
                    .when_some(tech_macd, |el, (_, _, hist)| {
                        let mcol = if hist >= 0.0 { colors.green } else { colors.red };
                        el.child(
                            div()
                                .flex()
                                .gap(px(3.0))
                                .child(div().text_color(colors.muted).child("MACD"))
                                .child(
                                    div()
                                        .font_family(SharedString::from(mono_font.to_string()))
                                        .font_weight(FontWeight::BOLD)
                                        .text_color(mcol)
                                        .child(format!("{hist:+.2}")),
                                ),
                        )
                    }),
            )
        })
        // Correlation row
        .when(!top_corrs.is_empty(), |d| {
            let corr_str = top_corrs
                .iter()
                .take(3)
                .map(|(s, r)| format!("{s} {r:+.2}"))
                .collect::<Vec<_>>()
                .join(" · ");
            d.child(
                div()
                    .text_size(px(9.0))
                    .text_color(colors.muted)
                    .truncate()
                    .child(format!("{}: {corr_str}", tr(lang, "Korelasyon"))),
            )
        })
        // Action chips: Fundamentals & SEC X-Ray (wired to ActiveModal)
        .child(
            div()
                .flex()
                .items_center()
                .gap(px(6.0))
                .pt(px(4.0))
                .child(chip_btn(
                    "detail-chip-fund",
                    tr(lang, "Temel veriler"),
                    colors,
                    cx.listener(move |this, _, window, cx| {
                        this.open_modal(
                            ActiveModal::Fundamentals {
                                symbol: sym_fund.clone(),
                            },
                            window,
                            cx,
                        );
                    }),
                ))
                .child(chip_btn(
                    "detail-chip-sec",
                    "SEC Röntgen".to_string(),
                    colors,
                    cx.listener(move |this, _, window, cx| {
                        this.open_modal(
                            ActiveModal::SecXray {
                                symbol: sym_sec.clone(),
                            },
                            window,
                            cx,
                        );
                    }),
                )),
        );

    // Build combined shell (Detail + optional collapsible News rail)
    // Constrain height strictly to the window height so the bottom border and
    // rounded corners of both Detail and News panels are NEVER clipped.
    let panel_h = (view.desired_window_height() - 2.0).max(400.0);
    let mut shell = div()
        .id("sw-detail-shell")
        .h(px(panel_h))
        .max_h(px(panel_h))
        .bg(view.card_bg())
        .rounded(px(radius))
        .border_1()
        .border_color(with_alpha(colors.divider, 0.85))
        .overflow_hidden()
        .flex()
        .flex_shrink_0()
        .items_stretch()
        .font_family(SharedString::from(ui_font.to_string()));

    if show_news {
        let news_rail = render_news_rail(sym, view, colors, lang, news_on_left, cx);
        if news_on_left {
            shell = shell.child(news_rail).child(detail_main);
        } else {
            shell = shell.child(detail_main).child(news_rail);
        }
    } else {
        shell = shell.child(detail_main);
    }

    shell.into_any_element()
}

fn render_news_rail(
    sym: &str,
    view: &StockWidgetView,
    colors: &ThemeColors,
    lang: &str,
    news_on_left: bool,
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let items = view.news_cache.get(sym).cloned().unwrap_or_default();
    let count_str = if items.is_empty() {
        String::new()
    } else {
        format!(" {}", items.len())
    };
    let sym_refresh = sym.to_string();

    let mut rail = div()
        .w(px(NEWS_WIDTH))
        .h_full()
        .p(px(12.0))
        .when(news_on_left, |d| d.border_r_1().border_color(colors.divider))
        .when(!news_on_left, |d| d.border_l_1().border_color(colors.divider))
        .flex()
        .flex_col()
        .gap(px(6.0))
        .flex_shrink_0()
        // News header
        .child(
            div()
                .flex()
                .items_center()
                .justify_between()
                .gap(px(6.0))
                .child(
                    div()
                        .text_size(px(10.0))
                        .font_weight(FontWeight::BOLD)
                        .text_color(colors.muted)
                        .child(format!("{}{}", tr(lang, "HABERLER"), count_str)),
                )
                .child(
                    div()
                        .flex()
                        .gap(px(3.0))
                        .child(
                            div()
                                .id("news-collapse-btn")
                                .w(px(20.0))
                                .h(px(20.0))
                                .rounded(px(5.0))
                                .flex()
                                .items_center()
                                .justify_center()
                                .cursor_pointer()
                                .text_size(px(11.0))
                                .text_color(colors.muted)
                                .hover(|s| s.bg(colors.hover).text_color(colors.fg))
                                .on_click(cx.listener(|this, _, window, cx| {
                                    this.set_news_collapsed(true, window, cx);
                                }))
                                .child(if news_on_left { "‹" } else { "›" }),
                        )
                        .child(
                            div()
                                .id("news-refresh-btn")
                                .w(px(20.0))
                                .h(px(20.0))
                                .rounded(px(5.0))
                                .flex()
                                .items_center()
                                .justify_center()
                                .cursor_pointer()
                                .text_size(px(11.0))
                                .text_color(colors.muted)
                                .hover(|s| s.bg(colors.hover).text_color(colors.fg))
                                .on_click(cx.listener(move |this, _, _, cx| {
                                    this.load_news_for(sym_refresh.clone(), true, cx);
                                }))
                                .child("↻"),
                        ),
                ),
        )
        .child(
            div()
                .text_size(px(9.0))
                .text_color(colors.dim)
                .child(if view.loading_news {
                    tr(lang, "haberler yükleniyor…")
                } else {
                    format!("Google / Yahoo RSS · {}", tr(lang, "az önce"))
                }),
        );

    let mut list = div()
        .id("sw-news-list")
        .flex_1()
        .min_h_0()
        .flex()
        .flex_col()
        .gap(px(6.0))
        .overflow_y_scroll();

    if !view.loading_news && items.is_empty() {
        list = list.child(
            div()
                .py(px(12.0))
                .text_size(px(10.5))
                .text_color(colors.dim)
                .child(tr(lang, "haber bulunamadı")),
        );
    } else {
        for (idx, item) in items.into_iter().enumerate() {
            let badge_col: Hsla = rgb(NEWS_BADGE_COLORS[idx % NEWS_BADGE_COLORS.len()]).into();
            let initial = item
                .source
                .trim()
                .chars()
                .next()
                .unwrap_or('N')
                .to_uppercase()
                .to_string();
            let age = if !item.age_text.is_empty() {
                item.age_text.clone()
            } else {
                fmt_age(item.published_ts, lang)
            };
            let meta = if item.source.is_empty() {
                age
            } else {
                format!("{} · {age}", item.source)
            };
            let link = item.link.clone();

            list = list.child(
                div()
                    .id(SharedString::from(format!("news-item-{idx}")))
                    .flex()
                    .items_start()
                    .gap(px(8.0))
                    .p(px(5.0))
                    .rounded(px(7.0))
                    .cursor_pointer()
                    .hover(|s| s.bg(colors.hover))
                    .on_click(move |_, _, _| {
                        if !link.is_empty() {
                            let _ = stock_widget_win32::open_url(&link);
                        }
                    })
                    .child(
                        div()
                            .w(px(18.0))
                            .h(px(18.0))
                            .rounded(px(4.0))
                            .bg(with_alpha(badge_col, 0.22))
                            .flex()
                            .items_center()
                            .justify_center()
                            .flex_shrink_0()
                            .text_size(px(9.5))
                            .font_weight(FontWeight::BOLD)
                            .text_color(badge_col)
                            .child(initial),
                    )
                    .child(
                        div()
                            .flex_1()
                            .min_w_0()
                            .flex()
                            .flex_col()
                            .gap(px(2.0))
                            .child(
                                div()
                                    .text_size(px(10.5))
                                    .font_weight(FontWeight::BOLD)
                                    .text_color(colors.fg)
                                    .line_height(px(14.0))
                                    .child(item.title),
                            )
                            .child(
                                div()
                                    .text_size(px(9.0))
                                    .text_color(colors.dim)
                                    .child(meta),
                            ),
                    ),
            );
        }
    }

    rail = rail.child(list);
    rail.into_any_element()
}

fn ind_chip(
    id: &'static str,
    label: &'static str,
    active: bool,
    colors: &ThemeColors,
    on_click: impl Fn(&ClickEvent, &mut Window, &mut App) + 'static,
) -> impl IntoElement {
    div()
        .id(id)
        .px(px(6.0))
        .py(px(2.0))
        .rounded(px(5.0))
        .cursor_pointer()
        .text_size(px(9.0))
        .font_weight(FontWeight::BOLD)
        .bg(if active {
            with_alpha(colors.accent, 0.22)
        } else {
            colors.raised
        })
        .text_color(if active { colors.accent } else { colors.muted })
        .hover(|s| s.bg(colors.btn_hover).text_color(colors.fg))
        .on_click(on_click)
        .child(label)
}

fn chip_btn(
    id: &'static str,
    label: String,
    colors: &ThemeColors,
    on_click: impl Fn(&ClickEvent, &mut Window, &mut App) + 'static,
) -> impl IntoElement {
    div()
        .id(id)
        .px(px(8.0))
        .py(px(3.5))
        .rounded(px(6.0))
        .bg(colors.btn)
        .border_1()
        .border_color(colors.entry_border)
        .cursor_pointer()
        .text_size(px(9.5))
        .font_weight(FontWeight::BOLD)
        .text_color(colors.fg)
        .hover(|s| s.bg(colors.btn_hover))
        .on_click(on_click)
        .child(label)
}

fn stat_row(label: String, value: String, colors: &ThemeColors, mono_font: &str) -> impl IntoElement {
    div()
        .flex()
        .items_center()
        .justify_between()
        .text_size(px(10.0))
        .child(div().text_color(colors.muted).child(label))
        .child(
            div()
                .font_family(SharedString::from(mono_font.to_string()))
                .font_weight(FontWeight::BOLD)
                .text_color(colors.fg)
                .child(value),
        )
}

fn range_bar_block(
    label: String,
    lo: Option<f64>,
    hi: Option<f64>,
    current: Option<f64>,
    target: Option<f64>,
    currency: &str,
    colors: &ThemeColors,
) -> impl IntoElement {
    let pct = match (lo, hi, current) {
        (Some(l), Some(h), Some(c)) if h > l => ((c - l) / (h - l)).clamp(0.0, 1.0) as f32,
        _ => 0.0,
    };
    let target_pct = match (lo, hi, target) {
        (Some(l), Some(h), Some(t)) if h > l && t.is_finite() => {
            Some(((t - l) / (h - l)).clamp(0.0, 1.0) as f32)
        }
        _ => None,
    };
    let range_text = match (lo, hi) {
        (Some(l), Some(h)) => format!("{} – {}", fmt_money(l, currency), fmt_money(h, currency)),
        _ => "—".to_string(),
    };
    let accent = colors.accent;
    let fg = colors.fg;
    let track = colors.track;
    let amber = colors.amber;

    div()
        .flex()
        .flex_col()
        .gap(px(2.0))
        .child(
            div()
                .flex()
                .items_center()
                .justify_between()
                .text_size(px(9.5))
                .child(div().text_color(colors.muted).child(label))
                .child(
                    div()
                        .font_weight(FontWeight::BOLD)
                        .text_color(colors.fg)
                        .child(range_text),
                ),
        )
        .child(
            canvas(
                move |_b, _w, _c| (pct, target_pct),
                move |bounds, (frac, tfrac), window, _cx| {
                    let ox = f32::from(bounds.origin.x);
                    let oy = f32::from(bounds.origin.y);
                    let bw = f32::from(bounds.size.width).max(1.0);
                    let bar_y = oy + 3.0;
                    // Track
                    window.paint_quad(quad(
                        Bounds::new(point(px(ox), px(bar_y)), size(px(bw), px(5.0))),
                        Corners::all(px(2.5)),
                        track,
                        Edges::default(),
                        transparent_black(),
                        BorderStyle::Solid,
                    ));
                    // Fill
                    if frac > 0.0 {
                        window.paint_quad(quad(
                            Bounds::new(point(px(ox), px(bar_y)), size(px((bw * frac).max(3.0)), px(5.0))),
                            Corners::all(px(2.5)),
                            accent,
                            Edges::default(),
                            transparent_black(),
                            BorderStyle::Solid,
                        ));
                        // Thumb
                        let tx = ox + bw * frac - 3.5;
                        window.paint_quad(quad(
                            Bounds::new(point(px(tx), px(oy)), size(px(7.0), px(11.0))),
                            Corners::all(px(3.0)),
                            fg,
                            Edges::default(),
                            transparent_black(),
                            BorderStyle::Solid,
                        ));
                    }
                    // Amber analyst target tick
                    if let Some(tf) = tfrac {
                        let kx = ox + bw * tf - 1.0;
                        window.paint_quad(fill(
                            Bounds::new(point(px(kx), px(oy + 0.5)), size(px(2.0), px(10.0))),
                            amber,
                        ));
                    }
                },
            )
            .w_full()
            .h(px(11.0)),
        )
}
