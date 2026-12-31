//! Pure-Rust configuration schema, normalization, atomic JSON persistence,
//! snapshot, portfolio history, alarm history, and backup/restore.
//! 100% compatible with Python `%APPDATA%\StockWidget\config.json`.
//! Zero Tauri imports.

use crate::themes::{builtin_palettes, clean_custom_themes, custom_themes_to_value, normalize_hex};
use chrono::{NaiveDate, Utc};
use serde::{Deserialize, Serialize};
use serde_json::{json, Map, Value};
use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

pub const APP_NAME: &str = "StockWidget";
pub const APP_VERSION: &str = env!("CARGO_PKG_VERSION");
pub const DEFAULT_SYMBOLS: &[&str] = &["AAPL", "MSFT", "NVDA", "GOOGL", "AMZN"];
pub const MAX_SYMBOLS: usize = 20;
pub const MAX_WATCHLISTS: usize = 10;
pub const MAX_CURRENCIES: usize = 20;
pub const CASHFLOW_MAX_ENTRIES: usize = 500;
pub const MAX_LEVELS_PER_SYMBOL: usize = 8;
pub const HISTORY_MAX_ENTRIES: usize = 400;
pub const ALARM_HISTORY_MAX: usize = 100;
pub const BACKUP_VERSION: i64 = 1;
pub const BACKUP_APP: &str = "StockWidget";

/// JSON-backed StockWidget configuration, 100% compatible with Python `%APPDATA%\StockWidget\config.json`.
pub type Config = Value;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Position {
    pub qty: f64,
    pub avg: f64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub target: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub currency: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub note: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct HistoryBucket {
    pub value: f64,
    pub cost: f64,
    pub day: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct HistoryEntry {
    pub date: String,
    pub ts: f64,
    pub totals: HashMap<String, HistoryBucket>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct AlarmHistoryEntry {
    pub ts: f64,
    #[serde(default)]
    pub symbol: String,
    #[serde(default)]
    pub kind: String,
    pub message: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BackupParsed {
    pub config: Value,
    pub history: Vec<HistoryEntry>,
    pub alarm_history: Vec<AlarmHistoryEntry>,
    pub api_stats: Option<Value>,
    pub created_at: String,
    pub app_version: String,
}

pub fn now_epoch() -> f64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs_f64())
        .unwrap_or(0.0)
}

/// Resolves data directory: `SW_DATA_DIR` override -> `%APPDATA%\StockWidget` -> home fallback.
pub fn resolve_data_dir() -> PathBuf {
    if let Ok(override_dir) = std::env::var("SW_DATA_DIR") {
        let trimmed = override_dir.trim();
        if !trimmed.is_empty() {
            return PathBuf::from(trimmed);
        }
    }
    if let Ok(appdata) = std::env::var("APPDATA") {
        if !appdata.trim().is_empty() {
            return PathBuf::from(appdata).join(APP_NAME);
        }
    }
    if let Ok(home) = std::env::var("USERPROFILE").or_else(|_| std::env::var("HOME")) {
        if !home.trim().is_empty() {
            return PathBuf::from(home).join(APP_NAME);
        }
    }
    PathBuf::from(".").join(APP_NAME)
}

pub fn to_finite_f64(val: Option<&Value>) -> Option<f64> {
    let v = val?;
    match v {
        Value::Number(n) => {
            let f = n.as_f64()?;
            if f.is_finite() { Some(f) } else { None }
        }
        Value::String(s) => {
            let f = s.trim().parse::<f64>().ok()?;
            if f.is_finite() { Some(f) } else { None }
        }
        _ => None,
    }
}

pub fn to_i64(val: Option<&Value>) -> Option<i64> {
    let v = val?;
    match v {
        Value::Number(n) => n
            .as_i64()
            .or_else(|| n.as_f64().filter(|f| f.is_finite()).map(|f| f as i64)),
        Value::String(s) => s.trim().parse::<i64>().ok(),
        _ => None,
    }
}

pub fn cfg_bool(map: &Map<String, Value>, key: &str, default: bool) -> bool {
    let Some(v) = map.get(key) else {
        return default;
    };
    match v {
        Value::Bool(b) => *b,
        Value::Number(n) => n
            .as_f64()
            .filter(|f| f.is_finite())
            .map(|f| f != 0.0)
            .unwrap_or(default),
        Value::String(s) => match s.trim().to_lowercase().as_str() {
            "1" | "true" | "yes" | "on" | "evet" | "acik" | "açık" => true,
            "0" | "false" | "no" | "off" | "hayir" | "hayır" | "kapali" | "kapalı" => false,
            _ => default,
        },
        _ => default,
    }
}

fn exchange_prefix_suffix(prefix: &str) -> Option<&'static str> {
    match prefix {
        "NASDAQ" | "NYSE" | "AMEX" | "ARCA" | "NYSEARCA" | "BATS" | "CBOE" | "OTC" | "US" => {
            Some("")
        }
        "BIST" | "IST" | "IMKB" => Some(".IS"),
        _ => None,
    }
}

fn is_valid_symbol_pattern(sym: &str) -> bool {
    let bytes = sym.as_bytes();
    if bytes.is_empty() || bytes.len() > 12 {
        return false;
    }
    let first = bytes[0];
    if !(first.is_ascii_uppercase() || first.is_ascii_digit() || first == b'^') {
        return false;
    }
    bytes[1..].iter().all(|&b| {
        b.is_ascii_uppercase()
            || b.is_ascii_digit()
            || matches!(b, b'.' | b'-' | b'^' | b'=')
    })
}

pub fn clean_symbol(value: &str) -> Option<String> {
    let mut sym: String = value
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_ascii_uppercase();
    if let Some((prefix, rest)) = sym.split_once(':') {
        let suffix = exchange_prefix_suffix(prefix)?;
        if rest.is_empty() {
            return None;
        }
        sym = if suffix.is_empty() || rest.ends_with(suffix) {
            rest.to_string()
        } else {
            format!("{rest}{suffix}")
        };
    }
    if let Some((head, tail)) = sym.rsplit_once('.') {
        if !head.is_empty() && tail.len() == 1 {
            sym = format!("{head}-{tail}");
        }
    }
    if is_valid_symbol_pattern(&sym) {
        Some(sym)
    } else {
        None
    }
}

pub fn symbol_candidates(value: &str) -> Vec<String> {
    let Some(sym) = clean_symbol(value) else {
        return Vec::new();
    };
    let mut out = vec![sym.clone()];
    let bare = !sym.contains('.') && !sym.contains('-') && !sym.contains('=') && !sym.starts_with('^');
    if bare {
        out.push(format!("{sym}.IS"));
    }
    out
}

pub fn clean_symbols(val: Option<&Value>) -> Vec<String> {
    let Some(arr) = val.and_then(Value::as_array) else {
        return DEFAULT_SYMBOLS.iter().map(|s| (*s).to_string()).collect();
    };
    let mut out = Vec::new();
    let mut seen = HashSet::new();
    for item in arr {
        if let Some(s) = item.as_str().and_then(clean_symbol) {
            if seen.insert(s.clone()) {
                out.push(s);
                if out.len() >= MAX_SYMBOLS {
                    break;
                }
            }
        }
    }
    out
}

pub fn clean_currency(value: &str) -> Option<String> {
    let cur = value.trim().to_ascii_uppercase();
    if (2..=8).contains(&cur.len()) && cur.bytes().all(|b| b.is_ascii_uppercase() || b.is_ascii_digit()) {
        Some(cur)
    } else {
        None
    }
}

pub fn clean_positions(val: Option<&Value>) -> BTreeMap<String, Position> {
    let mut out = BTreeMap::new();
    let Some(obj) = val.and_then(Value::as_object) else {
        return out;
    };
    for (k, rec_val) in obj {
        let Some(sym) = clean_symbol(k) else { continue };
        let Some(rec) = rec_val.as_object() else { continue };
        let Some(qty) = to_finite_f64(rec.get("qty")) else { continue };
        let Some(avg) = to_finite_f64(rec.get("avg")) else { continue };
        if qty <= 0.0 || avg < 0.0 || qty > 1e12 || avg > 1e12 {
            continue;
        }
        let target = to_finite_f64(rec.get("target")).filter(|&t| t > 0.0 && t <= 1e12);
        let currency = rec.get("currency").and_then(Value::as_str).and_then(clean_currency);
        let note = rec
            .get("note")
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(|s| s.chars().take(120).collect());
        out.insert(
            sym,
            Position {
                qty,
                avg,
                target,
                currency,
                note,
            },
        );
    }
    out
}

pub fn clean_cash(val: Option<&Value>) -> BTreeMap<String, f64> {
    let mut out = BTreeMap::new();
    let Some(obj) = val.and_then(Value::as_object) else {
        return out;
    };
    for (k, raw_amount) in obj {
        if out.len() >= MAX_CURRENCIES {
            break;
        }
        let Some(cur) = clean_currency(k) else { continue };
        let Some(amount) = to_finite_f64(Some(raw_amount)) else { continue };
        if amount == 0.0 || amount.abs() > 1e12 {
            continue;
        }
        out.insert(cur, amount);
    }
    out
}

pub fn clean_cashflow_entries(val: Option<&Value>, allow_negative: bool) -> Vec<Value> {
    let arr_opt = match val {
        Some(Value::Object(obj)) => obj.get("entries").and_then(Value::as_array),
        Some(Value::Array(arr)) => Some(arr),
        _ => None,
    };
    let Some(arr) = arr_opt else {
        return Vec::new();
    };
    let mut rows: Vec<(String, String, Value)> = Vec::new();
    for rec_val in arr {
        if rows.len() >= CASHFLOW_MAX_ENTRIES {
            break;
        }
        let Some(rec) = rec_val.as_object() else { continue };
        let Some(date_str) = rec.get("date").and_then(Value::as_str) else { continue };
        let Ok(day) = NaiveDate::parse_from_str(date_str.trim(), "%Y-%m-%d") else { continue };
        let Some(amount) = to_finite_f64(rec.get("amount")) else { continue };
        let Some(cur) = rec.get("currency").and_then(Value::as_str).and_then(clean_currency) else {
            continue;
        };
        if amount == 0.0 || amount.abs() > 1e12 || (!allow_negative && amount < 0.0) {
            continue;
        }
        let mut clean = Map::new();
        let iso = day.format("%Y-%m-%d").to_string();
        clean.insert("date".into(), Value::String(iso.clone()));
        clean.insert("amount".into(), json!(amount));
        clean.insert("currency".into(), Value::String(cur));
        let sym_str = rec
            .get("symbol")
            .and_then(Value::as_str)
            .and_then(clean_symbol);
        if let Some(ref sym) = sym_str {
            clean.insert("symbol".into(), Value::String(sym.clone()));
        }
        if let Some(note) = rec.get("note").and_then(Value::as_str) {
            let trimmed: String = note.split_whitespace().collect::<Vec<_>>().join(" ");
            if !trimmed.is_empty() {
                clean.insert(
                    "note".into(),
                    Value::String(trimmed.chars().take(120).collect()),
                );
            }
        }
        rows.push((iso, sym_str.unwrap_or_default(), Value::Object(clean)));
    }
    rows.sort_by(|a, b| a.0.cmp(&b.0).then_with(|| a.1.cmp(&b.1)));
    rows.into_iter().map(|(_, _, v)| v).collect()
}

pub fn clean_watchlists(val: Option<&Value>) -> BTreeMap<String, Vec<String>> {
    let mut out = BTreeMap::new();
    let Some(obj) = val.and_then(Value::as_object) else {
        return out;
    };
    for (name, syms_val) in obj {
        if out.len() >= MAX_WATCHLISTS {
            break;
        }
        let trimmed = name.trim();
        if trimmed.is_empty()
            || trimmed.chars().count() > 24
            || trimmed.chars().any(|c| (c as u32) < 32)
        {
            continue;
        }
        let Some(arr) = syms_val.as_array() else { continue };
        let mut cleaned = Vec::new();
        let mut seen = HashSet::new();
        for item in arr {
            if let Some(sym) = item.as_str().and_then(clean_symbol) {
                if seen.insert(sym.clone()) {
                    cleaned.push(sym);
                    if cleaned.len() >= MAX_SYMBOLS {
                        break;
                    }
                }
            }
        }
        if !cleaned.is_empty() {
            out.insert(trimmed.to_string(), cleaned);
        }
    }
    out
}

pub fn clean_symbol_groups(val: Option<&Value>, allowed_symbols: &HashSet<String>) -> BTreeMap<String, String> {
    let mut out = BTreeMap::new();
    let Some(obj) = val.and_then(Value::as_object) else {
        return out;
    };
    for (k, g_val) in obj {
        let Some(sym) = clean_symbol(k) else { continue };
        if !allowed_symbols.contains(&sym) {
            continue;
        }
        let Some(name) = g_val.as_str().map(str::trim).filter(|s| !s.is_empty()) else {
            continue;
        };
        out.insert(sym, name.chars().take(24).collect());
    }
    out
}

pub fn clean_symbol_colors(val: Option<&Value>, allowed_symbols: &HashSet<String>) -> BTreeMap<String, String> {
    let mut out = BTreeMap::new();
    let Some(obj) = val.and_then(Value::as_object) else {
        return out;
    };
    for (k, c_val) in obj {
        let Some(sym) = clean_symbol(k) else { continue };
        if !allowed_symbols.contains(&sym) {
            continue;
        }
        let Some(text) = c_val.as_str().map(str::trim) else { continue };
        if text.len() == 7 && text.starts_with('#') && text[1..].bytes().all(|b| b.is_ascii_hexdigit()) {
            out.insert(sym, text.to_ascii_uppercase());
        }
    }
    out
}

pub fn clean_alarms(val: Option<&Value>) -> BTreeMap<String, Value> {
    let mut out = BTreeMap::new();
    let Some(obj) = val.and_then(Value::as_object) else {
        return out;
    };
    for (k, rec_val) in obj {
        let Some(sym) = clean_symbol(k) else { continue };
        let Some(rec) = rec_val.as_object() else { continue };
        let mut clean = Map::new();
        for field in ["above", "below", "pct", "profit", "loss"] {
            if let Some(n) = to_finite_f64(rec.get(field)).filter(|&v| v > 0.0) {
                clean.insert(field.into(), json!(n));
            }
        }
        if let Some(vol) = to_finite_f64(rec.get("vol_spike")).filter(|&v| v > 1.0) {
            clean.insert("vol_spike".into(), json!(vol.min(100.0)));
        }
        for field in ["rsi_above", "rsi_below"] {
            if let Some(n) = to_finite_f64(rec.get(field)).filter(|&v| (1.0..=99.0).contains(&v)) {
                clean.insert(field.into(), json!(n));
            }
        }
        if rec.get("sma_cross") == Some(&Value::Bool(true)) {
            clean.insert("sma_cross".into(), Value::Bool(true));
        }
        if clean.is_empty() {
            continue;
        }
        let ext = rec.get("extended") == Some(&Value::Bool(true));
        clean.insert("extended".into(), Value::Bool(ext));
        out.insert(sym, Value::Object(clean));
    }
    out
}

pub fn clean_chart_levels(val: Option<&Value>) -> BTreeMap<String, Vec<Value>> {
    let mut out = BTreeMap::new();
    let Some(obj) = val.and_then(Value::as_object) else {
        return out;
    };
    for (k, items_val) in obj {
        let Some(sym) = clean_symbol(k) else { continue };
        let Some(items) = items_val.as_array() else { continue };
        let mut bucket = Vec::new();
        let mut seen = HashSet::new();
        for rec_val in items {
            if bucket.len() >= MAX_LEVELS_PER_SYMBOL {
                break;
            }
            let Some(rec) = rec_val.as_object() else { continue };
            let Some(price) = to_finite_f64(rec.get("price")).filter(|&p| p > 0.0 && p <= 1e12) else {
                continue;
            };
            let raw_id = rec.get("id").and_then(Value::as_str).map(|s| {
                s.trim()
                    .chars()
                    .filter(|c| (*c as u32) >= 32)
                    .take(32)
                    .collect::<String>()
            });
            let lid = match raw_id {
                Some(id) if !id.is_empty() && !seen.contains(&id) => id,
                _ => {
                    let mut idx = 1usize;
                    loop {
                        let cand = format!("lvl_{idx}");
                        if !seen.contains(&cand) {
                            break cand;
                        }
                        idx += 1;
                    }
                }
            };
            seen.insert(lid.clone());
            let label = rec
                .get("label")
                .and_then(Value::as_str)
                .map(|s| {
                    let no_ctrl: String = s.chars().filter(|c| (*c as u32) >= 32).collect();
                    no_ctrl
                        .split_whitespace()
                        .collect::<Vec<_>>()
                        .join(" ")
                        .chars()
                        .take(24)
                        .collect::<String>()
                })
                .unwrap_or_default();
            let color = rec
                .get("color")
                .and_then(Value::as_str)
                .and_then(normalize_hex)
                .unwrap_or_else(|| "#e8b13f".to_string());
            bucket.push(json!({
                "id": lid,
                "price": price,
                "label": label,
                "color": color,
            }));
        }
        if !bucket.is_empty() {
            out.insert(sym, bucket);
        }
    }
    out
}

pub fn default_config() -> Value {
    let mut map = Map::new();
    let part1 = json!({
        "symbols": DEFAULT_SYMBOLS,
        "positions": {},
        "theme": "gece",
        "opacity": 0.97,
        "density": "normal",
        "always_on_top": true,
        "refresh_open": 15,
        "refresh_closed": 60,
        "pause_when_closed": false,
        "night_pause": true,
        "extended_hours": true,
        "close_to_tray": true,
        "auto_check_updates": true,
        "sort_mode": "manual",
        "portfolio_show_cost": false,
        "portfolio_base_currency": "",
        "cash": {},
        "dividends": [],
        "realized": [],
        "hide_portfolio_amount": false,
        "alarms": {},
        "chart_levels": {},
        "quiet_enabled": false,
        "quiet_start": 23,
        "quiet_end": 8,
        "focus_mode": false,
        "focus_symbol": "",
        "symbol_groups": {},
        "symbol_colors": {},
        "group_filter": "",
        "language": "tr",
        "news_enabled": true,
        "news_side": "right",
        "news_company_only": false,
        "news_density": "comfortable",
        "alloc_chart": "bar",
        "alloc_palette": "categorical",
        "treemap_color_mode": "daily",
    });
    let part2 = json!({
        "pf_chart_range": "30",
        "pf_chart_mode": "value",
        "pf_chart_fill": true,
        "pf_chart_cost": false,
        "watchlists": {},
        "alarm_sound": false,
        "refresh_profile": "normal",
        "heatmap_mode": false,
        "macro_strip": false,
        "ticker_mode": false,
        "dock_snap": true,
        "accessibility_large": false,
        "chart_log": false,
        "chart_sma": false,
        "chart_vwap": false,
        "chart_session_bands": false,
        "chart_osc_rsi": false,
        "chart_osc_macd": false,
        "last_seen_version": "",
        "custom_themes": {},
        "card_width": 300,
        "badge_style": "pill",
        "corner_radius": 14,
        "ui_font_family": "",
        "mono_font_family": "",
        "show_color_stripe": true,
        "show_sparkline": true,
        "show_spark_volume": true,
        "show_company_name": true,
        "show_row_pl": true,
        "show_portfolio_footer": true,
        "tab_strip_mode": "auto",
        "x": null,
        "y": null,
    });
    if let Value::Object(m1) = part1 {
        map.extend(m1);
    }
    if let Value::Object(m2) = part2 {
        map.extend(m2);
    }
    Value::Object(map)
}

/// Normalizes raw JSON config matching Python `config_store.normalize_config`.
pub fn normalize_config(raw: Option<&Value>) -> Value {
    let mut map = default_config()
        .as_object()
        .cloned()
        .unwrap_or_default();
    if let Some(Value::Object(input)) = raw {
        for (k, v) in input {
            map.insert(k.clone(), v.clone());
        }
    }

    let symbols = clean_symbols(map.get("symbols"));
    let sym_set: HashSet<String> = symbols.iter().cloned().collect();
    map.insert("symbols".into(), json!(symbols));

    let custom_themes = clean_custom_themes(map.get("custom_themes"));
    let valid_builtins = builtin_palettes();
    let theme_ok = map
        .get("theme")
        .and_then(Value::as_str)
        .is_some_and(|t| valid_builtins.contains_key(t) || custom_themes.contains_key(t));
    if !theme_ok {
        map.insert("theme".into(), json!("gece"));
    }
    map.insert("custom_themes".into(), custom_themes_to_value(&custom_themes));

    let opacity = to_finite_f64(map.get("opacity"))
        .unwrap_or(0.97)
        .clamp(0.6, 1.0);
    map.insert("opacity".into(), json!(opacity));

    if !matches!(map.get("density").and_then(Value::as_str), Some("normal" | "compact")) {
        map.insert("density".into(), json!("normal"));
    }

    let positions = clean_positions(map.get("positions"));
    map.insert("positions".into(), json!(positions));

    let cash = clean_cash(map.get("cash"));
    map.insert("cash".into(), json!(cash));

    let dividends = clean_cashflow_entries(map.get("dividends"), false);
    map.insert("dividends".into(), Value::Array(dividends));

    let realized = clean_cashflow_entries(map.get("realized"), true);
    map.insert("realized".into(), Value::Array(realized));

    let alarms = clean_alarms(map.get("alarms"));
    map.insert("alarms".into(), json!(alarms));

    let levels = clean_chart_levels(map.get("chart_levels"));
    map.insert("chart_levels".into(), json!(levels));

    let groups = clean_symbol_groups(map.get("symbol_groups"), &sym_set);
    let group_values: HashSet<String> = groups.values().cloned().collect();
    map.insert("symbol_groups".into(), json!(groups));

    let colors = clean_symbol_colors(map.get("symbol_colors"), &sym_set);
    map.insert("symbol_colors".into(), json!(colors));

    map.insert("quiet_enabled".into(), json!(cfg_bool(&map, "quiet_enabled", false)));
    for (k, def) in [("quiet_start", 23i64), ("quiet_end", 8i64)] {
        let v = to_i64(map.get(k)).unwrap_or(def).clamp(0, 23);
        map.insert(k.into(), json!(v));
    }

    map.insert("focus_mode".into(), json!(cfg_bool(&map, "focus_mode", false)));
    let focus_sym = map
        .get("focus_symbol")
        .and_then(Value::as_str)
        .and_then(clean_symbol)
        .filter(|s| sym_set.contains(s))
        .unwrap_or_default();
    map.insert("focus_symbol".into(), json!(focus_sym));

    let gf = map
        .get("group_filter")
        .and_then(Value::as_str)
        .filter(|g| !g.is_empty() && group_values.contains(*g))
        .unwrap_or("")
        .to_string();
    map.insert("group_filter".into(), json!(gf));

    if !matches!(map.get("language").and_then(Value::as_str), Some("tr" | "en")) {
        map.insert("language".into(), json!("tr"));
    }

    for (k, def) in [
        ("news_enabled", true),
        ("news_company_only", false),
        ("portfolio_show_cost", false),
        ("hide_portfolio_amount", false),
        ("always_on_top", true),
        ("close_to_tray", true),
        ("auto_check_updates", true),
        ("pause_when_closed", false),
        ("night_pause", true),
        ("extended_hours", true),
        ("heatmap_mode", false),
        ("macro_strip", false),
        ("ticker_mode", false),
        ("alarm_sound", false),
        ("pf_chart_fill", true),
        ("pf_chart_cost", false),
        ("dock_snap", true),
        ("accessibility_large", false),
        ("chart_log", false),
        ("chart_sma", false),
        ("chart_vwap", false),
        ("chart_session_bands", false),
        ("chart_osc_rsi", false),
        ("chart_osc_macd", false),
        ("show_color_stripe", true),
        ("show_sparkline", true),
        ("show_spark_volume", true),
        ("show_company_name", true),
        ("show_row_pl", true),
        ("show_portfolio_footer", true),
    ] {
        map.insert(k.into(), json!(cfg_bool(&map, k, def)));
    }

    if !matches!(map.get("news_side").and_then(Value::as_str), Some("left" | "right")) {
        map.insert("news_side".into(), json!("right"));
    }
    if !matches!(map.get("news_density").and_then(Value::as_str), Some("comfortable" | "compact")) {
        map.insert("news_density".into(), json!("comfortable"));
    }
    if !matches!(
        map.get("sort_mode").and_then(Value::as_str),
        Some("manual" | "change" | "symbol" | "value")
    ) {
        map.insert("sort_mode".into(), json!("manual"));
    }

    let watchlists = clean_watchlists(map.get("watchlists"));
    map.insert("watchlists".into(), json!(watchlists));

    if !matches!(
        map.get("alloc_chart").and_then(Value::as_str),
        Some("bar" | "pie" | "donut" | "treemap")
    ) {
        map.insert("alloc_chart".into(), json!("bar"));
    }
    if !matches!(
        map.get("alloc_palette").and_then(Value::as_str),
        Some("categorical" | "symbol" | "accent" | "performance")
    ) {
        map.insert("alloc_palette".into(), json!("categorical"));
    }
    if !matches!(
        map.get("treemap_color_mode").and_then(Value::as_str),
        Some("daily" | "pl")
    ) {
        map.insert("treemap_color_mode".into(), json!("daily"));
    }

    let base_cur = map
        .get("portfolio_base_currency")
        .and_then(Value::as_str)
        .map(|s| s.trim().to_ascii_uppercase())
        .filter(|s| matches!(s.as_str(), "" | "USD" | "TRY" | "EUR"))
        .unwrap_or_default();
    map.insert("portfolio_base_currency".into(), json!(base_cur));

    if !matches!(
        map.get("tab_strip_mode").and_then(Value::as_str),
        Some("auto" | "watchlists" | "groups" | "off")
    ) {
        map.insert("tab_strip_mode".into(), json!("auto"));
    }

    let pf_range = match map.get("pf_chart_range") {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Number(n)) => n.to_string(),
        _ => "30".to_string(),
    };
    let pf_range_clean = if matches!(pf_range.as_str(), "7" | "30" | "90" | "all") {
        pf_range
    } else {
        "30".to_string()
    };
    map.insert("pf_chart_range".into(), json!(pf_range_clean));

    if !matches!(
        map.get("pf_chart_mode").and_then(Value::as_str),
        Some("value" | "pct" | "return")
    ) {
        map.insert("pf_chart_mode".into(), json!("value"));
    }
    if !matches!(
        map.get("refresh_profile").and_then(Value::as_str),
        Some("auto" | "sakin" | "calm" | "normal" | "aktif" | "active")
    ) {
        map.insert("refresh_profile".into(), json!("normal"));
    }

    let cw = to_i64(map.get("card_width")).unwrap_or(300).clamp(240, 380);
    map.insert("card_width".into(), json!(cw));

    if !matches!(
        map.get("badge_style").and_then(Value::as_str),
        Some("pill" | "square" | "minimal")
    ) {
        map.insert("badge_style".into(), json!("pill"));
    }

    let cr = to_i64(map.get("corner_radius")).unwrap_or(14).clamp(0, 18);
    map.insert("corner_radius".into(), json!(cr));

    for k in ["ui_font_family", "mono_font_family"] {
        let s = map
            .get(k)
            .and_then(Value::as_str)
            .map(|x| x.trim().chars().take(48).collect::<String>())
            .unwrap_or_default();
        map.insert(k.into(), json!(s));
    }
    let lsv = map
        .get("last_seen_version")
        .and_then(Value::as_str)
        .map(|x| x.trim().chars().take(24).collect::<String>())
        .unwrap_or_default();
    map.insert("last_seen_version".into(), json!(lsv));

    for (k, def) in [("refresh_open", 15i64), ("refresh_closed", 60i64)] {
        let v = to_i64(map.get(k)).unwrap_or(def).clamp(1, 1440);
        map.insert(k.into(), json!(v));
    }

    for k in ["x", "y"] {
        let v = to_i64(map.get(k)).map(|n| json!(n)).unwrap_or(Value::Null);
        map.insert(k.into(), v);
    }

    Value::Object(map)
}

/// Atomic JSON writer: writes to a temp file in the same directory, syncs, then renames.
pub fn atomic_write_json(path: &Path, payload: &Value, pretty: bool) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            fs::create_dir_all(parent).map_err(|e| format!("Dizin oluşturulamadı: {e}"))?;
        }
    }
    let pid = std::process::id();
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    let tmp_name = format!(
        "{}.{}.{}.tmp",
        path.file_name().and_then(|s| s.to_str()).unwrap_or("data.json"),
        pid,
        nanos
    );
    let tmp_path = path.with_file_name(tmp_name);
    let bytes = if pretty {
        serde_json::to_vec_pretty(payload)
    } else {
        serde_json::to_vec(payload)
    }
    .map_err(|e| format!("JSON serileştirme hatası: {e}"))?;

    fs::write(&tmp_path, bytes).map_err(|e| format!("Geçici dosya yazılamadı: {e}"))?;
    if let Err(e) = fs::rename(&tmp_path, path) {
        // On Windows, rename over existing file can occasionally fail if locked; fallback copy+remove
        if fs::copy(&tmp_path, path).is_ok() {
            let _ = fs::remove_file(&tmp_path);
            return Ok(());
        }
        let _ = fs::remove_file(&tmp_path);
        return Err(format!("Dosya değiştirilemedi: {e}"));
    }
    Ok(())
}

pub fn read_config_file(path: &Path) -> (Value, bool) {
    let bak = PathBuf::from(format!("{}.bak", path.display()));
    for (idx, cand) in [path.to_path_buf(), bak].into_iter().enumerate() {
        if !cand.exists() {
            continue;
        }
        let Ok(raw_text) = fs::read_to_string(&cand) else {
            continue;
        };
        let stripped = raw_text.trim_start_matches('\u{feff}');
        if let Ok(val @ Value::Object(_)) = serde_json::from_str::<Value>(stripped) {
            return (val, idx == 1);
        }
    }
    (Value::Object(Map::new()), false)
}

pub fn write_config_file(path: &Path, cfg: &Value, make_backup: bool) -> Result<(), String> {
    if make_backup && path.exists() {
        let bak = PathBuf::from(format!("{}.bak", path.display()));
        let _ = fs::copy(path, bak);
    }
    atomic_write_json(path, cfg, true)
}

// --- Portfolio History ---

pub fn clean_history(raw: Option<&Value>) -> Vec<HistoryEntry> {
    let arr_opt = match raw {
        Some(Value::Object(obj)) => obj.get("entries").and_then(Value::as_array),
        Some(Value::Array(arr)) => Some(arr),
        _ => None,
    };
    let Some(arr) = arr_opt else {
        return Vec::new();
    };
    let mut seen = HashSet::new();
    let mut out = Vec::new();
    for rec in arr {
        let Some(obj) = rec.as_object() else { continue };
        let Some(date_s) = obj.get("date").and_then(Value::as_str) else { continue };
        let Ok(day) = NaiveDate::parse_from_str(date_s.trim(), "%Y-%m-%d") else { continue };
        let iso = day.format("%Y-%m-%d").to_string();
        if seen.contains(&iso) {
            continue;
        }
        let Some(totals_obj) = obj.get("totals").and_then(Value::as_object) else { continue };
        let mut clean_totals = HashMap::new();
        for (cur, b_val) in totals_obj {
            let Some(b) = b_val.as_object() else { continue };
            let Some(val) = to_finite_f64(b.get("value")).filter(|&v| v >= 0.0) else { continue };
            let cost = to_finite_f64(b.get("cost")).unwrap_or(0.0);
            let day_chg = to_finite_f64(b.get("day")).unwrap_or(0.0);
            let cur_key: String = cur.chars().take(8).collect();
            clean_totals.insert(
                cur_key,
                HistoryBucket {
                    value: val,
                    cost,
                    day: day_chg,
                },
            );
        }
        if clean_totals.is_empty() {
            continue;
        }
        seen.insert(iso.clone());
        out.push(HistoryEntry {
            date: iso,
            ts: to_finite_f64(obj.get("ts")).unwrap_or(0.0),
            totals: clean_totals,
        });
    }
    out.sort_by(|a, b| a.date.cmp(&b.date));
    if out.len() > HISTORY_MAX_ENTRIES {
        out.drain(0..out.len() - HISTORY_MAX_ENTRIES);
    }
    out
}

pub fn record_history(
    entries: &[HistoryEntry],
    totals: &HashMap<String, HistoryBucket>,
    day_override: Option<NaiveDate>,
) -> Vec<HistoryEntry> {
    if totals.is_empty() {
        return entries.to_vec();
    }
    let iso = day_override
        .unwrap_or_else(|| Utc::now().date_naive())
        .format("%Y-%m-%d")
        .to_string();
    if let Some(existing) = entries.iter().find(|e| e.date == iso) {
        if &existing.totals == totals {
            return entries.to_vec();
        }
    }
    let mut kept: Vec<HistoryEntry> = entries
        .iter()
        .filter(|e| e.date != iso)
        .cloned()
        .collect();
    kept.push(HistoryEntry {
        date: iso,
        ts: now_epoch(),
        totals: totals.clone(),
    });
    kept.sort_by(|a, b| a.date.cmp(&b.date));
    if kept.len() > HISTORY_MAX_ENTRIES {
        kept.drain(0..kept.len() - HISTORY_MAX_ENTRIES);
    }
    kept
}

pub fn load_history_file(path: &Path) -> Vec<HistoryEntry> {
    fs::read_to_string(path)
        .ok()
        .and_then(|s| serde_json::from_str::<Value>(&s).ok())
        .map(|v| clean_history(Some(&v)))
        .unwrap_or_default()
}

pub fn save_history_file(path: &Path, entries: &[HistoryEntry]) -> Result<(), String> {
    atomic_write_json(path, &json!({ "entries": entries }), false)
}

// --- Alarm History ---

pub fn clean_alarm_history(raw: Option<&Value>) -> Vec<AlarmHistoryEntry> {
    let arr_opt = match raw {
        Some(Value::Object(obj)) => obj.get("entries").and_then(Value::as_array),
        Some(Value::Array(arr)) => Some(arr),
        _ => None,
    };
    let Some(arr) = arr_opt else {
        return Vec::new();
    };
    let mut out = Vec::new();
    for rec in arr {
        let Some(obj) = rec.as_object() else { continue };
        let Some(msg) = obj.get("message").and_then(Value::as_str).map(str::trim).filter(|s| !s.is_empty()) else {
            continue;
        };
        let Some(ts) = to_finite_f64(obj.get("ts")) else { continue };
        let symbol = obj
            .get("symbol")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_string();
        let kind = obj
            .get("kind")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_string();
        out.push(AlarmHistoryEntry {
            ts,
            symbol,
            kind,
            message: msg.chars().take(300).collect(),
        });
    }
    out.sort_by(|a, b| a.ts.partial_cmp(&b.ts).unwrap_or(std::cmp::Ordering::Equal));
    if out.len() > ALARM_HISTORY_MAX {
        out.drain(0..out.len() - ALARM_HISTORY_MAX);
    }
    out
}

pub fn append_alarm_history(
    entries: &[AlarmHistoryEntry],
    new_events: &[AlarmHistoryEntry],
) -> Vec<AlarmHistoryEntry> {
    let mut out = entries.to_vec();
    for ev in new_events {
        out.push(AlarmHistoryEntry {
            ts: ev.ts,
            symbol: ev.symbol.clone(),
            kind: ev.kind.clone(),
            message: ev.message.chars().take(300).collect(),
        });
    }
    if out.len() > ALARM_HISTORY_MAX {
        out.drain(0..out.len() - ALARM_HISTORY_MAX);
    }
    out
}

pub fn load_alarm_history_file(path: &Path) -> Vec<AlarmHistoryEntry> {
    fs::read_to_string(path)
        .ok()
        .and_then(|s| serde_json::from_str::<Value>(&s).ok())
        .map(|v| clean_alarm_history(Some(&v)))
        .unwrap_or_default()
}

pub fn save_alarm_history_file(path: &Path, entries: &[AlarmHistoryEntry]) -> Result<(), String> {
    atomic_write_json(path, &json!({ "entries": entries }), false)
}

// --- Full Backup & Restore (Python compatible) ---

pub fn build_backup_payload(
    cfg: &Value,
    history: &[HistoryEntry],
    alarm_history: &[AlarmHistoryEntry],
    app_version: &str,
) -> Value {
    let created_at = Utc::now().to_rfc3339_opts(chrono::SecondsFormat::Secs, true);
    json!({
        "app": BACKUP_APP,
        "backup_version": BACKUP_VERSION,
        "created_at": created_at,
        "app_version": app_version,
        "config": cfg,
        "history": { "entries": history },
        "alarm_history": { "entries": alarm_history },
        "api_stats": null,
    })
}

pub fn parse_backup_payload(raw: &Value) -> Result<BackupParsed, String> {
    let obj = raw
        .as_object()
        .ok_or_else(|| "Yedek kökü nesne değil.".to_string())?;
    if obj.get("app").and_then(Value::as_str) != Some(BACKUP_APP) {
        return Err("Dosya StockWidget yedeği değil.".to_string());
    }
    let version = to_i64(obj.get("backup_version"));
    if version != Some(BACKUP_VERSION) {
        return Err(format!("Desteklenmeyen yedek sürümü: {:?}", obj.get("backup_version")));
    }
    let raw_cfg = obj
        .get("config")
        .filter(|v| v.is_object())
        .ok_or_else(|| "Yedekte geçerli config bölümü yok.".to_string())?;
    let cfg = normalize_config(Some(raw_cfg));
    let history = clean_history(obj.get("history"));
    let alarm_history = clean_alarm_history(obj.get("alarm_history"));
    let created_at = obj
        .get("created_at")
        .and_then(Value::as_str)
        .unwrap_or("")
        .chars()
        .take(64)
        .collect();
    let app_version = obj
        .get("app_version")
        .and_then(Value::as_str)
        .unwrap_or("")
        .chars()
        .take(40)
        .collect();
    Ok(BackupParsed {
        config: cfg,
        history,
        alarm_history,
        api_stats: obj.get("api_stats").cloned(),
        created_at,
        app_version,
    })
}

#[cfg(test)]
pub(crate) fn test_temp_dir() -> tempfile::TempDir {
    tempfile::tempdir().unwrap_or_else(|_| {
        let base = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("target").join("test-tmp");
        let _ = fs::create_dir_all(&base);
        tempfile::tempdir_in(base).expect("isolated test tempdir in target/test-tmp")
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn symbol_normalization_matches_python() {
        assert_eq!(clean_symbol(" aapl "), Some("AAPL".into()));
        assert_eq!(clean_symbol("NASDAQ:AAPL"), Some("AAPL".into()));
        assert_eq!(clean_symbol("BIST:ASELS"), Some("ASELS.IS".into()));
        assert_eq!(clean_symbol("BRK.B"), Some("BRK-B".into()));
        assert_eq!(clean_symbol("THYAO.IS"), Some("THYAO.IS".into()));
        assert_eq!(clean_symbol("BTC-USD"), Some("BTC-USD".into()));
        assert_eq!(clean_symbol("^GSPC"), Some("^GSPC".into()));
        assert_eq!(clean_symbol("BAD:SYM"), None);
        assert_eq!(symbol_candidates("ASELS"), vec!["ASELS", "ASELS.IS"]);
        assert_eq!(symbol_candidates("BTC-USD"), vec!["BTC-USD"]);
    }

    #[test]
    fn normalize_config_roundtrips_and_clamps() {
        let raw = json!({
            "symbols": ["aapl", "BIST:THYAO", "AAPL"],
            "theme": "nonexistent",
            "opacity": 0.2,
            "card_width": 999,
            "corner_radius": -5,
            "refresh_open": 0,
            "language": "en",
            "portfolio_base_currency": "try",
            "positions": {
                "aapl": { "qty": 10, "avg": 150.5, "target": 220, "note": "long" },
                "BAD": { "qty": -1, "avg": 10 }
            },
            "alarms": {
                "AAPL": { "above": 250, "rsi_above": 75, "extended": true }
            },
            "chart_levels": {
                "aapl": [{ "price": 190.5, "label": "Destek", "color": "#3DDC84" }]
            }
        });
        let cfg = normalize_config(Some(&raw));
        assert_eq!(cfg["symbols"], json!(["AAPL", "THYAO.IS"]));
        assert_eq!(cfg["theme"], json!("gece"));
        assert_eq!(cfg["opacity"], json!(0.6));
        assert_eq!(cfg["card_width"], json!(380));
        assert_eq!(cfg["corner_radius"], json!(0));
        assert_eq!(cfg["refresh_open"], json!(1));
        assert_eq!(cfg["language"], json!("en"));
        assert_eq!(cfg["portfolio_base_currency"], json!("TRY"));
        assert!(cfg["positions"]["AAPL"].is_object());
        assert!(cfg["positions"]["BAD"].is_null());
        assert_eq!(cfg["alarms"]["AAPL"]["above"], json!(250.0));
        assert_eq!(cfg["chart_levels"]["AAPL"][0]["color"], json!("#3ddc84"));
    }

    #[test]
    fn atomic_config_and_backup_isolated_in_tempdir() {
        let dir = test_temp_dir();
        let cfg_path = dir.path().join("config.json");
        let cfg = normalize_config(Some(&json!({"theme": "neon", "symbols": ["NVDA"]})));
        write_config_file(&cfg_path, &cfg, true).unwrap();

        let (loaded, from_bak) = read_config_file(&cfg_path);
        assert!(!from_bak);
        assert_eq!(loaded["theme"], json!("neon"));

        // Corrupt primary, verify .bak recovery
        write_config_file(&cfg_path, &cfg, true).unwrap();
        fs::write(&cfg_path, "{broken json").unwrap();
        let (recovered, from_bak) = read_config_file(&cfg_path);
        assert!(from_bak);
        assert_eq!(recovered["theme"], json!("neon"));

        // Backup roundtrip
        let backup = build_backup_payload(&cfg, &[], &[], APP_VERSION);
        let parsed = parse_backup_payload(&backup).unwrap();
        assert_eq!(parsed.config["theme"], json!("neon"));
    }
}
