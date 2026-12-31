//! Entry point for the native GPU-accelerated StockWidget application.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod actions;
mod app;
mod card;
mod chart;
mod detail;
mod geometry;
mod menu;
mod modals;
mod sparkline;
mod theme;
mod workers;

use std::sync::Arc;

use gpui_kit::*;
use serde_json::Value;
use stock_widget_core::{tr, CoreEngine};
use stock_widget_win32::{
    GlobalHotkey, SingleInstanceGuard, SystemTray, TrayLabels,
};
use tokio::sync::mpsc;

use crate::app::{AppEvent, StockWidgetView};

fn main() {
    // Ensure only one StockWidget instance runs at a time
    let _instance_guard = match SingleInstanceGuard::acquire_default() {
        Some(g) => g,
        None => return,
    };

    // Start dedicated Tokio runtime for Yahoo/Nasdaq/RSS network I/O & timers
    let tokio_rt = tokio::runtime::Builder::new_multi_thread()
        .worker_threads(2)
        .enable_all()
        .build()
        .expect("failed to build Tokio runtime");
    let tokio_handle = tokio_rt.handle().clone();

    // Clean up any `.old` binary left over from a previous in-app self-update.
    stock_widget_win32::cleanup_old_update_binary();

    // Load real StockWidget config & snapshot (`%APPDATA%\StockWidget` or `SW_DATA_DIR`)
    let engine = Arc::new(CoreEngine::load_default());
    let cfg = engine.config();
    let lang = cfg
        .get("language")
        .and_then(Value::as_str)
        .unwrap_or("tr")
        .to_string();
    let card_w = cfg
        .get("card_width")
        .and_then(Value::as_f64)
        .unwrap_or(300.0)
        .clamp(240.0, 380.0) as f32;
    let always_on_top = cfg
        .get("always_on_top")
        .and_then(Value::as_bool)
        .unwrap_or(true);
    let initial_x = cfg.get("x").and_then(Value::as_f64).map(|v| v as f32);
    let initial_y = cfg.get("y").and_then(Value::as_f64).map(|v| v as f32);

    let (event_tx, event_rx) = mpsc::unbounded_channel::<AppEvent>();

    // Native Win32 system tray icon (runs on its own thread)
    let tray_tx = event_tx.clone();
    let tray_labels = TrayLabels {
        show_hide: tr(&lang, "Göster / Gizle"),
        refresh: tr(&lang, "Yenile"),
        always_on_top: tr(&lang, "Her zaman üstte"),
        quit: tr(&lang, "Çıkış"),
    };
    let tray = SystemTray::with_labels("StockWidget", tray_labels, always_on_top, move |ev| {
        let _ = tray_tx.send(AppEvent::Tray(ev));
    })
    .ok();

    // Global hotkey Ctrl+Alt+S (show/hide widget from anywhere)
    let hk_tx = event_tx.clone();
    let hotkey = GlobalHotkey::register_default(move || {
        let _ = hk_tx.send(AppEvent::HotkeyToggle);
    })
    .ok();

    let mut slot_rx = Some(event_rx);
    let mut slot_tray = tray;
    let mut slot_hotkey = hotkey;

    gpui_kit::application()
        .with_assets(gpui_kit::assets::Assets)
        .run(move |cx| {
            gpui_kit::init(cx);

            let origin = point(
                px(initial_x.unwrap_or(80.0)),
                px(initial_y.unwrap_or(80.0)),
            );
            let initial_size = size(px(card_w), px(360.0));
            let window_options = WindowOptions {
                window_bounds: Some(WindowBounds::Windowed(Bounds::new(origin, initial_size))),
                titlebar: None,
                window_decorations: Some(WindowDecorations::Client),
                window_background: WindowBackgroundAppearance::Transparent,
                kind: WindowKind::PopUp,
                is_movable: true,
                is_resizable: true,
                focus: true,
                show: true,
                app_id: Some("StockWidget".to_string()),
                ..Default::default()
            };

            let engine_win = Arc::clone(&engine);
            let handle_win = tokio_handle.clone();
            let tx_win = event_tx.clone();
            let rx_win = slot_rx.take().expect("event_rx already consumed");
            let tray_win = slot_tray.take();
            let hk_win = slot_hotkey.take();

            // Open window directly via `cx.open_window` (bypassing `gpui_base::Root`, which paints
            // an opaque light theme backdrop across the entire transparent window).
            cx.open_window(window_options, move |window, cx| {
                window.set_background_appearance(WindowBackgroundAppearance::Transparent);
                let focus_handle_view = cx.new(|cx| {
                    StockWidgetView::new(
                        engine_win,
                        handle_win,
                        tx_win,
                        rx_win,
                        None,
                        tray_win,
                        hk_win,
                        cx,
                    )
                });
                let fh = focus_handle_view.read(cx).focus_handle.clone();
                window.focus(&fh, cx);
                focus_handle_view
            })
            .detach_and_log_err(cx);
        });
}
