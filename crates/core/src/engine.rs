//! Unified Tauri-free `CoreEngine` coordinating config, quotes, macro strip,
//! FX rates, palettes, alarm history, caches, and snapshot persistence.

use crate::catalysts::{fetch_catalysts_for_symbols, CatalystItem};
use crate::chart_math::{compute_correlation_result, CorrelationResult};
use crate::config::{
    append_alarm_history, build_backup_payload, clean_positions, clean_symbols,
    load_alarm_history_file, load_history_file, normalize_config, parse_backup_payload,
    read_config_file, record_history, resolve_data_dir, save_alarm_history_file,
    save_history_file, write_config_file, AlarmHistoryEntry, Config, HistoryEntry, APP_VERSION,
};
use crate::format::{compute_portfolio_summary, PortfolioSummary};
use crate::market_time::{
    build_market_summary, crypto_phase, exchange_profile, market_phase, market_state_phase,
    tr_phase, MarketSummary,
};
use crate::portfolio::{
    evaluate_alarm, expand_fx_aliases, export_portfolio_csv as build_portfolio_csv,
    fetch_fx_rates as fetch_fx_rates_impl, is_quiet_time_now, load_fx_cache,
    parse_portfolio_csv_text, portfolio_by_currency, seed_rates_from_quotes, AlarmState,
    CsvImportPreview, FX_CACHE_TTL,
};
use crate::quotes::{
    build_http_client, fetch_fundamentals as fetch_fundamentals_impl,
    fetch_macro_quotes as fetch_macro_quotes_impl, fetch_news as fetch_news_impl,
    fetch_quote_with_fallback, fetch_series as fetch_series_impl, load_snapshot_file,
    resolve_symbol as resolve_symbol_impl, save_snapshot_file, FundamentalsData, MarketCaches,
    NewsItem, Quote, ResolveResult, SeriesData,
};
use crate::sec_xray::{fetch_sec_xray as fetch_sec_xray_impl, SecXrayCache};
use crate::themes::{
    all_palettes, derive_theme_with_wcag, extract_palette_from_image_path,
    extract_palette_from_wallpaper, theme_order_with_customs, ExtractedTheme, PaletteMap,
    ThemeDerived,
};
use reqwest::Client;
use serde_json::{Map, Value};
use std::collections::HashMap;
use std::path::PathBuf;
use std::sync::{Mutex, RwLock};
use std::time::Duration;

pub const CONFIG_FILENAME: &str = "config.json";
pub const SNAPSHOT_FILENAME: &str = "snapshot.json";
pub const HISTORY_FILENAME: &str = "portfolio-history.json";
pub const ALARM_HISTORY_FILENAME: &str = "alarm-history.json";
pub const FX_CACHE_FILENAME: &str = "fx-cache.json";

/// Shared, thread-safe domain engine for StockWidget (GPUI or any Rust frontend).
pub struct CoreEngine {
    pub data_dir: PathBuf,
    pub http: Client,
    cfg: RwLock<Config>,
    cfg_from_backup: Mutex<bool>,
    quotes: RwLock<HashMap<String, Quote>>,
    macro_quotes: RwLock<HashMap<String, Quote>>,
    fx_rates: RwLock<HashMap<String, f64>>,
    palettes: RwLock<HashMap<String, PaletteMap>>,
    history: RwLock<Vec<HistoryEntry>>,
    alarm_history: RwLock<Vec<AlarmHistoryEntry>>,
    alarm_state: Mutex<AlarmState>,
    last_snapshot_ts: RwLock<Option<f64>>,
    pub market_caches: MarketCaches,
    pub sec_cache: SecXrayCache,
    pub refresh_notify: tokio::sync::Notify,
}

impl CoreEngine {
    /// Loads engine state from an explicit data directory (safe for isolated tests).
    pub fn load(data_dir: PathBuf) -> Self {
        let cfg_path = data_dir.join(CONFIG_FILENAME);
        let (raw_cfg, from_bak) = read_config_file(&cfg_path);
        let cfg = normalize_config(Some(&raw_cfg));
        let symbols = clean_symbols(cfg.get("symbols"));
        let palettes = all_palettes(cfg.get("custom_themes"));
        let (quotes, snap_ts) = load_snapshot_file(&data_dir.join(SNAPSHOT_FILENAME), &symbols);
        let history = load_history_file(&data_dir.join(HISTORY_FILENAME));
        let alarm_history = load_alarm_history_file(&data_dir.join(ALARM_HISTORY_FILENAME));
        let (mut fx_rates, _) =
            load_fx_cache(&data_dir.join(FX_CACHE_FILENAME), FX_CACHE_TTL, None);
        fx_rates.extend(seed_rates_from_quotes(&quotes));

        Self {
            data_dir,
            http: build_http_client(),
            cfg: RwLock::new(cfg),
            cfg_from_backup: Mutex::new(from_bak),
            quotes: RwLock::new(quotes),
            macro_quotes: RwLock::new(HashMap::new()),
            fx_rates: RwLock::new(fx_rates),
            palettes: RwLock::new(palettes),
            history: RwLock::new(history),
            alarm_history: RwLock::new(alarm_history),
            alarm_state: Mutex::new(AlarmState::default()),
            last_snapshot_ts: RwLock::new(snap_ts),
            market_caches: MarketCaches::default(),
            sec_cache: SecXrayCache::default(),
            refresh_notify: tokio::sync::Notify::new(),
        }
    }

    /// Loads engine state from the default StockWidget data directory (`SW_DATA_DIR` or `%APPDATA%\StockWidget`).
    pub fn load_default() -> Self {
        Self::load(resolve_data_dir())
    }

    // --- State accessors ---

    pub fn config(&self) -> Config {
        self.cfg
            .read()
            .map(|g| g.clone())
            .unwrap_or_else(|_| normalize_config(None))
    }

    pub fn config_from_backup(&self) -> bool {
        self.cfg_from_backup.lock().map(|g| *g).unwrap_or(false)
    }

    pub fn quotes(&self) -> HashMap<String, Quote> {
        self.quotes.read().map(|g| g.clone()).unwrap_or_default()
    }

    pub fn macro_quotes(&self) -> HashMap<String, Quote> {
        self.macro_quotes
            .read()
            .map(|g| g.clone())
            .unwrap_or_default()
    }

    pub fn fx_rates(&self) -> HashMap<String, f64> {
        self.fx_rates
            .read()
            .map(|g| expand_fx_aliases(&g))
            .unwrap_or_default()
    }

    pub fn palettes(&self) -> HashMap<String, PaletteMap> {
        self.palettes
            .read()
            .map(|g| g.clone())
            .unwrap_or_else(|_| all_palettes(None))
    }

    pub fn active_palette(&self) -> PaletteMap {
        let cfg = self.config();
        let key = cfg.get("theme").and_then(Value::as_str).unwrap_or("gece");
        let pals = self.palettes();
        pals.get(key)
            .cloned()
            .or_else(|| pals.get("gece").cloned())
            .unwrap_or_default()
    }

    pub fn theme_order(&self) -> Vec<String> {
        let cfg = self.config();
        theme_order_with_customs(cfg.get("custom_themes"))
    }

    pub fn history(&self) -> Vec<HistoryEntry> {
        self.history.read().map(|g| g.clone()).unwrap_or_default()
    }

    pub fn alarm_history(&self) -> Vec<AlarmHistoryEntry> {
        self.alarm_history
            .read()
            .map(|g| g.clone())
            .unwrap_or_default()
    }

    pub fn last_snapshot_ts(&self) -> Option<f64> {
        self.last_snapshot_ts.read().ok().and_then(|g| *g)
    }

    pub fn language(&self) -> String {
        self.config()
            .get("language")
            .and_then(Value::as_str)
            .unwrap_or("tr")
            .to_string()
    }

    pub fn portfolio_summary(&self) -> PortfolioSummary {
        let cfg = self.config();
        let quotes = self.quotes();
        let fx = self.fx_rates();
        compute_portfolio_summary(&cfg, &quotes, &fx)
    }

    // --- Config & Snapshot persistence ---

    pub fn save_config(&self, raw_cfg: &Config) -> Result<Config, String> {
        let normalized = normalize_config(Some(raw_cfg));
        let path = self.data_dir.join(CONFIG_FILENAME);
        write_config_file(&path, &normalized, true)?;
        let next_palettes = all_palettes(normalized.get("custom_themes"));
        if let Ok(mut g) = self.cfg.write() {
            *g = normalized.clone();
        }
        if let Ok(mut p) = self.palettes.write() {
            *p = next_palettes;
        }
        if let Ok(mut b) = self.cfg_from_backup.lock() {
            *b = false;
        }
        Ok(normalized)
    }

    pub fn save_config_patch(&self, patch: &Map<String, Value>) -> Result<Config, String> {
        let mut merged = self.config();
        if let Some(obj) = merged.as_object_mut() {
            for (k, v) in patch {
                obj.insert(k.clone(), v.clone());
            }
        }
        self.save_config(&merged)
    }

    pub fn save_snapshot(&self) {
        let quotes = self.quotes();
        if !quotes.is_empty() {
            save_snapshot_file(&self.data_dir.join(SNAPSHOT_FILENAME), &quotes);
            if let Ok(mut ts) = self.last_snapshot_ts.write() {
                *ts = Some(crate::config::now_epoch());
            }
        }
    }

    pub fn load_snapshot(&self) -> HashMap<String, Quote> {
        let symbols = clean_symbols(self.config().get("symbols"));
        let (loaded, ts) = load_snapshot_file(&self.data_dir.join(SNAPSHOT_FILENAME), &symbols);
        if !loaded.is_empty() {
            if let Ok(mut g) = self.quotes.write() {
                *g = loaded.clone();
            }
            let seeded = seed_rates_from_quotes(&loaded);
            if !seeded.is_empty() {
                if let Ok(mut fx) = self.fx_rates.write() {
                    fx.extend(seeded);
                }
            }
        }
        if let Ok(mut st) = self.last_snapshot_ts.write() {
            *st = ts;
        }
        loaded
    }

    // --- Market Summary & Scheduling ---

    pub fn market_summary(&self) -> MarketSummary {
        let cfg = self.config();
        let quotes = self.quotes();
        let symbols = clean_symbols(cfg.get("symbols"));
        let extended = cfg
            .get("extended_hours")
            .and_then(Value::as_bool)
            .unwrap_or(true);
        let meta_map: HashMap<String, (&str, &str, &str, &str, &str)> = quotes
            .iter()
            .map(|(k, q)| {
                (
                    k.clone(),
                    (
                        q.exchange_code.as_str(),
                        q.exchange.as_str(),
                        q.timezone.as_str(),
                        q.instrument_type.as_str(),
                        q.market_state.as_str(),
                    ),
                )
            })
            .collect();
        build_market_summary(&symbols, &meta_map, extended)
    }

    pub fn is_any_market_active(&self) -> bool {
        let cfg = self.config();
        let symbols = clean_symbols(cfg.get("symbols"));
        if symbols.is_empty() {
            return false;
        }
        let quotes = self.quotes();
        symbols.iter().any(|sym| {
            let phase = if let Some(q) = quotes.get(sym) {
                let p = exchange_profile(
                    &q.exchange_code,
                    &q.exchange,
                    &q.timezone,
                    &q.instrument_type,
                    sym,
                );
                match p {
                    "tr" => tr_phase(),
                    "crypto" => Some(crypto_phase()),
                    "us" => market_phase(),
                    _ => market_state_phase(&q.market_state),
                }
            } else {
                let p = exchange_profile("", "", "", "", sym);
                match p {
                    "tr" => tr_phase(),
                    "crypto" => Some(crypto_phase()),
                    _ => market_phase(),
                }
            };
            phase.is_some()
        })
    }

    pub fn refresh_interval_secs(&self, is_open: bool) -> u64 {
        let cfg = self.config();
        if is_open {
            let profile = cfg
                .get("refresh_profile")
                .and_then(Value::as_str)
                .unwrap_or("normal");
            match profile {
                "sakin" | "calm" => return 30 * 60,
                "aktif" | "active" => return 5 * 60,
                "auto" => {
                    let n = clean_symbols(cfg.get("symbols")).len().max(1);
                    let mins = (((2 * n) as f64 / 5.0).ceil() as u64 * 5).clamp(15, 45);
                    return mins * 60;
                }
                _ => {}
            }
        }
        let key = if is_open {
            "refresh_open"
        } else {
            "refresh_closed"
        };
        let default = if is_open { 15u64 } else { 60u64 };
        let mins = cfg
            .get(key)
            .and_then(Value::as_u64)
            .unwrap_or(default)
            .max(1);
        mins * 60
    }

    // --- Async Network & Refresh Methods ---

    pub async fn refresh_quotes(&self, force: bool) -> Result<HashMap<String, Quote>, String> {
        let (merged, _) = self.refresh_quotes_with_alarms(force).await?;
        Ok(merged)
    }

    /// Refreshes all configured symbols, persists snapshot & portfolio history,
    /// evaluates alarms (respecting quiet hours), and returns `(merged_quotes, notify_alarms)`.
    pub async fn refresh_quotes_with_alarms(
        &self,
        _force: bool,
    ) -> Result<(HashMap<String, Quote>, Vec<AlarmHistoryEntry>), String> {
        let cfg = self.config();
        let symbols = clean_symbols(cfg.get("symbols"));
        let extended = cfg
            .get("extended_hours")
            .and_then(Value::as_bool)
            .unwrap_or(true);

        let mut fetched: HashMap<String, Quote> = HashMap::new();
        for (idx, sym) in symbols.iter().enumerate() {
            if idx > 0 {
                tokio::time::sleep(Duration::from_millis(350)).await;
            }
            match fetch_quote_with_fallback(&self.http, sym, extended).await {
                Ok(q) => {
                    fetched.insert(sym.clone(), q);
                }
                Err((Some(429), _)) => break,
                Err(_) => continue,
            }
        }

        let merged = {
            let mut guard = self
                .quotes
                .write()
                .map_err(|_| "quotes lock error".to_string())?;
            for (sym, q) in &fetched {
                guard.insert(sym.clone(), q.clone());
            }
            guard.clone()
        };

        let mut notify_events = Vec::new();
        if !fetched.is_empty() {
            save_snapshot_file(&self.data_dir.join(SNAPSHOT_FILENAME), &merged);
            if let Ok(mut ts) = self.last_snapshot_ts.write() {
                *ts = Some(crate::config::now_epoch());
            }

            let seeded = seed_rates_from_quotes(&fetched);
            if !seeded.is_empty() {
                if let Ok(mut fx) = self.fx_rates.write() {
                    fx.extend(seeded);
                }
            }

            let positions = clean_positions(cfg.get("positions"));
            let totals = portfolio_by_currency(&positions, &merged, extended);
            if !totals.is_empty() {
                let mut updated_opt = None;
                if let Ok(mut h) = self.history.write() {
                    let next = record_history(&h, &totals, None);
                    if next != *h {
                        *h = next.clone();
                        updated_opt = Some(next);
                    }
                }
                if let Some(updated) = updated_opt {
                    let _ = save_history_file(&self.data_dir.join(HISTORY_FILENAME), &updated);
                }
            }

            let mut triggered = Vec::new();
            if let Some(alarms) = cfg.get("alarms").and_then(Value::as_object) {
                if let Ok(mut st) = self.alarm_state.lock() {
                    for (sym, rule) in alarms {
                        if let Some(info) = merged.get(sym) {
                            let rule_ext = rule
                                .get("extended")
                                .and_then(Value::as_bool)
                                .unwrap_or(false);
                            let pos = positions.get(sym);
                            triggered.extend(evaluate_alarm(
                                sym,
                                info,
                                rule,
                                &mut st,
                                extended && rule_ext,
                                pos,
                            ));
                        }
                    }
                }
            }

            if !triggered.is_empty() {
                if let Ok(mut ah) = self.alarm_history.write() {
                    let next = append_alarm_history(&ah, &triggered);
                    *ah = next.clone();
                    let _ = save_alarm_history_file(
                        &self.data_dir.join(ALARM_HISTORY_FILENAME),
                        &next,
                    );
                }
                let quiet_enabled = cfg
                    .get("quiet_enabled")
                    .and_then(Value::as_bool)
                    .unwrap_or(false);
                let q_start = cfg.get("quiet_start").and_then(Value::as_i64).unwrap_or(23);
                let q_end = cfg.get("quiet_end").and_then(Value::as_i64).unwrap_or(8);
                if !(quiet_enabled && is_quiet_time_now(q_start, q_end)) {
                    notify_events = triggered;
                }
            }
        }

        Ok((merged, notify_events))
    }

    pub async fn resolve_symbol(&self, raw: &str) -> ResolveResult {
        resolve_symbol_impl(&self.http, raw).await
    }

    /// Resolves any symbol or company query and fetches a full live [`Quote`]
    /// for quick overview without adding it to the persisted watchlist config.
    pub async fn preview_symbol(&self, raw: &str) -> Result<Quote, String> {
        let trimmed = raw.trim();
        if trimmed.is_empty() {
            return Err("Empty symbol query".to_string());
        }
        let resolved = self.resolve_symbol(trimmed).await;
        let sym = match resolved.symbol.filter(|s| !s.is_empty()) {
            Some(s) if resolved.ok => s,
            _ => {
                return Err(resolved
                    .error
                    .unwrap_or_else(|| format!("Symbol not found: {trimmed}")));
            }
        };
        let extended = self
            .config()
            .get("extended_hours")
            .and_then(Value::as_bool)
            .unwrap_or(true);
        let quote = fetch_quote_with_fallback(&self.http, &sym, extended)
            .await
            .map_err(|(_, msg)| msg)?;
        if let Ok(mut g) = self.quotes.write() {
            g.insert(sym.clone(), quote.clone());
        }
        Ok(quote)
    }

    pub async fn fetch_macro_quotes(&self, force: bool) -> Result<HashMap<String, Quote>, String> {
        let fetched = fetch_macro_quotes_impl(&self.http, &self.market_caches, force).await?;
        if !fetched.is_empty() {
            if let Ok(mut g) = self.macro_quotes.write() {
                *g = fetched.clone();
            }
            let seeded = seed_rates_from_quotes(&fetched);
            if !seeded.is_empty() {
                if let Ok(mut fx) = self.fx_rates.write() {
                    fx.extend(seeded);
                }
            }
        }
        Ok(fetched)
    }

    pub async fn fetch_fx_rates(
        &self,
        currencies: &[String],
        base_currency: &str,
        force: bool,
    ) -> HashMap<String, f64> {
        let existing = self.fx_rates.read().map(|g| g.clone()).unwrap_or_default();
        let cache_path = self.data_dir.join(FX_CACHE_FILENAME);
        let updated = fetch_fx_rates_impl(
            &self.http,
            currencies,
            base_currency,
            &existing,
            Some(&cache_path),
            force,
        )
        .await;
        if let Ok(mut g) = self.fx_rates.write() {
            *g = updated.clone();
        }
        expand_fx_aliases(&updated)
    }

    pub async fn fetch_series(
        &self,
        symbol: &str,
        tf: &str,
        force: bool,
    ) -> Result<SeriesData, String> {
        let extended = self
            .config()
            .get("extended_hours")
            .and_then(Value::as_bool)
            .unwrap_or(true);
        fetch_series_impl(
            &self.http,
            &self.market_caches,
            symbol,
            tf,
            force,
            extended,
        )
        .await
    }

    pub async fn fetch_series_with_opts(
        &self,
        symbol: &str,
        tf: &str,
        force: bool,
        include_prepost: bool,
    ) -> Result<SeriesData, String> {
        fetch_series_impl(
            &self.http,
            &self.market_caches,
            symbol,
            tf,
            force,
            include_prepost,
        )
        .await
    }

    pub async fn fetch_news(
        &self,
        symbol: &str,
        company_only: bool,
        force: bool,
    ) -> Result<Vec<NewsItem>, String> {
        let lang = self.language();
        let company_name = self
            .quotes
            .read()
            .ok()
            .and_then(|g| g.get(symbol).map(|q| q.name.clone()))
            .unwrap_or_default();
        fetch_news_impl(
            &self.http,
            &self.market_caches,
            symbol,
            &company_name,
            &lang,
            company_only,
            force,
        )
        .await
    }

    pub async fn fetch_fundamentals(
        &self,
        symbol: &str,
        force: bool,
    ) -> Result<FundamentalsData, String> {
        fetch_fundamentals_impl(&self.http, &self.market_caches, symbol, force).await
    }

    pub async fn check_for_updates(&self) -> Result<Option<crate::updater::ReleaseInfo>, String> {
        crate::updater::check_latest_release(&self.http, crate::config::APP_VERSION).await
    }

    pub async fn download_update(
        &self,
        info: &crate::updater::ReleaseInfo,
    ) -> Result<PathBuf, String> {
        crate::updater::download_and_verify_update(&self.http, info, &self.data_dir.join("updates"))
            .await
    }

    pub async fn fetch_sec_xray(&self, symbol: &str, force: bool) -> Value {
        let itype = self
            .quotes
            .read()
            .ok()
            .and_then(|g| g.get(symbol).map(|q| q.instrument_type.clone()))
            .unwrap_or_default();
        fetch_sec_xray_impl(
            &self.http,
            &self.sec_cache,
            &self.data_dir,
            symbol,
            force,
            &itype,
        )
        .await
    }

    pub async fn fetch_catalysts(&self, force: bool) -> Vec<CatalystItem> {
        let symbols = clean_symbols(self.config().get("symbols"));
        fetch_catalysts_for_symbols(
            &self.http,
            &self.market_caches,
            &self.data_dir,
            &symbols,
            force,
        )
        .await
    }

    pub async fn compute_correlations(&self, top_limit: usize) -> CorrelationResult {
        let symbols = clean_symbols(self.config().get("symbols"));
        let mut series = HashMap::new();
        for sym in &symbols {
            if let Ok(s) =
                fetch_series_impl(&self.http, &self.market_caches, sym, "1A", false, false).await
            {
                series.insert(sym.clone(), s.closes);
            }
        }
        compute_correlation_result(&symbols, &series, top_limit)
    }

    // --- Theme, CSV & Backup helpers ---

    pub fn derive_theme(
        &self,
        seeds: &PaletteMap,
        overrides: Option<&PaletteMap>,
    ) -> ThemeDerived {
        derive_theme_with_wcag(seeds, overrides)
    }

    pub fn extract_wallpaper_palette(&self) -> Result<ExtractedTheme, String> {
        extract_palette_from_wallpaper()
    }

    pub fn extract_image_palette(&self, path: &str) -> Result<ExtractedTheme, String> {
        extract_palette_from_image_path(path)
    }

    pub fn export_portfolio_csv(&self) -> String {
        let cfg = self.config();
        let quotes = self.quotes();
        let positions = clean_positions(cfg.get("positions"));
        let extended = cfg
            .get("extended_hours")
            .and_then(Value::as_bool)
            .unwrap_or(true);
        build_portfolio_csv(&positions, &quotes, extended)
    }

    pub fn preview_portfolio_csv(&self, csv_text: &str) -> CsvImportPreview {
        parse_portfolio_csv_text(csv_text)
    }

    pub fn export_backup(&self) -> Value {
        let cfg = self.config();
        let history = self.history();
        let alarm_history = self.alarm_history();
        build_backup_payload(&cfg, &history, &alarm_history, APP_VERSION)
    }

    pub fn import_backup(&self, raw: &Value) -> Result<Config, String> {
        let parsed = parse_backup_payload(raw)?;
        let saved = self.save_config(&parsed.config)?;
        if let Ok(mut h) = self.history.write() {
            *h = parsed.history.clone();
            let _ = save_history_file(&self.data_dir.join(HISTORY_FILENAME), &parsed.history);
        }
        if let Ok(mut ah) = self.alarm_history.write() {
            *ah = parsed.alarm_history.clone();
            let _ = save_alarm_history_file(
                &self.data_dir.join(ALARM_HISTORY_FILENAME),
                &parsed.alarm_history,
            );
        }
        Ok(saved)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn engine_isolated_load_save_snapshot_and_summary() {
        let dir = crate::config::test_temp_dir();
        let engine = CoreEngine::load(dir.path().to_path_buf());
        assert_eq!(engine.palettes().len(), 9);
        assert_eq!(engine.language(), "tr");

        let mut patch = Map::new();
        patch.insert("theme".into(), json!("slate"));
        patch.insert("language".into(), json!("en"));
        patch.insert("symbols".into(), json!(["AAPL", "THYAO.IS"]));
        let saved = engine.save_config_patch(&patch).unwrap();
        assert_eq!(saved["theme"], json!("slate"));
        assert_eq!(engine.language(), "en");
        assert_eq!(engine.active_palette()["card"], "#11151c");

        {
            let mut q = engine.quotes.write().unwrap();
            q.insert(
                "AAPL".into(),
                Quote {
                    symbol: "AAPL".into(),
                    name: "Apple Inc.".into(),
                    currency: "USD".into(),
                    price: 200.0,
                    prev_close: 195.0,
                    change_pct: 2.56,
                    change_abs: 5.0,
                    exchange_code: "NMS".into(),
                    timezone: "America/New_York".into(),
                    instrument_type: "EQUITY".into(),
                    ..Default::default()
                },
            );
        }
        engine.save_snapshot();
        assert!(dir.path().join(SNAPSHOT_FILENAME).exists());

        let reloaded = CoreEngine::load(dir.path().to_path_buf());
        assert_eq!(reloaded.config()["theme"], json!("slate"));
        assert!(reloaded.quotes().contains_key("AAPL"));
        assert!(reloaded.last_snapshot_ts().is_some());

        let summary = reloaded.market_summary();
        assert!(!summary.details.is_empty());
        assert_eq!(summary.label, "çoklu");
    }
}
