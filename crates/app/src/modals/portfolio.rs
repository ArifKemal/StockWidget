//! Portfolio modal: Positions editor + GPU-rendered Allocation charts (Bar, Donut, Finviz Treemap),
//! base currency FX switcher, and CSV export.

use std::sync::Arc;

use gpui_kit::prelude::FluentBuilder;
use gpui_kit::*;
use serde_json::{json, Map};
use stock_widget_core::chart_math::squarified_treemap;
use stock_widget_core::config::clean_positions;
use stock_widget_core::format::{
    clean_symbol_input, display_change_pct, display_price, fmt_money, fmt_pct, fx_convert,
};
use stock_widget_core::{is_en, tr};

use crate::app::{AppEvent, StockWidgetView};
use crate::modals::{
    modal_btn, modal_chip, modal_empty_or_loading, modal_input_box, modal_mini_icon_btn,
    modal_primary_btn, modal_section_title, modal_stat_tile, modal_status_banner,
    parse_user_number, AllocChartMode, ModalField, PortfolioTab,
};
use crate::theme::{hex_to_hsla, with_alpha, ThemeColors};

const ALLOC_PALETTE: &[&str] = &[
    "#4c8dff", "#3ddc84", "#9b5de5", "#f59e0b", "#00d2b4", "#ff3d71", "#38bdf8", "#f97316",
];

#[derive(Clone)]
struct AllocItem {
    symbol: String,
    value_base: f64,
    pct_weight: f64,
    day_pct: f64,
    color: Hsla,
}

pub fn submit_position_form(view: &mut StockWidgetView, cx: &mut Context<StockWidgetView>) {
    let en = is_en(&view.lang());
    let sym = clean_symbol_input(&view.modal_state.pos_symbol);
    let qty = parse_user_number(&view.modal_state.pos_qty).filter(|&v| v > 0.0);
    let avg = parse_user_number(&view.modal_state.pos_avg).filter(|&v| v >= 0.0);

    if sym.is_empty() {
        view.modal_state.pos_status = Some((
            true,
            if en { "Enter symbol." } else { "Sembol girin." }.to_string(),
        ));
        cx.notify();
        return;
    }
    let Some(qty) = qty else {
        view.modal_state.pos_status = Some((
            true,
            if en {
                "Quantity must be > 0."
            } else {
                "Adet 0'dan büyük olmalı."
            }
            .to_string(),
        ));
        cx.notify();
        return;
    };
    let Some(avg) = avg else {
        view.modal_state.pos_status = Some((
            true,
            if en {
                "Average cost must be >= 0."
            } else {
                "Ortalama maliyet >= 0 olmalı."
            }
            .to_string(),
        ));
        cx.notify();
        return;
    };

    let mut positions = view
        .cfg
        .get("positions")
        .and_then(serde_json::Value::as_object)
        .cloned()
        .unwrap_or_default();
    if let Some(old) = view.modal_state.pos_editing.take() {
        if old != sym {
            positions.remove(&old);
        }
    }
    positions.insert(sym.clone(), json!({ "qty": qty, "avg": avg }));
    let mut p = Map::new();
    p.insert("positions".into(), serde_json::Value::Object(positions));
    view.apply_config_patch(p);
    view.modal_state.pos_symbol.clear();
    view.modal_state.pos_qty.clear();
    view.modal_state.pos_avg.clear();
    view.modal_state.pos_status = Some((
        false,
        if en {
            format!("Saved position {sym}.")
        } else {
            format!("{sym} pozisyonu kaydedildi.")
        },
    ));
    cx.notify();
}

pub fn delete_position(view: &mut StockWidgetView, sym: &str, cx: &mut Context<StockWidgetView>) {
    let mut positions = view
        .cfg
        .get("positions")
        .and_then(serde_json::Value::as_object)
        .cloned()
        .unwrap_or_default();
    positions.remove(sym);
    let mut p = Map::new();
    p.insert("positions".into(), serde_json::Value::Object(positions));
    view.apply_config_patch(p);
    view.modal_state.pos_status = Some((
        false,
        if is_en(&view.lang()) {
            format!("Removed {sym}.")
        } else {
            format!("{sym} silindi.")
        },
    ));
    cx.notify();
}

pub fn set_base_currency(view: &mut StockWidgetView, base: &str, cx: &mut Context<StockWidgetView>) {
    let mut p = Map::new();
    p.insert("portfolio_base_currency".into(), json!(base));
    view.apply_config_patch(p);
    if !base.is_empty() {
        let engine = Arc::clone(&view.engine);
        let tx = view.event_tx.clone();
        let base_owned = base.to_string();
        view.tokio_handle.spawn(async move {
            let curs = vec![
                "USD".to_string(),
                "EUR".to_string(),
                "TRY".to_string(),
                "GBP".to_string(),
            ];
            let fx = engine.fetch_fx_rates(&curs, &base_owned, false).await;
            let _ = tx.send(AppEvent::FxRefreshed(fx));
        });
    }
    cx.notify();
}

pub fn export_csv_action(view: &mut StockWidgetView, save_file: bool, cx: &mut Context<StockWidgetView>) {
    let en = is_en(&view.lang());
    let csv = view.engine.export_portfolio_csv();
    cx.write_to_clipboard(ClipboardItem::new_string(csv.clone()));
    if save_file {
        let path = view.engine.data_dir.join("portfolio-export.csv");
        match std::fs::write(&path, csv) {
            Ok(_) => {
                view.modal_state.pos_status = Some((
                    false,
                    if en {
                        format!("Saved & copied: {}", path.display())
                    } else {
                        format!("Kaydedildi ve kopyalandı: {}", path.display())
                    },
                ));
            }
            Err(e) => {
                view.modal_state.pos_status = Some((true, format!("CSV error: {e}")));
            }
        }
    } else {
        view.modal_state.pos_status = Some((
            false,
            if en {
                "Portfolio CSV copied to clipboard."
            } else {
                "Portföy CSV panoya kopyalandı."
            }
            .to_string(),
        ));
    }
    cx.notify();
}

fn build_alloc_items(view: &StockWidgetView, base_cur: &str, colors: &ThemeColors) -> (Vec<AllocItem>, f64) {
    let positions = clean_positions(view.cfg.get("positions"));
    let ext = view.cfg_bool("extended_hours", true);
    let target_cur = if base_cur.is_empty() { "USD" } else { base_cur };

    let mut raw: Vec<(String, f64, f64)> = Vec::new();
    let mut total = 0.0;
    for (sym, pos) in &positions {
        let Some(q) = view.quotes.get(sym) else {
            continue;
        };
        let px = display_price(q, ext);
        let native_val = px * pos.qty;
        let cur = if q.currency.is_empty() { "USD" } else { &q.currency };
        let val = if cur.eq_ignore_ascii_case(target_cur) {
            native_val
        } else {
            fx_convert(native_val, cur, target_cur, &view.fx_rates).unwrap_or(native_val)
        };
        if val > 0.0 && val.is_finite() {
            total += val;
            raw.push((sym.clone(), val, display_change_pct(q, ext)));
        }
    }
    raw.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(std::cmp::Ordering::Equal));
    let items = raw
        .into_iter()
        .enumerate()
        .map(|(i, (symbol, value_base, day_pct))| AllocItem {
            symbol,
            value_base,
            pct_weight: if total > 0.0 {
                value_base / total * 100.0
            } else {
                0.0
            },
            day_pct,
            color: hex_to_hsla(ALLOC_PALETTE[i % ALLOC_PALETTE.len()], colors.accent),
        })
        .collect();
    (items, total)
}

pub fn render_portfolio_modal(
    view: &StockWidgetView,
    colors: &ThemeColors,
    ui_font: &str,
    mono_font: &str,
    lang: &str,
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let en = is_en(lang);
    let base_cur = view.cfg_str("portfolio_base_currency", "");
    let pf = &view.portfolio_summary;
    let bucket = pf.unified.as_ref().or_else(|| pf.buckets.first());
    let privacy = view.privacy_mode;

    let (val_txt, cost_txt, pl_txt, pl_col) = if let Some(b) = bucket {
        let amt = |v: f64| {
            if privacy {
                "••••".to_string()
            } else {
                fmt_money(v, &b.currency)
            }
        };
        let col = if b.pl_abs >= 0.0 {
            colors.green
        } else {
            colors.red
        };
        (
            amt(b.value),
            amt(b.cost),
            format!("{} ({})", amt(b.pl_abs), fmt_pct(b.pl_pct, 1, true)),
            Some(col),
        )
    } else {
        ("—".to_string(), "—".to_string(), "—".to_string(), None)
    };

    let tab = view.modal_state.portfolio_tab;

    div()
        .flex()
        .flex_col()
        .gap(px(10.0))
        // Summary KPI tiles
        .child(
            div()
                .flex()
                .gap(px(6.0))
                .child(modal_stat_tile(
                    if en { "Total Value" } else { "Toplam Değer" },
                    val_txt,
                    None,
                    mono_font,
                    colors,
                ))
                .child(modal_stat_tile(
                    if en { "Cost Basis" } else { "Maliyet" },
                    cost_txt,
                    None,
                    mono_font,
                    colors,
                ))
                .child(modal_stat_tile(
                    if en { "Total P/L" } else { "Toplam K/Z" },
                    pl_txt,
                    pl_col,
                    mono_font,
                    colors,
                )),
        )
        // Base currency + Tabs + Export CSV
        .child(
            div()
                .flex()
                .items_center()
                .justify_between()
                .gap(px(6.0))
                .flex_wrap()
                .child(
                    div()
                        .flex()
                        .gap(px(4.0))
                        .child(modal_chip(
                            "pf-tab-pos",
                            if en { "Positions" } else { "Pozisyonlar" },
                            tab == PortfolioTab::Positions,
                            colors,
                            cx.listener(|this, _, _, cx| {
                                this.modal_state.portfolio_tab = PortfolioTab::Positions;
                                cx.notify();
                            }),
                        ))
                        .child(modal_chip(
                            "pf-tab-alloc",
                            if en { "Allocation" } else { "Dağılım" },
                            tab == PortfolioTab::Allocation,
                            colors,
                            cx.listener(|this, _, _, cx| {
                                this.modal_state.portfolio_tab = PortfolioTab::Allocation;
                                cx.notify();
                            }),
                        )),
                )
                .child(
                    div()
                        .flex()
                        .items_center()
                        .gap(px(3.0))
                        .children(["USD", "TRY", "EUR"].iter().map(|&cur| {
                            let active = base_cur.eq_ignore_ascii_case(cur);
                            let next = if active { "" } else { cur };
                            modal_chip(
                                SharedString::from(format!("pf-cur-{cur}")),
                                cur,
                                active,
                                colors,
                                cx.listener(move |this, _, _, cx| {
                                    set_base_currency(this, next, cx);
                                }),
                            )
                        }))
                        .child(modal_btn(
                            "pf-csv-copy",
                            "CSV",
                            colors,
                            cx.listener(|this, _, _, cx| {
                                export_csv_action(this, false, cx);
                            }),
                        ))
                        .child(modal_btn(
                            "pf-csv-save",
                            "↓",
                            colors,
                            cx.listener(|this, _, _, cx| {
                                export_csv_action(this, true, cx);
                            }),
                        )),
                ),
        )
        .child(modal_status_banner(&view.modal_state.pos_status, colors))
        .child(match tab {
            PortfolioTab::Positions => render_positions_tab(view, colors, mono_font, lang, cx),
            PortfolioTab::Allocation => {
                render_allocation_tab(view, &base_cur, colors, ui_font, mono_font, lang, cx)
            }
        })
        .into_any_element()
}

fn render_positions_tab(
    view: &StockWidgetView,
    colors: &ThemeColors,
    mono_font: &str,
    lang: &str,
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let en = is_en(lang);
    let positions = clean_positions(view.cfg.get("positions"));
    let ext = view.cfg_bool("extended_hours", true);
    let privacy = view.privacy_mode;

    let mut rows = div().flex().flex_col().gap(px(4.0));
    if positions.is_empty() {
        rows = rows.child(modal_empty_or_loading(
            if en {
                "No positions yet. Add one below."
            } else {
                "Henüz pozisyon yok. Aşağıdan ekleyin."
            },
            colors,
        ));
    } else {
        for (sym, pos) in &positions {
            let q = view.quotes.get(sym);
            let cur = q
                .map(|qt| qt.currency.as_str())
                .filter(|s| !s.is_empty())
                .unwrap_or("USD");
            let (val_s, pl_s, pl_col) = if let Some(qt) = q {
                let px = display_price(qt, ext);
                let val = px * pos.qty;
                let cost = pos.avg * pos.qty;
                let pl = val - cost;
                let pct = if cost > 0.0 { pl / cost * 100.0 } else { 0.0 };
                let col = if pl >= 0.0 { colors.green } else { colors.red };
                if privacy {
                    ("••••".to_string(), fmt_pct(pct, 1, true), col)
                } else {
                    (
                        fmt_money(val, cur),
                        format!("{} ({})", fmt_money(pl, cur), fmt_pct(pct, 1, true)),
                        col,
                    )
                }
            } else {
                ("—".to_string(), "—".to_string(), colors.dim)
            };

            let sym_edit = sym.clone();
            let qty_edit = format!("{}", pos.qty);
            let avg_edit = format!("{}", pos.avg);
            let sym_del = sym.clone();

            rows = rows.child(
                div()
                    .px(px(9.0))
                    .py(px(6.0))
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
                            .flex_col()
                            .gap(px(1.0))
                            .child(
                                div()
                                    .text_size(px(11.0))
                                    .font_weight(FontWeight::BOLD)
                                    .text_color(colors.fg)
                                    .child(sym.clone()),
                            )
                            .child(
                                div()
                                    .font_family(SharedString::from(mono_font.to_string()))
                                    .text_size(px(9.5))
                                    .text_color(colors.dim)
                                    .child(format!("{} × {}", pos.qty, fmt_money(pos.avg, cur))),
                            ),
                    )
                    .child(
                        div()
                            .flex()
                            .items_center()
                            .gap(px(7.0))
                            .child(
                                div()
                                    .flex()
                                    .flex_col()
                                    .items_end()
                                    .gap(px(1.0))
                                    .child(
                                        div()
                                            .font_family(SharedString::from(mono_font.to_string()))
                                            .text_size(px(10.5))
                                            .font_weight(FontWeight::BOLD)
                                            .text_color(colors.fg)
                                            .child(val_s),
                                    )
                                    .child(
                                        div()
                                            .font_family(SharedString::from(mono_font.to_string()))
                                            .text_size(px(9.0))
                                            .font_weight(FontWeight::BOLD)
                                            .text_color(pl_col)
                                            .child(pl_s),
                                    ),
                            )
                            .child(modal_mini_icon_btn(
                                SharedString::from(format!("pos-edit-{sym}")),
                                "✎",
                                false,
                                colors,
                                cx.listener(move |this, _, _, cx| {
                                    this.modal_state.pos_editing = Some(sym_edit.clone());
                                    this.modal_state.pos_symbol = sym_edit.clone();
                                    this.modal_state.pos_qty = qty_edit.clone();
                                    this.modal_state.pos_avg = avg_edit.clone();
                                    this.modal_state.focused_field = Some(ModalField::PosQty);
                                    cx.notify();
                                }),
                            ))
                            .child(modal_mini_icon_btn(
                                SharedString::from(format!("pos-del-{sym}")),
                                "✕",
                                true,
                                colors,
                                cx.listener(move |this, _, _, cx| {
                                    delete_position(this, &sym_del, cx);
                                }),
                            )),
                    ),
            );
        }
    }

    let editing = view.modal_state.pos_editing.is_some();

    div()
        .flex()
        .flex_col()
        .gap(px(8.0))
        .child(modal_section_title(
            if editing {
                if en { "Edit Position" } else { "Pozisyon Düzenle" }
            } else if en {
                "Add / Update Position"
            } else {
                "Pozisyon Ekle / Güncelle"
            },
            colors,
        ))
        .child(
            div()
                .flex()
                .items_center()
                .gap(px(5.0))
                .child(modal_input_box(
                    "inp-pos-sym",
                    ModalField::PosSymbol,
                    &view.modal_state.pos_symbol,
                    "AAPL",
                    view.modal_state.focused_field == Some(ModalField::PosSymbol),
                    Some(mono_font),
                    colors,
                    cx,
                ))
                .child(modal_input_box(
                    "inp-pos-qty",
                    ModalField::PosQty,
                    &view.modal_state.pos_qty,
                    if en { "Qty" } else { "Adet" },
                    view.modal_state.focused_field == Some(ModalField::PosQty),
                    Some(mono_font),
                    colors,
                    cx,
                ))
                .child(modal_input_box(
                    "inp-pos-avg",
                    ModalField::PosAvg,
                    &view.modal_state.pos_avg,
                    if en { "Avg cost" } else { "Maliyet" },
                    view.modal_state.focused_field == Some(ModalField::PosAvg),
                    Some(mono_font),
                    colors,
                    cx,
                ))
                .child(modal_primary_btn(
                    "btn-pos-save",
                    tr(lang, "Kaydet"),
                    colors,
                    cx.listener(|this, _, _, cx| {
                        submit_position_form(this, cx);
                    }),
                ))
                .when(editing, |d| {
                    d.child(modal_btn(
                        "btn-pos-cancel",
                        "✕",
                        colors,
                        cx.listener(|this, _, _, cx| {
                            this.modal_state.pos_editing = None;
                            this.modal_state.pos_symbol.clear();
                            this.modal_state.pos_qty.clear();
                            this.modal_state.pos_avg.clear();
                            cx.notify();
                        }),
                    ))
                }),
        )
        .child(rows)
        .into_any_element()
}

fn render_allocation_tab(
    view: &StockWidgetView,
    base_cur: &str,
    colors: &ThemeColors,
    ui_font: &str,
    mono_font: &str,
    lang: &str,
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let en = is_en(lang);
    let target_cur = if base_cur.is_empty() { "USD" } else { base_cur };
    let (items, total) = build_alloc_items(view, target_cur, colors);
    let mode = view.modal_state.alloc_mode;

    if items.is_empty() {
        return modal_empty_or_loading(
            if en {
                "Add positions with live quotes to visualize allocation."
            } else {
                "Dağılım grafiği için canlı verili pozisyon ekleyin."
            },
            colors,
        );
    }

    let chart_el = match mode {
        AllocChartMode::Bar => render_bar_canvas(items.clone(), *colors, ui_font.to_string(), mono_font.to_string()),
        AllocChartMode::Donut => render_donut_canvas(
            items.clone(),
            if view.privacy_mode {
                "••••".to_string()
            } else {
                fmt_money(total, target_cur)
            },
            *colors,
            ui_font.to_string(),
            mono_font.to_string(),
        ),
        AllocChartMode::Treemap => {
            render_treemap_canvas(items.clone(), *colors, ui_font.to_string(), mono_font.to_string())
        }
    };

    let mut legend = div().flex().flex_wrap().gap(px(6.0));
    for it in &items {
        legend = legend.child(
            div()
                .flex()
                .items_center()
                .gap(px(4.0))
                .px(px(6.0))
                .py(px(2.0))
                .rounded(px(5.0))
                .bg(colors.raised)
                .child(div().w(px(7.0)).h(px(7.0)).rounded(px(2.0)).bg(it.color))
                .child(
                    div()
                        .text_size(px(9.5))
                        .font_weight(FontWeight::BOLD)
                        .text_color(colors.fg)
                        .child(it.symbol.clone()),
                )
                .child(
                    div()
                        .font_family(SharedString::from(mono_font.to_string()))
                        .text_size(px(9.5))
                        .text_color(colors.muted)
                        .child(format!("{:.1}%", it.pct_weight)),
                ),
        );
    }

    div()
        .flex()
        .flex_col()
        .gap(px(8.0))
        .child(
            div()
                .flex()
                .items_center()
                .gap(px(4.0))
                .child(modal_chip(
                    "alloc-bar",
                    if en { "Bar" } else { "Çubuk" },
                    mode == AllocChartMode::Bar,
                    colors,
                    cx.listener(|this, _, _, cx| {
                        this.modal_state.alloc_mode = AllocChartMode::Bar;
                        cx.notify();
                    }),
                ))
                .child(modal_chip(
                    "alloc-donut",
                    "Donut",
                    mode == AllocChartMode::Donut,
                    colors,
                    cx.listener(|this, _, _, cx| {
                        this.modal_state.alloc_mode = AllocChartMode::Donut;
                        cx.notify();
                    }),
                ))
                .child(modal_chip(
                    "alloc-treemap",
                    "Treemap",
                    mode == AllocChartMode::Treemap,
                    colors,
                    cx.listener(|this, _, _, cx| {
                        this.modal_state.alloc_mode = AllocChartMode::Treemap;
                        cx.notify();
                    }),
                )),
        )
        .child(
            div()
                .w_full()
                .p(px(8.0))
                .rounded(px(8.0))
                .bg(colors.raised)
                .border_1()
                .border_color(colors.divider)
                .child(chart_el),
        )
        .child(legend)
        .into_any_element()
}

#[allow(clippy::too_many_arguments)]
fn paint_text(
    window: &mut Window,
    cx: &mut App,
    text: String,
    x: f32,
    y: f32,
    size_px: f32,
    color: Hsla,
    font_family: &str,
    bold: bool,
    align: TextAlign,
) {
    let label: SharedString = text.into();
    let font = Font {
        family: SharedString::from(font_family.to_string()),
        features: FontFeatures::default(),
        fallbacks: None,
        weight: if bold {
            FontWeight::BOLD
        } else {
            FontWeight::NORMAL
        },
        style: FontStyle::Normal,
    };
    let run = TextRun {
        len: label.len(),
        font,
        color,
        background_color: None,
        underline: None,
        strikethrough: None,
    };
    let shaped = window
        .text_system()
        .shape_line(label, px(size_px), &[run], None);
    let draw_x = match align {
        TextAlign::Center => x - f32::from(shaped.width) * 0.5,
        TextAlign::Right => x - f32::from(shaped.width),
        _ => x,
    };
    let _ = shaped.paint(
        point(px(draw_x), px(y)),
        px(size_px + 2.0),
        TextAlign::Left,
        None,
        window,
        cx,
    );
}

fn render_bar_canvas(
    items: Vec<AllocItem>,
    colors: ThemeColors,
    ui_font: String,
    mono_font: String,
) -> AnyElement {
    let rows = items.len().max(1);
    let h = (rows as f32 * 26.0 + 8.0).clamp(110.0, 260.0);
    canvas(
        move |_b, _w, _cx| items,
        move |bounds, items, window, cx| {
            let ox = f32::from(bounds.origin.x);
            let oy = f32::from(bounds.origin.y);
            let bw = f32::from(bounds.size.width).max(10.0);
            let label_w = 64.0_f32;
            let pct_w = 48.0_f32;
            let bar_max_w = (bw - label_w - pct_w - 12.0).max(20.0);
            let row_step = (f32::from(bounds.size.height) - 8.0) / items.len().max(1) as f32;
            let bar_h = (row_step - 8.0).clamp(10.0, 16.0);
            let max_pct = items
                .iter()
                .map(|i| i.pct_weight)
                .fold(1.0_f64, f64::max);

            for (i, it) in items.iter().enumerate() {
                let ry = oy + 4.0 + i as f32 * row_step;
                paint_text(
                    window,
                    cx,
                    it.symbol.clone(),
                    ox + 2.0,
                    ry + (bar_h - 10.0) * 0.5,
                    10.0,
                    colors.fg,
                    &ui_font,
                    true,
                    TextAlign::Left,
                );
                let bx = ox + label_w;
                // Track
                window.paint_quad(quad(
                    Bounds::new(point(px(bx), px(ry)), size(px(bar_max_w), px(bar_h))),
                    Corners::all(px(4.0)),
                    colors.track,
                    Edges::default(),
                    transparent_black(),
                    BorderStyle::Solid,
                ));
                // Fill
                let fw = ((it.pct_weight / max_pct) as f32 * bar_max_w).max(4.0);
                window.paint_quad(quad(
                    Bounds::new(point(px(bx), px(ry)), size(px(fw), px(bar_h))),
                    Corners::all(px(4.0)),
                    it.color,
                    Edges::default(),
                    transparent_black(),
                    BorderStyle::Solid,
                ));
                paint_text(
                    window,
                    cx,
                    format!("{:.1}%", it.pct_weight),
                    ox + bw - 2.0,
                    ry + (bar_h - 10.0) * 0.5,
                    9.5,
                    colors.muted,
                    &mono_font,
                    false,
                    TextAlign::Right,
                );
            }
        },
    )
    .w_full()
    .h(px(h))
    .into_any_element()
}

fn render_donut_canvas(
    items: Vec<AllocItem>,
    center_label: String,
    colors: ThemeColors,
    ui_font: String,
    mono_font: String,
) -> AnyElement {
    canvas(
        move |_b, _w, _cx| items,
        move |bounds, items, window, cx| {
            let ox = f32::from(bounds.origin.x);
            let oy = f32::from(bounds.origin.y);
            let bw = f32::from(bounds.size.width).max(40.0);
            let bh = f32::from(bounds.size.height).max(40.0);
            let cx_pt = ox + bw * 0.5;
            let cy_pt = oy + bh * 0.5;
            let outer_r = (bw.min(bh) * 0.45).max(30.0);
            let inner_r = outer_r * 0.58;
            let gap = 0.025_f32;
            let mut angle = -std::f32::consts::FRAC_PI_2;

            for it in &items {
                let sweep = (it.pct_weight as f32 / 100.0) * std::f32::consts::TAU;
                if sweep <= 0.01 {
                    continue;
                }
                let a0 = angle + gap * 0.5;
                let a1 = (angle + sweep - gap * 0.5).max(a0 + 0.005);
                let steps = ((a1 - a0) / 0.12).ceil().clamp(3.0, 48.0) as usize;
                let mut pb = PathBuilder::fill();
                for s in 0..=steps {
                    let t = a0 + (a1 - a0) * (s as f32 / steps as f32);
                    let pt = point(px(cx_pt + outer_r * t.cos()), px(cy_pt + outer_r * t.sin()));
                    if s == 0 {
                        pb.move_to(pt);
                    } else {
                        pb.line_to(pt);
                    }
                }
                for s in (0..=steps).rev() {
                    let t = a0 + (a1 - a0) * (s as f32 / steps as f32);
                    pb.line_to(point(px(cx_pt + inner_r * t.cos()), px(cy_pt + inner_r * t.sin())));
                }
                pb.close();
                if let Ok(path) = pb.build() {
                    window.paint_path(path, it.color);
                }
                angle += sweep;
            }

            paint_text(
                window,
                cx,
                "TOTAL".to_string(),
                cx_pt,
                cy_pt - 14.0,
                8.5,
                colors.dim,
                &ui_font,
                true,
                TextAlign::Center,
            );
            paint_text(
                window,
                cx,
                center_label.clone(),
                cx_pt,
                cy_pt - 2.0,
                11.0,
                colors.fg,
                &mono_font,
                true,
                TextAlign::Center,
            );
        },
    )
    .w_full()
    .h(px(210.0))
    .into_any_element()
}

fn render_treemap_canvas(
    items: Vec<AllocItem>,
    colors: ThemeColors,
    ui_font: String,
    mono_font: String,
) -> AnyElement {
    canvas(
        move |_b, _w, _cx| items,
        move |bounds, items, window, cx| {
            let ox = f32::from(bounds.origin.x);
            let oy = f32::from(bounds.origin.y);
            let bw = f32::from(bounds.size.width).max(20.0) as f64;
            let bh = f32::from(bounds.size.height).max(20.0) as f64;
            let weights: Vec<f64> = items.iter().map(|i| i.value_base).collect();
            let rects = squarified_treemap(&weights, 0.0, 0.0, bw, bh);
            let pad = 1.5_f32;

            for r in rects {
                let Some(it) = items.get(r.index) else {
                    continue;
                };
                let x = ox + r.x1 as f32 + pad;
                let y = oy + r.y1 as f32 + pad;
                let w = ((r.x2 - r.x1) as f32 - pad * 2.0).max(2.0);
                let h = ((r.y2 - r.y1) as f32 - pad * 2.0).max(2.0);

                // Finviz daily change tint intensity
                let intensity = (it.day_pct.abs() / 4.0).clamp(0.18, 0.92) as f32;
                let cell_bg = if it.day_pct > 0.01 {
                    with_alpha(colors.green, 0.25 + intensity * 0.55)
                } else if it.day_pct < -0.01 {
                    with_alpha(colors.red, 0.25 + intensity * 0.55)
                } else {
                    with_alpha(colors.track, 0.85)
                };
                let border = if it.day_pct >= 0.0 {
                    with_alpha(colors.green, 0.45)
                } else {
                    with_alpha(colors.red, 0.45)
                };

                window.paint_quad(quad(
                    Bounds::new(point(px(x), px(y)), size(px(w), px(h))),
                    Corners::all(px(5.0)),
                    cell_bg,
                    Edges::all(px(1.0)),
                    border,
                    BorderStyle::Solid,
                ));

                if w >= 42.0 && h >= 28.0 {
                    paint_text(
                        window,
                        cx,
                        it.symbol.clone(),
                        x + w * 0.5,
                        y + h * 0.5 - if h >= 44.0 { 11.0 } else { 5.0 },
                        if w >= 85.0 { 12.0 } else { 10.0 },
                        hsla(0.0, 0.0, 1.0, 0.96),
                        &ui_font,
                        true,
                        TextAlign::Center,
                    );
                    if h >= 44.0 {
                        paint_text(
                            window,
                            cx,
                            format!("{} · {:.0}%", fmt_pct(it.day_pct, 1, true), it.pct_weight),
                            x + w * 0.5,
                            y + h * 0.5 + 3.0,
                            9.0,
                            hsla(0.0, 0.0, 1.0, 0.86),
                            &mono_font,
                            false,
                            TextAlign::Center,
                        );
                    }
                }
            }
        },
    )
    .w_full()
    .h(px(210.0))
    .into_any_element()
}
