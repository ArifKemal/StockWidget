//! Keyboard navigation, quick-search / quick-preview inline input,
//! and shortcut routing for `StockWidgetView`.

use gpui_kit::*;

use crate::app::StockWidgetView;
use crate::modals::{handle_modal_key_down, ActiveModal};

impl StockWidgetView {
    pub(crate) fn on_key_down(
        &mut self,
        ev: &KeyDownEvent,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        let key = ev.keystroke.key.as_str();
        let ctrl = ev.keystroke.modifiers.control;
        let alt = ev.keystroke.modifiers.alt;

        // Global shortcuts
        if ctrl && key.eq_ignore_ascii_case("k") {
            if matches!(self.active_modal, Some(ActiveModal::CommandPalette)) {
                self.close_modal(window, cx);
            } else {
                self.open_modal(ActiveModal::CommandPalette, window, cx);
            }
            return;
        }
        if key.eq_ignore_ascii_case("f1") {
            if matches!(self.active_modal, Some(ActiveModal::Shortcuts)) {
                self.close_modal(window, cx);
            } else {
                self.open_modal(ActiveModal::Shortcuts, window, cx);
            }
            return;
        }
        if ctrl && key.eq_ignore_ascii_case("f") {
            if self.active_modal.is_some() {
                self.close_modal(window, cx);
            }
            self.toggle_quick_search(window, cx);
            return;
        }
        // Quick `/` shortcut opens inline search when no modal/search is active
        if !ctrl
            && !alt
            && self.active_modal.is_none()
            && !self.search_open
            && ev.keystroke.key_char.as_deref() == Some("/")
        {
            self.toggle_quick_search(window, cx);
            return;
        }
        if key.eq_ignore_ascii_case("f5") || (ctrl && key.eq_ignore_ascii_case("r")) {
            self.trigger_refresh(true, cx);
            return;
        }
        if ctrl && key.eq_ignore_ascii_case("h") {
            self.toggle_privacy(cx);
            return;
        }

        // Escape layered dismiss: menu -> modal -> search -> detail -> clear selection
        if key.eq_ignore_ascii_case("escape") {
            if self.context_menu.is_some() {
                self.close_context_menu(cx);
            } else if self.active_modal.is_some() {
                self.close_modal(window, cx);
            } else if self.search_open {
                self.close_quick_search(window, cx);
            } else if self.detail_open {
                self.close_detail(window, cx);
            } else if self.kbd_index.is_some() || self.selected_symbol.is_some() {
                self.kbd_index = None;
                self.selected_symbol = None;
                cx.notify();
            }
            return;
        }

        // Route all other key events into active modal (text inputs, Tab, Enter, Ctrl+V, Palette nav)
        if let Some(modal) = self.active_modal.clone() {
            let _ = handle_modal_key_down(self, &modal, ev, window, cx);
            return;
        }

        // Arrow navigation & Enter
        let visible = self.visible_symbols();
        if key.eq_ignore_ascii_case("down") && !visible.is_empty() {
            let next = match self.kbd_index {
                Some(i) => (i + 1).min(visible.len() - 1),
                None => 0,
            };
            self.kbd_index = Some(next);
            cx.notify();
            return;
        }
        if key.eq_ignore_ascii_case("up") && !visible.is_empty() {
            let prev = match self.kbd_index {
                Some(i) => i.saturating_sub(1),
                None => visible.len() - 1,
            };
            self.kbd_index = Some(prev);
            cx.notify();
            return;
        }
        if key.eq_ignore_ascii_case("enter") {
            if let Some(idx) = self.kbd_index {
                if let Some(sym) = visible.get(idx).cloned() {
                    if self.search_open {
                        self.close_quick_search(window, cx);
                    }
                    self.open_detail(sym, window, cx);
                    return;
                }
            } else if self.search_open {
                let q = self.search_query.trim().to_string();
                if let Some(sym) = visible.first().cloned() {
                    self.close_quick_search(window, cx);
                    self.open_detail(sym, window, cx);
                    return;
                } else if !q.is_empty() {
                    self.open_quick_preview(q, window, cx);
                    return;
                }
            }
        }

        // Quick Search inline text capture
        if self.search_open && !ctrl && !alt {
            if key.eq_ignore_ascii_case("backspace") {
                self.search_query.pop();
                self.kbd_index = None;
                cx.notify();
            } else if let Some(ch) = ev.keystroke.key_char.as_deref() {
                if !ch.is_empty() && ch.chars().all(|c| !c.is_control()) {
                    self.search_query.push_str(ch);
                    self.kbd_index = None;
                    cx.notify();
                }
            }
        }
    }

    pub fn toggle_quick_search(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        if self.search_open {
            self.close_quick_search(window, cx);
        } else {
            self.search_open = true;
            self.search_query.clear();
            self.kbd_index = None;
            self.focus_handle.focus(window, cx);
            self.sync_window_geometry(window);
            cx.notify();
        }
    }

    pub fn close_quick_search(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        if self.search_open || !self.search_query.is_empty() {
            self.search_open = false;
            self.search_query.clear();
            self.kbd_index = None;
            self.focus_handle.focus(window, cx);
            self.sync_window_geometry(window);
            cx.notify();
        }
    }
}
