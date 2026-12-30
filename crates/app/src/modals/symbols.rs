//! Symbols modal: async `resolve_symbol` add, remove (with Undo toast), reorder up/down,
//! and watchlist preset switching / saving.

use std::sync::Arc;

use gpui_kit::prelude::FluentBuilder;
use gpui_kit::*;
use serde_json::{json, Map};
use stock_widget_core::config::{clean_symbols, clean_watchlists, MAX_SYMBOLS};
use stock_widget_core::format::{clean_symbol_input, display_change_pct, display_price, fmt_money, fmt_pct};
use stock_widget_core::is_en;

use crate::app::{AppEvent, StockWidgetView};
use crate::modals::{
    modal_btn, modal_chip, modal_input_box, modal_mini_icon_btn, modal_primary_btn,
    modal_section_title, modal_status_banner, ModalField,
};
use crate::theme::ThemeColors;

const BUILTIN_PRESETS: &[(&str, &str, &[&str])] = &[
    ("US Tech", "ABD Teknoloji", &["AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META"]),
    ("BIST 5", "BIST 5", &["THYAO.IS", "ASELS.IS", "AKBNK.IS", "KCHOL.IS", "BIMAS.IS"]),
    ("Global Mix", "Küresel Karma", &["AAPL", "SPY", "QQQ", "BTC-USD", "GLD", "USDTRY=X"]),
];

pub fn submit_add_symbol(view: &mut StockWidgetView, cx: &mut Context<StockWidgetView>) {
    if view.modal_state.symbol_resolving {
        return;
    }
    let en = is_en(&view.lang());
    let cleaned = clean_symbol_input(&view.modal_state.symbol_input);
    if cleaned.is_empty() {
        view.modal_state.symbol_status = Some((
            true,
            if en {
                "Enter a ticker symbol (e.g. AAPL, THYAO.IS, BTC-USD)."
            } else {
                "Bir sembol girin (örn. AAPL, THYAO.IS, BTC-USD)."
            }
            .to_string(),
        ));
        cx.notify();
        return;
    }
    let current = clean_symbols(view.cfg.get("symbols"));
    if current.len() >= MAX_SYMBOLS {
        view.modal_state.symbol_status = Some((
            true,
            if en {
                format!("Maximum {MAX_SYMBOLS} symbols allowed.")
            } else {
                format!("En fazla {MAX_SYMBOLS} sembol eklenebilir.")
            },
        ));
        cx.notify();
        return;
    }
    if current.contains(&cleaned) {
        view.modal_state.symbol_status = Some((
            true,
            if en {
                format!("{cleaned} is already in your watchlist.")
            } else {
                format!("{cleaned} zaten takip listesinde.")
            },
        ));
        cx.notify();
        return;
    }

    view.modal_state.symbol_resolving = true;
    view.modal_state.symbol_status = Some((
        false,
        if en {
            format!("Validating {cleaned}…")
        } else {
            format!("{cleaned} doğrulanıyor…")
        },
    ));
    let engine = Arc::clone(&view.engine);
    let tx = view.event_tx.clone();
    view.tokio_handle.spawn(async move {
        let result = Box::new(engine.resolve_symbol(&cleaned).await);
        let _ = tx.send(AppEvent::SymbolResolved { raw: cleaned, result });
    });
    cx.notify();
}

pub fn move_symbol(
    view: &mut StockWidgetView,
    idx: usize,
    delta: isize,
    cx: &mut Context<StockWidgetView>,
) {
    let mut syms = clean_symbols(view.cfg.get("symbols"));
    let target = idx as isize + delta;
    if idx >= syms.len() || target < 0 || target as usize >= syms.len() {
        return;
    }
    syms.swap(idx, target as usize);
    let mut p = Map::new();
    p.insert("symbols".into(), json!(syms));
    p.insert("sort_mode".into(), json!("manual"));
    view.apply_config_patch(p);
    cx.notify();
}

pub fn apply_symbol_preset(
    view: &mut StockWidgetView,
    symbols: Vec<String>,
    label: String,
    cx: &mut Context<StockWidgetView>,
) {
    if symbols.is_empty() {
        return;
    }
    let mut p = Map::new();
    p.insert("symbols".into(), json!(symbols));
    view.apply_config_patch(p);
    view.modal_state.symbol_status = Some((
        false,
        if is_en(&view.lang()) {
            format!("Loaded watchlist: {label}")
        } else {
            format!("Liste yüklendi: {label}")
        },
    ));
    view.trigger_refresh(true, cx);
    cx.notify();
}

pub fn save_current_watchlist(view: &mut StockWidgetView, cx: &mut Context<StockWidgetView>) {
    let en = is_en(&view.lang());
    let name: String = view.modal_state.watchlist_name_input.trim().chars().take(24).collect();
    if name.is_empty() {
        view.modal_state.symbol_status = Some((
            true,
            if en {
                "Enter a watchlist name first."
            } else {
                "Önce liste adı girin."
            }
            .to_string(),
        ));
        cx.notify();
        return;
    }
    let syms = clean_symbols(view.cfg.get("symbols"));
    if syms.is_empty() {
        return;
    }
    let mut wls = clean_watchlists(view.cfg.get("watchlists"));
    wls.insert(name.clone(), syms);
    let mut p = Map::new();
    p.insert("watchlists".into(), json!(wls));
    view.apply_config_patch(p);
    view.modal_state.watchlist_name_input.clear();
    view.modal_state.symbol_status = Some((
        false,
        if en {
            format!("Saved watchlist '{name}'.")
        } else {
            format!("'{name}' listesi kaydedildi.")
        },
    ));
    cx.notify();
}

pub fn render_symbols_modal(
    view: &StockWidgetView,
    colors: &ThemeColors,
    mono_font: &str,
    lang: &str,
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let en = is_en(lang);
    let syms = clean_symbols(view.cfg.get("symbols"));
    let ext = view.cfg_bool("extended_hours", true);
    let watchlists = clean_watchlists(view.cfg.get("watchlists"));

    let add_label = if view.modal_state.symbol_resolving {
        if en { "Checking…" } else { "Kontrol…" }
    } else if en {
        "Add"
    } else {
        "Ekle"
    };

    let mut list_col = div().flex().flex_col().gap(px(4.0));
    let total = syms.len();
    for (idx, sym) in syms.iter().enumerate() {
        let q = view.quotes.get(sym);
        let (price_s, pct_s, pct_col) = if let Some(qt) = q {
            let pct = display_change_pct(qt, ext);
            let col = if pct >= 0.0 { colors.green } else { colors.red };
            (fmt_money(display_price(qt, ext), &qt.currency), fmt_pct(pct, 2, true), col)
        } else {
            ("—".to_string(), "".to_string(), colors.dim)
        };
        let sym_rem = sym.clone();
        list_col = list_col.child(
            div()
                .px(px(9.0))
                .py(px(5.0))
                .rounded(px(7.0))
                .bg(colors.raised)
                .border_1()
                .border_color(colors.divider)
                .flex()
                .items_center()
                .justify_between()
                .gap(px(8.0))
                .child(
                    div()
                        .flex()
                        .items_center()
                        .gap(px(8.0))
                        .min_w_0()
                        .flex_1()
                        .child(
                            div()
                                .text_size(px(11.0))
                                .font_weight(FontWeight::BOLD)
                                .text_color(colors.fg)
                                .child(sym.clone()),
                        )
                        .when_some(q, |d, qt| {
                            d.child(
                                div()
                                    .text_size(px(9.5))
                                    .text_color(colors.dim)
                                    .truncate()
                                    .child(qt.name.clone()),
                            )
                        }),
                )
                .child(
                    div()
                        .flex()
                        .items_center()
                        .gap(px(6.0))
                        .flex_shrink_0()
                        .child(
                            div()
                                .font_family(SharedString::from(mono_font.to_string()))
                                .text_size(px(10.5))
                                .text_color(colors.fg)
                                .child(price_s),
                        )
                        .when(!pct_s.is_empty(), |d| {
                            d.child(
                                div()
                                    .font_family(SharedString::from(mono_font.to_string()))
                                    .text_size(px(9.5))
                                    .font_weight(FontWeight::BOLD)
                                    .text_color(pct_col)
                                    .child(pct_s),
                            )
                        })
                        .child(modal_mini_icon_btn(
                            SharedString::from(format!("sym-up-{sym}")),
                            "↑",
                            false,
                            colors,
                            cx.listener(move |this, _, _, cx| {
                                move_symbol(this, idx, -1, cx);
                            }),
                        ))
                        .child(modal_mini_icon_btn(
                            SharedString::from(format!("sym-dn-{sym}")),
                            "↓",
                            false,
                            colors,
                            cx.listener(move |this, _, _, cx| {
                                if idx + 1 < total {
                                    move_symbol(this, idx, 1, cx);
                                }
                            }),
                        ))
                        .child(modal_mini_icon_btn(
                            SharedString::from(format!("sym-del-{sym}")),
                            "✕",
                            true,
                            colors,
                            cx.listener(move |this, _, window, cx| {
                                this.remove_symbol(&sym_rem, window, cx);
                            }),
                        )),
                ),
        );
    }

    let mut presets_wrap = div().flex().flex_wrap().gap(px(5.0));
    for (en_name, tr_name, list) in BUILTIN_PRESETS {
        let lbl = if en { *en_name } else { *tr_name }.to_string();
        let lbl_click = lbl.clone();
        let syms_owned: Vec<String> = list.iter().map(|s| s.to_string()).collect();
        presets_wrap = presets_wrap.child(modal_chip(
            SharedString::from(format!("preset-bi-{en_name}")),
            lbl,
            false,
            colors,
            cx.listener(move |this, _, _, cx| {
                apply_symbol_preset(this, syms_owned.clone(), lbl_click.clone(), cx);
            }),
        ));
    }
    for (wl_name, wl_syms) in &watchlists {
        let lbl = wl_name.clone();
        let syms_owned = wl_syms.clone();
        presets_wrap = presets_wrap.child(modal_chip(
            SharedString::from(format!("preset-wl-{wl_name}")),
            format!("★ {wl_name}"),
            false,
            colors,
            cx.listener(move |this, _, _, cx| {
                apply_symbol_preset(this, syms_owned.clone(), lbl.clone(), cx);
            }),
        ));
    }

    div()
        .flex()
        .flex_col()
        .gap(px(10.0))
        // Add symbol input bar
        .child(
            div()
                .flex()
                .items_center()
                .gap(px(6.0))
                .child(modal_input_box(
                    "inp-symbol-add",
                    ModalField::SymbolAdd,
                    &view.modal_state.symbol_input,
                    "AAPL, BIST:THYAO, BTC-USD…",
                    view.modal_state.focused_field == Some(ModalField::SymbolAdd),
                    Some(mono_font),
                    colors,
                    cx,
                ))
                .child(modal_primary_btn(
                    "btn-symbol-add",
                    add_label,
                    colors,
                    cx.listener(|this, _, _, cx| {
                        submit_add_symbol(this, cx);
                    }),
                )),
        )
        .child(modal_status_banner(&view.modal_state.symbol_status, colors))
        // Symbol list
        .child(modal_section_title(
            if en {
                format!("Watchlist ({}/{MAX_SYMBOLS})", syms.len())
            } else {
                format!("Takip Listesi ({}/{MAX_SYMBOLS})", syms.len())
            },
            colors,
        ))
        .child(list_col)
        // Presets & saved watchlists
        .child(modal_section_title(
            if en {
                "Quick Presets & Saved Lists"
            } else {
                "Hazır Listeler & Kayıtlılar"
            },
            colors,
        ))
        .child(presets_wrap)
        .child(
            div()
                .flex()
                .items_center()
                .gap(px(6.0))
                .child(modal_input_box(
                    "inp-wl-name",
                    ModalField::WatchlistName,
                    &view.modal_state.watchlist_name_input,
                    if en {
                        "Save current as list name…"
                    } else {
                        "Mevcut listeyi kaydet (ad)…"
                    },
                    view.modal_state.focused_field == Some(ModalField::WatchlistName),
                    None,
                    colors,
                    cx,
                ))
                .child(modal_btn(
                    "btn-wl-save",
                    if en { "Save" } else { "Kaydet" },
                    colors,
                    cx.listener(|this, _, _, cx| {
                        save_current_watchlist(this, cx);
                    }),
                )),
        )
        .into_any_element()
}
