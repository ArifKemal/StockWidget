//! Command Palette (`Ctrl+K`) with fuzzy filtering and Keyboard Shortcuts modal (`F1`).

use gpui_kit::prelude::FluentBuilder;
use gpui_kit::*;
use stock_widget_core::config::clean_symbols;
use stock_widget_core::{is_en, THEME_ORDER};

use crate::app::StockWidgetView;
use crate::modals::{modal_input_box, modal_section_title, ActiveModal, ModalField};
use crate::theme::{theme_display_label, with_alpha, ThemeColors};

#[derive(Debug, Clone)]
pub enum PaletteAction {
    OpenDetail(String),
    PreviewSymbol(String),
    OpenModal(ActiveModal),
    SetTheme(String),
    Refresh,
    TogglePrivacy,
    ToggleCompact,
    ToggleMacro,
    ToggleExtended,
    ToggleNews,
}

#[derive(Debug, Clone)]
pub struct PaletteItem {
    pub id: String,
    pub label: String,
    pub category: String,
    pub shortcut: Option<&'static str>,
    pub action: PaletteAction,
}

/// Simple case-insensitive subsequence + prefix fuzzy scorer (`None` = no match).
pub fn fuzzy_match_score(query: &str, candidate: &str) -> Option<i32> {
    let q = query.trim().to_lowercase();
    if q.is_empty() {
        return Some(0);
    }
    let c = candidate.to_lowercase();
    if c == q {
        return Some(1000);
    }
    if c.starts_with(&q) {
        return Some(500 - c.len() as i32);
    }
    if let Some(pos) = c.find(&q) {
        return Some(300 - pos as i32 - (c.len() as i32 / 4));
    }
    let mut qi = q.chars().peekable();
    let mut score = 0_i32;
    let mut prev_matched = false;
    for ch in c.chars() {
        if qi.peek() == Some(&ch) {
            qi.next();
            score += if prev_matched { 15 } else { 8 };
            prev_matched = true;
        } else {
            prev_matched = false;
            score -= 1;
        }
    }
    if qi.peek().is_none() {
        Some(score)
    } else {
        None
    }
}

pub fn filtered_palette_items(
    view: &StockWidgetView,
    query: &str,
    lang: &str,
) -> Vec<PaletteItem> {
    let en = is_en(lang);
    let mut all: Vec<PaletteItem> = Vec::new();

    // Quick actions
    all.push(PaletteItem {
        id: "act-refresh".into(),
        label: if en { "Refresh quotes" } else { "Fiyatları yenile" }.into(),
        category: if en { "Action" } else { "Eylem" }.into(),
        shortcut: Some("F5"),
        action: PaletteAction::Refresh,
    });
    all.push(PaletteItem {
        id: "act-privacy".into(),
        label: if en { "Toggle privacy mode" } else { "Gizlilik modunu aç/kapat" }.into(),
        category: if en { "Action" } else { "Eylem" }.into(),
        shortcut: Some("Ctrl+H"),
        action: PaletteAction::TogglePrivacy,
    });
    all.push(PaletteItem {
        id: "act-compact".into(),
        label: if en { "Toggle compact density" } else { "Kompakt görünümü aç/kapat" }.into(),
        category: if en { "Action" } else { "Eylem" }.into(),
        shortcut: None,
        action: PaletteAction::ToggleCompact,
    });
    all.push(PaletteItem {
        id: "act-macro".into(),
        label: if en { "Toggle macro strip" } else { "Makro şeridini aç/kapat" }.into(),
        category: if en { "Action" } else { "Eylem" }.into(),
        shortcut: None,
        action: PaletteAction::ToggleMacro,
    });
    all.push(PaletteItem {
        id: "act-ext".into(),
        label: if en { "Toggle extended hours" } else { "Uzatılmış saatleri aç/kapat" }.into(),
        category: if en { "Action" } else { "Eylem" }.into(),
        shortcut: None,
        action: PaletteAction::ToggleExtended,
    });
    all.push(PaletteItem {
        id: "act-news".into(),
        label: if en { "Toggle news panel" } else { "Haber panelini aç/kapat" }.into(),
        category: if en { "Action" } else { "Eylem" }.into(),
        shortcut: None,
        action: PaletteAction::ToggleNews,
    });

    // Modals
    for (id, label, modal, sc) in [
        ("m-symbols", if en { "Manage symbols" } else { "Sembol ekle / çıkar" }, ActiveModal::Symbols, None),
        ("m-portfolio", if en { "Portfolio & allocation" } else { "Portföy ve dağılım" }, ActiveModal::Portfolio, None),
        ("m-alarms", if en { "Alarms & history" } else { "Alarmlar ve geçmiş" }, ActiveModal::Alarms { symbol: None }, None),
        ("m-corr", if en { "Correlation matrix" } else { "Korelasyon matrisi" }, ActiveModal::Correlation, None),
        ("m-cat", if en { "Upcoming catalysts" } else { "Katalizör takvimi" }, ActiveModal::Catalysts, None),
        ("m-studio", if en { "Theme & Layout Studio" } else { "Tema & Düzen Stüdyosu" }, ActiveModal::Studio, None),
        ("m-groups", if en { "Groups & tags" } else { "Gruplar ve etiketler" }, ActiveModal::Groups, None),
        ("m-settings", if en { "Settings" } else { "Ayarlar" }, ActiveModal::Settings, None),
        ("m-shortcuts", if en { "Keyboard shortcuts" } else { "Klavye kısayolları" }, ActiveModal::Shortcuts, Some("F1")),
    ] {
        all.push(PaletteItem {
            id: id.into(),
            label: label.into(),
            category: if en { "View" } else { "Ekran" }.into(),
            shortcut: sc,
            action: PaletteAction::OpenModal(modal),
        });
    }

    // Symbol jump items
    for sym in clean_symbols(view.cfg.get("symbols")) {
        let name = view
            .quotes
            .get(&sym)
            .map(|q| q.name.as_str())
            .unwrap_or("");
        let lbl = if name.is_empty() {
            sym.clone()
        } else {
            format!("{sym} · {name}")
        };
        all.push(PaletteItem {
            id: format!("sym-{sym}"),
            label: lbl,
            category: if en { "Symbol" } else { "Sembol" }.into(),
            shortcut: None,
            action: PaletteAction::OpenDetail(sym),
        });
    }

    // Theme switches
    for tkey in THEME_ORDER {
        all.push(PaletteItem {
            id: format!("theme-{tkey}"),
            label: format!(
                "{}: {}",
                if en { "Theme" } else { "Tema" },
                theme_display_label(tkey, lang)
            ),
            category: if en { "Theme" } else { "Tema" }.into(),
            shortcut: None,
            action: PaletteAction::SetTheme((*tkey).to_string()),
        });
    }

    let mut scored: Vec<(i32, PaletteItem)> = all
        .into_iter()
        .filter_map(|it| {
            let haystack = format!("{} {}", it.label, it.category);
            fuzzy_match_score(query, &haystack).map(|s| (s, it))
        })
        .collect();
    if !query.trim().is_empty() {
        scored.sort_by_key(|a| std::cmp::Reverse(a.0));
    }
    let mut results: Vec<PaletteItem> = scored.into_iter().map(|(_, it)| it).take(29).collect();

    // Dynamic "Quick Overview" option for any ticker not yet in the watchlist
    let q_trim = query.trim();
    if !q_trim.is_empty() && q_trim.len() <= 24 {
        let already_in_list = clean_symbols(view.cfg.get("symbols"))
            .iter()
            .any(|s| s.eq_ignore_ascii_case(q_trim));
        if !already_in_list {
            let preview_item = PaletteItem {
                id: format!("preview-{q_trim}"),
                label: if en {
                    format!("Quick overview: {} (inspect without adding)", q_trim.to_uppercase())
                } else {
                    format!("Hızlı önizleme: {} (takibe almadan incele)", q_trim.to_uppercase())
                },
                category: if en { "Preview" } else { "Önizleme" }.into(),
                shortcut: Some("Enter"),
                action: PaletteAction::PreviewSymbol(q_trim.to_string()),
            };
            results.push(preview_item);
        }
    }
    results
}

pub fn execute_palette_action(
    action: PaletteAction,
    view: &mut StockWidgetView,
    window: &mut Window,
    cx: &mut Context<StockWidgetView>,
) {
    match action {
        PaletteAction::OpenDetail(sym) => {
            view.close_modal(window, cx);
            view.open_detail(sym, window, cx);
        }
        PaletteAction::PreviewSymbol(raw) => {
            view.close_modal(window, cx);
            view.open_quick_preview(raw, window, cx);
        }
        PaletteAction::OpenModal(modal) => {
            view.open_modal(modal, window, cx);
        }
        PaletteAction::SetTheme(key) => {
            view.set_theme(&key, cx);
            view.close_modal(window, cx);
        }
        PaletteAction::Refresh => {
            view.close_modal(window, cx);
            view.trigger_refresh(true, cx);
        }
        PaletteAction::TogglePrivacy => {
            view.toggle_privacy(cx);
            view.close_modal(window, cx);
        }
        PaletteAction::ToggleCompact => {
            view.close_modal(window, cx);
            view.toggle_density(window, cx);
        }
        PaletteAction::ToggleMacro => {
            view.close_modal(window, cx);
            view.toggle_macro_strip(window, cx);
        }
        PaletteAction::ToggleExtended => {
            view.toggle_config_bool("extended_hours", true, cx);
            view.close_modal(window, cx);
        }
        PaletteAction::ToggleNews => {
            view.close_modal(window, cx);
            view.toggle_news_enabled(window, cx);
        }
    }
}

pub fn render_command_palette(
    view: &StockWidgetView,
    colors: &ThemeColors,
    mono_font: &str,
    lang: &str,
    cx: &mut Context<StockWidgetView>,
) -> AnyElement {
    let en = is_en(lang);
    let items = filtered_palette_items(view, &view.modal_state.palette_query, lang);
    let sel = view
        .modal_state
        .palette_index
        .min(items.len().saturating_sub(1));

    let mut list = div().flex().flex_col().gap(px(3.0));
    if items.is_empty() {
        list = list.child(
            div()
                .py(px(24.0))
                .flex()
                .justify_center()
                .text_size(px(11.0))
                .text_color(colors.muted)
                .child(if en { "No matching commands." } else { "Eşleşen komut yok." }),
        );
    } else {
        for (i, it) in items.into_iter().enumerate() {
            let active = i == sel;
            let action = it.action.clone();
            list = list.child(
                div()
                    .id(SharedString::from(format!("pal-{}", it.id)))
                    .px(px(10.0))
                    .py(px(6.0))
                    .rounded(px(7.0))
                    .bg(if active {
                        with_alpha(colors.accent, 0.22)
                    } else {
                        colors.raised
                    })
                    .border_1()
                    .border_color(if active {
                        colors.accent
                    } else {
                        colors.divider
                    })
                    .flex()
                    .items_center()
                    .justify_between()
                    .gap(px(8.0))
                    .cursor_pointer()
                    .hover(|s| s.bg(colors.hover))
                    .on_click(cx.listener(move |this, _, window, cx| {
                        execute_palette_action(action.clone(), this, window, cx);
                    }))
                    .child(
                        div()
                            .flex()
                            .items_center()
                            .gap(px(8.0))
                            .min_w_0()
                            .child(
                                div()
                                    .px(px(5.0))
                                    .py(px(1.0))
                                    .rounded(px(4.0))
                                    .bg(colors.track)
                                    .text_size(px(8.5))
                                    .font_weight(FontWeight::BOLD)
                                    .text_color(colors.muted)
                                    .child(it.category),
                            )
                            .child(
                                div()
                                    .text_size(px(10.5))
                                    .text_color(colors.fg)
                                    .truncate()
                                    .child(it.label),
                            ),
                    )
                    .when_some(it.shortcut, |d, sc| {
                        d.child(
                            div()
                                .font_family(SharedString::from(mono_font.to_string()))
                                .text_size(px(9.0))
                                .text_color(colors.dim)
                                .child(sc),
                        )
                    }),
            );
        }
    }

    div()
        .flex()
        .flex_col()
        .gap(px(9.0))
        .child(modal_input_box(
            "inp-palette-query",
            ModalField::PaletteQuery,
            &view.modal_state.palette_query,
            if en {
                "Type to search symbols, modals, themes, actions…"
            } else {
                "Sembol, ekran, tema veya eylem ara…"
            },
            view.modal_state.focused_field == Some(ModalField::PaletteQuery),
            None,
            colors,
            cx,
        ))
        .child(list)
        .into_any_element()
}

pub fn render_shortcuts_modal(
    colors: &ThemeColors,
    mono_font: &str,
    lang: &str,
) -> AnyElement {
    let en = is_en(lang);
    let rows: &[(&str, &str)] = if en {
        &[
            ("Ctrl+K", "Open Command Palette"),
            ("Ctrl+F", "Toggle quick symbol filter"),
            ("F5 / Ctrl+R", "Force refresh all quotes"),
            ("Ctrl+H", "Toggle privacy mode (mask amounts)"),
            ("F1", "Show keyboard shortcuts"),
            ("↑ / ↓", "Navigate watchlist rows / palette"),
            ("Enter", "Open selected symbol / submit modal form"),
            ("Tab / Shift+Tab", "Cycle focused input field inside modal"),
            ("Ctrl+V", "Paste clipboard into focused modal field"),
            ("Shift+Drag", "Measure range % on detail chart"),
            ("Esc", "Layered close (menu → modal → search → detail)"),
            ("Ctrl+Alt+S", "Global show/hide hotkey"),
        ]
    } else {
        &[
            ("Ctrl+K", "Komut Paletini aç"),
            ("Ctrl+F", "Hızlı sembol filtresini aç/kapat"),
            ("F5 / Ctrl+R", "Tüm fiyatları zorla yenile"),
            ("Ctrl+H", "Gizlilik modunu aç/kapat (tutarları maskele)"),
            ("F1", "Klavye kısayollarını göster"),
            ("↑ / ↓", "Takip listesi satırlarında / palette gezin"),
            ("Enter", "Seçili sembolü aç / modal formunu gönder"),
            ("Tab / Shift+Tab", "Modal içindeki giriş alanları arası geç"),
            ("Ctrl+V", "Panoyu odaklanan alana yapıştır"),
            ("Shift+Sürükle", "Detay grafikte aralık % ölçümü"),
            ("Esc", "Kademeli kapat (menü → modal → arama → detay)"),
            ("Ctrl+Alt+S", "Genel göster/gizle kısayolu"),
        ]
    };

    let mut list = div().flex().flex_col().gap(px(5.0));
    for &(key, desc) in rows {
        list = list.child(
            div()
                .px(px(10.0))
                .py(px(6.0))
                .rounded(px(7.0))
                .bg(colors.raised)
                .border_1()
                .border_color(colors.divider)
                .flex()
                .items_center()
                .justify_between()
                .gap(px(10.0))
                .child(
                    div()
                        .text_size(px(10.5))
                        .text_color(colors.fg)
                        .child(desc),
                )
                .child(
                    div()
                        .px(px(7.0))
                        .py(px(2.0))
                        .rounded(px(5.0))
                        .bg(colors.track)
                        .font_family(SharedString::from(mono_font.to_string()))
                        .text_size(px(9.5))
                        .font_weight(FontWeight::BOLD)
                        .text_color(colors.accent)
                        .child(key),
                ),
        );
    }

    div()
        .flex()
        .flex_col()
        .gap(px(9.0))
        .child(modal_section_title(
            if en { "Navigation & Tools" } else { "Gezinme ve Araçlar" },
            colors,
        ))
        .child(list)
        .into_any_element()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[core::prelude::v1::test]
    fn fuzzy_matcher_ranks_exact_and_prefix_above_subsequence() {
        let exact = fuzzy_match_score("aapl", "AAPL").unwrap();
        let prefix = fuzzy_match_score("aa", "AAPL").unwrap();
        let sub = fuzzy_match_score("al", "AAPL").unwrap();
        assert!(exact > prefix);
        assert!(prefix > sub);
        assert!(fuzzy_match_score("zzz", "AAPL").is_none());
        assert_eq!(fuzzy_match_score("", "Anything"), Some(0));
    }
}
