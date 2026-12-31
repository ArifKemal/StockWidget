//! Settings modal (language, refresh profile, Win32 behavior, autostart, backup JSON)
//! and Groups modal (assign/clear group tags & switch active group filter).

use chrono::Local;
use gpui_kit::prelude::FluentBuilder;
use gpui_kit::*;
use serde_json::{json, Map, Value};
use stock_widget_core::config::clean_symbols;
use stock_widget_core::{is_en, APP_NAME, APP_VERSION};
use stock_widget_win32::{apply_widget_style, is_autostart_enabled, open_url, set_autostart};

use crate::app::StockWidgetView;
use crate::modals::{
    modal_btn, modal_chip, modal_input_box, modal_mini_icon_btn, modal_section_title,
    modal_status_banner, modal_toggle_row, ModalField,
};
use crate::theme::ThemeColors;

pub fn toggle_autostart(view: &mut StockWidgetView, cx: &mut Context<StockWidgetView>) {
    let en = is_en(&view.lang());
    let next = !view.modal_state.autostart_enabled;
    let exe_path = std::env::current_exe()
        .map(|p| p.to_string_lossy().to_string())
        .unwrap_or_default();
    match set_autostart(APP_NAME, &exe_path, next) {
        Ok(_) => {
            view.modal_state.autostart_enabled = is_autostart_enabled(APP_NAME);
            view.modal_state.backup_status = Some((
                false,
                if next {
                    if en { "Windows autostart enabled." } else { "Windows başlangıcı açıldı." }
                } else if en {
                    "Windows autostart disabled."
                } else {
                    "Windows başlangıcı kapatıldı."
                }
                .to_string(),
            ));
        }
        Err(e) => {
            view.modal_state.backup_status = Some((true, format!("Autostart error: {e}")));
        }
    }
    cx.notify();
}

pub fn export_backup_json(view: &mut StockWidgetView, save_file: bool, cx: &mut Context<StockWidgetView>) {
    let en = is_en(&view.lang());
    let payload = view.engine.export_backup();
    let json_text = match serde_json::to_string_pretty(&payload) {
        Ok(t) => t,
        Err(e) => {
            view.modal_state.backup_status = Some((true, format!("JSON error: {e}")));
            cx.notify();
            return;
        }
    };
    cx.write_to_clipboard(ClipboardItem::new_string(json_text.clone()));
    if save_file {
        let fname = format!("backup-{}.json", Local::now().format("%Y-%m-%d"));
        let path = view.engine.data_dir.join(fname);
        match std::fs::write(&path, json_text) {
            Ok(_) => {
                view.modal_state.backup_status = Some((
                    false,
                    if en {
                        format!("Backup saved & copied: {}", path.display())
                    } else {
                        format!("Yedek kaydedildi ve kopyalandı: {}", path.display())
                    },
                ));
            }
            Err(e) => {
                view.modal_state.backup_status = Some((true, format!("Write error: {e}")));
            }
        }
    } else {
        view.modal_state.backup_status = Some((
            false,
            if en {
                "Backup JSON copied to clipboard."
            } else {
                "Yedek JSON panoya kopyalandı."
            }
            .to_string(),
        ));
    }
    cx.notify();
}

pub fn render_settings_modal(
    view: &StockWidgetView,
    colors: &ThemeColors,
    mono_font: &str,
    lang: &str,
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let en = is_en(lang);
    let profile = view.cfg_str("refresh_profile", "normal");
    let hide_taskbar = view.cfg_bool("hide_from_taskbar", true);

    div()
        .flex()
        .flex_col()
        .gap(px(9.0))
        // Language
        .child(
            div()
                .flex()
                .items_center()
                .justify_between()
                .child(modal_section_title(
                    if en { "Language" } else { "Dil" },
                    colors,
                ))
                .child(
                    div()
                        .flex()
                        .gap(px(5.0))
                        .child(modal_chip(
                            "set-lang-tr",
                            "Türkçe (TR)",
                            !en,
                            colors,
                            cx.listener(|this, _, _, cx| {
                                this.set_language("tr", cx);
                            }),
                        ))
                        .child(modal_chip(
                            "set-lang-en",
                            "English (EN)",
                            en,
                            colors,
                            cx.listener(|this, _, _, cx| {
                                this.set_language("en", cx);
                            }),
                        )),
                ),
        )
        // Refresh profile
        .child(
            div()
                .flex()
                .items_center()
                .justify_between()
                .child(modal_section_title(
                    if en { "Refresh Interval" } else { "Yenileme Sıklığı" },
                    colors,
                ))
                .child(
                    div()
                        .flex()
                        .gap(px(4.0))
                        .children(
                            [
                                ("aktif", if en { "Active 5m" } else { "Aktif 5dk" }),
                                ("normal", if en { "Normal 15m" } else { "Normal 15dk" }),
                                ("sakin", if en { "Calm 30m" } else { "Sakin 30dk" }),
                                ("auto", if en { "Auto" } else { "Oto" }),
                            ]
                            .iter()
                            .map(|&(k, lbl)| {
                                let active = profile == k
                                    || (k == "aktif" && profile == "active")
                                    || (k == "sakin" && profile == "calm");
                                modal_chip(
                                    SharedString::from(format!("set-ref-{k}")),
                                    lbl,
                                    active,
                                    colors,
                                    cx.listener(move |this, _, _, cx| {
                                        let mut p = Map::new();
                                        p.insert("refresh_profile".into(), json!(k));
                                        this.apply_config_patch(p);
                                        cx.notify();
                                    }),
                                )
                            }),
                        ),
                ),
        )
        .child(modal_section_title(
            if en { "Behavior & System" } else { "Davranış ve Sistem" },
            colors,
        ))
        .child(modal_toggle_row(
            "set-ext-hrs",
            if en { "Extended hours (pre/post market)" } else { "Uzatılmış saatler (piyasa öncesi/sonrası)" },
            None,
            view.cfg_bool("extended_hours", true),
            colors,
            cx.listener(|this, _, _, cx| {
                this.toggle_config_bool("extended_hours", true, cx);
            }),
        ))
        .child(modal_toggle_row(
            "set-topmost",
            if en { "Always on top" } else { "Her zaman üstte" },
            None,
            view.cfg_bool("always_on_top", true),
            colors,
            cx.listener(|this, _, _, cx| {
                this.toggle_always_on_top(cx);
            }),
        ))
        .child(modal_toggle_row(
            "set-taskbar",
            if en { "Hide from taskbar" } else { "Görev çubuğundan gizle" },
            None,
            hide_taskbar,
            colors,
            cx.listener(|this, _, _, cx| {
                let next = !this.cfg_bool("hide_from_taskbar", true);
                let mut p = Map::new();
                p.insert("hide_from_taskbar".into(), json!(next));
                this.apply_config_patch(p);
                if let Some(hwnd) = this.hwnd {
                    apply_widget_style(hwnd, this.cfg_bool("always_on_top", true), next);
                }
                cx.notify();
            }),
        ))
        .child(modal_toggle_row(
            "set-tray-close",
            if en { "Close button hides to tray" } else { "Kapatma tuşu tepsiye gizlesin" },
            None,
            view.cfg_bool("close_to_tray", true),
            colors,
            cx.listener(|this, _, _, cx| {
                this.toggle_config_bool("close_to_tray", true, cx);
            }),
        ))
        .child(modal_toggle_row(
            "set-autostart",
            if en { "Start with Windows" } else { "Windows ile başlat" },
            Some("HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run".to_string()),
            view.modal_state.autostart_enabled,
            colors,
            cx.listener(|this, _, _, cx| {
                toggle_autostart(this, cx);
            }),
        ))
        .child(modal_toggle_row(
            "set-pf-footer",
            if en { "Show portfolio footer bar" } else { "Portföy alt çubuğunu göster" },
            None,
            view.cfg_bool("show_portfolio_footer", true),
            colors,
            cx.listener(|this, _, _, cx| {
                this.toggle_config_bool("show_portfolio_footer", true, cx);
            }),
        ))
        .child(modal_toggle_row(
            "set-hide-amt",
            if en { "Mask portfolio totals by default" } else { "Portföy tutarlarını varsayılan gizle" },
            None,
            view.cfg_bool("hide_portfolio_amount", false),
            colors,
            cx.listener(|this, _, _, cx| {
                this.toggle_config_bool("hide_portfolio_amount", false, cx);
                this.privacy_mode = this.cfg_bool("hide_portfolio_amount", false);
                cx.notify();
            }),
        ))
        .child(modal_toggle_row(
            "set-auto-upd",
            if en { "Check for updates automatically" } else { "Güncellemeleri otomatik kontrol et" },
            None,
            view.cfg_bool("auto_check_updates", true),
            colors,
            cx.listener(|this, _, _, cx| {
                this.toggle_config_bool("auto_check_updates", true, cx);
            }),
        ))
        // Updates
        .child(modal_section_title(
            if en { "Updates" } else { "Güncellemeler" },
            colors,
        ))
        .child({
            let avail = view.available_update.clone();
            let checking = view.update_checking;
            let downloading = view.update_downloading;
            let status_txt = if downloading {
                if en { "Downloading & verifying…" } else { "İndiriliyor ve doğrulanıyor…" }.to_string()
            } else if checking {
                if en { "Checking…" } else { "Kontrol ediliyor…" }.to_string()
            } else if let Some(ref info) = avail {
                if en {
                    format!("v{APP_VERSION} → v{} ready", info.version)
                } else {
                    format!("v{APP_VERSION} → v{} hazır", info.version)
                }
            } else {
                format!("StockWidget v{APP_VERSION}")
            };
            div()
                .flex()
                .items_center()
                .justify_between()
                .gap(px(8.0))
                .px(px(10.0))
                .py(px(7.0))
                .rounded(px(8.0))
                .bg(colors.raised)
                .border_1()
                .border_color(colors.divider)
                .child(
                    div()
                        .flex_1()
                        .min_w_0()
                        .font_family(SharedString::from(mono_font.to_string()))
                        .text_size(px(9.5))
                        .text_color(if avail.is_some() { colors.green } else { colors.fg })
                        .truncate()
                        .child(status_txt),
                )
                .child(
                    div()
                        .flex()
                        .gap(px(5.0))
                        .child(modal_btn(
                            "set-upd-check",
                            if en { "Check now" } else { "Kontrol et" },
                            colors,
                            cx.listener(|this, _, _, cx| {
                                this.trigger_update_check(true, cx);
                            }),
                        ))
                        .when_some(avail, |el, info| {
                            let url = info.html_url.clone();
                            el.child(modal_btn(
                                "set-upd-notes",
                                if en { "Notes" } else { "Notlar" },
                                colors,
                                move |_, _, _| {
                                    let _ = open_url(&url);
                                },
                            ))
                            .child(
                                div()
                                    .id("set-upd-install")
                                    .px(px(10.0))
                                    .py(px(5.0))
                                    .rounded(px(6.0))
                                    .bg(colors.accent)
                                    .text_size(px(10.0))
                                    .font_weight(FontWeight::BOLD)
                                    .text_color(hsla(0.0, 0.0, 1.0, 1.0))
                                    .cursor_pointer()
                                    .hover(|s| s.bg(colors.accent_hover))
                                    .on_click(cx.listener(|this, _, _, cx| {
                                        this.trigger_install_update(cx);
                                    }))
                                    .child(if downloading {
                                        if en { "Updating…" } else { "Güncelleniyor…" }
                                    } else if en {
                                        "Update & Restart"
                                    } else {
                                        "Güncelle ve Yeniden Başlat"
                                    }),
                            )
                        }),
                )
        })
        .child(modal_status_banner(&view.update_status, colors))
        // Backup JSON
        .child(modal_section_title(
            if en { "Backup & Data" } else { "Yedekleme ve Veri" },
            colors,
        ))
        .child(
            div()
                .flex()
                .items_center()
                .justify_between()
                .gap(px(8.0))
                .px(px(10.0))
                .py(px(7.0))
                .rounded(px(8.0))
                .bg(colors.raised)
                .border_1()
                .border_color(colors.divider)
                .child(
                    div()
                        .flex_1()
                        .min_w_0()
                        .font_family(SharedString::from(mono_font.to_string()))
                        .text_size(px(9.0))
                        .text_color(colors.dim)
                        .truncate()
                        .child(view.engine.data_dir.to_string_lossy().to_string()),
                )
                .child(
                    div()
                        .flex()
                        .gap(px(5.0))
                        .child(modal_btn(
                            "set-bak-copy",
                            if en { "Copy JSON" } else { "JSON Kopyala" },
                            colors,
                            cx.listener(|this, _, _, cx| {
                                export_backup_json(this, false, cx);
                            }),
                        ))
                        .child(modal_btn(
                            "set-bak-save",
                            if en { "Save File" } else { "Dosyaya Kaydet" },
                            colors,
                            cx.listener(|this, _, _, cx| {
                                export_backup_json(this, true, cx);
                            }),
                        )),
                ),
        )
        .child(modal_status_banner(&view.modal_state.backup_status, colors))
        .into_any_element()
}

// --- Groups Modal ---

pub fn assign_symbol_group(
    view: &mut StockWidgetView,
    sym: &str,
    group_opt: Option<&str>,
    cx: &mut Context<StockWidgetView>,
) {
    let mut groups = view
        .cfg
        .get("symbol_groups")
        .and_then(Value::as_object)
        .cloned()
        .unwrap_or_default();
    match group_opt.map(str::trim).filter(|s| !s.is_empty()) {
        Some(g) => {
            let clean: String = g.chars().take(24).collect();
            groups.insert(sym.to_string(), json!(clean));
        }
        None => {
            groups.remove(sym);
        }
    }
    let mut p = Map::new();
    p.insert("symbol_groups".into(), Value::Object(groups));
    view.apply_config_patch(p);
    cx.notify();
}

pub fn render_groups_modal(
    view: &StockWidgetView,
    colors: &ThemeColors,
    lang: &str,
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let en = is_en(lang);
    let syms = clean_symbols(view.cfg.get("symbols"));
    let sym_groups = view.cfg.get("symbol_groups").and_then(Value::as_object);
    let tabs = view.group_tabs();

    let mut filter_chips = div().flex().flex_wrap().gap(px(5.0));
    if tabs.is_empty() {
        filter_chips = filter_chips.child(modal_chip(
            "grp-flt-all",
            if en { "All" } else { "Tümü" },
            view.active_group.is_empty(),
            colors,
            cx.listener(|this, _, window, cx| {
                this.set_active_group(String::new(), window, cx);
            }),
        ));
    } else {
        for (gid, lbl) in tabs {
            let active = view.active_group == gid;
            let gid_click = gid.clone();
            filter_chips = filter_chips.child(modal_chip(
                SharedString::from(format!("grp-flt-{gid}")),
                lbl,
                active,
                colors,
                cx.listener(move |this, _, window, cx| {
                    this.set_active_group(gid_click.clone(), window, cx);
                }),
            ));
        }
    }

    let target_name = view.modal_state.group_name_input.trim().to_string();
    let mut rows = div().flex().flex_col().gap(px(4.0));
    for sym in &syms {
        let cur_grp = sym_groups
            .and_then(|m| m.get(sym))
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(String::from);
        let sym_assign = sym.clone();
        let sym_clear = sym.clone();
        let assign_val = target_name.clone();

        rows = rows.child(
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
                        .child(
                            div()
                                .text_size(px(11.0))
                                .font_weight(FontWeight::BOLD)
                                .text_color(colors.fg)
                                .child(sym.clone()),
                        )
                        .when_some(cur_grp.clone(), |d, g| {
                            d.child(
                                div()
                                    .px(px(6.0))
                                    .py(px(1.0))
                                    .rounded(px(999.0))
                                    .bg(colors.track)
                                    .text_size(px(9.5))
                                    .text_color(colors.accent)
                                    .child(g),
                            )
                        }),
                )
                .child(
                    div()
                        .flex()
                        .items_center()
                        .gap(px(4.0))
                        .when(!target_name.is_empty(), |d| {
                            d.child(modal_btn(
                                SharedString::from(format!("grp-set-{sym}")),
                                format!("→ {target_name}"),
                                colors,
                                cx.listener(move |this, _, _, cx| {
                                    assign_symbol_group(this, &sym_assign, Some(&assign_val), cx);
                                }),
                            ))
                        })
                        .when(cur_grp.is_some(), |d| {
                            d.child(modal_mini_icon_btn(
                                SharedString::from(format!("grp-clr-{sym}")),
                                "✕",
                                true,
                                colors,
                                cx.listener(move |this, _, _, cx| {
                                    assign_symbol_group(this, &sym_clear, None, cx);
                                }),
                            ))
                        }),
                ),
        );
    }

    div()
        .flex()
        .flex_col()
        .gap(px(10.0))
        .child(modal_section_title(
            if en { "Active Group Filter" } else { "Aktif Grup Filtresi" },
            colors,
        ))
        .child(filter_chips)
        .child(modal_section_title(
            if en {
                "Assign Group Tag"
            } else {
                "Grup Etiketi Ata"
            },
            colors,
        ))
        .child(modal_input_box(
            "inp-group-name",
            ModalField::GroupName,
            &view.modal_state.group_name_input,
            if en {
                "Type group name (e.g. Tech, BIST, Crypto)…"
            } else {
                "Grup adı yazın (örn. Teknoloji, BIST, Kripto)…"
            },
            view.modal_state.focused_field == Some(ModalField::GroupName),
            None,
            colors,
            cx,
        ))
        .child(rows)
        .into_any_element()
}
