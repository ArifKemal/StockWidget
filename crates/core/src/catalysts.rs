//! Pure-Rust upcoming Earnings & Ex-Dividend catalysts calendar with 12h disk
//! cache and HTTP 429 rate-limit protection. Zero Tauri imports.

use crate::config::{atomic_write_json, now_epoch, to_finite_f64};
use crate::quotes::{fetch_fundamentals, parse_date_ts_value, FundamentalsData, MarketCaches};
use chrono::{TimeZone, Utc};
use reqwest::Client;
use serde::{Deserialize, Serialize};
use serde_json::{json, Map, Value};
use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::Path;
use std::time::Duration;

pub const CATALYSTS_CACHE_TTL: f64 = 12.0 * 3600.0;
pub const CATALYSTS_CACHE_FILENAME: &str = "catalysts-cache.json";
pub const CATALYSTS_PACE_MS: u64 = 350;

const CRYPTO_QUOTE_SUFFIXES: &[&str] = &[
    "USD", "USDT", "USDC", "TRY", "EUR", "GBP", "JPY", "CAD", "AUD", "CHF", "CNY", "HKD", "KRW",
    "INR", "BRL", "BTC", "ETH", "BNB", "BUSD",
];

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct CatalystItem {
    pub kind: String,
    pub symbol: String,
    pub date_ts: f64,
    pub date_iso: String,
    pub date_str: String,
    pub days_away: i64,
    pub bucket: String,
    pub eps_est: Option<f64>,
    pub detail: Option<String>,
    pub label: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct CatalystRecord {
    pub symbol: String,
    pub earnings_date: Option<f64>,
    pub earnings_eps: Option<f64>,
    pub ex_dividend_date: Option<f64>,
}

pub fn is_catalyst_eligible(symbol: &str) -> bool {
    let sym = symbol.trim().to_ascii_uppercase();
    if sym.is_empty() || sym.starts_with('^') || sym.contains('=') {
        return false;
    }
    if let Some((head, tail)) = sym.rsplit_once('-') {
        if !head.is_empty() && CRYPTO_QUOTE_SUFFIXES.contains(&tail) {
            return false;
        }
    }
    true
}

pub fn extract_symbol_catalysts(
    symbol: &str,
    rec: &CatalystRecord,
    now_ts: Option<f64>,
) -> Vec<CatalystItem> {
    let sym = symbol.trim().to_ascii_uppercase();
    if sym.is_empty() {
        return Vec::new();
    }
    let now_val = now_ts.unwrap_or_else(now_epoch);
    let Some(now_dt) = Utc.timestamp_opt(now_val.floor() as i64, 0).single() else {
        return Vec::new();
    };
    let today = now_dt.date_naive();
    let mut items = Vec::new();

    let bucket_for = |days: i64| -> String {
        if days <= 7 {
            "week".to_string()
        } else if days <= 30 {
            "month".to_string()
        } else {
            "later".to_string()
        }
    };

    if let Some(ets) = rec.earnings_date.filter(|v| v.is_finite() && *v > 0.0) {
        if let Some(ev_dt) = Utc.timestamp_opt(ets.floor() as i64, 0).single() {
            let ev_day = ev_dt.date_naive();
            let days_away = (ev_day - today).num_days();
            if days_away >= -1 {
                let iso = ev_day.format("%Y-%m-%d").to_string();
                let eps = rec.earnings_eps.filter(|v| v.is_finite());
                let detail = eps.map(|e| format!("EPS ~{e:.2}"));
                items.push(CatalystItem {
                    kind: "earnings".to_string(),
                    symbol: sym.clone(),
                    date_ts: ets,
                    date_iso: iso.clone(),
                    date_str: iso,
                    days_away,
                    bucket: bucket_for(days_away),
                    eps_est: eps,
                    detail,
                    label: "Bilanço".to_string(),
                });
            }
        }
    }

    if let Some(ex_ts) = rec.ex_dividend_date.filter(|v| v.is_finite() && *v > 0.0) {
        if let Some(ev_dt) = Utc.timestamp_opt(ex_ts.floor() as i64, 0).single() {
            let ev_day = ev_dt.date_naive();
            let days_away = (ev_day - today).num_days();
            if days_away >= -1 {
                let iso = ev_day.format("%Y-%m-%d").to_string();
                items.push(CatalystItem {
                    kind: "ex_div".to_string(),
                    symbol: sym,
                    date_ts: ex_ts,
                    date_iso: iso.clone(),
                    date_str: iso,
                    days_away,
                    bucket: bucket_for(days_away),
                    eps_est: None,
                    detail: None,
                    label: "Temettü (Ex-Div)".to_string(),
                });
            }
        }
    }

    items.sort_by(|a, b| {
        a.days_away
            .cmp(&b.days_away)
            .then_with(|| a.date_ts.partial_cmp(&b.date_ts).unwrap_or(std::cmp::Ordering::Equal))
            .then_with(|| a.symbol.cmp(&b.symbol))
            .then_with(|| a.kind.cmp(&b.kind))
    });
    items
}

pub fn load_catalysts_cache(
    path: &Path,
    ttl: f64,
    now: Option<f64>,
) -> HashMap<String, (f64, CatalystRecord)> {
    let Ok(text) = fs::read_to_string(path) else {
        return HashMap::new();
    };
    let Ok(Value::Object(root)) = serde_json::from_str::<Value>(&text) else {
        return HashMap::new();
    };
    let Some(Value::Object(entries)) = root.get("entries") else {
        return HashMap::new();
    };
    let current = now.unwrap_or_else(now_epoch);
    let mut out = HashMap::new();
    for (raw_sym, rec) in entries {
        let sym = raw_sym.trim().to_ascii_uppercase();
        if sym.is_empty() {
            continue;
        }
        let Some(ts) = to_finite_f64(rec.get("ts")).filter(|&t| t > 0.0) else {
            continue;
        };
        if current - ts >= ttl || ts > current + 300.0 {
            continue;
        }
        let Some(data) = rec.get("data").and_then(Value::as_object) else {
            continue;
        };
        out.insert(
            sym.clone(),
            (
                ts,
                CatalystRecord {
                    symbol: sym,
                    earnings_date: parse_date_ts_value(data.get("earnings_date")),
                    earnings_eps: to_finite_f64(data.get("earnings_eps")),
                    ex_dividend_date: parse_date_ts_value(data.get("ex_dividend_date")),
                },
            ),
        );
    }
    out
}

pub fn save_catalysts_cache(path: &Path, entries: &HashMap<String, (f64, CatalystRecord)>) {
    let mut map = Map::new();
    for (sym, (ts, rec)) in entries {
        map.insert(
            sym.clone(),
            json!({
                "ts": ts,
                "data": {
                    "symbol": rec.symbol,
                    "earnings_date": rec.earnings_date,
                    "earnings_eps": rec.earnings_eps,
                    "ex_dividend_date": rec.ex_dividend_date,
                }
            }),
        );
    }
    let _ = atomic_write_json(path, &json!({ "entries": map }), false);
}

fn record_from_fundamentals(f: &FundamentalsData) -> CatalystRecord {
    CatalystRecord {
        symbol: f.symbol.clone(),
        earnings_date: f.earnings_date,
        earnings_eps: f.earnings_eps,
        ex_dividend_date: f.ex_dividend_date,
    }
}

pub async fn fetch_catalysts_for_symbols(
    client: &Client,
    caches: &MarketCaches,
    data_dir: &Path,
    symbols: &[String],
    force: bool,
) -> Vec<CatalystItem> {
    let now_val = now_epoch();
    let mut eligible = Vec::new();
    let mut seen = HashSet::new();
    for raw in symbols {
        let sym = raw.trim().to_ascii_uppercase();
        if !sym.is_empty() && is_catalyst_eligible(&sym) && seen.insert(sym.clone()) {
            eligible.push(sym);
        }
    }
    let cache_path = data_dir.join(CATALYSTS_CACHE_FILENAME);
    let mut disk_entries = load_catalysts_cache(&cache_path, CATALYSTS_CACHE_TTL, Some(now_val));
    let mut to_fetch = Vec::new();
    let mut dirty = false;

    for sym in &eligible {
        if !force && disk_entries.contains_key(sym) {
            continue;
        }
        if !force {
            if let Some(mem) = caches.get_cached_fundamentals(sym) {
                disk_entries.insert(sym.clone(), (now_val, record_from_fundamentals(&mem)));
                dirty = true;
                continue;
            }
        }
        to_fetch.push(sym.clone());
    }

    for (idx, sym) in to_fetch.iter().enumerate() {
        if idx > 0 {
            tokio::time::sleep(Duration::from_millis(CATALYSTS_PACE_MS)).await;
        }
        match fetch_fundamentals(client, caches, sym, force).await {
            Ok(fund) => {
                disk_entries.insert(sym.clone(), (now_val, record_from_fundamentals(&fund)));
                dirty = true;
            }
            Err(e) if e.contains("429") => break,
            Err(_) => continue,
        }
    }

    if dirty {
        save_catalysts_cache(&cache_path, &disk_entries);
    }

    let mut items = Vec::new();
    for sym in &eligible {
        if let Some((_, rec)) = disk_entries.get(sym) {
            items.extend(extract_symbol_catalysts(sym, rec, Some(now_val)));
        }
    }
    items.sort_by(|a, b| {
        a.days_away
            .cmp(&b.days_away)
            .then_with(|| a.date_ts.partial_cmp(&b.date_ts).unwrap_or(std::cmp::Ordering::Equal))
            .then_with(|| a.symbol.cmp(&b.symbol))
            .then_with(|| a.kind.cmp(&b.kind))
    });
    items
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn catalyst_eligibility_and_extraction() {
        assert!(is_catalyst_eligible("AAPL"));
        assert!(is_catalyst_eligible("THYAO.IS"));
        assert!(is_catalyst_eligible("BRK-B"));
        assert!(!is_catalyst_eligible("BTC-USD"));
        assert!(!is_catalyst_eligible("^VIX"));
        assert!(!is_catalyst_eligible("USDTRY=X"));

        let now = Utc.with_ymd_and_hms(2026, 4, 10, 12, 0, 0).unwrap().timestamp() as f64;
        let earn = Utc.with_ymd_and_hms(2026, 4, 15, 0, 0, 0).unwrap().timestamp() as f64;
        let ex_div = Utc.with_ymd_and_hms(2026, 4, 20, 0, 0, 0).unwrap().timestamp() as f64;
        let rec = CatalystRecord {
            symbol: "AAPL".into(),
            earnings_date: Some(earn),
            earnings_eps: Some(1.65),
            ex_dividend_date: Some(ex_div),
        };
        let items = extract_symbol_catalysts("AAPL", &rec, Some(now));
        assert_eq!(items.len(), 2);
        assert_eq!(items[0].kind, "earnings");
        assert_eq!(items[0].days_away, 5);
        assert_eq!(items[1].kind, "ex_div");
        assert_eq!(items[1].days_away, 10);

        let dir = crate::config::test_temp_dir();
        let path = dir.path().join(CATALYSTS_CACHE_FILENAME);
        let mut map = HashMap::new();
        map.insert("AAPL".into(), (now, rec));
        save_catalysts_cache(&path, &map);
        let loaded = load_catalysts_cache(&path, CATALYSTS_CACHE_TTL, Some(now + 100.0));
        assert!(loaded.contains_key("AAPL"));
    }
}
