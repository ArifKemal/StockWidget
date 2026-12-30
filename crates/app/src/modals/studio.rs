//! Theme & Layout Studio modal: 9 built-in theme live-preview cards, Windows Wallpaper
//! palette extractor, custom theme save/apply, card width, density, badge style, toggles, opacity.

use std::sync::Arc;

use gpui_kit::prelude::FluentBuilder;
use gpui_kit::*;
use serde_json::{json, Map};
use stock_widget_core::{is_en, THEME_ORDER};
use stock_widget_win32::set_window_opacity;

use crate::app::{AppEvent, StockWidgetView};
use crate::modals::{
    modal_btn, modal_chip, modal_primary_btn, modal_section_title, modal_status_banner,
    modal_toggle_row, StudioTab,
};
use crate::theme::{hex_to_hsla, theme_display_label, ThemeColors};

pub fn trigger_wallpaper_extract(view: &mut StockWidgetView, cx: &mut Context<StockWidgetView>) {
    let en = is_en(&view.lang());
    view.modal_state.wallpaper_status = Some((
        false,
        if en {
            "Extracting palette from Windows wallpaper…"
        } else {
            "Windows duvar kağıdından palet çıkarılıyor…"
        }
        .to_string(),
    ));
    let engine = Arc::clone(&view.engine);
    let tx = view.event_tx.clone();
    view.tokio_handle.spawn(async move {
        let res = tokio::task::spawn_blocking(move || engine.extract_wallpaper_palette())
            .await
            .unwrap_or_else(|e| Err(format!("Task error: {e}")));
        let _ = tx.send(AppEvent::WallpaperExtracted(res));
    });
    cx.notify();
}

pub fn apply_extracted_wallpaper(view: &mut StockWidgetView, cx: &mut Context<StockWidgetView>) {
    let Some(ext) = view.modal_state.wallpaper_preview.clone() else {
        return;
    };
    let mut customs = view
        .cfg
        .get("custom_themes")
        .and_then(serde_json::Value::as_object)
        .cloned()
        .unwrap_or_default();
    customs.insert(
        "wallpaper".to_string(),
        json!({
            "label": if is_en(&view.lang()) { "Wallpaper" } else { "Duvar Kağıdı" },
            "palette": ext.palette,
        }),
    );
    let mut p = Map::new();
    p.insert("custom_themes".into(), serde_json::Value::Object(customs));
    p.insert("theme".into(), json!("custom:wallpaper"));
    view.apply_config_patch(p);
    view.modal_state.wallpaper_status = Some((
        false,
        if is_en(&view.lang()) {
            "Applied & saved wallpaper theme!"
        } else {
            "Duvar kağıdı teması uygulandı ve kaydedildi!"
        }
        .to_string(),
    ));
    cx.notify();
}

pub fn render_studio_modal(
    view: &StockWidgetView,
    colors: &ThemeColors,
    mono_font: &str,
    lang: &str,
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let en = is_en(lang);
    let tab = view.modal_state.studio_tab;

    let tabs = div()
        .flex()
        .gap(px(5.0))
        .child(modal_chip(
            "studio-tab-themes",
            if en { "Themes" } else { "Temalar" },
            tab == StudioTab::Themes,
            colors,
            cx.listener(|this, _, _, cx| {
                this.modal_state.studio_tab = StudioTab::Themes;
                cx.notify();
            }),
        ))
        .child(modal_chip(
            "studio-tab-layout",
            if en { "Layout" } else { "Düzen" },
            tab == StudioTab::Layout,
            colors,
            cx.listener(|this, _, _, cx| {
                this.modal_state.studio_tab = StudioTab::Layout;
                cx.notify();
            }),
        ));

    let body = match tab {
        StudioTab::Themes => render_themes_tab(view, colors, mono_font, lang, cx),
        StudioTab::Layout => render_layout_tab(view, colors, lang, cx),
    };

    div()
        .flex()
        .flex_col()
        .gap(px(10.0))
        .child(tabs)
        .child(body)
        .into_any_element()
}

fn render_themes_tab(
    view: &StockWidgetView,
    colors: &ThemeColors,
    mono_font: &str,
    lang: &str,
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let en = is_en(lang);
    let active_theme = view.cfg_str("theme", "gece");
    let pals = view.engine.palettes();

    let mut grid = div().flex().flex_wrap().gap(px(7.0));
    for tkey in THEME_ORDER {
        let Some(pal) = pals.get(*tkey) else {
            continue;
        };
        let active = active_theme == *tkey;
        let lbl = theme_display_label(tkey, lang);
        let key_owned = (*tkey).to_string();

        let p_card = hex_to_hsla(pal.get("card").map(String::as_str).unwrap_or("#14161b"), colors.card);
        let p_fg = hex_to_hsla(pal.get("fg").map(String::as_str).unwrap_or("#f2f3f5"), colors.fg);
        let p_acc = hex_to_hsla(pal.get("accent").map(String::as_str).unwrap_or("#4c8dff"), colors.accent);
        let p_grn = hex_to_hsla(pal.get("green").map(String::as_str).unwrap_or("#3ddc84"), colors.green);
        let p_red = hex_to_hsla(pal.get("red").map(String::as_str).unwrap_or("#ff5a5f"), colors.red);

        grid = grid.child(
            div()
                .id(SharedString::from(format!("studio-theme-{tkey}")))
                .w(px(154.0))
                .p(px(8.0))
                .rounded(px(9.0))
                .bg(p_card)
                .border_2()
                .border_color(if active { colors.accent } else { colors.entry_border })
                .flex()
                .flex_col()
                .gap(px(6.0))
                .cursor_pointer()
                .hover(|s| s.border_color(colors.accent))
                .on_click(cx.listener(move |this, _, _, cx| {
                    this.set_theme(&key_owned, cx);
                }))
                .child(
                    div()
                        .flex()
                        .items_center()
                        .justify_between()
                        .child(
                            div()
                                .text_size(px(11.0))
                                .font_weight(FontWeight::BOLD)
                                .text_color(p_fg)
                                .child(lbl),
                        )
                        .when(active, |d| {
                            d.child(div().text_size(px(10.0)).text_color(colors.accent).child("✓"))
                        }),
                )
                .child(
                    div()
                        .flex()
                        .gap(px(4.0))
                        .child(div().w(px(16.0)).h(px(10.0)).rounded(px(3.0)).bg(p_acc))
                        .child(div().w(px(16.0)).h(px(10.0)).rounded(px(3.0)).bg(p_grn))
                        .child(div().w(px(16.0)).h(px(10.0)).rounded(px(3.0)).bg(p_red))
                        .child(div().w(px(16.0)).h(px(10.0)).rounded(px(3.0)).bg(p_fg)),
                ),
        );
    }

    let wp_card = view.modal_state.wallpaper_preview.as_ref().map(|ext| {
        let swatch = |k: &str| {
            let hex = ext.palette.get(k).map(String::as_str).unwrap_or("#888888");
            div()
                .w(px(22.0))
                .h(px(16.0))
                .rounded(px(4.0))
                .bg(hex_to_hsla(hex, colors.accent))
                .border_1()
                .border_color(colors.entry_border)
        };
        div()
            .p(px(9.0))
            .rounded(px(8.0))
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
                    .gap(px(4.0))
                    .child(
                        div()
                            .flex()
                            .gap(px(4.0))
                            .child(swatch("card"))
                            .child(swatch("fg"))
                            .child(swatch("accent"))
                            .child(swatch("green"))
                            .child(swatch("red"))
                            .child(swatch("amber")),
                    )
                    .child(
                        div()
                            .font_family(SharedString::from(mono_font.to_string()))
                            .text_size(px(9.5))
                            .text_color(colors.muted)
                            .child(format!(
                                "WCAG {} ({:.1}:1)",
                                ext.wcag_level, ext.contrast_ratio
                            )),
                    ),
            )
            .child(modal_primary_btn(
                "studio-wp-apply",
                if en { "Apply & Save" } else { "Uygula & Kaydet" },
                colors,
                cx.listener(|this, _, _, cx| {
                    apply_extracted_wallpaper(this, cx);
                }),
            ))
    });

    div()
        .flex()
        .flex_col()
        .gap(px(10.0))
        .child(modal_section_title(
            if en { "Built-in Themes" } else { "Hazır Temalar" },
            colors,
        ))
        .child(grid)
        .child(modal_section_title(
            if en {
                "Windows Wallpaper Extraction"
            } else {
                "Windows Duvar Kağıdından Tema"
            },
            colors,
        ))
        .child(
            div()
                .flex()
                .items_center()
                .gap(px(8.0))
                .child(modal_btn(
                    "studio-wp-extract",
                    if en {
                        "Extract from Windows Wallpaper"
                    } else {
                        "Windows Duvar Kağıdından Çıkar"
                    },
                    colors,
                    cx.listener(|this, _, _, cx| {
                        trigger_wallpaper_extract(this, cx);
                    }),
                ))
                .when(pals.contains_key("custom:wallpaper"), |d| {
                    d.child(modal_chip(
                        "studio-wp-select",
                        if en { "Use Saved" } else { "Kayıtlıyı Kullan" },
                        active_theme == "custom:wallpaper",
                        colors,
                        cx.listener(|this, _, _, cx| {
                            this.set_theme("custom:wallpaper", cx);
                        }),
                    ))
                }),
        )
        .when_some(wp_card, |d, el| d.child(el))
        .child(modal_status_banner(&view.modal_state.wallpaper_status, colors))
        .into_any_element()
}

fn render_layout_tab(
    view: &StockWidgetView,
    colors: &ThemeColors,
    lang: &str,
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let en = is_en(lang);
    let card_w = view.card_width().round() as i32;
    let density = view.cfg_str("density", "normal");
    let badge = view.cfg_str("badge_style", "pill");
    let opacity_pct = (view
        .cfg
        .get("opacity")
        .and_then(serde_json::Value::as_f64)
        .unwrap_or(0.97)
        * 100.0)
        .round() as i32;

    div()
        .flex()
        .flex_col()
        .gap(px(9.0))
        // Card width
        .child(
            div()
                .flex()
                .items_center()
                .justify_between()
                .child(modal_section_title(
                    if en { "Card Width" } else { "Kart Genişliği" },
                    colors,
                ))
                .child(
                    div().flex().gap(px(4.0)).children([280, 300, 340, 380].iter().map(|&w| {
                        modal_chip(
                            SharedString::from(format!("layout-w-{w}")),
                            format!("{w}px"),
                            (card_w - w).abs() <= 10,
                            colors,
                            cx.listener(move |this, _, _, cx| {
                                let mut p = Map::new();
                                p.insert("card_width".into(), json!(w));
                                this.apply_config_patch(p);
                                cx.notify();
                            }),
                        )
                    })),
                ),
        )
        // Density
        .child(
            div()
                .flex()
                .items_center()
                .justify_between()
                .child(modal_section_title(
                    if en { "Density" } else { "Yoğunluk" },
                    colors,
                ))
                .child(
                    div()
                        .flex()
                        .gap(px(4.0))
                        .child(modal_chip(
                            "layout-den-norm",
                            "Normal",
                            density != "compact",
                            colors,
                            cx.listener(|this, _, _, cx| {
                                let mut p = Map::new();
                                p.insert("density".into(), json!("normal"));
                                this.apply_config_patch(p);
                                cx.notify();
                            }),
                        ))
                        .child(modal_chip(
                            "layout-den-cmp",
                            if en { "Compact" } else { "Kompakt" },
                            density == "compact",
                            colors,
                            cx.listener(|this, _, _, cx| {
                                let mut p = Map::new();
                                p.insert("density".into(), json!("compact"));
                                this.apply_config_patch(p);
                                cx.notify();
                            }),
                        )),
                ),
        )
        // Badge style
        .child(
            div()
                .flex()
                .items_center()
                .justify_between()
                .child(modal_section_title(
                    if en { "Badge Style" } else { "Rozet Stili" },
                    colors,
                ))
                .child(
                    div()
                        .flex()
                        .gap(px(4.0))
                        .children([("pill", "Pill"), ("square", "Square"), ("minimal", "Minimal")].iter().map(|&(k, lbl)| {
                            modal_chip(
                                SharedString::from(format!("layout-badge-{k}")),
                                lbl,
                                badge == k,
                                colors,
                                cx.listener(move |this, _, _, cx| {
                                    let mut p = Map::new();
                                    p.insert("badge_style".into(), json!(k));
                                    this.apply_config_patch(p);
                                    cx.notify();
                                }),
                            )
                        })),
                ),
        )
        // Opacity
        .child(
            div()
                .flex()
                .items_center()
                .justify_between()
                .child(modal_section_title(
                    if en { "Opacity" } else { "Şeffaflık" },
                    colors,
                ))
                .child(
                    div()
                        .flex()
                        .gap(px(4.0))
                        .children([75, 85, 92, 97, 100].iter().map(|&pct| {
                            modal_chip(
                                SharedString::from(format!("layout-op-{pct}")),
                                format!("{pct}%"),
                                (opacity_pct - pct).abs() <= 2,
                                colors,
                                cx.listener(move |this, _, _, cx| {
                                    let op = pct as f32 / 100.0;
                                    let mut p = Map::new();
                                    p.insert("opacity".into(), json!(op));
                                    this.apply_config_patch(p);
                                    if let Some(hwnd) = this.hwnd {
                                        set_window_opacity(hwnd, op);
                                    }
                                    cx.notify();
                                }),
                            )
                        })),
                ),
        )
        // Toggles
        .child(modal_section_title(
            if en { "Card Elements" } else { "Kart Öğeleri" },
            colors,
        ))
        .child(modal_toggle_row(
            "tog-stripe",
            if en { "Left color stripe" } else { "Sol renk şeridi" },
            None,
            view.cfg_bool("show_color_stripe", true),
            colors,
            cx.listener(|this, _, _, cx| {
                this.toggle_config_bool("show_color_stripe", true, cx);
            }),
        ))
        .child(modal_toggle_row(
            "tog-spark",
            if en { "Sparkline chart" } else { "Mini grafik (Sparkline)" },
            None,
            view.cfg_bool("show_sparkline", true),
            colors,
            cx.listener(|this, _, _, cx| {
                this.toggle_config_bool("show_sparkline", true, cx);
            }),
        ))
        .child(modal_toggle_row(
            "tog-spark-vol",
            if en { "Sparkline volume bars" } else { "Mini grafik hacim çubukları" },
            None,
            view.cfg_bool("show_spark_volume", true),
            colors,
            cx.listener(|this, _, _, cx| {
                this.toggle_config_bool("show_spark_volume", true, cx);
            }),
        ))
        .child(modal_toggle_row(
            "tog-company",
            if en { "Company name" } else { "Şirket adı" },
            None,
            view.cfg_bool("show_company_name", true),
            colors,
            cx.listener(|this, _, _, cx| {
                this.toggle_config_bool("show_company_name", true, cx);
            }),
        ))
        .child(modal_toggle_row(
            "tog-row-pl",
            if en { "Row P/L %" } else { "Satır içi K/Z %" },
            None,
            view.cfg_bool("show_row_pl", true),
            colors,
            cx.listener(|this, _, _, cx| {
                this.toggle_config_bool("show_row_pl", true, cx);
            }),
        ))
        .child(modal_toggle_row(
            "tog-macro",
            if en { "Macro strip (SPY/QQQ/VIX/USDTRY)" } else { "Makro şeridi (SPY/QQQ/VIX/USDTRY)" },
            None,
            view.cfg_bool("macro_strip", false),
            colors,
            cx.listener(|this, _, _, cx| {
                this.toggle_config_bool("macro_strip", false, cx);
            }),
        ))
        .child(modal_toggle_row(
            "tog-news",
            if en { "News panel" } else { "Haber paneli" },
            None,
            view.cfg_bool("news_enabled", true),
            colors,
            cx.listener(|this, _, _, cx| {
                this.toggle_config_bool("news_enabled", true, cx);
            }),
        ))
        .child(modal_toggle_row(
            "tog-large",
            if en { "Large text (accessibility)" } else { "Büyük yazı (erişilebilirlik)" },
            None,
            view.cfg_bool("accessibility_large", false),
            colors,
            cx.listener(|this, _, _, cx| {
                this.toggle_config_bool("accessibility_large", false, cx);
            }),
        ))
        .into_any_element()
}
