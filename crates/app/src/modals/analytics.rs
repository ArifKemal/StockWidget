//! Analytics modals: Alarms (rules + history), Fundamentals, SEC EDGAR X-Ray,
//! Correlation matrix, and Upcoming Catalysts calendar.

use std::sync::Arc;

use chrono::{Local, TimeZone};
use gpui_kit::prelude::FluentBuilder;
use gpui_kit::*;
use serde_json::{json, Map, Value};
use stock_widget_core::config::clean_symbols;
use stock_widget_core::format::{fmt_compact, fmt_money_opt, fmt_pct_opt};
use stock_widget_core::is_en;

use crate::app::{AppEvent, StockWidgetView};
use crate::modals::{
    modal_btn, modal_chip, modal_empty_or_loading, modal_input_box, modal_primary_btn,
    modal_section_title, modal_stat_tile, modal_status_banner, modal_toggle_row, parse_user_number,
    AlarmsTab, ModalField,
};
use crate::theme::{with_alpha, ThemeColors};

// --- Alarms ---

pub fn load_alarm_fields(view: &mut StockWidgetView, sym: &str) {
    view.modal_state.alarm_symbol = sym.to_string();
    let rule = view
        .cfg
        .get("alarms")
        .and_then(Value::as_object)
        .and_then(|m| m.get(sym))
        .and_then(Value::as_object);
    let get_num = |k: &str| {
        rule.and_then(|r| r.get(k))
            .and_then(Value::as_f64)
            .map(|v| format!("{v}"))
            .unwrap_or_default()
    };
    view.modal_state.alarm_above = get_num("above");
    view.modal_state.alarm_below = get_num("below");
    view.modal_state.alarm_pct = get_num("pct");
    view.modal_state.alarm_profit = get_num("profit");
    view.modal_state.alarm_loss = get_num("loss");
    view.modal_state.alarm_extended = rule
        .and_then(|r| r.get("extended"))
        .and_then(Value::as_bool)
        .unwrap_or(false);
    view.modal_state.alarm_status = None;
}

pub fn save_alarm_form(view: &mut StockWidgetView, cx: &mut Context<StockWidgetView>) {
    let en = is_en(&view.lang());
    let sym = view.modal_state.alarm_symbol.clone();
    if sym.is_empty() {
        return;
    }
    let mut alarms = view
        .cfg
        .get("alarms")
        .and_then(Value::as_object)
        .cloned()
        .unwrap_or_default();
    let mut rule = Map::new();
    for (key, raw) in [
        ("above", view.modal_state.alarm_above.as_str()),
        ("below", view.modal_state.alarm_below.as_str()),
        ("pct", view.modal_state.alarm_pct.as_str()),
        ("profit", view.modal_state.alarm_profit.as_str()),
        ("loss", view.modal_state.alarm_loss.as_str()),
    ] {
        if let Some(n) = parse_user_number(raw).filter(|&v| v > 0.0) {
            rule.insert(key.into(), json!(n));
        }
    }
    if rule.is_empty() {
        alarms.remove(&sym);
    } else {
        rule.insert("extended".into(), json!(view.modal_state.alarm_extended));
        alarms.insert(sym.clone(), Value::Object(rule));
    }
    let mut p = Map::new();
    p.insert("alarms".into(), Value::Object(alarms));
    view.apply_config_patch(p);
    view.modal_state.alarm_status = Some((
        false,
        if en {
            format!("Saved alarms for {sym}.")
        } else {
            format!("{sym} alarmları kaydedildi.")
        },
    ));
    cx.notify();
}

pub fn clear_alarm_for_symbol(view: &mut StockWidgetView, cx: &mut Context<StockWidgetView>) {
    let sym = view.modal_state.alarm_symbol.clone();
    let mut alarms = view
        .cfg
        .get("alarms")
        .and_then(Value::as_object)
        .cloned()
        .unwrap_or_default();
    alarms.remove(&sym);
    let mut p = Map::new();
    p.insert("alarms".into(), Value::Object(alarms));
    view.apply_config_patch(p);
    load_alarm_fields(view, &sym);
    view.modal_state.alarm_status = Some((
        false,
        if is_en(&view.lang()) {
            format!("Cleared alarms for {sym}.")
        } else {
            format!("{sym} alarmları temizlendi.")
        },
    ));
    cx.notify();
}

pub fn render_alarms_modal(
    _initial_sym: Option<&str>,
    view: &StockWidgetView,
    colors: &ThemeColors,
    mono_font: &str,
    lang: &str,
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let en = is_en(lang);
    let tab = view.modal_state.alarms_tab;
    let syms = clean_symbols(view.cfg.get("symbols"));
    let active_sym = &view.modal_state.alarm_symbol;

    let tabs = div()
        .flex()
        .gap(px(5.0))
        .child(modal_chip(
            "alarm-tab-rules",
            if en { "Rules" } else { "Kurallar" },
            tab == AlarmsTab::Rules,
            colors,
            cx.listener(|this, _, _, cx| {
                this.modal_state.alarms_tab = AlarmsTab::Rules;
                cx.notify();
            }),
        ))
        .child(modal_chip(
            "alarm-tab-hist",
            if en { "History" } else { "Geçmiş" },
            tab == AlarmsTab::History,
            colors,
            cx.listener(|this, _, _, cx| {
                this.modal_state.alarms_tab = AlarmsTab::History;
                cx.notify();
            }),
        ));

    if tab == AlarmsTab::History {
        let hist = view.engine.alarm_history();
        let mut col = div().flex().flex_col().gap(px(5.0));
        if hist.is_empty() {
            col = col.child(modal_empty_or_loading(
                if en {
                    "No alarms have triggered yet."
                } else {
                    "Henüz tetiklenen alarm yok."
                },
                colors,
            ));
        } else {
            for entry in hist.iter().rev().take(40) {
                let ts_str = Local
                    .timestamp_opt(entry.ts.floor() as i64, 0)
                    .single()
                    .map(|dt| dt.format("%Y-%m-%d %H:%M").to_string())
                    .unwrap_or_else(|| "—".to_string());
                col = col.child(
                    div()
                        .px(px(9.0))
                        .py(px(6.0))
                        .rounded(px(7.0))
                        .bg(colors.raised)
                        .border_1()
                        .border_color(colors.divider)
                        .flex()
                        .flex_col()
                        .gap(px(2.0))
                        .child(
                            div()
                                .flex()
                                .items_center()
                                .justify_between()
                                .child(
                                    div()
                                        .text_size(px(10.5))
                                        .font_weight(FontWeight::BOLD)
                                        .text_color(colors.amber)
                                        .child(if entry.symbol.is_empty() {
                                            "ALARM".to_string()
                                        } else {
                                            entry.symbol.clone()
                                        }),
                                )
                                .child(
                                    div()
                                        .font_family(SharedString::from(mono_font.to_string()))
                                        .text_size(px(9.0))
                                        .text_color(colors.dim)
                                        .child(ts_str),
                                ),
                        )
                        .child(
                            div()
                                .text_size(px(10.0))
                                .text_color(colors.fg)
                                .child(entry.message.clone()),
                        ),
                );
            }
        }
        return div().flex().flex_col().gap(px(10.0)).child(tabs).child(col).into_any_element();
    }

    let mut sym_chips = div().flex().flex_wrap().gap(px(4.0));
    for s in &syms {
        let s_click = s.clone();
        sym_chips = sym_chips.child(modal_chip(
            SharedString::from(format!("alarm-sym-{s}")),
            s.clone(),
            active_sym == s,
            colors,
            cx.listener(move |this, _, _, cx| {
                load_alarm_fields(this, &s_click);
                cx.notify();
            }),
        ));
    }

    let field_row = |label: String,
                     id: &'static str,
                     field: ModalField,
                     val: &str,
                     ph: &'static str,
                     cx: &mut Context<StockWidgetView>| {
        div()
            .flex()
            .items_center()
            .gap(px(8.0))
            .child(
                div()
                    .w(px(140.0))
                    .flex_shrink_0()
                    .text_size(px(10.5))
                    .text_color(colors.muted)
                    .child(label),
            )
            .child(modal_input_box(
                id,
                field,
                val,
                ph,
                view.modal_state.focused_field == Some(field),
                Some(mono_font),
                colors,
                cx,
            ))
    };

    div()
        .flex()
        .flex_col()
        .gap(px(10.0))
        .child(tabs)
        .child(sym_chips)
        .child(modal_section_title(
            format!(
                "{active_sym} · {}",
                if en { "Thresholds" } else { "Eşik Değerleri" }
            ),
            colors,
        ))
        .child(field_row(
            if en { "Price above" } else { "Üst fiyat" }.to_string(),
            "inp-al-above",
            ModalField::AlarmAbove,
            &view.modal_state.alarm_above,
            "e.g. 250",
            cx,
        ))
        .child(field_row(
            if en { "Price below" } else { "Alt fiyat" }.to_string(),
            "inp-al-below",
            ModalField::AlarmBelow,
            &view.modal_state.alarm_below,
            "e.g. 180",
            cx,
        ))
        .child(field_row(
            if en { "Daily % move" } else { "Günlük % değişim" }.to_string(),
            "inp-al-pct",
            ModalField::AlarmPct,
            &view.modal_state.alarm_pct,
            "e.g. 5",
            cx,
        ))
        .child(field_row(
            if en { "Profit target (%)" } else { "Kâr hedefi (%)" }.to_string(),
            "inp-al-profit",
            ModalField::AlarmProfit,
            &view.modal_state.alarm_profit,
            "e.g. 20",
            cx,
        ))
        .child(field_row(
            if en { "Loss alert (%)" } else { "Zarar uyarısı (%)" }.to_string(),
            "inp-al-loss",
            ModalField::AlarmLoss,
            &view.modal_state.alarm_loss,
            "e.g. 10",
            cx,
        ))
        .child(modal_toggle_row(
            "al-toggle-ext",
            if en {
                "Include extended hours"
            } else {
                "Uzatılmış saatleri dahil et"
            },
            None,
            view.modal_state.alarm_extended,
            colors,
            cx.listener(|this, _, _, cx| {
                this.modal_state.alarm_extended = !this.modal_state.alarm_extended;
                cx.notify();
            }),
        ))
        .child(modal_status_banner(&view.modal_state.alarm_status, colors))
        .child(
            div()
                .flex()
                .justify_end()
                .gap(px(6.0))
                .child(modal_btn(
                    "btn-al-clear",
                    if en { "Clear" } else { "Temizle" },
                    colors,
                    cx.listener(|this, _, _, cx| {
                        clear_alarm_for_symbol(this, cx);
                    }),
                ))
                .child(modal_primary_btn(
                    "btn-al-save",
                    if en { "Save" } else { "Kaydet" },
                    colors,
                    cx.listener(|this, _, _, cx| {
                        save_alarm_form(this, cx);
                    }),
                )),
        )
        .into_any_element()
}

// --- Fundamentals ---

pub fn trigger_fetch_fundamentals(
    view: &mut StockWidgetView,
    symbol: &str,
    force: bool,
    cx: &mut Context<StockWidgetView>,
) {
    if !force && view.modal_state.fundamentals_cache.contains_key(symbol) {
        return;
    }
    view.modal_state.fundamentals_loading = Some(symbol.to_string());
    let engine = Arc::clone(&view.engine);
    let tx = view.event_tx.clone();
    let sym = symbol.to_string();
    view.tokio_handle.spawn(async move {
        let result = engine.fetch_fundamentals(&sym, force).await;
        let _ = tx.send(AppEvent::FundamentalsLoaded { symbol: sym, result });
    });
    cx.notify();
}

pub fn render_fundamentals_modal(
    symbol: &str,
    view: &StockWidgetView,
    colors: &ThemeColors,
    mono_font: &str,
    lang: &str,
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let en = is_en(lang);
    let loading = view.modal_state.fundamentals_loading.as_deref() == Some(symbol);
    let sym_refresh = symbol.to_string();

    let header_bar = div()
        .flex()
        .justify_between()
        .items_center()
        .child(
            div()
                .text_size(px(10.0))
                .text_color(colors.muted)
                .child(if en {
                    "Yahoo Finance Key Metrics"
                } else {
                    "Yahoo Finance Temel Metrikler"
                }),
        )
        .child(modal_btn(
            "fund-refresh",
            if en { "Refresh" } else { "Yenile" },
            colors,
            cx.listener(move |this, _, _, cx| {
                trigger_fetch_fundamentals(this, &sym_refresh, true, cx);
            }),
        ));

    if loading && !view.modal_state.fundamentals_cache.contains_key(symbol) {
        return div()
            .flex()
            .flex_col()
            .gap(px(8.0))
            .child(header_bar)
            .child(modal_empty_or_loading(
                if en {
                    "Loading fundamentals…"
                } else {
                    "Temel veriler yükleniyor…"
                },
                colors,
            ))
            .into_any_element();
    }

    let Some(entry) = view.modal_state.fundamentals_cache.get(symbol) else {
        return div()
            .flex()
            .flex_col()
            .gap(px(8.0))
            .child(header_bar)
            .child(modal_empty_or_loading("—", colors))
            .into_any_element();
    };

    let data = match entry {
        Ok(d) => d,
        Err(err) => {
            return div()
                .flex()
                .flex_col()
                .gap(px(8.0))
                .child(header_bar)
                .child(modal_status_banner(&Some((true, err.clone())), colors))
                .into_any_element();
        }
    };

    let cur = if data.currency.is_empty() {
        "USD"
    } else {
        &data.currency
    };
    let fmt_opt_f = |v: Option<f64>| {
        v.map(|x| format!("{x:.2}")).unwrap_or_else(|| "—".to_string())
    };
    let fmt_date = |ts: Option<f64>| {
        ts.and_then(|t| Local.timestamp_opt(t.floor() as i64, 0).single())
            .map(|dt| dt.format("%Y-%m-%d").to_string())
            .unwrap_or_else(|| "—".to_string())
    };
    let analyst_tgt = view.analyst_target.get(symbol).copied();

    div()
        .flex()
        .flex_col()
        .gap(px(10.0))
        .child(header_bar)
        .when(!data.short_name.is_empty() || !data.sector.is_empty(), |d| {
            d.child(
                div()
                    .px(px(10.0))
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
                            .text_size(px(11.5))
                            .font_weight(FontWeight::BOLD)
                            .text_color(colors.fg)
                            .child(data.short_name.clone()),
                    )
                    .when(!data.sector.is_empty() || !data.industry.is_empty(), |el| {
                        el.child(
                            div()
                                .text_size(px(9.5))
                                .text_color(colors.muted)
                                .child(format!("{} · {}", data.sector, data.industry)),
                        )
                    }),
            )
        })
        .child(
            div()
                .flex()
                .flex_wrap()
                .gap(px(6.0))
                .child(modal_stat_tile(
                    if en { "Market Cap" } else { "Piyasa Değeri" },
                    data.market_cap
                        .map(|m| fmt_compact(m, cur))
                        .unwrap_or_else(|| "—".to_string()),
                    None,
                    mono_font,
                    colors,
                ))
                .child(modal_stat_tile(
                    "P/E (TTM)",
                    fmt_opt_f(data.trailing_pe),
                    None,
                    mono_font,
                    colors,
                ))
                .child(modal_stat_tile(
                    "Forward P/E",
                    fmt_opt_f(data.forward_pe),
                    None,
                    mono_font,
                    colors,
                ))
                .child(modal_stat_tile(
                    if en { "Dividend Yield" } else { "Temettü Verimi" },
                    fmt_pct_opt(data.dividend_yield.map(|y| y * 100.0), 2, false),
                    None,
                    mono_font,
                    colors,
                ))
                .child(modal_stat_tile(
                    "Beta",
                    fmt_opt_f(data.beta),
                    None,
                    mono_font,
                    colors,
                ))
                .child(modal_stat_tile(
                    if en { "52W High" } else { "52H Zirve" },
                    fmt_money_opt(data.fifty_two_week_high, cur),
                    Some(colors.green),
                    mono_font,
                    colors,
                ))
                .child(modal_stat_tile(
                    if en { "52W Low" } else { "52H Dip" },
                    fmt_money_opt(data.fifty_two_week_low, cur),
                    Some(colors.red),
                    mono_font,
                    colors,
                ))
                .child(modal_stat_tile(
                    if en { "Analyst Target" } else { "Analist Hedefi" },
                    fmt_money_opt(analyst_tgt, cur),
                    Some(colors.amber),
                    mono_font,
                    colors,
                ))
                .child(modal_stat_tile(
                    if en { "Earnings Date" } else { "Bilanço Tarihi" },
                    fmt_date(data.earnings_date),
                    None,
                    mono_font,
                    colors,
                ))
                .child(modal_stat_tile(
                    if en { "EPS Est." } else { "EPS Beklenti" },
                    fmt_opt_f(data.earnings_eps),
                    None,
                    mono_font,
                    colors,
                ))
                .child(modal_stat_tile(
                    "Ex-Dividend",
                    fmt_date(data.ex_dividend_date),
                    None,
                    mono_font,
                    colors,
                )),
        )
        .into_any_element()
}

// --- SEC EDGAR X-Ray ---

pub fn trigger_fetch_sec_xray(
    view: &mut StockWidgetView,
    symbol: &str,
    force: bool,
    cx: &mut Context<StockWidgetView>,
) {
    if !force && view.modal_state.sec_xray_cache.contains_key(symbol) {
        return;
    }
    view.modal_state.sec_xray_loading = Some(symbol.to_string());
    let engine = Arc::clone(&view.engine);
    let tx = view.event_tx.clone();
    let sym = symbol.to_string();
    view.tokio_handle.spawn(async move {
        let result = engine.fetch_sec_xray(&sym, force).await;
        let _ = tx.send(AppEvent::SecXrayLoaded { symbol: sym, result });
    });
    cx.notify();
}

pub fn render_sec_xray_modal(
    symbol: &str,
    view: &StockWidgetView,
    colors: &ThemeColors,
    mono_font: &str,
    lang: &str,
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let en = is_en(lang);
    let loading = view.modal_state.sec_xray_loading.as_deref() == Some(symbol);
    let sym_refresh = symbol.to_string();

    let bar = div()
        .flex()
        .items_center()
        .justify_between()
        .child(
            div()
                .text_size(px(10.0))
                .text_color(colors.muted)
                .child("SEC EDGAR · 5-Second X-Ray"),
        )
        .child(modal_btn(
            "sec-refresh",
            if en { "Refresh" } else { "Yenile" },
            colors,
            cx.listener(move |this, _, _, cx| {
                trigger_fetch_sec_xray(this, &sym_refresh, true, cx);
            }),
        ));

    if loading && !view.modal_state.sec_xray_cache.contains_key(symbol) {
        return div()
            .flex()
            .flex_col()
            .gap(px(8.0))
            .child(bar)
            .child(modal_empty_or_loading(
                if en {
                    "Fetching SEC EDGAR filings…"
                } else {
                    "SEC EDGAR dosyaları getiriliyor…"
                },
                colors,
            ))
            .into_any_element();
    }

    let Some(val) = view.modal_state.sec_xray_cache.get(symbol) else {
        return div().flex().flex_col().gap(px(8.0)).child(bar).child(modal_empty_or_loading("—", colors)).into_any_element();
    };

    let status = val.get("status").and_then(Value::as_str).unwrap_or("");
    if status != "ok" {
        let msg = match status {
            "not_us" => {
                if en {
                    "SEC EDGAR is only available for US-listed equities."
                } else {
                    "SEC EDGAR yalnızca ABD borsası hisseleri için geçerlidir."
                }
                .to_string()
            }
            "not_found" => {
                if en {
                    "Ticker not found in SEC EDGAR registry."
                } else {
                    "Sembol SEC EDGAR kaydında bulunamadı."
                }
                .to_string()
            }
            _ => val
                .get("message")
                .and_then(Value::as_str)
                .unwrap_or("SEC error")
                .to_string(),
        };
        return div()
            .flex()
            .flex_col()
            .gap(px(8.0))
            .child(bar)
            .child(modal_status_banner(&Some((true, msg)), colors))
            .into_any_element();
    }

    let cname = val.get("company_name").and_then(Value::as_str).unwrap_or(symbol);
    let cik = val.get("cik").and_then(Value::as_str).unwrap_or("");
    let edgar_url = val.get("edgar_url").and_then(Value::as_str).unwrap_or("").to_string();
    let warning = val.get("non_operating_warning").and_then(Value::as_str).unwrap_or("");

    let cash = val.get("cash").and_then(Value::as_f64);
    let debt = val.get("debt").and_then(Value::as_f64);
    let monthly_ocf = val.get("monthly_ocf").and_then(Value::as_f64);
    let cash_pos = val.get("cash_positive").and_then(Value::as_bool).unwrap_or(false);
    let runway = val.get("runway_months").and_then(Value::as_f64);
    let dilution = val.get("dilution_1y_pct").and_then(Value::as_f64);
    let buy_cnt = val.get("insider_buy_count_90d").and_then(Value::as_u64).unwrap_or(0);
    let sell_cnt = val.get("insider_sell_count_90d").and_then(Value::as_u64).unwrap_or(0);
    let buy_usd = val.get("insider_buy_usd_90d").and_then(Value::as_f64).unwrap_or(0.0);
    let sell_usd = val.get("insider_sell_usd_90d").and_then(Value::as_f64).unwrap_or(0.0);
    let s3_cnt = val.get("s3_424b_180d").and_then(Value::as_u64).unwrap_or(0);
    let c8k_cnt = val.get("critical_8k_90d").and_then(Value::as_u64).unwrap_or(0);

    let runway_txt = if cash_pos {
        if en { "Cash positive" } else { "Nakit üretiyor" }.to_string()
    } else if let Some(m) = runway {
        format!("{m:.1} {}", if en { "mo" } else { "ay" })
    } else {
        "—".to_string()
    };

    let mut filings_col = div().flex().flex_col().gap(px(4.0));
    if let Some(arr) = val.get("recent_filings").and_then(Value::as_array) {
        for (i, item) in arr.iter().take(6).enumerate() {
            let form = item.get("form").and_then(Value::as_str).unwrap_or("—").to_string();
            let date = item.get("date").and_then(Value::as_str).unwrap_or("").to_string();
            let desc = item.get("description").and_then(Value::as_str).unwrap_or("").to_string();
            let url = item.get("url").and_then(Value::as_str).unwrap_or("").to_string();
            let crit = item.get("critical").and_then(Value::as_bool).unwrap_or(false);
            let url_open = url.clone();
            filings_col = filings_col.child(
                div()
                    .id(SharedString::from(format!("sec-fil-{i}")))
                    .px(px(9.0))
                    .py(px(5.0))
                    .rounded(px(6.0))
                    .bg(colors.raised)
                    .border_1()
                    .border_color(if crit { with_alpha(colors.red, 0.5) } else { colors.divider })
                    .flex()
                    .items_center()
                    .justify_between()
                    .gap(px(8.0))
                    .cursor_pointer()
                    .hover(|s| s.bg(colors.hover))
                    .on_click(move |_, _, _| {
                        if !url_open.is_empty() {
                            let _ = stock_widget_win32::open_url(&url_open);
                        }
                    })
                    .child(
                        div()
                            .flex()
                            .items_center()
                            .gap(px(7.0))
                            .min_w_0()
                            .child(
                                div()
                                    .px(px(5.0))
                                    .py(px(1.0))
                                    .rounded(px(4.0))
                                    .bg(if crit { colors.red_dim } else { colors.track })
                                    .text_size(px(9.5))
                                    .font_weight(FontWeight::BOLD)
                                    .text_color(if crit { colors.red } else { colors.accent })
                                    .child(form),
                            )
                            .when(!desc.is_empty(), |d| {
                                d.child(
                                    div()
                                        .text_size(px(9.5))
                                        .text_color(colors.muted)
                                        .truncate()
                                        .child(desc),
                                )
                            }),
                    )
                    .child(
                        div()
                            .flex()
                            .items_center()
                            .gap(px(5.0))
                            .flex_shrink_0()
                            .child(
                                div()
                                    .font_family(SharedString::from(mono_font.to_string()))
                                    .text_size(px(9.0))
                                    .text_color(colors.dim)
                                    .child(date),
                            )
                            .child(div().text_size(px(9.0)).text_color(colors.accent).child("↗")),
                    ),
            );
        }
    }

    div()
        .flex()
        .flex_col()
        .gap(px(9.0))
        .child(bar)
        .child(
            div()
                .flex()
                .items_center()
                .justify_between()
                .gap(px(6.0))
                .child(
                    div()
                        .flex()
                        .flex_col()
                        .child(
                            div()
                                .text_size(px(11.5))
                                .font_weight(FontWeight::BOLD)
                                .text_color(colors.fg)
                                .child(cname.to_string()),
                        )
                        .child(
                            div()
                                .font_family(SharedString::from(mono_font.to_string()))
                                .text_size(px(9.0))
                                .text_color(colors.dim)
                                .child(format!("CIK {cik}")),
                        ),
                )
                .when(!edgar_url.is_empty(), |d| {
                    let u = edgar_url.clone();
                    d.child(modal_btn("sec-open-edgar", "EDGAR ↗", colors, move |_, _, _| {
                        let _ = stock_widget_win32::open_url(&u);
                    }))
                }),
        )
        .when(!warning.is_empty(), |d| {
            d.child(modal_status_banner(
                &Some((true, format!("Note: {warning}"))),
                colors,
            ))
        })
        .child(
            div()
                .flex()
                .flex_wrap()
                .gap(px(6.0))
                .child(modal_stat_tile(
                    if en { "Cash" } else { "Nakit" },
                    cash.map(|v| fmt_compact(v, "USD")).unwrap_or_else(|| "—".to_string()),
                    None,
                    mono_font,
                    colors,
                ))
                .child(modal_stat_tile(
                    if en { "Debt" } else { "Borç" },
                    debt.map(|v| fmt_compact(v, "USD")).unwrap_or_else(|| "—".to_string()),
                    None,
                    mono_font,
                    colors,
                ))
                .child(modal_stat_tile(
                    "Monthly OCF",
                    monthly_ocf.map(|v| fmt_compact(v, "USD")).unwrap_or_else(|| "—".to_string()),
                    monthly_ocf.map(|v| if v >= 0.0 { colors.green } else { colors.red }),
                    mono_font,
                    colors,
                ))
                .child(modal_stat_tile(
                    "Runway",
                    runway_txt,
                    Some(if cash_pos { colors.green } else { colors.amber }),
                    mono_font,
                    colors,
                ))
                .child(modal_stat_tile(
                    if en { "1Y Dilution" } else { "1Y Seyreltme" },
                    fmt_pct_opt(dilution, 1, true),
                    dilution.map(|d| if d > 5.0 { colors.red } else { colors.muted }),
                    mono_font,
                    colors,
                ))
                .child(modal_stat_tile(
                    "S-3 / 8-K",
                    format!("{s3_cnt} / {c8k_cnt}"),
                    if s3_cnt > 0 || c8k_cnt > 0 { Some(colors.amber) } else { None },
                    mono_font,
                    colors,
                )),
        )
        .child(modal_section_title(
            if en {
                "Form 4 Insider (90d)"
            } else {
                "Form 4 İçeriden İşlemler (90g)"
            },
            colors,
        ))
        .child(
            div()
                .flex()
                .gap(px(6.0))
                .child(modal_stat_tile(
                    if en { "Buys" } else { "Alım" },
                    format!("{buy_cnt} ({})", fmt_compact(buy_usd, "USD")),
                    Some(colors.green),
                    mono_font,
                    colors,
                ))
                .child(modal_stat_tile(
                    if en { "Sells" } else { "Satış" },
                    format!("{sell_cnt} ({})", fmt_compact(sell_usd, "USD")),
                    Some(colors.red),
                    mono_font,
                    colors,
                )),
        )
        .child(modal_section_title(
            if en {
                "Recent Filings (click to open)"
            } else {
                "Son Dosyalar (açmak için tıkla)"
            },
            colors,
        ))
        .child(filings_col)
        .into_any_element()
}

// --- Correlation ---

pub fn trigger_fetch_correlations(
    view: &mut StockWidgetView,
    force: bool,
    cx: &mut Context<StockWidgetView>,
) {
    if !force && view.correlations.is_some() {
        return;
    }
    view.modal_state.correlations_loading = true;
    let engine = Arc::clone(&view.engine);
    let tx = view.event_tx.clone();
    view.tokio_handle.spawn(async move {
        let corr = engine.compute_correlations(10).await;
        let _ = tx.send(AppEvent::CorrelationsLoaded(corr));
    });
    cx.notify();
}

pub fn render_correlation_modal(
    view: &StockWidgetView,
    colors: &ThemeColors,
    mono_font: &str,
    lang: &str,
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let en = is_en(lang);
    let bar = div()
        .flex()
        .items_center()
        .justify_between()
        .child(
            div()
                .text_size(px(10.0))
                .text_color(colors.muted)
                .child(if en {
                    "30-day Return Correlation Matrix"
                } else {
                    "30 Günlük Getiri Korelasyon Matrisi"
                }),
        )
        .child(modal_btn(
            "corr-refresh",
            if en { "Recalculate" } else { "Yenile" },
            colors,
            cx.listener(|this, _, _, cx| {
                trigger_fetch_correlations(this, true, cx);
            }),
        ));

    if view.modal_state.correlations_loading && view.correlations.is_none() {
        return div()
            .flex()
            .flex_col()
            .gap(px(8.0))
            .child(bar)
            .child(modal_empty_or_loading(
                if en {
                    "Computing correlations…"
                } else {
                    "Korelasyon hesaplanıyor…"
                },
                colors,
            ))
            .into_any_element();
    }

    let Some(corr) = &view.correlations else {
        return div().flex().flex_col().gap(px(8.0)).child(bar).child(modal_empty_or_loading("—", colors)).into_any_element();
    };

    let syms: Vec<&String> = corr.symbols.iter().take(7).collect();
    let mut grid = div().flex().flex_col().gap(px(2.0));

    // Header row
    let mut hdr = div().flex().gap(px(2.0)).child(div().w(px(58.0)).flex_shrink_0());
    for s in &syms {
        let short = s.split('.').next().unwrap_or(s);
        hdr = hdr.child(
            div()
                .flex_1()
                .min_w(px(40.0))
                .text_size(px(8.5))
                .font_weight(FontWeight::BOLD)
                .text_color(colors.muted)
                .flex()
                .justify_center()
                .truncate()
                .child(short.to_string()),
        );
    }
    grid = grid.child(hdr);

    for r_sym in &syms {
        let r_short = r_sym.split('.').next().unwrap_or(r_sym);
        let mut row = div().flex().items_center().gap(px(2.0)).child(
            div()
                .w(px(58.0))
                .flex_shrink_0()
                .text_size(px(9.0))
                .font_weight(FontWeight::BOLD)
                .text_color(colors.fg)
                .truncate()
                .child(r_short.to_string()),
        );
        for c_sym in &syms {
            let val = corr
                .matrix
                .get(*r_sym)
                .and_then(|m| m.get(*c_sym))
                .copied()
                .flatten();
            let (bg, fg, txt) = if let Some(r) = val {
                let bg = if r_sym == c_sym {
                    colors.track
                } else if r >= 0.0 {
                    with_alpha(colors.green, (r.abs() * 0.65).clamp(0.10, 0.72) as f32)
                } else {
                    with_alpha(colors.red, (r.abs() * 0.65).clamp(0.10, 0.72) as f32)
                };
                let fg = if r.abs() > 0.45 && r_sym != c_sym {
                    hsla(0.0, 0.0, 1.0, 0.96)
                } else {
                    colors.fg
                };
                (bg, fg, format!("{r:+.2}"))
            } else {
                (colors.raised, colors.dim, "—".to_string())
            };
            row = row.child(
                div()
                    .flex_1()
                    .min_w(px(40.0))
                    .h(px(26.0))
                    .rounded(px(4.0))
                    .bg(bg)
                    .flex()
                    .items_center()
                    .justify_center()
                    .font_family(SharedString::from(mono_font.to_string()))
                    .text_size(px(9.0))
                    .font_weight(FontWeight::BOLD)
                    .text_color(fg)
                    .child(txt),
            );
        }
        grid = grid.child(row);
    }

    // Top unique pairs
    let mut pairs: Vec<(String, String, f64)> = Vec::new();
    for (i, a) in corr.symbols.iter().enumerate() {
        for b in corr.symbols.iter().skip(i + 1) {
            if let Some(Some(r)) = corr.matrix.get(a).and_then(|m| m.get(b)) {
                pairs.push((a.clone(), b.clone(), *r));
            }
        }
    }
    pairs.sort_by(|a, b| b.2.abs().partial_cmp(&a.2.abs()).unwrap_or(std::cmp::Ordering::Equal));

    let mut pairs_col = div().flex().flex_wrap().gap(px(5.0));
    for (a, b, r) in pairs.into_iter().take(10) {
        let col = if r >= 0.0 { colors.green } else { colors.red };
        pairs_col = pairs_col.child(
            div()
                .px(px(7.0))
                .py(px(3.0))
                .rounded(px(5.0))
                .bg(colors.raised)
                .border_1()
                .border_color(colors.divider)
                .flex()
                .items_center()
                .gap(px(5.0))
                .child(div().text_size(px(9.5)).text_color(colors.fg).child(format!("{a} ↔ {b}")))
                .child(
                    div()
                        .font_family(SharedString::from(mono_font.to_string()))
                        .text_size(px(9.5))
                        .font_weight(FontWeight::BOLD)
                        .text_color(col)
                        .child(format!("{r:+.2}")),
                ),
        );
    }

    div()
        .flex()
        .flex_col()
        .gap(px(10.0))
        .child(bar)
        .child(grid)
        .child(modal_section_title(
            if en {
                "Strongest Correlated Pairs"
            } else {
                "En Güçlü Korelasyon Çiftleri"
            },
            colors,
        ))
        .child(pairs_col)
        .into_any_element()
}

// --- Catalysts ---

pub fn trigger_fetch_catalysts(
    view: &mut StockWidgetView,
    force: bool,
    cx: &mut Context<StockWidgetView>,
) {
    if !force && view.modal_state.catalysts.is_some() {
        return;
    }
    view.modal_state.catalysts_loading = true;
    let engine = Arc::clone(&view.engine);
    let tx = view.event_tx.clone();
    view.tokio_handle.spawn(async move {
        let items = engine.fetch_catalysts(force).await;
        let _ = tx.send(AppEvent::CatalystsLoaded(items));
    });
    cx.notify();
}

pub fn render_catalysts_modal(
    view: &StockWidgetView,
    colors: &ThemeColors,
    mono_font: &str,
    lang: &str,
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let en = is_en(lang);
    let bar = div()
        .flex()
        .items_center()
        .justify_between()
        .child(
            div()
                .text_size(px(10.0))
                .text_color(colors.muted)
                .child(if en {
                    "Upcoming Earnings & Ex-Dividend Dates"
                } else {
                    "Yaklaşan Bilanço ve Temettü Tarihleri"
                }),
        )
        .child(modal_btn(
            "cat-refresh",
            if en { "Refresh" } else { "Yenile" },
            colors,
            cx.listener(|this, _, _, cx| {
                trigger_fetch_catalysts(this, true, cx);
            }),
        ));

    if view.modal_state.catalysts_loading && view.modal_state.catalysts.is_none() {
        return div()
            .flex()
            .flex_col()
            .gap(px(8.0))
            .child(bar)
            .child(modal_empty_or_loading(
                if en {
                    "Loading catalysts…"
                } else {
                    "Katalizörler yükleniyor…"
                },
                colors,
            ))
            .into_any_element();
    }

    let items = view.modal_state.catalysts.as_deref().unwrap_or(&[]);
    if items.is_empty() {
        return div()
            .flex()
            .flex_col()
            .gap(px(8.0))
            .child(bar)
            .child(modal_empty_or_loading(
                if en {
                    "No upcoming catalysts found."
                } else {
                    "Yaklaşan katalizör bulunamadı."
                },
                colors,
            ))
            .into_any_element();
    }

    let mut col = div().flex().flex_col().gap(px(5.0));
    for item in items {
        let is_earn = item.kind == "earnings";
        let badge_col = if is_earn { colors.amber } else { colors.accent };
        let days_label = if item.days_away <= 0 {
            if en { "Today" } else { "Bugün" }.to_string()
        } else if en {
            format!("{}d", item.days_away)
        } else {
            format!("{}g", item.days_away)
        };
        let kind_label = if is_earn {
            if en { "Earnings" } else { "Bilanço" }
        } else if en {
            "Ex-Div"
        } else {
            "Temettü"
        };

        col = col.child(
            div()
                .px(px(10.0))
                .py(px(6.0))
                .rounded(px(7.0))
                .bg(colors.raised)
                .border_1()
                .border_color(if item.bucket == "week" {
                    with_alpha(colors.amber, 0.5)
                } else {
                    colors.divider
                })
                .flex()
                .items_center()
                .justify_between()
                .gap(px(8.0))
                .child(
                    div()
                        .flex()
                        .items_center()
                        .gap(px(7.0))
                        .child(
                            div()
                                .text_size(px(11.0))
                                .font_weight(FontWeight::BOLD)
                                .text_color(colors.fg)
                                .child(item.symbol.clone()),
                        )
                        .child(
                            div()
                                .px(px(6.0))
                                .py(px(1.0))
                                .rounded(px(4.0))
                                .bg(with_alpha(badge_col, 0.2))
                                .text_size(px(9.0))
                                .font_weight(FontWeight::BOLD)
                                .text_color(badge_col)
                                .child(kind_label),
                        )
                        .when_some(item.detail.clone(), |d, det| {
                            d.child(div().text_size(px(9.5)).text_color(colors.dim).child(det))
                        }),
                )
                .child(
                    div()
                        .flex()
                        .items_center()
                        .gap(px(6.0))
                        .child(
                            div()
                                .font_family(SharedString::from(mono_font.to_string()))
                                .text_size(px(9.5))
                                .text_color(colors.muted)
                                .child(item.date_iso.clone()),
                        )
                        .child(
                            div()
                                .px(px(5.0))
                                .py(px(1.0))
                                .rounded(px(4.0))
                                .bg(colors.track)
                                .font_family(SharedString::from(mono_font.to_string()))
                                .text_size(px(9.0))
                                .font_weight(FontWeight::BOLD)
                                .text_color(colors.fg)
                                .child(days_label),
                        ),
                ),
        );
    }

    div()
        .flex()
        .flex_col()
        .gap(px(8.0))
        .child(bar)
        .child(col)
        .into_any_element()
}
