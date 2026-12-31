//! StockWidget native Windows integration built on Microsoft's `windows` (`windows-rs`) crate.

pub mod hotkey;
pub mod system;
pub mod tray;
pub mod window;

pub use hotkey::{GlobalHotkey, DEFAULT_HOTKEY_MODIFIERS, DEFAULT_HOTKEY_VK};
pub use system::{
    apply_self_update_and_restart, cleanup_old_update_binary, is_autostart_enabled, open_url,
    set_autostart, SingleInstanceGuard, DEFAULT_MUTEX_NAME,
};
pub use tray::{SystemTray, TrayEvent, TrayLabels};
pub use window::{
    apply_widget_style, begin_window_drag, bring_to_front, get_dpi_scale, get_monitor_work_area,
    get_window_rect, is_window_visible, set_always_on_top, set_window_bounds, set_window_opacity,
    show_window, NativeHwnd, WinRect,
};
