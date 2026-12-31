//! Floating GPUI context menu matching StockWidget's native right-click menu.

use gpui_kit::prelude::FluentBuilder;
use gpui_kit::*;
use stock_widget_core::format::NAMED_ROW_COLORS;
use stock_widget_core::tr;

use crate::app::{ContextMenuState, StockWidgetView};
use crate::modals::ActiveModal;
use crate::theme::{hex_to_hsla, theme_display_label, ThemeColors};

/// Renders the floating context menu at the requested `(x, y)` window coordinates.
pub fn render_context_menu(
    menu: &ContextMenuState,
    view: &StockWidgetView,
    colors: &ThemeColors,
    ui_font: &str,
    lang: &str,
    win_size: (f32, f32),
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let (win_w, win_h) = win_size;
    let menu_w = 216.0_f32;
    let clamped_x = menu.x.clamp(6.0, (win_w - menu_w - 6.0).max(6.0));
    let clamped_y = menu.y.clamp(6.0, (win_h - 460.0).max(6.0));
    let max_menu_h = (win_h - clamped_y - 8.0).max(180.0);

    let always_on_top = view.cfg_bool("always_on_top", true);
    let extended_hours = view.cfg_bool("extended_hours", true);
    let is_compact = view.cfg_str("density", "normal") == "compact";
    let show_macro = view.cfg_bool("macro_strip", false);
    let news_enabled = view.cfg_bool("news_enabled", true);
    let active_theme = view.cfg_str("theme", "gece");
    let theme_order = view.engine.theme_order();
    let privacy = view.privacy_mode;
    let row_sym = menu.symbol.clone();

    let sep = || {
        div()
            .h(px(1.0))
            .mx(px(6.0))
            .my(px(3.0))
            .bg(colors.divider)
    };

    let section = |label: String| {
        div()
            .px(px(9.0))
            .pt(px(4.0))
            .pb(px(2.0))
            .text_size(px(9.5))
            .font_weight(FontWeight::BOLD)
            .text_color(colors.dim)
            .child(label.to_uppercase())
    };

    let mut items_col = div()
        .id("ctx-menu-panel")
        .absolute()
        .left(px(clamped_x))
        .top(px(clamped_y))
        .w(px(menu_w))
        .max_h(px(max_menu_h))
        .overflow_y_scroll()
        .bg(colors.menu_bg)
        .border_1()
        .border_color(colors.entry_border)
        .rounded(px(10.0))
        .p(px(5.0))
        .flex()
        .flex_col()
        .gap(px(1.0))
        .shadow_lg()
        .font_family(SharedString::from(ui_font.to_string()))
        .on_mouse_down(MouseButton::Left, |_, _, cx| {
            cx.stop_propagation();
        })
        .on_mouse_down(MouseButton::Right, |_, _, cx| {
            cx.stop_propagation();
        });

    // Row-specific context menu matching Python StockWidget 1:1
    if let Some(sym) = row_sym {
        let s_alarm = sym.clone();
        let s_focus = sym.clone();
        let s_up = sym.clone();
        let s_down = sym.clone();
        let s_copy = sym.clone();
        let s_price = sym.clone();
        let s_fund = sym.clone();
        let s_sec = sym.clone();
        let s_yahoo = sym.clone();
        let s_rem = sym.clone();
        let is_focused = view.cfg_bool("focus_mode", false)
            && view.cfg_str("focus_symbol", "") == sym;
        let focus_lbl = if is_focused {
            tr(lang, "Odak modundan çık")
        } else {
            tr(lang, "Sadece bunu göster")
        };
        let cur_color = view
            .cfg
            .get("symbol_colors")
            .and_then(|v| v.as_object())
            .and_then(|m| m.get(&sym))
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_string();

        // Compact row color swatch strip (matches Python "Satır rengi ▶")
        let mut color_row = div()
            .px(px(9.0))
            .py(px(4.0))
            .flex()
            .items_center()
            .justify_between()
            .gap(px(4.0))
            .child(
                div()
                    .text_size(px(10.5))
                    .text_color(colors.muted)
                    .child(tr(lang, "Satır rengi")),
            );
        let mut swatches = div().flex().items_center().gap(px(4.0));
        for (cname, hex) in NAMED_ROW_COLORS.iter().take(7) {
            let s_col = sym.clone();
            let hex_s = (*hex).to_string();
            let selected = cur_color.eq_ignore_ascii_case(hex)
                || cur_color.eq_ignore_ascii_case(cname);
            let dot_col = hex_to_hsla(hex, colors.accent);
            swatches = swatches.child(
                div()
                    .id(SharedString::from(format!("ctx-rowcol-{cname}")))
                    .w(px(12.0))
                    .h(px(12.0))
                    .rounded(px(999.0))
                    .bg(dot_col)
                    .cursor_pointer()
                    .when(selected, |d| d.border_2().border_color(colors.fg))
                    .on_click(cx.listener(move |this, _, _, cx| {
                        this.close_context_menu(cx);
                        this.set_symbol_color(&s_col, Some(&hex_s), cx);
                    })),
            );
        }
        let s_reset = sym.clone();
        swatches = swatches.child(
            div()
                .id("ctx-rowcol-reset")
                .w(px(13.0))
                .h(px(13.0))
                .rounded(px(4.0))
                .bg(colors.raised)
                .flex()
                .items_center()
                .justify_center()
                .cursor_pointer()
                .text_size(px(9.0))
                .text_color(colors.muted)
                .hover(|s| s.bg(colors.menu_active).text_color(colors.fg))
                .on_click(cx.listener(move |this, _, _, cx| {
                    this.close_context_menu(cx);
                    this.set_symbol_color(&s_reset, None, cx);
                }))
                .child("×"),
        );
        color_row = color_row.child(swatches);

        items_col = items_col
            .child(menu_row(
                "ctx-sym-alarm",
                format!("{sym} · {}", tr(lang, "Alarm kur…")),
                None,
                false,
                colors,
                cx.listener(move |this, _, window, cx| {
                    this.close_context_menu(cx);
                    this.open_modal(
                        ActiveModal::Alarms {
                            symbol: Some(s_alarm.clone()),
                        },
                        window,
                        cx,
                    );
                }),
            ))
            .child(menu_row(
                "ctx-focus-sym",
                focus_lbl,
                None,
                false,
                colors,
                cx.listener(move |this, _, window, cx| {
                    this.close_context_menu(cx);
                    this.toggle_focus_symbol(&s_focus, window, cx);
                }),
            ))
            .child(color_row)
            .child(menu_row(
                "ctx-sym-group",
                tr(lang, "Etiket/grup…"),
                None,
                false,
                colors,
                cx.listener(|this, _, window, cx| {
                    this.close_context_menu(cx);
                    this.open_modal(ActiveModal::Groups, window, cx);
                }),
            ))
            .child(sep())
            .child(menu_row(
                "ctx-move-up",
                tr(lang, "Yukarı taşı"),
                None,
                false,
                colors,
                cx.listener(move |this, _, _, cx| {
                    this.close_context_menu(cx);
                    this.move_symbol_delta(&s_up, -1, cx);
                }),
            ))
            .child(menu_row(
                "ctx-move-down",
                tr(lang, "Aşağı taşı"),
                None,
                false,
                colors,
                cx.listener(move |this, _, _, cx| {
                    this.close_context_menu(cx);
                    this.move_symbol_delta(&s_down, 1, cx);
                }),
            ))
            .child(sep())
            .child(menu_row(
                "ctx-copy-sym",
                tr(lang, "Sembolü kopyala"),
                None,
                false,
                colors,
                cx.listener(move |this, _, _, cx| {
                    this.close_context_menu(cx);
                    cx.write_to_clipboard(ClipboardItem::new_string(s_copy.clone()));
                    this.show_toast(format!("{s_copy} ✓"), cx);
                }),
            ))
            .child(menu_row(
                "ctx-copy-price",
                tr(lang, "Fiyatı kopyala"),
                None,
                false,
                colors,
                cx.listener(move |this, _, _, cx| {
                    this.close_context_menu(cx);
                    this.copy_symbol_price(&s_price, cx);
                }),
            ))
            .child(menu_row(
                "ctx-sym-fund",
                tr(lang, "Temel veriler…"),
                None,
                false,
                colors,
                cx.listener(move |this, _, window, cx| {
                    this.close_context_menu(cx);
                    this.open_modal(
                        ActiveModal::Fundamentals {
                            symbol: s_fund.clone(),
                        },
                        window,
                        cx,
                    );
                }),
            ))
            .child(menu_row(
                "ctx-sym-sec",
                tr(lang, "SEC Röntgen…"),
                None,
                false,
                colors,
                cx.listener(move |this, _, window, cx| {
                    this.close_context_menu(cx);
                    this.open_modal(
                        ActiveModal::SecXray {
                            symbol: s_sec.clone(),
                        },
                        window,
                        cx,
                    );
                }),
            ))
            .child(menu_row(
                "ctx-open-yahoo",
                tr(lang, "Yahoo Finance'te aç"),
                None,
                false,
                colors,
                cx.listener(move |this, _, _, cx| {
                    this.close_context_menu(cx);
                    let url = format!("https://finance.yahoo.com/quote/{s_yahoo}");
                    let _ = stock_widget_win32::open_url(&url);
                }),
            ))
            .child(sep())
            .child(menu_row(
                "ctx-row-settings",
                tr(lang, "Ayarlar…"),
                None,
                false,
                colors,
                cx.listener(|this, _, window, cx| {
                    this.close_context_menu(cx);
                    this.open_modal(ActiveModal::Settings, window, cx);
                }),
            ))
            .child(menu_row(
                "ctx-row-symbols",
                tr(lang, "Semboller…"),
                None,
                false,
                colors,
                cx.listener(|this, _, window, cx| {
                    this.close_context_menu(cx);
                    this.open_modal(ActiveModal::Symbols, window, cx);
                }),
            ))
            .child(menu_row(
                "ctx-row-portfolio",
                tr(lang, "Portföy…"),
                None,
                false,
                colors,
                cx.listener(|this, _, window, cx| {
                    this.close_context_menu(cx);
                    this.open_modal(ActiveModal::Portfolio, window, cx);
                }),
            ))
            .child(menu_row(
                "ctx-row-allocation",
                tr(lang, "Portföy dağılımı…"),
                None,
                false,
                colors,
                cx.listener(|this, _, window, cx| {
                    this.close_context_menu(cx);
                    this.open_portfolio_allocation(window, cx);
                }),
            ))
            .child(menu_row(
                "ctx-row-groups",
                format!("{}…", tr(lang, "Gruplar")),
                None,
                false,
                colors,
                cx.listener(|this, _, window, cx| {
                    this.close_context_menu(cx);
                    this.open_modal(ActiveModal::Groups, window, cx);
                }),
            ))
            .child(sep())
            .child(menu_row(
                "ctx-remove-sym",
                tr(lang, "Listeden çıkar"),
                None,
                true,
                colors,
                cx.listener(move |this, _, window, cx| {
                    this.close_context_menu(cx);
                    this.remove_symbol(&s_rem, window, cx);
                }),
            ));

        return div()
            .id("ctx-menu-backdrop")
            .absolute()
            .top_0()
            .left_0()
            .right_0()
            .bottom_0()
            .on_mouse_down(
                MouseButton::Left,
                cx.listener(|this, _, _, cx| {
                    this.close_context_menu(cx);
                }),
            )
            .on_mouse_down(
                MouseButton::Right,
                cx.listener(|this, _, _, cx| {
                    this.close_context_menu(cx);
                }),
            )
            .child(items_col)
            .into_any_element();
    }

    // Core actions & quick toggles
    items_col = items_col
        .child(menu_row(
            "ctx-refresh",
            tr(lang, "Yenile"),
            Some("F5".to_string()),
            false,
            colors,
            cx.listener(|this, _, _, cx| {
                this.close_context_menu(cx);
                this.trigger_refresh(true, cx);
            }),
        ))
        .child(menu_row(
            "ctx-topmost",
            tr(lang, "Her zaman üstte"),
            Some(check_mark(always_on_top)),
            false,
            colors,
            cx.listener(|this, _, _, cx| {
                this.close_context_menu(cx);
                this.toggle_always_on_top(cx);
            }),
        ))
        .child(menu_row(
            "ctx-privacy",
            tr(lang, "Gizlilik modu"),
            Some(check_mark(privacy)),
            false,
            colors,
            cx.listener(|this, _, _, cx| {
                this.close_context_menu(cx);
                this.toggle_privacy(cx);
            }),
        ))
        .child(menu_row(
            "ctx-ext",
            tr(lang, "Uzatılmış saatler"),
            Some(check_mark(extended_hours)),
            false,
            colors,
            cx.listener(|this, _, _, cx| {
                this.close_context_menu(cx);
                this.toggle_config_bool("extended_hours", true, cx);
            }),
        ))
        .child(menu_row(
            "ctx-density",
            tr(lang, "Kompakt görünüm"),
            Some(check_mark(is_compact)),
            false,
            colors,
            cx.listener(|this, _, window, cx| {
                this.close_context_menu(cx);
                this.toggle_density(window, cx);
            }),
        ))
        .child(menu_row(
            "ctx-macro",
            tr(lang, "Makro şeridi"),
            Some(check_mark(show_macro)),
            false,
            colors,
            cx.listener(|this, _, window, cx| {
                this.close_context_menu(cx);
                this.toggle_macro_strip(window, cx);
            }),
        ))
        .child(menu_row(
            "ctx-news",
            tr(lang, "Haberleri göster"),
            Some(check_mark(news_enabled)),
            false,
            colors,
            cx.listener(|this, _, window, cx| {
                this.close_context_menu(cx);
                this.toggle_news_enabled(window, cx);
            }),
        ))
        .child(sep())
        .child(section(tr(lang, "Tema")));

    // Compact 3-column grid of all 9 built-in themes
    let mut theme_grid = div().flex().flex_wrap().gap(px(3.0)).px(px(6.0)).py(px(3.0));
    for tkey in theme_order.iter().take(9) {
        let key_owned = tkey.clone();
        let active = active_theme == *tkey;
        let lbl = theme_display_label(tkey, lang);
        theme_grid = theme_grid.child(
            div()
                .id(SharedString::from(format!("ctx-theme-{tkey}")))
                .px(px(6.0))
                .py(px(3.0))
                .rounded(px(5.0))
                .text_size(px(10.0))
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
                        colors.menu_active
                    })
                    .text_color(if active {
                        hsla(0.0, 0.0, 1.0, 1.0)
                    } else {
                        colors.fg
                    })
                })
                .on_click(cx.listener(move |this, _, _, cx| {
                    this.close_context_menu(cx);
                    this.set_theme(&key_owned, cx);
                }))
                .child(lbl),
        );
    }
    items_col = items_col.child(theme_grid);

    // Language switch TR / EN
    items_col = items_col.child(sep()).child(
        div()
            .flex()
            .items_center()
            .justify_between()
            .px(px(9.0))
            .py(px(3.0))
            .child(
                div()
                    .text_size(px(11.0))
                    .text_color(colors.fg)
                    .child(tr(lang, "Dil")),
            )
            .child(
                div()
                    .flex()
                    .gap(px(4.0))
                    .child(lang_chip("TR", !stock_widget_core::is_en(lang), colors, cx.listener(
                        |this, _, _, cx| {
                            this.close_context_menu(cx);
                            this.set_language("tr", cx);
                        },
                    )))
                    .child(lang_chip("EN", stock_widget_core::is_en(lang), colors, cx.listener(
                        |this, _, _, cx| {
                            this.close_context_menu(cx);
                            this.set_language("en", cx);
                        },
                    ))),
            ),
    );

    // Modal launchers
    items_col = items_col
        .child(sep())
        .child(menu_row(
            "ctx-m-palette",
            if stock_widget_core::is_en(lang) {
                "Command Palette…".to_string()
            } else {
                "Komut Paleti…".to_string()
            },
            Some("Ctrl+K".to_string()),
            false,
            colors,
            cx.listener(|this, _, window, cx| {
                this.close_context_menu(cx);
                this.open_modal(ActiveModal::CommandPalette, window, cx);
            }),
        ))
        .child(menu_row(
            "ctx-m-symbols",
            tr(lang, "Sembol ekle / çıkar…"),
            None,
            false,
            colors,
            cx.listener(|this, _, window, cx| {
                this.close_context_menu(cx);
                this.open_modal(ActiveModal::Symbols, window, cx);
            }),
        ))
        .child(menu_row(
            "ctx-m-portfolio",
            tr(lang, "Portföy…"),
            None,
            false,
            colors,
            cx.listener(|this, _, window, cx| {
                this.close_context_menu(cx);
                this.open_modal(ActiveModal::Portfolio, window, cx);
            }),
        ))
        .child(menu_row(
            "ctx-m-allocation",
            tr(lang, "Portföy dağılımı…"),
            None,
            false,
            colors,
            cx.listener(|this, _, window, cx| {
                this.close_context_menu(cx);
                this.open_portfolio_allocation(window, cx);
            }),
        ))
        .child(menu_row(
            "ctx-m-alarms",
            tr(lang, "Alarmlar…"),
            None,
            false,
            colors,
            cx.listener(|this, _, window, cx| {
                this.close_context_menu(cx);
                this.open_modal(ActiveModal::Alarms { symbol: None }, window, cx);
            }),
        ))
        .child(menu_row(
            "ctx-m-groups",
            format!("{}…", tr(lang, "Gruplar")),
            None,
            false,
            colors,
            cx.listener(|this, _, window, cx| {
                this.close_context_menu(cx);
                this.open_modal(ActiveModal::Groups, window, cx);
            }),
        ))
        .child(menu_row(
            "ctx-m-corr",
            format!("{}…", tr(lang, "Korelasyon")),
            None,
            false,
            colors,
            cx.listener(|this, _, window, cx| {
                this.close_context_menu(cx);
                this.open_modal(ActiveModal::Correlation, window, cx);
            }),
        ))
        .child(menu_row(
            "ctx-m-cat",
            format!("{}…", tr(lang, "Katalizörler")),
            None,
            false,
            colors,
            cx.listener(|this, _, window, cx| {
                this.close_context_menu(cx);
                this.open_modal(ActiveModal::Catalysts, window, cx);
            }),
        ))
        .child(menu_row(
            "ctx-m-settings",
            tr(lang, "Ayarlar…"),
            None,
            false,
            colors,
            cx.listener(|this, _, window, cx| {
                this.close_context_menu(cx);
                this.open_modal(ActiveModal::Settings, window, cx);
            }),
        ))
        .child(menu_row(
            "ctx-m-studio",
            format!("{}…", tr(lang, "Tema Stüdyosu")),
            None,
            false,
            colors,
            cx.listener(|this, _, window, cx| {
                this.close_context_menu(cx);
                this.open_modal(ActiveModal::Studio, window, cx);
            }),
        ))
        .child(menu_row(
            "ctx-m-shortcuts",
            if stock_widget_core::is_en(lang) {
                "Shortcuts…".to_string()
            } else {
                "Kısayollar…".to_string()
            },
            Some("F1".to_string()),
            false,
            colors,
            cx.listener(|this, _, window, cx| {
                this.close_context_menu(cx);
                this.open_modal(ActiveModal::Shortcuts, window, cx);
            }),
        ))
        .child(sep())
        .child(menu_row(
            "ctx-hide",
            tr(lang, "Gizle"),
            None,
            false,
            colors,
            cx.listener(|this, _, _, cx| {
                this.close_context_menu(cx);
                this.hide_to_tray();
            }),
        ))
        .child(menu_row(
            "ctx-quit",
            tr(lang, "Çıkış"),
            None,
            true,
            colors,
            cx.listener(|this, _, _, cx| {
                this.close_context_menu(cx);
                this.quit_app(cx);
            }),
        ));

    // Transparent full-window dismiss layer behind popup
    div()
        .id("ctx-menu-backdrop")
        .absolute()
        .top_0()
        .left_0()
        .right_0()
        .bottom_0()
        .on_mouse_down(
            MouseButton::Left,
            cx.listener(|this, _, _, cx| {
                this.close_context_menu(cx);
            }),
        )
        .on_mouse_down(
            MouseButton::Right,
            cx.listener(|this, _, _, cx| {
                this.close_context_menu(cx);
            }),
        )
        .child(items_col)
        .into_any_element()
}

fn check_mark(on: bool) -> String {
    if on { "✓" } else { "" }.to_string()
}

fn menu_row(
    id: &'static str,
    label: String,
    right: Option<String>,
    danger: bool,
    colors: &ThemeColors,
    on_click: impl Fn(&ClickEvent, &mut Window, &mut App) + 'static,
) -> impl IntoElement {
    let fg = if danger { colors.red } else { colors.fg };
    let r_color = if right.as_deref() == Some("✓") {
        colors.accent
    } else {
        colors.dim
    };
    div()
        .id(id)
        .w_full()
        .px(px(9.0))
        .py(px(3.5))
        .rounded(px(5.0))
        .flex()
        .items_center()
        .justify_between()
        .gap(px(8.0))
        .cursor_pointer()
        .text_size(px(11.0))
        .text_color(fg)
        .hover(|s| s.bg(colors.menu_active))
        .on_click(on_click)
        .child(div().truncate().child(label))
        .when_some(right.filter(|s| !s.is_empty()), |el, r| {
            el.child(
                div()
                    .text_size(px(10.5))
                    .font_weight(FontWeight::BOLD)
                    .text_color(r_color)
                    .child(r),
            )
        })
}

fn lang_chip(
    label: &'static str,
    active: bool,
    colors: &ThemeColors,
    on_click: impl Fn(&ClickEvent, &mut Window, &mut App) + 'static,
) -> impl IntoElement {
    div()
        .id(SharedString::from(format!("ctx-lang-{label}")))
        .px(px(7.0))
        .py(px(2.0))
        .rounded(px(4.0))
        .text_size(px(10.0))
        .font_weight(FontWeight::BOLD)
        .cursor_pointer()
        .bg(if active { colors.accent } else { colors.raised })
        .text_color(if active {
            hsla(0.0, 0.0, 1.0, 1.0)
        } else {
            colors.muted
        })
        .on_click(on_click)
        .child(label)
}
