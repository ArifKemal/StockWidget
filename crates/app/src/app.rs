//! Root GPUI entity (`StockWidgetView`), app state, async bridge, keyboard nav,
//! and Win32 window geometry management.

use std::cell::RefCell;
use std::collections::HashMap;
use std::rc::Rc;
use std::sync::Arc;
use std::time::{Duration, Instant};

use gpui_kit::*;
use serde_json::{json, Map, Value};
use stock_widget_core::chart_math::CorrelationResult;
use stock_widget_core::config::{clean_symbols, now_epoch, Config};
use stock_widget_core::format::{display_change_pct, display_price, fmt_money};
use stock_widget_core::{
    tr, CatalystItem, CoreEngine, ExtractedTheme, FundamentalsData, MarketSummary, NewsItem,
    PortfolioSummary, Quote, ReleaseInfo, ResolveResult, SeriesData, APP_VERSION, APP_NAME,
};
use stock_widget_win32::{
    apply_widget_style, begin_window_drag, bring_to_front, get_dpi_scale, get_monitor_work_area,
    get_window_rect, is_autostart_enabled, is_window_visible, set_always_on_top, set_window_bounds,
    set_window_opacity, show_window, GlobalHotkey, NativeHwnd, SystemTray, TrayEvent, WinRect,
};
use tokio::sync::mpsc;

use crate::card::render_card;
use crate::chart::ChartInteractionState;
use crate::detail::render_detail_panel;
use crate::menu::render_context_menu;
use crate::modals::{
    analytics, handle_modal_key_down, render_modal_overlay, ActiveModal, ModalField, ModalState,
    PortfolioTab, MODAL_MIN_H, MODAL_MIN_W,
};
use crate::theme::{ThemeColors, FONT_MONO_DEFAULT, FONT_UI_DEFAULT};

pub const DETAIL_WIDTH: f32 = 300.0;
pub const NEWS_WIDTH: f32 = 340.0;
pub const PANEL_GAP: f32 = 8.0;

/// Active floating right-click context menu state.
#[derive(Debug, Clone)]
pub struct ContextMenuState {
    pub x: f32,
    pub y: f32,
    pub symbol: Option<String>,
}

/// Asynchronous events routed from Tokio tasks, Win32 tray/hotkey threads, and timers into GPUI.
#[derive(Debug)]
pub enum AppEvent {
    QuotesRefreshed {
        quotes: HashMap<String, Quote>,
        alarms_triggered: usize,
        ts: f64,
    },
    RefreshFailed(String),
    MacroRefreshed(HashMap<String, Quote>),
    FxRefreshed(HashMap<String, f64>),
    SeriesLoaded {
        symbol: String,
        tf: String,
        result: Result<SeriesData, String>,
    },
    NewsLoaded {
        symbol: String,
        result: Result<Vec<NewsItem>, String>,
    },
    CorrelationsLoaded(CorrelationResult),
    SymbolResolved {
        raw: String,
        result: Box<ResolveResult>,
    },
    PreviewLoaded {
        raw: String,
        result: Result<Box<Quote>, String>,
    },
    FundamentalsLoaded {
        symbol: String,
        result: Result<FundamentalsData, String>,
    },
    SecXrayLoaded {
        symbol: String,
        result: Value,
    },
    CatalystsLoaded(Vec<CatalystItem>),
    WallpaperExtracted(Result<ExtractedTheme, String>),
    ToastTick,
    #[allow(dead_code)]
    AnalystTargetLoaded {
        symbol: String,
        target: Option<f64>,
    },
    MarketTick,
    UpdateCheckFinished {
        manual: bool,
        result: Result<Option<ReleaseInfo>, String>,
    },
    UpdateDownloadFinished {
        result: Result<std::path::PathBuf, String>,
    },
    Tray(TrayEvent),
    HotkeyToggle,
}

/// Computed screen-space window placement & detail side.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct WindowLayoutPlan {
    pub x: i32,
    pub y: i32,
    pub width: i32,
    pub height: i32,
    pub detail_left: bool,
}

/// Pure geometry helper computing anchored window bounds and left/right auto-flip.
///
/// Keeps the main card anchored at its current screen X position when opening or
/// closing the detail/news panel, flipping the detail panel to the left of the
/// card if there is insufficient horizontal space on the right.
pub fn compute_window_layout(
    cur_win: WinRect,
    work_area: Option<WinRect>,
    card_w_px: i32,
    extra_w_px: i32,
    desired_h_px: i32,
    currently_detail_left: bool,
) -> WindowLayoutPlan {
    let card_x = if currently_detail_left && cur_win.width > card_w_px + 2 {
        cur_win.right() - card_w_px
    } else {
        cur_win.x
    };
    let card_y = cur_win.y;

    let mut detail_left = false;
    if extra_w_px > 0 {
        if let Some(wa) = work_area {
            let space_right = wa.right() - (card_x + card_w_px);
            let space_left = card_x - wa.x;
            if space_right < extra_w_px && (space_left >= extra_w_px || space_left > space_right) {
                detail_left = true;
            }
        }
    }

    let total_w = card_w_px + extra_w_px;
    let mut x = if detail_left {
        card_x - extra_w_px
    } else {
        card_x
    };
    let mut y = card_y;

    if let Some(wa) = work_area {
        if x + total_w > wa.right() {
            x = (wa.right() - total_w).max(wa.x);
        }
        if x < wa.x {
            x = wa.x;
        }
        if y + desired_h_px > wa.bottom() {
            y = (wa.bottom() - desired_h_px).max(wa.y);
        }
        if y < wa.y {
            y = wa.y;
        }
    }

    WindowLayoutPlan {
        x,
        y,
        width: total_w.max(120),
        height: desired_h_px.max(120),
        detail_left,
    }
}

/// Pure geometry helper computing centered, work-area-clamped modal window bounds.
pub fn compute_modal_window_plan(
    cur_win: WinRect,
    work_area: Option<WinRect>,
    modal_w_px: i32,
    modal_h_px: i32,
) -> WindowLayoutPlan {
    let w = modal_w_px.max(cur_win.width).max(320);
    let h = modal_h_px.max(cur_win.height).max(320);
    let mut x = cur_win.x + (cur_win.width - w) / 2;
    let mut y = cur_win.y + (cur_win.height - h) / 2;

    if let Some(wa) = work_area {
        let clamped_w = w.min(wa.width.max(320));
        let clamped_h = h.min(wa.height.max(320));
        x = cur_win.x + (cur_win.width - clamped_w) / 2;
        y = cur_win.y + (cur_win.height - clamped_h) / 2;
        if x + clamped_w > wa.right() {
            x = wa.right() - clamped_w;
        }
        if x < wa.x {
            x = wa.x;
        }
        if y + clamped_h > wa.bottom() {
            y = wa.bottom() - clamped_h;
        }
        if y < wa.y {
            y = wa.y;
        }
        return WindowLayoutPlan {
            x,
            y,
            width: clamped_w,
            height: clamped_h,
            detail_left: false,
        };
    }

    WindowLayoutPlan {
        x,
        y,
        width: w,
        height: h,
        detail_left: false,
    }
}

pub type ChartBoundsCell = Rc<RefCell<((f32, f32), (f32, f32))>>;

/// Root GPUI view entity owning StockWidget state and coordinating rendering + async work.
pub struct StockWidgetView {
    pub engine: Arc<CoreEngine>,
    pub tokio_handle: tokio::runtime::Handle,
    pub event_tx: mpsc::UnboundedSender<AppEvent>,
    pub focus_handle: FocusHandle,
    pub hwnd: Option<NativeHwnd>,

    // Live domain state snapshots
    pub cfg: Config,
    pub quotes: HashMap<String, Quote>,
    pub macro_quotes: HashMap<String, Quote>,
    pub fx_rates: HashMap<String, f64>,
    pub market_summary: MarketSummary,
    pub portfolio_summary: PortfolioSummary,
    pub colors: ThemeColors,
    pub last_updated_ts: Option<f64>,

    // UI state
    pub selected_symbol: Option<String>,
    pub detail_open: bool,
    pub detail_side_left: bool,
    pub detail_tf: String,
    pub candle_mode: bool,
    pub show_vwap: bool,
    pub show_rsi: bool,
    pub show_macd: bool,
    pub news_collapsed: bool,
    pub search_open: bool,
    pub search_query: String,
    pub active_group: String,
    pub kbd_index: Option<usize>,
    pub context_menu: Option<ContextMenuState>,
    pub active_modal: Option<ActiveModal>,
    pub modal_state: ModalState,
    pub pre_modal_rect: Option<WinRect>,
    pub undo_removed_symbol: Option<(String, usize, Instant)>,
    pub privacy_mode: bool,
    pub refreshing: bool,
    pub loading_series: bool,
    pub loading_news: bool,
    pub preview_loading: Option<String>,
    pub needs_geometry_sync: bool,
    pub toast: Option<(String, Instant)>,

    // In-app auto-updater state
    pub available_update: Option<ReleaseInfo>,
    pub update_dismissed: bool,
    pub update_checking: bool,
    pub update_downloading: bool,
    pub update_status: Option<(bool, String)>,

    // Detail caches
    pub series_cache: HashMap<String, SeriesData>,
    pub news_cache: HashMap<String, Vec<NewsItem>>,
    pub correlations: Option<CorrelationResult>,
    pub analyst_target: HashMap<String, f64>,

    // Chart interaction
    pub chart_interaction: ChartInteractionState,
    pub chart_bounds_cell: ChartBoundsCell,

    // Win32 handles kept alive for the lifetime of the view
    pub tray: Option<SystemTray>,
    #[allow(dead_code)]
    pub hotkey: Option<GlobalHotkey>,
}

impl StockWidgetView {
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        engine: Arc<CoreEngine>,
        tokio_handle: tokio::runtime::Handle,
        event_tx: mpsc::UnboundedSender<AppEvent>,
        event_rx: mpsc::UnboundedReceiver<AppEvent>,
        hwnd: Option<NativeHwnd>,
        tray: Option<SystemTray>,
        hotkey: Option<GlobalHotkey>,
        cx: &mut Context<Self>,
    ) -> Self {
        let cfg = engine.config();
        let quotes = engine.quotes();
        let macro_quotes = engine.macro_quotes();
        let fx_rates = engine.fx_rates();
        let market_summary = engine.market_summary();
        let portfolio_summary = engine.portfolio_summary();
        let colors = ThemeColors::from_palette(&engine.active_palette());
        let last_updated_ts = engine.last_snapshot_ts();
        let show_vwap = cfg.get("chart_vwap").and_then(Value::as_bool).unwrap_or(false);
        let show_rsi = cfg.get("chart_osc_rsi").and_then(Value::as_bool).unwrap_or(false);
        let show_macd = cfg.get("chart_osc_macd").and_then(Value::as_bool).unwrap_or(false);
        let privacy_mode = cfg
            .get("hide_portfolio_amount")
            .and_then(Value::as_bool)
            .unwrap_or(false);
        let active_group = cfg
            .get("group_filter")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_string();

        // Spawn reactive event pump on GPUI foreground executor (zero busy polling)
        cx.spawn(async move |this: WeakEntity<Self>, cx: &mut AsyncApp| {
            let mut rx = event_rx;
            while let Some(ev) = rx.recv().await {
                let updated = this.update(cx, |view, cx| {
                    view.handle_event(ev, cx);
                });
                if updated.is_err() {
                    break;
                }
            }
        })
        .detach();

        let view = Self {
            engine,
            tokio_handle,
            event_tx,
            focus_handle: cx.focus_handle(),
            hwnd,
            cfg,
            quotes,
            macro_quotes,
            fx_rates,
            market_summary,
            portfolio_summary,
            colors,
            last_updated_ts,
            selected_symbol: None,
            detail_open: false,
            detail_side_left: false,
            detail_tf: "1G".to_string(),
            candle_mode: false,
            show_vwap,
            show_rsi,
            show_macd,
            news_collapsed: false,
            search_open: false,
            search_query: String::new(),
            active_group,
            kbd_index: None,
            context_menu: None,
            active_modal: None,
            modal_state: ModalState::default(),
            pre_modal_rect: None,
            undo_removed_symbol: None,
            privacy_mode,
            refreshing: false,
            loading_series: false,
            loading_news: false,
            preview_loading: None,
            needs_geometry_sync: false,
            toast: None,
            available_update: None,
            update_dismissed: false,
            update_checking: false,
            update_downloading: false,
            update_status: None,
            series_cache: HashMap::new(),
            news_cache: HashMap::new(),
            correlations: None,
            analyst_target: HashMap::new(),
            chart_interaction: ChartInteractionState::default(),
            chart_bounds_cell: Rc::new(RefCell::new(((0.0, 0.0), (0.0, 0.0)))),
            tray,
            hotkey,
        };

        // Kick off initial background data refresh + periodic timers on Tokio
        view.start_background_workers();
        view
    }

    fn start_background_workers(&self) {
        let engine = Arc::clone(&self.engine);
        let tx = self.event_tx.clone();
        self.tokio_handle.spawn(async move {
            // Immediate initial fetch for quotes, macro strip, FX rates
            Self::run_refresh_cycle(&engine, &tx).await;

            // Periodic quote refresh respecting core refresh_interval_secs
            loop {
                let is_open = engine.is_any_market_active();
                let secs = engine.refresh_interval_secs(is_open).max(60);
                tokio::select! {
                    _ = tokio::time::sleep(Duration::from_secs(secs)) => {}
                    _ = engine.refresh_notify.notified() => {}
                }
                Self::run_refresh_cycle(&engine, &tx).await;
            }
        });

        // 30s market-summary clock/phase tick
        let tx_tick = self.event_tx.clone();
        self.tokio_handle.spawn(async move {
            let mut interval = tokio::time::interval(Duration::from_secs(30));
            interval.tick().await; // skip immediate
            loop {
                interval.tick().await;
                if tx_tick.send(AppEvent::MarketTick).is_err() {
                    break;
                }
            }
        });

        // Background GitHub Releases update checker (6s after startup, then every 6h)
        let engine_upd = Arc::clone(&self.engine);
        let tx_upd = self.event_tx.clone();
        self.tokio_handle.spawn(async move {
            tokio::time::sleep(Duration::from_secs(6)).await;
            loop {
                let enabled = engine_upd
                    .config()
                    .get("auto_check_updates")
                    .and_then(Value::as_bool)
                    .unwrap_or(true);
                if enabled {
                    let result = engine_upd.check_for_updates().await;
                    if tx_upd
                        .send(AppEvent::UpdateCheckFinished {
                            manual: false,
                            result,
                        })
                        .is_err()
                    {
                        break;
                    }
                }
                tokio::time::sleep(Duration::from_secs(6 * 3600)).await;
            }
        });
    }

    async fn run_refresh_cycle(engine: &CoreEngine, tx: &mpsc::UnboundedSender<AppEvent>) {
        match engine.refresh_quotes_with_alarms(false).await {
            Ok((quotes, triggered)) => {
                let _ = tx.send(AppEvent::QuotesRefreshed {
                    quotes,
                    alarms_triggered: triggered.len(),
                    ts: now_epoch(),
                });
            }
            Err(err) => {
                let _ = tx.send(AppEvent::RefreshFailed(err));
            }
        }
        if let Ok(macro_q) = engine.fetch_macro_quotes(false).await {
            let _ = tx.send(AppEvent::MacroRefreshed(macro_q));
        }
        let base = engine
            .config()
            .get("portfolio_base_currency")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_string();
        if !base.is_empty() {
            let currencies = vec!["USD".to_string(), "EUR".to_string(), "TRY".to_string(), "GBP".to_string()];
            let fx = engine.fetch_fx_rates(&currencies, &base, false).await;
            let _ = tx.send(AppEvent::FxRefreshed(fx));
        }
    }

    pub fn handle_event(&mut self, ev: AppEvent, cx: &mut Context<Self>) {
        match ev {
            AppEvent::QuotesRefreshed {
                quotes,
                alarms_triggered,
                ts,
            } => {
                self.quotes = quotes;
                self.last_updated_ts = Some(ts);
                self.refreshing = false;
                self.market_summary = self.engine.market_summary();
                self.portfolio_summary = self.engine.portfolio_summary();
                if alarms_triggered > 0 {
                    let msg = if stock_widget_core::is_en(&self.lang()) {
                        format!("{alarms_triggered} alarm(s) triggered")
                    } else {
                        format!("{alarms_triggered} alarm tetiklendi")
                    };
                    self.show_toast(msg, cx);
                }
                cx.notify();
            }
            AppEvent::RefreshFailed(err) => {
                self.refreshing = false;
                self.show_toast(err, cx);
                cx.notify();
            }
            AppEvent::MacroRefreshed(m) => {
                self.macro_quotes = m;
                cx.notify();
            }
            AppEvent::FxRefreshed(fx) => {
                self.fx_rates = fx;
                self.portfolio_summary = self.engine.portfolio_summary();
                cx.notify();
            }
            AppEvent::SeriesLoaded { symbol, tf, result } => {
                if self.selected_symbol.as_deref() == Some(symbol.as_str()) && self.detail_tf == tf {
                    self.loading_series = false;
                }
                if let Ok(data) = result {
                    self.series_cache.insert(format!("{symbol}:{tf}"), data);
                }
                cx.notify();
            }
            AppEvent::NewsLoaded { symbol, result } => {
                if self.selected_symbol.as_deref() == Some(symbol.as_str()) {
                    self.loading_news = false;
                }
                self.news_cache.insert(symbol, result.unwrap_or_default());
                cx.notify();
            }
            AppEvent::CorrelationsLoaded(corr) => {
                self.correlations = Some(corr);
                self.modal_state.correlations_loading = false;
                cx.notify();
            }
            AppEvent::SymbolResolved { raw, result } => {
                let result = *result;
                self.modal_state.symbol_resolving = false;
                let en = stock_widget_core::is_en(&self.lang());
                if result.ok {
                    let sym = result.symbol.unwrap_or(raw);
                    let mut syms = clean_symbols(self.cfg.get("symbols"));
                    if !syms.contains(&sym) {
                        syms.push(sym.clone());
                        let mut p = Map::new();
                        p.insert("symbols".into(), json!(syms));
                        self.save_patch(p);
                    }
                    if let Some(qt) = result.quote {
                        self.quotes.insert(sym.clone(), qt);
                    }
                    self.modal_state.symbol_input.clear();
                    self.modal_state.symbol_status = Some((
                        false,
                        if en {
                            format!("Added {sym}.")
                        } else {
                            format!("{sym} eklendi.")
                        },
                    ));
                    self.trigger_refresh(true, cx);
                } else {
                    let err = result.error.unwrap_or_else(|| {
                        if en {
                            format!("Symbol not found: {raw}")
                        } else {
                            format!("Sembol bulunamadı: {raw}")
                        }
                    });
                    self.modal_state.symbol_status = Some((true, err));
                }
                cx.notify();
            }
            AppEvent::PreviewLoaded { raw, result } => {
                self.preview_loading = None;
                let en = stock_widget_core::is_en(&self.lang());
                match result {
                    Ok(quote) => {
                        let quote = *quote;
                        let sym = quote.symbol.clone();
                        self.quotes.insert(sym.clone(), quote);
                        self.selected_symbol = Some(sym.clone());
                        self.detail_open = true;
                        self.detail_tf = "1G".to_string();
                        self.news_collapsed = false;
                        self.chart_interaction.reset();
                        self.search_open = false;
                        self.search_query.clear();
                        self.kbd_index = None;
                        self.needs_geometry_sync = true;
                        if self.is_news_rail_visible() {
                            self.load_news_for(sym, false, cx);
                        }
                    }
                    Err(e) => {
                        let msg = if en {
                            format!("Preview failed ({raw}): {e}")
                        } else {
                            format!("Önizleme başarısız ({raw}): {e}")
                        };
                        self.show_toast(msg, cx);
                    }
                }
                cx.notify();
            }
            AppEvent::FundamentalsLoaded { symbol, result } => {
                if self.modal_state.fundamentals_loading.as_deref() == Some(symbol.as_str()) {
                    self.modal_state.fundamentals_loading = None;
                }
                self.modal_state.fundamentals_cache.insert(symbol, result);
                cx.notify();
            }
            AppEvent::SecXrayLoaded { symbol, result } => {
                if self.modal_state.sec_xray_loading.as_deref() == Some(symbol.as_str()) {
                    self.modal_state.sec_xray_loading = None;
                }
                self.modal_state.sec_xray_cache.insert(symbol, result);
                cx.notify();
            }
            AppEvent::CatalystsLoaded(items) => {
                self.modal_state.catalysts_loading = false;
                self.modal_state.catalysts = Some(items);
                cx.notify();
            }
            AppEvent::WallpaperExtracted(res) => {
                let en = stock_widget_core::is_en(&self.lang());
                match res {
                    Ok(ext) => {
                        self.modal_state.wallpaper_status = Some((
                            false,
                            if en {
                                "Palette extracted. Click Apply & Save to use."
                            } else {
                                "Palet çıkarıldı. Kullanmak için Uygula & Kaydet'e tıklayın."
                            }
                            .to_string(),
                        ));
                        self.modal_state.wallpaper_preview = Some(ext);
                    }
                    Err(e) => {
                        self.modal_state.wallpaper_status = Some((true, e));
                    }
                }
                cx.notify();
            }
            AppEvent::ToastTick => {
                let now = Instant::now();
                let mut changed = false;
                if let Some((_, expires)) = &self.toast {
                    if now >= *expires {
                        self.toast = None;
                        changed = true;
                    }
                }
                if let Some((_, _, expires)) = &self.undo_removed_symbol {
                    if now >= *expires {
                        self.undo_removed_symbol = None;
                        changed = true;
                    }
                }
                if changed {
                    cx.notify();
                }
            }
            AppEvent::AnalystTargetLoaded { symbol, target } => {
                if let Some(t) = target.filter(|v| v.is_finite() && *v > 0.0) {
                    self.analyst_target.insert(symbol, t);
                    cx.notify();
                }
            }
            AppEvent::MarketTick => {
                self.market_summary = self.engine.market_summary();
                // Clear expired toast
                if let Some((_, expires)) = &self.toast {
                    if Instant::now() >= *expires {
                        self.toast = None;
                    }
                }
                cx.notify();
            }
            AppEvent::UpdateCheckFinished { manual, result } => {
                self.update_checking = false;
                let en = stock_widget_core::is_en(&self.lang());
                match result {
                    Ok(Some(info)) => {
                        let ver = info.version.clone();
                        self.available_update = Some(info);
                        self.update_dismissed = false;
                        self.update_status = Some((
                            false,
                            if en {
                                format!("New version v{ver} is ready to install.")
                            } else {
                                format!("Yeni sürüm v{ver} kuruluma hazır.")
                            },
                        ));
                        self.needs_geometry_sync = true;
                    }
                    Ok(None) => {
                        self.available_update = None;
                        if manual {
                            self.update_status = Some((
                                false,
                                if en {
                                    format!("You're up to date (v{APP_VERSION}).")
                                } else {
                                    format!("Güncel sürümü kullanıyorsunuz (v{APP_VERSION}).")
                                },
                            ));
                        }
                    }
                    Err(e) => {
                        if manual {
                            self.update_status = Some((true, e));
                        }
                    }
                }
                cx.notify();
            }
            AppEvent::UpdateDownloadFinished { result } => {
                self.update_downloading = false;
                let en = stock_widget_core::is_en(&self.lang());
                match result {
                    Ok(staged_path) => {
                        match stock_widget_win32::apply_self_update_and_restart(&staged_path) {
                            Ok(()) => {
                                self.quit_app(cx);
                                std::process::exit(0);
                            }
                            Err(e) => {
                                self.update_status = Some((true, e.clone()));
                                self.show_toast(
                                    if en {
                                        format!("Update failed: {e}")
                                    } else {
                                        format!("Güncelleme hatası: {e}")
                                    },
                                    cx,
                                );
                            }
                        }
                    }
                    Err(e) => {
                        self.update_status = Some((true, e.clone()));
                        self.show_toast(
                            if en {
                                format!("Download failed: {e}")
                            } else {
                                format!("İndirme hatası: {e}")
                            },
                            cx,
                        );
                    }
                }
                cx.notify();
            }
            AppEvent::Tray(tray_ev) => match tray_ev {
                TrayEvent::ToggleVisibility => self.toggle_visibility(),
                TrayEvent::Refresh => self.trigger_refresh(true, cx),
                TrayEvent::ToggleAlwaysOnTop => self.toggle_always_on_top(cx),
                TrayEvent::Quit => self.quit_app(cx),
            },
            AppEvent::HotkeyToggle => {
                self.toggle_visibility();
            }
        }
    }

    // --- Config helpers ---

    pub fn cfg_bool(&self, key: &str, default: bool) -> bool {
        self.cfg.get(key).and_then(Value::as_bool).unwrap_or(default)
    }

    pub fn cfg_str(&self, key: &str, default: &str) -> String {
        self.cfg
            .get(key)
            .and_then(Value::as_str)
            .unwrap_or(default)
            .to_string()
    }

    pub fn lang(&self) -> String {
        self.cfg_str("language", "tr")
    }

    pub fn card_width(&self) -> f32 {
        self.cfg
            .get("card_width")
            .and_then(Value::as_f64)
            .unwrap_or(300.0)
            .clamp(240.0, 380.0) as f32
    }

    pub fn corner_radius(&self) -> f32 {
        self.cfg
            .get("corner_radius")
            .and_then(Value::as_f64)
            .unwrap_or(12.0)
            .clamp(4.0, 20.0) as f32
    }

    pub fn card_bg(&self) -> Hsla {
        let opacity = self
            .cfg
            .get("opacity")
            .and_then(Value::as_f64)
            .unwrap_or(0.97)
            .clamp(0.45, 1.0) as f32;
        crate::theme::with_alpha(self.colors.card, opacity)
    }

    pub fn ui_font(&self) -> String {
        let f = self.cfg_str("ui_font_family", "");
        if f.trim().is_empty() {
            FONT_UI_DEFAULT.to_string()
        } else {
            f
        }
    }

    pub fn mono_font(&self) -> String {
        let f = self.cfg_str("mono_font_family", "");
        if f.trim().is_empty() {
            FONT_MONO_DEFAULT.to_string()
        } else {
            f
        }
    }

    pub fn is_news_rail_visible(&self) -> bool {
        self.cfg_bool("news_enabled", true) && !self.news_collapsed
    }

    fn save_patch(&mut self, patch: Map<String, Value>) {
        if let Ok(saved) = self.engine.save_config_patch(&patch) {
            self.cfg = saved;
            self.colors = ThemeColors::from_palette(&self.engine.active_palette());
            self.market_summary = self.engine.market_summary();
            self.portfolio_summary = self.engine.portfolio_summary();
        }
    }

    pub fn apply_config_patch(&mut self, patch: Map<String, Value>) {
        self.save_patch(patch);
    }

    // --- Symbol list & tabs ---

    pub fn visible_symbols(&self) -> Vec<String> {
        let mut list = clean_symbols(self.cfg.get("symbols"));
        if self.cfg_bool("focus_mode", false) {
            let fsym = self.cfg_str("focus_symbol", "");
            if !fsym.is_empty() && list.contains(&fsym) {
                list = vec![fsym];
            }
        } else if !self.active_group.is_empty() {
            let groups = self.cfg.get("symbol_groups").and_then(Value::as_object);
            list.retain(|s| {
                groups
                    .and_then(|m| m.get(s))
                    .and_then(Value::as_str)
                    .map(str::trim)
                    == Some(self.active_group.as_str())
            });
        }

        let q = self.search_query.trim().to_lowercase();
        if !q.is_empty() {
            let groups = self.cfg.get("symbol_groups").and_then(Value::as_object);
            list.retain(|s| {
                let name = self
                    .quotes
                    .get(s)
                    .map(|qt| qt.name.to_lowercase())
                    .unwrap_or_default();
                let grp = groups
                    .and_then(|m| m.get(s))
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_lowercase();
                s.to_lowercase().contains(&q) || name.contains(&q) || grp.contains(&q)
            });
        }

        let ext = self.cfg_bool("extended_hours", true);
        match self.cfg_str("sort_mode", "manual").as_str() {
            "symbol" => list.sort(),
            "change" => list.sort_by(|a, b| {
                let ca = self
                    .quotes
                    .get(a)
                    .map(|qt| display_change_pct(qt, ext))
                    .unwrap_or(-9999.0);
                let cb = self
                    .quotes
                    .get(b)
                    .map(|qt| display_change_pct(qt, ext))
                    .unwrap_or(-9999.0);
                cb.partial_cmp(&ca).unwrap_or(std::cmp::Ordering::Equal)
            }),
            _ => {}
        }
        list
    }

    pub fn group_tabs(&self) -> Vec<(String, String)> {
        if self.cfg_str("tab_strip_mode", "auto") == "off" {
            return Vec::new();
        }
        let symbols = clean_symbols(self.cfg.get("symbols"));
        let Some(groups) = self.cfg.get("symbol_groups").and_then(Value::as_object) else {
            return Vec::new();
        };
        let mut names: Vec<String> = symbols
            .iter()
            .filter_map(|s| groups.get(s).and_then(Value::as_str).map(str::trim))
            .filter(|g| !g.is_empty())
            .map(String::from)
            .collect();
        names.sort();
        names.dedup();
        if names.is_empty() {
            return Vec::new();
        }
        let mut tabs = vec![(String::new(), tr(&self.lang(), "Tümü"))];
        for g in names {
            tabs.push((g.clone(), g));
        }
        tabs
    }

    pub fn active_series_for(&self, sym: &str) -> SeriesData {
        let is_intraday = self.detail_tf == "1G" || self.detail_tf == "1D";
        // For 1G/1D, prefer the live quote's sparkline so the left card sparkline
        // and the right detail 1G chart always render the exact same intraday series.
        if is_intraday {
            if let Some(q) = self.quotes.get(sym) {
                if q.spark.len() >= 2 {
                    return SeriesData {
                        symbol: sym.to_string(),
                        tf: self.detail_tf.clone(),
                        closes: q.spark.clone(),
                        times: q.spark_times.clone(),
                        volumes: q.spark_volumes.clone(),
                        ohlc: q.spark_ohlc.clone(),
                        prev_close: Some(q.prev_close),
                        dividends: q.dividends.clone(),
                        splits: q.splits.clone(),
                    };
                }
            }
        }
        let key = format!("{sym}:{}", self.detail_tf);
        if let Some(cached) = self.series_cache.get(&key) {
            if cached.closes.len() >= 2 {
                return cached.clone();
            }
        }
        if let Some(q) = self.quotes.get(sym) {
            return SeriesData {
                symbol: sym.to_string(),
                tf: self.detail_tf.clone(),
                closes: q.spark.clone(),
                times: q.spark_times.clone(),
                volumes: q.spark_volumes.clone(),
                ohlc: q.spark_ohlc.clone(),
                prev_close: Some(q.prev_close),
                dividends: q.dividends.clone(),
                splits: q.splits.clone(),
            };
        }
        SeriesData {
            symbol: sym.to_string(),
            tf: self.detail_tf.clone(),
            closes: Vec::new(),
            times: Vec::new(),
            volumes: Vec::new(),
            ohlc: Vec::new(),
            prev_close: None,
            dividends: Vec::new(),
            splits: Vec::new(),
        }
    }

    // --- Window sizing & Win32 actions ---

    pub fn estimated_card_height(&self) -> f32 {
        let is_compact = self.cfg_str("density", "normal") == "compact";
        let row_h = if is_compact { 40.0 } else { 46.0 };
        let count = self.visible_symbols().len().clamp(1, 11) as f32;
        let mut h = 34.0; // header
        if self.search_open {
            h += 31.0;
        }
        if !self.group_tabs().is_empty() {
            h += 24.0;
        }
        h += count * row_h;
        if self.cfg_bool("macro_strip", false) {
            h += 22.0;
        }
        if self.cfg_bool("show_portfolio_footer", true) {
            h += 28.0;
        }
        if self.toast.is_some() {
            h += 30.0;
        }
        if self.show_update_banner() {
            h += 30.0;
        }
        h += 30.0; // footer
        h += 2.0; // borders
        h
    }

    pub fn desired_window_height(&self) -> f32 {
        let mut h = self.estimated_card_height();
        if self.detail_open {
            let detail_min = if self.show_rsi && self.show_macd {
                646.0
            } else if self.show_rsi || self.show_macd {
                610.0
            } else {
                572.0
            };
            h = h.max(detail_min);
        }
        if self.context_menu.is_some() {
            h = h.max(480.0);
        }
        h
    }

    pub fn sync_window_geometry(&mut self, window: &mut Window) {
        if let Some(modal) = &self.active_modal {
            let (min_w, min_h) = modal.min_window_size();
            let target_w = min_w.max(MODAL_MIN_W);
            let target_h = min_h.max(MODAL_MIN_H);
            window.resize(size(px(target_w), px(target_h)));
            if let Some(hwnd) = self.hwnd.filter(|h| h.is_valid()) {
                let scale = get_dpi_scale(hwnd).max(0.5);
                let modal_w_px = (target_w * scale).round() as i32;
                let modal_h_px = (target_h * scale).round() as i32;
                if let Some(cur_rect) = get_window_rect(hwnd) {
                    let wa = get_monitor_work_area(hwnd);
                    let plan = compute_modal_window_plan(cur_rect, wa, modal_w_px, modal_h_px);
                    set_window_bounds(hwnd, plan.x, plan.y, plan.width, plan.height);
                }
            }
            return;
        }

        let card_w = self.card_width();
        let extra_w = if self.detail_open {
            let news_w = if self.is_news_rail_visible() {
                NEWS_WIDTH
            } else {
                0.0
            };
            PANEL_GAP + DETAIL_WIDTH + news_w
        } else {
            0.0
        };
        let total_w = card_w + extra_w;
        let desired_h = self.desired_window_height();

        window.resize(size(px(total_w), px(desired_h)));
        if let Some(hwnd) = self.hwnd.filter(|h| h.is_valid()) {
            let scale = get_dpi_scale(hwnd).max(0.5);
            let card_w_px = (card_w * scale).round() as i32;
            let extra_w_px = (extra_w * scale).round() as i32;
            let desired_h_px = (desired_h * scale).round() as i32;
            let anchor_rect = self.pre_modal_rect.take().or_else(|| get_window_rect(hwnd));
            if let Some(cur_rect) = anchor_rect {
                let wa = get_monitor_work_area(hwnd);
                let plan = compute_window_layout(
                    cur_rect,
                    wa,
                    card_w_px,
                    extra_w_px,
                    desired_h_px,
                    self.detail_side_left,
                );
                self.detail_side_left = plan.detail_left;
                set_window_bounds(hwnd, plan.x, plan.y, plan.width, plan.height);
            }
        }
    }

    pub fn begin_drag(&self, window: &Window) {
        if let Some(hwnd) = self.hwnd.or_else(|| NativeHwnd::from_window_handle(window)) {
            begin_window_drag(hwnd);
        }
    }

    pub fn toggle_visibility(&self) {
        if let Some(hwnd) = self.hwnd.filter(|h| h.is_valid()) {
            if is_window_visible(hwnd) {
                show_window(hwnd, false);
            } else {
                bring_to_front(hwnd);
            }
        }
    }

    pub fn hide_to_tray(&self) {
        if let Some(hwnd) = self.hwnd.filter(|h| h.is_valid()) {
            show_window(hwnd, false);
        }
    }

    pub fn quit_app(&self, cx: &mut App) {
        self.engine.save_snapshot();
        cx.quit();
    }

    // --- User actions ---

    pub fn trigger_refresh(&mut self, force: bool, cx: &mut Context<Self>) {
        if self.refreshing {
            return;
        }
        self.refreshing = true;
        cx.notify();
        let engine = Arc::clone(&self.engine);
        let tx = self.event_tx.clone();
        self.tokio_handle.spawn(async move {
            match engine.refresh_quotes_with_alarms(force).await {
                Ok((quotes, triggered)) => {
                    let _ = tx.send(AppEvent::QuotesRefreshed {
                        quotes,
                        alarms_triggered: triggered.len(),
                        ts: now_epoch(),
                    });
                }
                Err(err) => {
                    let _ = tx.send(AppEvent::RefreshFailed(err));
                }
            }
            if let Ok(macro_q) = engine.fetch_macro_quotes(force).await {
                let _ = tx.send(AppEvent::MacroRefreshed(macro_q));
            }
        });
    }

    pub fn toggle_detail_for(&mut self, sym: String, window: &mut Window, cx: &mut Context<Self>) {
        if self.detail_open && self.selected_symbol.as_deref() == Some(sym.as_str()) {
            self.close_detail(window, cx);
        } else {
            self.open_detail(sym, window, cx);
        }
    }

    pub fn open_detail(&mut self, sym: String, window: &mut Window, cx: &mut Context<Self>) {
        let changed = self.selected_symbol.as_deref() != Some(sym.as_str());
        self.selected_symbol = Some(sym.clone());
        self.detail_open = true;
        self.chart_interaction.reset();
        if changed {
            self.detail_tf = "1G".to_string();
            self.news_collapsed = false;
        }
        self.sync_window_geometry(window);
        self.load_series_for(sym.clone(), self.detail_tf.clone(), false, cx);
        if self.is_news_rail_visible() {
            self.load_news_for(sym.clone(), false, cx);
        }
        self.load_correlations_if_needed(cx);
        cx.notify();
    }

    pub fn close_detail(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.detail_open = false;
        self.selected_symbol = None;
        self.kbd_index = None;
        self.chart_interaction.reset();
        self.sync_window_geometry(window);
        cx.notify();
    }

    pub fn is_symbol_in_watchlist(&self, sym: &str) -> bool {
        clean_symbols(self.cfg.get("symbols"))
            .iter()
            .any(|s| s.eq_ignore_ascii_case(sym))
    }

    pub fn open_quick_preview(&mut self, raw: String, window: &mut Window, cx: &mut Context<Self>) {
        let trimmed = raw.trim().to_string();
        if trimmed.is_empty() {
            return;
        }
        let cleaned = stock_widget_core::clean_symbol_input(&trimmed);
        // If already in the user's watchlist, jump straight to its detail panel.
        if !cleaned.is_empty() && self.is_symbol_in_watchlist(&cleaned) {
            self.search_open = false;
            self.search_query.clear();
            self.open_detail(cleaned, window, cx);
            return;
        }
        let en = stock_widget_core::is_en(&self.lang());
        self.preview_loading = Some(trimmed.clone());
        self.show_toast(
            if en {
                format!("Loading overview for {}…", trimmed.to_uppercase())
            } else {
                format!("{} önizlemesi yükleniyor…", trimmed.to_uppercase())
            },
            cx,
        );
        let engine = Arc::clone(&self.engine);
        let tx = self.event_tx.clone();
        self.tokio_handle.spawn(async move {
            let result = engine.preview_symbol(&trimmed).await.map(Box::new);
            let _ = tx.send(AppEvent::PreviewLoaded {
                raw: trimmed,
                result,
            });
        });
        cx.notify();
    }

    pub fn add_preview_to_watchlist(&mut self, sym: String, cx: &mut Context<Self>) {
        let mut syms = clean_symbols(self.cfg.get("symbols"));
        if syms.iter().any(|s| s.eq_ignore_ascii_case(&sym)) {
            return;
        }
        syms.push(sym.clone());
        let mut p = Map::new();
        p.insert("symbols".into(), json!(syms));
        self.apply_config_patch(p);
        let en = stock_widget_core::is_en(&self.lang());
        self.show_toast(
            if en {
                format!("{sym} added to watchlist ✓")
            } else {
                format!("{sym} takip listesine eklendi ✓")
            },
            cx,
        );
        self.trigger_refresh(false, cx);
        cx.notify();
    }

    pub fn set_detail_timeframe(&mut self, tf: String, cx: &mut Context<Self>) {
        self.detail_tf = tf.clone();
        self.chart_interaction.reset();
        if let Some(sym) = self.selected_symbol.clone() {
            self.load_series_for(sym, tf, false, cx);
        }
        cx.notify();
    }

    pub fn set_news_collapsed(&mut self, collapsed: bool, window: &mut Window, cx: &mut Context<Self>) {
        self.news_collapsed = collapsed;
        self.sync_window_geometry(window);
        if !collapsed {
            if let Some(sym) = self.selected_symbol.clone() {
                self.load_news_for(sym, false, cx);
            }
        }
        cx.notify();
    }

    fn load_series_for(&mut self, sym: String, tf: String, force: bool, cx: &mut Context<Self>) {
        if !force
            && (tf == "1G" || tf == "1D")
            && self.quotes.get(&sym).is_some_and(|q| q.spark.len() >= 2)
        {
            self.loading_series = false;
            return;
        }
        let key = format!("{sym}:{tf}");
        if !force && self.series_cache.contains_key(&key) {
            return;
        }
        self.loading_series = true;
        let engine = Arc::clone(&self.engine);
        let tx = self.event_tx.clone();
        let extended = self.cfg_bool("extended_hours", true);
        self.tokio_handle.spawn(async move {
            let res = engine.fetch_series_with_opts(&sym, &tf, force, extended).await;
            let _ = tx.send(AppEvent::SeriesLoaded {
                symbol: sym,
                tf,
                result: res,
            });
        });
        cx.notify();
    }

    pub fn load_news_for(&mut self, sym: String, force: bool, cx: &mut Context<Self>) {
        if !force && self.news_cache.contains_key(&sym) {
            return;
        }
        self.loading_news = true;
        let engine = Arc::clone(&self.engine);
        let tx = self.event_tx.clone();
        let company_only = self.cfg_bool("news_company_only", false);
        self.tokio_handle.spawn(async move {
            let res = engine.fetch_news(&sym, company_only, force).await;
            let _ = tx.send(AppEvent::NewsLoaded { symbol: sym, result: res });
        });
        cx.notify();
    }

    fn load_correlations_if_needed(&self, _cx: &mut Context<Self>) {
        if self.correlations.is_some() {
            return;
        }
        let engine = Arc::clone(&self.engine);
        let tx = self.event_tx.clone();
        self.tokio_handle.spawn(async move {
            let corr = engine.compute_correlations(3).await;
            let _ = tx.send(AppEvent::CorrelationsLoaded(corr));
        });
    }

    pub fn toggle_privacy(&mut self, cx: &mut Context<Self>) {
        self.privacy_mode = !self.privacy_mode;
        cx.notify();
    }

    pub fn toggle_always_on_top(&mut self, cx: &mut Context<Self>) {
        let next = !self.cfg_bool("always_on_top", true);
        let mut p = Map::new();
        p.insert("always_on_top".into(), json!(next));
        self.save_patch(p);
        if let Some(hwnd) = self.hwnd {
            set_always_on_top(hwnd, next);
        }
        if let Some(tray) = &self.tray {
            tray.set_always_on_top(next);
        }
        cx.notify();
    }

    pub fn toggle_config_bool(&mut self, key: &str, default: bool, cx: &mut Context<Self>) {
        let next = !self.cfg_bool(key, default);
        let mut p = Map::new();
        p.insert(key.into(), json!(next));
        self.save_patch(p);
        cx.notify();
    }

    pub fn toggle_density(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let cur = self.cfg_str("density", "normal");
        let next = if cur == "compact" { "normal" } else { "compact" };
        let mut p = Map::new();
        p.insert("density".into(), json!(next));
        self.save_patch(p);
        self.sync_window_geometry(window);
        cx.notify();
    }

    pub fn toggle_macro_strip(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let next = !self.cfg_bool("macro_strip", false);
        let mut p = Map::new();
        p.insert("macro_strip".into(), json!(next));
        self.save_patch(p);
        self.sync_window_geometry(window);
        cx.notify();
    }

    pub fn toggle_news_enabled(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let next = !self.cfg_bool("news_enabled", true);
        let mut p = Map::new();
        p.insert("news_enabled".into(), json!(next));
        self.save_patch(p);
        if next {
            self.news_collapsed = false;
            if let Some(sym) = self.selected_symbol.clone() {
                self.load_news_for(sym, false, cx);
            }
        }
        self.sync_window_geometry(window);
        cx.notify();
    }

    pub fn set_theme(&mut self, key: &str, cx: &mut Context<Self>) {
        let mut p = Map::new();
        p.insert("theme".into(), json!(key));
        self.save_patch(p);
        if let Some(hwnd) = self.hwnd {
            let opacity = self.cfg.get("opacity").and_then(Value::as_f64).unwrap_or(0.97) as f32;
            set_window_opacity(hwnd, opacity);
        }
        cx.notify();
    }

    pub fn set_language(&mut self, lang: &str, cx: &mut Context<Self>) {
        let mut p = Map::new();
        p.insert("language".into(), json!(lang));
        self.save_patch(p);
        cx.notify();
    }

    pub fn set_active_group(&mut self, gid: String, window: &mut Window, cx: &mut Context<Self>) {
        self.active_group = gid.clone();
        let mut p = Map::new();
        p.insert("group_filter".into(), json!(gid));
        self.save_patch(p);
        self.kbd_index = None;
        self.sync_window_geometry(window);
        cx.notify();
    }

    pub fn remove_symbol(&mut self, sym: &str, window: &mut Window, cx: &mut Context<Self>) {
        let mut syms = clean_symbols(self.cfg.get("symbols"));
        let Some(orig_idx) = syms.iter().position(|s| s == sym) else {
            return;
        };
        syms.remove(orig_idx);
        let mut p = Map::new();
        p.insert("symbols".into(), json!(syms));
        self.save_patch(p);
        let expires = Instant::now() + Duration::from_secs(5);
        self.undo_removed_symbol = Some((sym.to_string(), orig_idx, expires));
        let en = stock_widget_core::is_en(&self.lang());
        let msg = if en {
            format!("Removed {sym}")
        } else {
            format!("{sym} kaldırıldı")
        };
        self.toast = Some((msg, expires));
        let tx = self.event_tx.clone();
        self.tokio_handle.spawn(async move {
            tokio::time::sleep(Duration::from_secs(5)).await;
            let _ = tx.send(AppEvent::ToastTick);
        });
        if self.selected_symbol.as_deref() == Some(sym) {
            self.detail_open = false;
            self.selected_symbol = None;
            self.kbd_index = None;
            self.chart_interaction.reset();
        }
        self.sync_window_geometry(window);
        cx.notify();
    }

    pub fn toggle_focus_symbol(&mut self, sym: &str, window: &mut Window, cx: &mut Context<Self>) {
        let already = self.cfg_bool("focus_mode", false)
            && self.cfg_str("focus_symbol", "") == sym;
        let mut p = Map::new();
        p.insert("focus_mode".into(), json!(!already));
        p.insert("focus_symbol".into(), json!(if already { "" } else { sym }));
        self.save_patch(p);
        self.sync_window_geometry(window);
        cx.notify();
    }

    pub fn move_symbol_delta(&mut self, sym: &str, delta: isize, cx: &mut Context<Self>) {
        let mut syms = clean_symbols(self.cfg.get("symbols"));
        let Some(idx) = syms.iter().position(|s| s == sym) else {
            return;
        };
        let target = idx as isize + delta;
        if target < 0 || target >= syms.len() as isize {
            return;
        }
        syms.swap(idx, target as usize);
        let mut p = Map::new();
        p.insert("symbols".into(), json!(syms));
        p.insert("sort_mode".into(), json!("manual"));
        self.save_patch(p);
        cx.notify();
    }

    pub fn set_symbol_color(&mut self, sym: &str, color_hex: Option<&str>, cx: &mut Context<Self>) {
        let mut map = self
            .cfg
            .get("symbol_colors")
            .and_then(Value::as_object)
            .cloned()
            .unwrap_or_default();
        match color_hex {
            Some(hex) if !hex.is_empty() => {
                map.insert(sym.to_string(), json!(hex));
            }
            _ => {
                map.remove(sym);
            }
        }
        let mut p = Map::new();
        p.insert("symbol_colors".into(), Value::Object(map));
        self.save_patch(p);
        cx.notify();
    }

    pub fn undo_remove_symbol(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let Some((sym, idx, _)) = self.undo_removed_symbol.take() else {
            return;
        };
        let mut syms = clean_symbols(self.cfg.get("symbols"));
        if !syms.contains(&sym) {
            let insert_at = idx.min(syms.len());
            syms.insert(insert_at, sym.clone());
            let mut p = Map::new();
            p.insert("symbols".into(), json!(syms));
            self.save_patch(p);
        }
        self.toast = None;
        self.show_toast(format!("{sym} ✓"), cx);
        self.sync_window_geometry(window);
        cx.notify();
    }

    pub fn copy_symbol_price(&mut self, sym: &str, cx: &mut Context<Self>) {
        if let Some(q) = self.quotes.get(sym) {
            let ext = self.cfg_bool("extended_hours", true);
            let txt = fmt_money(display_price(q, ext), &q.currency);
            cx.write_to_clipboard(ClipboardItem::new_string(txt.clone()));
            self.show_toast(format!("{sym}: {txt} ✓"), cx);
        }
    }

    pub fn open_context_menu(&mut self, menu: ContextMenuState, cx: &mut Context<Self>) {
        self.context_menu = Some(menu);
        self.needs_geometry_sync = true;
        cx.notify();
    }

    pub fn close_context_menu(&mut self, cx: &mut Context<Self>) {
        if self.context_menu.take().is_some() {
            self.needs_geometry_sync = true;
            cx.notify();
        }
    }

    pub fn open_portfolio_allocation(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.open_modal(ActiveModal::Portfolio, window, cx);
        self.modal_state.portfolio_tab = PortfolioTab::Allocation;
        self.modal_state.focused_field = None;
        cx.notify();
    }

    pub fn open_modal(&mut self, modal: ActiveModal, window: &mut Window, cx: &mut Context<Self>) {
        if self.active_modal.is_none() {
            if let Some(hwnd) = self.hwnd.filter(|h| h.is_valid()) {
                self.pre_modal_rect = get_window_rect(hwnd);
            }
        }
        self.context_menu = None;
        match &modal {
            ActiveModal::Symbols => {
                self.modal_state.focused_field = Some(ModalField::SymbolAdd);
                self.modal_state.symbol_status = None;
            }
            ActiveModal::Portfolio => {
                self.modal_state.portfolio_tab = PortfolioTab::Positions;
                self.modal_state.focused_field = Some(ModalField::PosSymbol);
                self.modal_state.pos_status = None;
            }
            ActiveModal::Alarms { symbol } => {
                let target = symbol
                    .clone()
                    .or_else(|| self.selected_symbol.clone())
                    .or_else(|| clean_symbols(self.cfg.get("symbols")).into_iter().next())
                    .unwrap_or_default();
                analytics::load_alarm_fields(self, &target);
                self.modal_state.focused_field = Some(ModalField::AlarmAbove);
            }
            ActiveModal::Fundamentals { symbol } => {
                self.modal_state.focused_field = None;
                let sym = symbol.clone();
                self.active_modal = Some(modal);
                self.sync_window_geometry(window);
                analytics::trigger_fetch_fundamentals(self, &sym, false, cx);
                return;
            }
            ActiveModal::SecXray { symbol } => {
                self.modal_state.focused_field = None;
                let sym = symbol.clone();
                self.active_modal = Some(modal);
                self.sync_window_geometry(window);
                analytics::trigger_fetch_sec_xray(self, &sym, false, cx);
                return;
            }
            ActiveModal::Correlation => {
                self.modal_state.focused_field = None;
                self.active_modal = Some(modal);
                self.sync_window_geometry(window);
                analytics::trigger_fetch_correlations(self, false, cx);
                return;
            }
            ActiveModal::Catalysts => {
                self.modal_state.focused_field = None;
                self.active_modal = Some(modal);
                self.sync_window_geometry(window);
                analytics::trigger_fetch_catalysts(self, false, cx);
                return;
            }
            ActiveModal::Settings => {
                self.modal_state.focused_field = None;
                self.modal_state.autostart_enabled = is_autostart_enabled(APP_NAME);
                self.modal_state.backup_status = None;
            }
            ActiveModal::Groups => {
                self.modal_state.focused_field = Some(ModalField::GroupName);
            }
            ActiveModal::CommandPalette => {
                self.modal_state.palette_query.clear();
                self.modal_state.palette_index = 0;
                self.modal_state.focused_field = Some(ModalField::PaletteQuery);
            }
            ActiveModal::Studio | ActiveModal::Shortcuts => {
                self.modal_state.focused_field = None;
            }
        }
        self.active_modal = Some(modal);
        self.sync_window_geometry(window);
        cx.notify();
    }

    pub fn close_modal(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        if self.active_modal.take().is_some() {
            self.modal_state.focused_field = None;
            self.sync_window_geometry(window);
            cx.notify();
        }
    }

    pub fn show_toast(&mut self, msg: String, cx: &mut Context<Self>) {
        self.toast = Some((msg, Instant::now() + Duration::from_secs(3)));
        let tx = self.event_tx.clone();
        self.tokio_handle.spawn(async move {
            tokio::time::sleep(Duration::from_secs(3)).await;
            let _ = tx.send(AppEvent::ToastTick);
        });
        cx.notify();
    }

    pub fn show_update_banner(&self) -> bool {
        self.available_update.is_some() && !self.update_dismissed
    }

    pub fn dismiss_update_banner(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.update_dismissed = true;
        self.sync_window_geometry(window);
        cx.notify();
    }

    pub fn trigger_update_check(&mut self, manual: bool, cx: &mut Context<Self>) {
        if self.update_checking || self.update_downloading {
            return;
        }
        self.update_checking = true;
        if manual {
            let en = stock_widget_core::is_en(&self.lang());
            self.update_status = Some((
                false,
                if en {
                    "Checking GitHub Releases…".to_string()
                } else {
                    "GitHub Releases kontrol ediliyor…".to_string()
                },
            ));
        }
        let engine = Arc::clone(&self.engine);
        let tx = self.event_tx.clone();
        self.tokio_handle.spawn(async move {
            let result = engine.check_for_updates().await;
            let _ = tx.send(AppEvent::UpdateCheckFinished { manual, result });
        });
        cx.notify();
    }

    pub fn trigger_install_update(&mut self, cx: &mut Context<Self>) {
        if self.update_downloading {
            return;
        }
        let Some(info) = self.available_update.clone() else {
            return;
        };
        let en = stock_widget_core::is_en(&self.lang());
        self.update_downloading = true;
        self.update_status = Some((
            false,
            if en {
                format!("Downloading & verifying v{}…", info.version)
            } else {
                format!("v{} indiriliyor ve doğrulanıyor…", info.version)
            },
        ));
        let engine = Arc::clone(&self.engine);
        let tx = self.event_tx.clone();
        self.tokio_handle.spawn(async move {
            let result = engine.download_update(&info).await;
            let _ = tx.send(AppEvent::UpdateDownloadFinished { result });
        });
        cx.notify();
    }

    // --- Keyboard navigation ---

    fn on_key_down(&mut self, ev: &KeyDownEvent, window: &mut Window, cx: &mut Context<Self>) {
        let key = ev.keystroke.key.as_str();
        let ctrl = ev.keystroke.modifiers.control;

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
            self.search_open = !self.search_open;
            if !self.search_open {
                self.search_query.clear();
            }
            self.kbd_index = None;
            self.sync_window_geometry(window);
            cx.notify();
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
                self.search_open = false;
                self.search_query.clear();
                self.kbd_index = None;
                self.sync_window_geometry(window);
                cx.notify();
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
                    self.open_detail(sym, window, cx);
                    return;
                }
            } else if self.search_open {
                let q = self.search_query.trim().to_string();
                if let Some(sym) = visible.first().cloned() {
                    self.open_detail(sym, window, cx);
                    return;
                } else if !q.is_empty() {
                    self.open_quick_preview(q, window, cx);
                    return;
                }
            }
        }

        // Quick Search inline text capture
        if self.search_open && !ctrl && !ev.keystroke.modifiers.alt {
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
}

impl Render for StockWidgetView {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        // Lazily capture Win32 HWND on first render and apply native widget styling
        if self.hwnd.is_none() {
            window.set_background_appearance(WindowBackgroundAppearance::Transparent);
            if let Some(native) = NativeHwnd::from_window_handle(window) {
                let topmost = self.cfg_bool("always_on_top", true);
                let hide_taskbar = self.cfg_bool("hide_from_taskbar", true);
                apply_widget_style(native, topmost, hide_taskbar);
                self.hwnd = Some(native);
                self.needs_geometry_sync = false;
                self.sync_window_geometry(window);
            }
        } else if self.needs_geometry_sync {
            self.needs_geometry_sync = false;
            self.sync_window_geometry(window);
        }

        let colors = self.colors;
        let ui_font = self.ui_font();
        let mono_font = self.mono_font();
        let lang = self.lang();
        let win_w = f32::from(window.bounds().size.width).max(self.card_width());
        let win_h = f32::from(window.bounds().size.height).max(self.desired_window_height());
        let radius = self.corner_radius();

        let card_el = render_card(self, &colors, &ui_font, &mono_font, &lang, cx);
        let detail_el = if self.detail_open {
            self.selected_symbol.as_deref().map(|sym| {
                render_detail_panel(sym, self, &colors, &ui_font, &mono_font, &lang, cx)
            })
        } else {
            None
        };

        let mut shell = div()
            .id("sw-app-shell")
            .relative()
            .size_full()
            .flex()
            .items_start()
            .gap(px(PANEL_GAP))
            .bg(transparent_black())
            .track_focus(&self.focus_handle)
            .on_key_down(cx.listener(Self::on_key_down));

        if let Some(detail) = detail_el {
            if self.detail_side_left {
                shell = shell.child(detail).child(card_el);
            } else {
                shell = shell.child(card_el).child(detail);
            }
        } else {
            shell = shell.child(card_el);
        }

        // Active modal overlay (full GPU modals & studio)
        if let Some(modal) = self.active_modal.clone() {
            shell = shell.child(render_modal_overlay(
                &modal,
                self,
                &colors,
                &ui_font,
                &mono_font,
                &lang,
                radius,
                cx,
            ));
        }

        // Floating right-click context menu overlay
        if let Some(menu) = self.context_menu.clone() {
            shell = shell.child(render_context_menu(
                &menu,
                self,
                &colors,
                &ui_font,
                &lang,
                (win_w, win_h),
                cx,
            ));
        }

        shell
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[core::prelude::v1::test]
    fn layout_keeps_card_anchored_right_when_space_available() {
        let wa = WinRect {
            x: 0,
            y: 0,
            width: 1920,
            height: 1040,
        };
        let cur = WinRect {
            x: 100,
            y: 100,
            width: 300,
            height: 360,
        };
        let plan = compute_window_layout(cur, Some(wa), 300, 648, 484, false);
        assert!(!plan.detail_left);
        assert_eq!(plan.x, 100);
        assert_eq!(plan.y, 100);
        assert_eq!(plan.width, 948);
        assert_eq!(plan.height, 484);
    }

    #[core::prelude::v1::test]
    fn layout_flips_detail_left_near_right_edge() {
        let wa = WinRect {
            x: 0,
            y: 0,
            width: 1920,
            height: 1040,
        };
        let cur = WinRect {
            x: 1580,
            y: 100,
            width: 300,
            height: 360,
        };
        let plan = compute_window_layout(cur, Some(wa), 300, 648, 484, false);
        assert!(plan.detail_left);
        // Right edge of card remains anchored at 1580 + 300 = 1880
        assert_eq!(plan.x + plan.width, 1880);
    }

    #[core::prelude::v1::test]
    fn layout_restores_card_anchor_when_closing_from_left_mode() {
        let wa = WinRect {
            x: 0,
            y: 0,
            width: 1920,
            height: 1040,
        };
        let cur = WinRect {
            x: 932,
            y: 100,
            width: 948,
            height: 484,
        };
        let plan = compute_window_layout(cur, Some(wa), 300, 0, 360, true);
        assert!(!plan.detail_left);
        assert_eq!(plan.x, 1580);
        assert_eq!(plan.width, 300);
    }

    #[core::prelude::v1::test]
    fn modal_layout_expands_centered_and_clamps_to_work_area() {
        let wa = WinRect {
            x: 0,
            y: 0,
            width: 1920,
            height: 1040,
        };
        let cur = WinRect {
            x: 1700,
            y: 700,
            width: 300,
            height: 360,
        };
        let plan = compute_modal_window_plan(cur, Some(wa), 540, 520);
        assert_eq!(plan.width, 540);
        assert_eq!(plan.height, 520);
        assert!(plan.x + plan.width <= wa.right());
        assert!(plan.y + plan.height <= wa.bottom());
        assert!(plan.x >= wa.x && plan.y >= wa.y);
    }
}
