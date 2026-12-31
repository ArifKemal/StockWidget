//! StockWidget core domain library — pure Rust, zero Tauri imports.
//!
//! Provides configuration persistence, 9 built-in + custom themes (with WCAG &
//! wallpaper extraction), market calendars, chart math & indicators, portfolio
//! FX & alarms, Yahoo/Nasdaq/RSS market data, SEC EDGAR X-Ray, upcoming
//! catalysts, TR/EN i18n, display formatting, and [`engine::CoreEngine`].

pub mod catalysts;
pub mod chart_math;
pub mod config;
pub mod engine;
pub mod format;
pub mod i18n;
pub mod market_time;
pub mod portfolio;
pub mod quotes;
pub mod sec_xray;
pub mod themes;
pub mod updater;

// Convenience re-exports for GPUI app consumers
pub use catalysts::{CatalystItem, CatalystRecord};
pub use chart_math::{CorrelationResult, RangeMeasurement, TreemapRect};
pub use config::{
    AlarmHistoryEntry, BackupParsed, Config, HistoryBucket, HistoryEntry, Position, APP_NAME,
    APP_VERSION, DEFAULT_SYMBOLS,
};
pub use engine::CoreEngine;
pub use format::{
    clean_symbol_input, compute_portfolio_summary, display_change_abs, display_change_pct,
    display_price, fmt_age, fmt_age_at, fmt_chart_time, fmt_compact, fmt_money, fmt_money_opt,
    fmt_pct, fmt_pct_opt, fmt_vol, fmt_vol_opt, fx_convert, named_row_color, position_currency,
    previous_close_value, reference_close, row_stripe_color, CurrencyBucket, PortfolioSummary,
    NAMED_ROW_COLORS, ROW_STRIPE_COLORS,
};
pub use i18n::{is_en, tr};
pub use market_time::MarketSummary;
pub use portfolio::{AlarmState, CsvImportPreview};
pub use quotes::{
    DividendItem, FundamentalsData, MarketCaches, NewsItem, Quote, ResolveResult, SeriesData,
    SplitItem, MACRO_SYMBOLS,
};
pub use sec_xray::SecXrayCache;
pub use themes::{
    all_palettes, builtin_palettes, derive_palette, derive_theme_with_wcag,
    extract_palette_from_image_path, extract_palette_from_wallpaper, theme_order_with_customs,
    CustomThemeEntry, ExtractedTheme, PaletteMap, ThemeDerived, THEME_ORDER, THEME_TOKEN_KEYS,
};
pub use updater::{
    check_latest_release, download_and_verify_update, is_newer_version, parse_semver,
    parse_sha256sums, ReleaseInfo,
};
