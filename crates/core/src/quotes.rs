//! Pure-Rust market data fetching & parsing: Yahoo v8 quotes, Nasdaq fallback,
//! symbol resolution, historical series with LRU cache, Yahoo crumb+cookie
//! fundamentals (incl. calendarEvents), RSS news (Google News + Yahoo Finance),
//! and macro strip quotes. Zero Tauri imports.

use crate::config::{atomic_write_json, clean_symbol, now_epoch, symbol_candidates, to_finite_f64};
use crate::market_time::{bar_session, exchange_profile, session_epoch_range};
use chrono::{NaiveDate, NaiveDateTime, TimeZone, Utc};
use chrono_tz::America::New_York;
use reqwest::Client;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::Path;
use std::sync::Mutex;
use std::time::Duration;

pub const USER_AGENT: &str =
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36";

pub const MACRO_SYMBOLS: &[&str] = &["SPY", "QQQ", "^VIX", "USDTRY=X"];
pub const MACRO_TTL: f64 = 300.0;
pub const SERIES_CACHE_MAX: usize = 32;
pub const FUNDAMENTALS_TTL: f64 = 6.0 * 3600.0;
pub const FUNDAMENTALS_FAIL_TTL: f64 = 10.0 * 60.0;
pub const YAHOO_CRUMB_TTL: f64 = 30.0 * 60.0;
pub const NEWS_TTL: f64 = 30.0 * 60.0;
pub const NEWS_MAX: usize = 5;

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct DividendItem {
    pub ts: f64,
    pub amount: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct SplitItem {
    pub ts: f64,
    pub num: f64,
    pub den: f64,
    #[serde(default)]
    pub label: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct Quote {
    pub symbol: String,
    pub name: String,
    pub currency: String,
    pub exchange: String,
    pub exchange_code: String,
    pub market_state: String,
    pub timezone: String,
    pub instrument_type: String,
    pub quote_ts: Option<f64>,
    pub bar_ts: Option<f64>,
    pub price: f64,
    pub prev_close: f64,
    pub change_pct: f64,
    pub change_abs: f64,
    pub ext_session: Option<String>,
    pub ext_price: Option<f64>,
    pub ext_change_pct: Option<f64>,
    pub ext_change_abs: Option<f64>,
    pub open: Option<f64>,
    pub day_high: Option<f64>,
    pub day_low: Option<f64>,
    pub high_52w: Option<f64>,
    pub low_52w: Option<f64>,
    pub volume: Option<f64>,
    #[serde(default)]
    pub spark: Vec<f64>,
    #[serde(default)]
    pub spark_times: Vec<f64>,
    #[serde(default)]
    pub spark_volumes: Vec<f64>,
    #[serde(default)]
    pub spark_ohlc: Vec<[f64; 4]>,
    #[serde(default)]
    pub dividends: Vec<DividendItem>,
    #[serde(default)]
    pub splits: Vec<SplitItem>,
    pub source: String,
    pub source_label: String,
    #[serde(default)]
    pub delayed: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolveResult {
    pub ok: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub symbol: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub name: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub quote: Option<Quote>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SeriesData {
    pub symbol: String,
    pub tf: String,
    pub closes: Vec<f64>,
    pub times: Vec<f64>,
    pub volumes: Vec<f64>,
    pub ohlc: Vec<[f64; 4]>,
    pub prev_close: Option<f64>,
    pub dividends: Vec<DividendItem>,
    pub splits: Vec<SplitItem>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FundamentalsData {
    pub symbol: String,
    pub short_name: String,
    pub currency: String,
    pub trailing_pe: Option<f64>,
    pub forward_pe: Option<f64>,
    pub market_cap: Option<f64>,
    pub dividend_yield: Option<f64>,
    pub beta: Option<f64>,
    pub sector: String,
    pub industry: String,
    pub earnings_date: Option<f64>,
    pub earnings_eps: Option<f64>,
    pub ex_dividend_date: Option<f64>,
    pub fifty_two_week_high: Option<f64>,
    pub fifty_two_week_low: Option<f64>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct NewsItem {
    pub title: String,
    pub link: String,
    pub source: String,
    pub published_ts: Option<f64>,
    pub age_text: String,
}

pub fn build_http_client() -> Client {
    Client::builder()
        .user_agent(USER_AGENT)
        .cookie_store(true)
        .timeout(Duration::from_secs(12))
        .build()
        .expect("reqwest client build")
}

// --- Snapshot load / save (100% compatible with Python snapshot.json) ---

pub fn load_snapshot_file(path: &Path, symbols: &[String]) -> (HashMap<String, Quote>, Option<f64>) {
    let Ok(raw_text) = fs::read_to_string(path) else {
        return (HashMap::new(), None);
    };
    let Ok(Value::Object(root)) = serde_json::from_str::<Value>(&raw_text) else {
        return (HashMap::new(), None);
    };
    let ts = to_finite_f64(root.get("ts"));
    let Some(Value::Object(quotes_map)) = root.get("quotes") else {
        return (HashMap::new(), ts);
    };
    let now = now_epoch();
    let mut out = HashMap::new();
    for sym in symbols {
        let Some(info_val) = quotes_map.get(sym) else {
            continue;
        };
        // Normalize Python tuple-style dividends/splits to object-style if present
        let mut normalized = info_val.clone();
        if let Some(obj) = normalized.as_object_mut() {
            if let Some(Value::Array(arr)) = obj.get("dividends").cloned() {
                let divs: Vec<Value> = arr
                    .into_iter()
                    .filter_map(|item| match item {
                        Value::Array(pair) if pair.len() >= 2 => Some(json!({
                            "ts": pair[0], "amount": pair[1]
                        })),
                        Value::Object(_) => Some(item),
                        _ => None,
                    })
                    .collect();
                obj.insert("dividends".into(), Value::Array(divs));
            }
            if let Some(Value::Array(arr)) = obj.get("splits").cloned() {
                let spls: Vec<Value> = arr
                    .into_iter()
                    .filter_map(|item| match item {
                        Value::Array(triple) if triple.len() >= 3 => {
                            let num = to_finite_f64(triple.get(1)).unwrap_or(1.0);
                            let den = to_finite_f64(triple.get(2)).unwrap_or(1.0);
                            Some(json!({
                                "ts": triple[0],
                                "num": num,
                                "den": den,
                                "label": format!("{num:.0}:{den:.0}")
                            }))
                        }
                        Value::Object(_) => Some(item),
                        _ => None,
                    })
                    .collect();
                obj.insert("splits".into(), Value::Array(spls));
            }
        }
        let Ok(mut q) = serde_json::from_value::<Quote>(normalized) else {
            continue;
        };
        if !q.price.is_finite() || q.price <= 0.0 || !q.prev_close.is_finite() || q.prev_close <= 0.0
        {
            continue;
        }
        if q.symbol.is_empty() {
            q.symbol = sym.clone();
        }
        if q.name.is_empty() {
            q.name = sym.clone();
        }
        if q.source != "yahoo" && q.source != "nasdaq" {
            q.source = "yahoo".to_string();
        }
        if q.source_label.is_empty() {
            q.source_label = if q.source == "nasdaq" {
                "Nasdaq".to_string()
            } else {
                "Yahoo Finance".to_string()
            };
        }
        if q.quote_ts.is_some_and(|t| t > now + 300.0) {
            q.quote_ts = None;
        }
        if q.bar_ts.is_some_and(|t| t > now + 300.0) {
            q.bar_ts = None;
        }
        out.insert(sym.clone(), q);
    }
    (out, ts)
}

pub fn save_snapshot_file(path: &Path, quotes: &HashMap<String, Quote>) {
    if quotes.is_empty() {
        return;
    }
    let payload = json!({
        "ts": now_epoch(),
        "quotes": quotes,
    });
    let _ = atomic_write_json(path, &payload, false);
}

// --- Yahoo chart parsing ---

fn parse_dividends(events: &Value) -> Vec<DividendItem> {
    let mut out = Vec::new();
    if let Some(obj) = events.get("dividends").and_then(Value::as_object) {
        for (key, item) in obj {
            let Some(m) = item.as_object() else { continue };
            let ts = to_finite_f64(m.get("date")).or_else(|| key.parse::<f64>().ok());
            let amount = to_finite_f64(m.get("amount"));
            if let (Some(t), Some(a)) = (ts, amount) {
                if a > 0.0 {
                    out.push(DividendItem { ts: t, amount: a });
                }
            }
        }
    }
    out.sort_by(|a, b| a.ts.partial_cmp(&b.ts).unwrap_or(std::cmp::Ordering::Equal));
    if out.len() > 50 {
        out.drain(0..out.len() - 50);
    }
    out
}

fn parse_splits(events: &Value) -> Vec<SplitItem> {
    let mut out = Vec::new();
    if let Some(obj) = events.get("splits").and_then(Value::as_object) {
        for (key, item) in obj {
            let Some(m) = item.as_object() else { continue };
            let ts = to_finite_f64(m.get("date")).or_else(|| key.parse::<f64>().ok());
            let num = to_finite_f64(m.get("numerator"));
            let den = to_finite_f64(m.get("denominator"));
            if let (Some(t), Some(n), Some(d)) = (ts, num, den) {
                if n > 0.0 && d > 0.0 {
                    out.push(SplitItem {
                        ts: t,
                        num: n,
                        den: d,
                        label: format!("{n:.0}:{d:.0}"),
                    });
                }
            }
        }
    }
    out.sort_by(|a, b| a.ts.partial_cmp(&b.ts).unwrap_or(std::cmp::Ordering::Equal));
    if out.len() > 20 {
        out.drain(0..out.len() - 20);
    }
    out
}

fn str_field(v: &Value, key: &str) -> String {
    v.get(key)
        .and_then(Value::as_str)
        .unwrap_or("")
        .to_string()
}

fn is_us_meta(meta: &Value, symbol: &str) -> bool {
    let ex_code = str_field(meta, "exchangeName");
    let ex_name = str_field(meta, "fullExchangeName");
    let tz = str_field(meta, "exchangeTimezoneName");
    let itype = str_field(meta, "instrumentType");
    let profile = exchange_profile(&ex_code, &ex_name, &tz, &itype, symbol);
    if profile == "us" {
        return true;
    }
    if profile == "tr" || profile == "crypto" {
        return false;
    }
    ex_code.is_empty() && ex_name.is_empty() && tz.is_empty()
}

fn is_us_symbol(symbol: &str) -> bool {
    let upper = symbol.trim().to_ascii_uppercase();
    if upper.ends_with("=X") {
        return false;
    }
    let profile = exchange_profile("", "", "", "", &upper);
    profile == "us" || profile == "generic"
}

pub fn quote_url_at(symbol: &str, include_prepost: bool, et: Option<NaiveDateTime>) -> String {
    let (start, end) = session_epoch_range(et);
    let encoded = urlencoding::encode(symbol);
    let pp = if include_prepost { "true" } else { "false" };
    format!(
        "https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?interval=5m&period1={start}&period2={end}&events=div%2Csplits&includePrePost={pp}"
    )
}

pub fn quote_url(symbol: &str, include_prepost: bool) -> String {
    quote_url_at(symbol, include_prepost, None)
}

pub fn series_url_at(
    symbol: &str,
    tf: &str,
    include_prepost: bool,
    et: Option<NaiveDateTime>,
) -> String {
    let norm_tf = normalize_tf(tf);
    let encoded = urlencoding::encode(symbol);
    if norm_tf == "1D" && is_us_symbol(symbol) {
        let (start, end) = session_epoch_range(et);
        let pp = if include_prepost { "true" } else { "false" };
        return format!(
            "https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?interval=5m&period1={start}&period2={end}&events=div%2Csplits&includePrePost={pp}"
        );
    }
    let (rng, interval, _) = tf_params(norm_tf);
    format!(
        "https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?range={rng}&interval={interval}&events=div%2Csplits"
    )
}

pub fn series_url(symbol: &str, tf: &str, include_prepost: bool) -> String {
    series_url_at(symbol, tf, include_prepost, None)
}

pub fn parse_yahoo_quote(data: &Value, symbol: &str, include_prepost: bool) -> Result<Quote, String> {
    let res = data
        .get("chart")
        .and_then(|c| c.get("result"))
        .and_then(Value::as_array)
        .and_then(|a| a.first())
        .ok_or_else(|| "no data".to_string())?;
    let meta = res.get("meta").unwrap_or(&Value::Null);
    let events = res.get("events").unwrap_or(&Value::Null);
    let dividends = parse_dividends(events);
    let splits = parse_splits(events);

    let price = to_finite_f64(meta.get("regularMarketPrice"))
        .filter(|&p| p > 0.0)
        .ok_or_else(|| "missing price".to_string())?;
    let prev = to_finite_f64(meta.get("chartPreviousClose"))
        .or_else(|| to_finite_f64(meta.get("previousClose")))
        .filter(|&p| p > 0.0)
        .ok_or_else(|| "missing prev_close".to_string())?;

    let quote_node = res
        .get("indicators")
        .and_then(|i| i.get("quote"))
        .and_then(Value::as_array)
        .and_then(|a| a.first())
        .unwrap_or(&Value::Null);
    let empty_vec: Vec<Value> = Vec::new();
    let closes_raw = quote_node.get("close").and_then(Value::as_array).unwrap_or(&empty_vec);
    let opens_raw = quote_node.get("open").and_then(Value::as_array).unwrap_or(&empty_vec);
    let highs_raw = quote_node.get("high").and_then(Value::as_array).unwrap_or(&empty_vec);
    let lows_raw = quote_node.get("low").and_then(Value::as_array).unwrap_or(&empty_vec);
    let vols_raw = quote_node.get("volume").and_then(Value::as_array).unwrap_or(&empty_vec);
    let stamps_raw = res.get("timestamp").and_then(Value::as_array).unwrap_or(&empty_vec);

    let mut rows: Vec<(Option<f64>, f64, f64, f64, f64, f64)> = Vec::new();
    for i in 0..closes_raw.len() {
        let Some(c) = to_finite_f64(closes_raw.get(i)) else {
            continue;
        };
        let o = to_finite_f64(opens_raw.get(i)).unwrap_or(c);
        let h = to_finite_f64(highs_raw.get(i)).unwrap_or(o).max(o).max(c);
        let lo = to_finite_f64(lows_raw.get(i)).unwrap_or(o).min(o).min(c);
        let ts = to_finite_f64(stamps_raw.get(i));
        let vol = to_finite_f64(vols_raw.get(i)).unwrap_or(0.0);
        rows.push((ts, c, o, h, lo, vol));
    }

    let us_ex = is_us_meta(meta, symbol);
    if !include_prepost && us_ex {
        rows.retain(|r| r.0.is_none_or(|ts| bar_session(ts).is_none()));
    }

    let last_bar_ts = rows.last().and_then(|r| r.0);
    let mut ext_session: Option<String> = None;
    let mut ext_price: Option<f64> = None;
    let mut ext_change_pct: Option<f64> = None;
    let mut ext_change_abs: Option<f64> = None;
    if include_prepost && us_ex {
        if let Some(last) = rows.last() {
            if let Some(sess) = last.0.and_then(bar_session) {
                ext_session = Some(sess.to_string());
                ext_price = Some(last.1);
                ext_change_pct = Some((last.1 / price - 1.0) * 100.0);
                ext_change_abs = Some(last.1 - price);
            }
        }
    }

    if rows.len() > 60 {
        let step = (rows.len() - 1) as f64 / 59.0;
        let mut seen_idx = HashSet::new();
        let mut sampled = Vec::with_capacity(60);
        for i in 0..60 {
            let idx = ((i as f64) * step).round() as usize;
            if idx < rows.len() && seen_idx.insert(idx) {
                sampled.push(rows[idx]);
            }
        }
        rows = sampled;
    }

    let spark: Vec<f64> = rows.iter().map(|r| r.1).collect();
    let spark_times: Vec<f64> = if rows.first().and_then(|r| r.0).is_some() {
        rows.iter().filter_map(|r| r.0).collect()
    } else {
        Vec::new()
    };
    let spark_volumes: Vec<f64> = rows.iter().map(|r| r.5).collect();
    let spark_ohlc: Vec<[f64; 4]> = rows.iter().map(|r| [r.2, r.3, r.4, r.1]).collect();

    let day_high = to_finite_f64(meta.get("regularMarketDayHigh")).or_else(|| {
        highs_raw
            .iter()
            .filter_map(|v| to_finite_f64(Some(v)))
            .reduce(f64::max)
    });
    let day_low = to_finite_f64(meta.get("regularMarketDayLow")).or_else(|| {
        lows_raw
            .iter()
            .filter_map(|v| to_finite_f64(Some(v)))
            .reduce(f64::min)
    });
    let open = opens_raw.iter().find_map(|v| to_finite_f64(Some(v)));
    let volume = to_finite_f64(meta.get("regularMarketVolume")).or_else(|| {
        let sum: f64 = vols_raw.iter().filter_map(|v| to_finite_f64(Some(v))).sum();
        if sum > 0.0 { Some(sum) } else { None }
    });

    let name = meta
        .get("shortName")
        .or_else(|| meta.get("longName"))
        .and_then(Value::as_str)
        .filter(|s| !s.is_empty())
        .unwrap_or(symbol)
        .to_string();
    let currency = meta
        .get("currency")
        .and_then(Value::as_str)
        .filter(|s| !s.is_empty())
        .unwrap_or("USD")
        .to_string();
    let exchange = meta
        .get("fullExchangeName")
        .or_else(|| meta.get("exchangeName"))
        .and_then(Value::as_str)
        .unwrap_or("")
        .to_string();

    Ok(Quote {
        symbol: symbol.to_string(),
        name,
        currency,
        exchange,
        exchange_code: str_field(meta, "exchangeName"),
        market_state: str_field(meta, "marketState"),
        timezone: str_field(meta, "exchangeTimezoneName"),
        instrument_type: str_field(meta, "instrumentType"),
        quote_ts: to_finite_f64(meta.get("regularMarketTime")),
        bar_ts: last_bar_ts,
        price,
        prev_close: prev,
        change_pct: (price / prev - 1.0) * 100.0,
        change_abs: price - prev,
        ext_session,
        ext_price,
        ext_change_pct,
        ext_change_abs,
        open,
        day_high,
        day_low,
        high_52w: to_finite_f64(meta.get("fiftyTwoWeekHigh")),
        low_52w: to_finite_f64(meta.get("fiftyTwoWeekLow")),
        volume,
        spark,
        spark_times,
        spark_volumes,
        spark_ohlc,
        dividends,
        splits,
        source: "yahoo".to_string(),
        source_label: "Yahoo Finance".to_string(),
        delayed: false,
    })
}

/// Minimum intraday bars before an early-session sparkline is considered populated.
const MIN_INTRADAY_SPARK_BARS: usize = 4;

/// Maximum trailing bars kept from the previous session when stitching an early-session sparkline.
const EARLY_SESSION_TAIL_BARS: usize = 48;

/// Stitches trailing bars from `prev_session` before `current`'s early-session bars
/// when `current` has fewer than [`MIN_INTRADAY_SPARK_BARS`] points (e.g., first
/// minutes of US Pre-Market). Keeps all parallel spark arrays (`spark`, `spark_times`,
/// `spark_volumes`, `spark_ohlc`) aligned and deduplicates overlapping timestamps.
pub fn merge_early_session_spark(current: &mut Quote, prev_session: &Quote) {
    if current.spark.len() >= MIN_INTRADAY_SPARK_BARS || prev_session.spark.len() < 2 {
        return;
    }
    let first_cur_ts = current.spark_times.first().copied();
    let prev_len = prev_session
        .spark
        .len()
        .min(prev_session.spark_times.len());
    if prev_len < 2 {
        return;
    }

    // Collect previous bars strictly earlier than the first current bar (or all if current is empty)
    let mut keep_indices: Vec<usize> = (0..prev_len)
        .filter(|&i| match first_cur_ts {
            Some(t0) => prev_session.spark_times[i] < t0 - 1.0,
            None => true,
        })
        .collect();
    if keep_indices.len() > EARLY_SESSION_TAIL_BARS {
        let drop_n = keep_indices.len() - EARLY_SESSION_TAIL_BARS;
        keep_indices.drain(0..drop_n);
    }
    if keep_indices.is_empty() {
        return;
    }

    let mut closes = Vec::with_capacity(keep_indices.len() + current.spark.len());
    let mut times = Vec::with_capacity(keep_indices.len() + current.spark_times.len());
    let mut vols = Vec::with_capacity(keep_indices.len() + current.spark_volumes.len());
    let mut ohlc = Vec::with_capacity(keep_indices.len() + current.spark_ohlc.len());

    let prev_has_vols = prev_session.spark_volumes.len() == prev_session.spark.len();
    let prev_has_ohlc = prev_session.spark_ohlc.len() == prev_session.spark.len();

    for i in keep_indices {
        let c = prev_session.spark[i];
        closes.push(c);
        times.push(prev_session.spark_times[i]);
        vols.push(if prev_has_vols { prev_session.spark_volumes[i] } else { 0.0 });
        ohlc.push(if prev_has_ohlc {
            prev_session.spark_ohlc[i]
        } else {
            [c, c, c, c]
        });
    }

    let cur_has_vols = current.spark_volumes.len() == current.spark.len();
    let cur_has_ohlc = current.spark_ohlc.len() == current.spark.len();
    for i in 0..current.spark.len() {
        let c = current.spark[i];
        closes.push(c);
        if let Some(&t) = current.spark_times.get(i) {
            times.push(t);
        }
        vols.push(if cur_has_vols { current.spark_volumes[i] } else { 0.0 });
        ohlc.push(if cur_has_ohlc {
            current.spark_ohlc[i]
        } else {
            [c, c, c, c]
        });
    }

    current.spark = closes;
    current.spark_times = times;
    current.spark_volumes = vols;
    current.spark_ohlc = ohlc;
}

pub async fn fetch_yahoo_quote(
    client: &Client,
    symbol: &str,
    include_prepost: bool,
) -> Result<Quote, (Option<u16>, String)> {
    let url = quote_url(symbol, include_prepost);
    let resp = client
        .get(&url)
        .send()
        .await
        .map_err(|e| (None, format!("network error: {e}")))?;
    let status = resp.status().as_u16();
    if !resp.status().is_success() {
        return Err((Some(status), format!("HTTP {status}")));
    }
    let data: Value = resp
        .json()
        .await
        .map_err(|e| (Some(status), format!("json error: {e}")))?;
    let mut quote = parse_yahoo_quote(&data, symbol, include_prepost).map_err(|e| (Some(status), e))?;

    // Early-session guard: during the first minutes of a new session (e.g., 04:00 ET Pre-Market)
    // `range=1d` / today's period has 0–3 bars. Stitch trailing bars from `range=5d&interval=15m`
    // so sparklines and 1D charts never appear blank or as a 2-point straight line.
    if quote.spark.len() < MIN_INTRADAY_SPARK_BARS {
        let encoded = urlencoding::encode(symbol);
        let prepost = if include_prepost { "true" } else { "false" };
        let fb_url = format!(
            "https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?range=5d&interval=15m&includePrePost={prepost}"
        );
        if let Ok(fb_resp) = client.get(&fb_url).send().await {
            if fb_resp.status().is_success() {
                if let Ok(fb_data) = fb_resp.json::<Value>().await {
                    if let Ok(fb_quote) = parse_yahoo_quote(&fb_data, symbol, include_prepost) {
                        merge_early_session_spark(&mut quote, &fb_quote);
                    }
                }
            }
        }
    }

    Ok(quote)
}

// --- Nasdaq fallback ---

fn is_nasdaq_symbol(symbol: &str) -> bool {
    let s = symbol.trim();
    (1..=5).contains(&s.len()) && s.bytes().all(|b| b.is_ascii_uppercase())
}

fn parse_nasdaq_float(val: Option<&Value>) -> Option<f64> {
    let v = val?;
    if let Some(n) = v.as_f64() {
        return if n.is_finite() { Some(n) } else { None };
    }
    let s = v.as_str()?;
    let cleaned = s.trim().replace([',', '$', '%'], "");
    if cleaned.is_empty() || matches!(cleaned.as_str(), "N/A" | "--" | "None") {
        return None;
    }
    cleaned.parse::<f64>().ok().filter(|f| f.is_finite())
}

fn parse_nasdaq_et_timestamp(text: &str) -> Option<f64> {
    let trimmed = text.trim().strip_suffix(" ET").unwrap_or(text.trim());
    for fmt in ["%b %d, %Y %I:%M %p", "%b %d, %Y %H:%M"] {
        if let Ok(naive) = NaiveDateTime::parse_from_str(trimmed, fmt) {
            if let Some(dt) = New_York
                .from_local_datetime(&naive)
                .earliest()
                .or_else(|| New_York.from_local_datetime(&naive).latest())
            {
                return Some(dt.timestamp() as f64);
            }
        }
    }
    None
}

pub fn parse_nasdaq_info(payload: &Value, symbol: &str, include_prepost: bool) -> Result<Quote, String> {
    let data = payload
        .get("data")
        .and_then(Value::as_object)
        .ok_or_else(|| "Nasdaq data missing".to_string())?;
    let primary = data
        .get("primaryData")
        .and_then(Value::as_object)
        .ok_or_else(|| "Nasdaq primaryData missing".to_string())?;

    let extract = |node: &serde_json::Map<String, Value>| -> Option<(f64, f64, f64, f64)> {
        let price = parse_nasdaq_float(node.get("lastSalePrice")).filter(|&p| p > 0.0)?;
        let net = parse_nasdaq_float(node.get("netChange"));
        let mut prev = net.map(|n| price - n).unwrap_or(price);
        if prev <= 0.0 {
            prev = price;
        }
        let pct = parse_nasdaq_float(node.get("percentageChange"))
            .unwrap_or(if prev > 0.0 { (price / prev - 1.0) * 100.0 } else { 0.0 });
        Some((price, prev, pct, price - prev))
    };

    let current = extract(primary).ok_or_else(|| "Nasdaq price missing".to_string())?;
    let status = data
        .get("marketStatus")
        .and_then(Value::as_str)
        .unwrap_or("")
        .trim()
        .to_string();
    let upper = status.to_ascii_uppercase();
    let is_ext = upper.contains("PRE") || upper.contains("AFTER") || upper.contains("POST");

    let mut regular = current;
    let mut ext: Option<(f64, f64, f64, f64)> = None;
    let mut ext_session: Option<String> = None;
    if is_ext {
        if let Some(sec) = data.get("secondaryData").and_then(Value::as_object).and_then(extract) {
            regular = sec;
            if include_prepost {
                ext = Some(current);
                ext_session = Some(if upper.contains("PRE") { "pre" } else { "post" }.to_string());
            }
        }
    }

    let quote_ts = primary
        .get("lastTradeTimestamp")
        .and_then(Value::as_str)
        .and_then(parse_nasdaq_et_timestamp)
        .unwrap_or_else(now_epoch);
    let is_rt = primary.get("isRealTime").and_then(Value::as_bool).unwrap_or(false);
    let exchange = data
        .get("exchange")
        .and_then(Value::as_str)
        .unwrap_or("NASDAQ")
        .trim()
        .to_ascii_uppercase();

    Ok(Quote {
        symbol: symbol.trim().to_ascii_uppercase(),
        name: data
            .get("companyName")
            .and_then(Value::as_str)
            .unwrap_or(symbol)
            .to_string(),
        currency: "USD".to_string(),
        exchange: exchange.clone(),
        exchange_code: exchange,
        market_state: status,
        timezone: "America/New_York".to_string(),
        instrument_type: String::new(),
        quote_ts: Some(quote_ts),
        bar_ts: Some(quote_ts),
        price: regular.0,
        prev_close: regular.1,
        change_pct: regular.2,
        change_abs: regular.3,
        ext_session,
        ext_price: ext.map(|e| e.0),
        ext_change_pct: ext.map(|e| e.2),
        ext_change_abs: ext.map(|e| e.3),
        open: None,
        day_high: None,
        day_low: None,
        high_52w: None,
        low_52w: None,
        volume: parse_nasdaq_float(primary.get("volume")),
        spark: Vec::new(),
        spark_times: Vec::new(),
        spark_volumes: Vec::new(),
        spark_ohlc: Vec::new(),
        dividends: Vec::new(),
        splits: Vec::new(),
        source: "nasdaq".to_string(),
        source_label: "Nasdaq".to_string(),
        delayed: !is_rt,
    })
}

pub async fn fetch_fallback_quote(
    client: &Client,
    symbol: &str,
    include_prepost: bool,
) -> Option<Quote> {
    if !is_nasdaq_symbol(symbol) {
        return None;
    }
    let sym = symbol.trim().to_ascii_uppercase();
    for assetclass in ["stocks", "etf"] {
        let info_url = format!(
            "https://api.nasdaq.com/api/quote/{sym}/info?assetclass={assetclass}"
        );
        let resp = match client
            .get(&info_url)
            .header("Accept", "application/json, text/plain, */*")
            .send()
            .await
        {
            Ok(r) => r,
            Err(_) => continue,
        };
        if resp.status().as_u16() == 429 {
            return None;
        }
        if !resp.status().is_success() {
            continue;
        }
        let Ok(payload) = resp.json::<Value>().await else {
            continue;
        };
        let Ok(quote) = parse_nasdaq_info(&payload, &sym, include_prepost) else {
            continue;
        };
        return Some(quote);
    }
    None
}

pub async fn fetch_quote_with_fallback(
    client: &Client,
    symbol: &str,
    include_prepost: bool,
) -> Result<Quote, (Option<u16>, String)> {
    match fetch_yahoo_quote(client, symbol, include_prepost).await {
        Ok(q) => Ok(q),
        Err((Some(429), msg)) => Err((Some(429), msg)),
        Err(err) => {
            if let Some(fb) = fetch_fallback_quote(client, symbol, include_prepost).await {
                Ok(fb)
            } else {
                Err(err)
            }
        }
    }
}

pub async fn resolve_symbol(client: &Client, raw: &str) -> ResolveResult {
    let candidates = symbol_candidates(raw);
    if candidates.is_empty() {
        return ResolveResult {
            ok: false,
            symbol: None,
            name: None,
            quote: None,
            error: Some("format".to_string()),
        };
    }
    let mut had_network_err = false;
    for cand in candidates {
        match fetch_yahoo_quote(client, &cand, true).await {
            Ok(q) => {
                let name = q.name.clone();
                return ResolveResult {
                    ok: true,
                    symbol: Some(cand),
                    name: Some(name),
                    quote: Some(q),
                    error: None,
                };
            }
            Err((Some(404), _)) => continue,
            Err((Some(200), _)) => continue,
            Err((None, _)) => {
                had_network_err = true;
                break;
            }
            Err(_) => continue,
        }
    }
    ResolveResult {
        ok: false,
        symbol: None,
        name: None,
        quote: None,
        error: Some(if had_network_err { "network" } else { "notfound" }.to_string()),
    }
}

// --- Historical Series with in-memory LRU cache ---

pub fn normalize_tf(tf: &str) -> &'static str {
    match tf.trim().to_ascii_uppercase().as_str() {
        "1D" | "1G" => "1D",
        "1H" | "1W" => "1H",
        "1A" | "1M" => "1A",
        "1Y" => "1Y",
        _ => "1A",
    }
}

fn tf_params(tf: &str) -> (&'static str, &'static str, f64) {
    match normalize_tf(tf) {
        "1D" => ("1d", "5m", 5.0 * 60.0),
        "1H" => ("5d", "15m", 15.0 * 60.0),
        "1A" => ("1mo", "1d", 60.0 * 60.0),
        "1Y" => ("1y", "1d", 60.0 * 60.0),
        _ => ("1mo", "1d", 60.0 * 60.0),
    }
}

type SeriesCacheEntry = ((String, String), f64, SeriesData);
type NewsCacheMap = HashMap<(String, bool), (f64, Vec<NewsItem>)>;

pub struct MarketCaches {
    series: Mutex<Vec<SeriesCacheEntry>>,
    fundamentals: Mutex<HashMap<String, (f64, FundamentalsData)>>,
    fundamentals_fail: Mutex<HashMap<String, f64>>,
    crumb: Mutex<(String, f64)>,
    news: Mutex<NewsCacheMap>,
    macro_quotes: Mutex<(f64, HashMap<String, Quote>)>,
}

impl Default for MarketCaches {
    fn default() -> Self {
        Self {
            series: Mutex::new(Vec::new()),
            fundamentals: Mutex::new(HashMap::new()),
            fundamentals_fail: Mutex::new(HashMap::new()),
            crumb: Mutex::new((String::new(), 0.0)),
            news: Mutex::new(HashMap::new()),
            macro_quotes: Mutex::new((0.0, HashMap::new())),
        }
    }
}

fn series_cache_key(tf: &str, include_prepost: bool) -> &'static str {
    let norm_tf = normalize_tf(tf);
    if norm_tf == "1D" {
        if include_prepost { "1D:ext" } else { "1D:reg" }
    } else {
        norm_tf
    }
}

impl MarketCaches {
    pub fn get_cached_series(&self, symbol: &str, tf: &str) -> Option<SeriesData> {
        self.get_cached_series_ext(symbol, tf, true)
    }

    pub fn get_cached_series_ext(
        &self,
        symbol: &str,
        tf: &str,
        include_prepost: bool,
    ) -> Option<SeriesData> {
        let norm_tf = normalize_tf(tf);
        let cache_tf = series_cache_key(norm_tf, include_prepost);
        let (_, _, ttl) = tf_params(norm_tf);
        let now = now_epoch();
        let mut guard = self.series.lock().ok()?;
        let pos = guard
            .iter()
            .position(|(k, ts, _)| k.0 == symbol && k.1 == cache_tf && now - ts < ttl)?;
        let item = guard.remove(pos);
        let data = item.2.clone();
        guard.push(item);
        Some(data)
    }

    pub fn put_cached_series(&self, symbol: &str, tf: &str, data: SeriesData) {
        self.put_cached_series_ext(symbol, tf, true, data);
    }

    pub fn put_cached_series_ext(
        &self,
        symbol: &str,
        tf: &str,
        include_prepost: bool,
        data: SeriesData,
    ) {
        let cache_tf = series_cache_key(tf, include_prepost).to_string();
        let now = now_epoch();
        if let Ok(mut guard) = self.series.lock() {
            guard.retain(|(k, _, _)| !(k.0 == symbol && k.1 == cache_tf));
            while guard.len() >= SERIES_CACHE_MAX {
                guard.remove(0);
            }
            guard.push(((symbol.to_string(), cache_tf), now, data));
        }
    }

    pub fn get_cached_fundamentals(&self, symbol: &str) -> Option<FundamentalsData> {
        let now = now_epoch();
        let guard = self.fundamentals.lock().ok()?;
        guard
            .get(symbol)
            .filter(|(ts, _)| now - ts < FUNDAMENTALS_TTL)
            .map(|(_, d)| d.clone())
    }

    pub fn put_cached_fundamentals(&self, symbol: &str, data: FundamentalsData) {
        let now = now_epoch();
        if let Ok(mut guard) = self.fundamentals.lock() {
            guard.insert(symbol.to_string(), (now, data));
        }
        if let Ok(mut fail) = self.fundamentals_fail.lock() {
            fail.remove(symbol);
        }
    }

    pub fn is_fundamentals_recently_failed(&self, symbol: &str) -> bool {
        let now = now_epoch();
        self.fundamentals_fail
            .lock()
            .ok()
            .and_then(|g| g.get(symbol).copied())
            .is_some_and(|ts| now - ts < FUNDAMENTALS_FAIL_TTL)
    }

    pub fn mark_fundamentals_failed(&self, symbol: &str) {
        if let Ok(mut fail) = self.fundamentals_fail.lock() {
            fail.insert(symbol.to_string(), now_epoch());
        }
    }

    pub fn clear_fundamentals_cache(&self, symbol: &str) {
        if let Ok(mut g) = self.fundamentals.lock() {
            g.remove(symbol);
        }
        if let Ok(mut f) = self.fundamentals_fail.lock() {
            f.remove(symbol);
        }
    }

    pub fn get_cached_macro(&self) -> Option<HashMap<String, Quote>> {
        let now = now_epoch();
        let guard = self.macro_quotes.lock().ok()?;
        if !guard.1.is_empty() && now - guard.0 < MACRO_TTL {
            Some(guard.1.clone())
        } else {
            None
        }
    }

    pub fn put_cached_macro(&self, quotes: HashMap<String, Quote>) {
        if let Ok(mut guard) = self.macro_quotes.lock() {
            *guard = (now_epoch(), quotes);
        }
    }
}

pub fn parse_yahoo_series(data: &Value, symbol: &str, tf: &str) -> Result<SeriesData, String> {
    parse_yahoo_series_with_opts(data, symbol, tf, true)
}

pub fn parse_yahoo_series_with_opts(
    data: &Value,
    symbol: &str,
    tf: &str,
    include_prepost: bool,
) -> Result<SeriesData, String> {
    let res = data
        .get("chart")
        .and_then(|c| c.get("result"))
        .and_then(Value::as_array)
        .and_then(|a| a.first())
        .ok_or_else(|| "empty series".to_string())?;
    let meta = res.get("meta").unwrap_or(&Value::Null);
    let prev_close = to_finite_f64(meta.get("chartPreviousClose"))
        .or_else(|| to_finite_f64(meta.get("previousClose")));
    let events = res.get("events").unwrap_or(&Value::Null);
    let empty_vec: Vec<Value> = Vec::new();
    let stamps = res.get("timestamp").and_then(Value::as_array).unwrap_or(&empty_vec);
    let q = res
        .get("indicators")
        .and_then(|i| i.get("quote"))
        .and_then(Value::as_array)
        .and_then(|a| a.first())
        .unwrap_or(&Value::Null);
    let closes_raw = q.get("close").and_then(Value::as_array).unwrap_or(&empty_vec);
    let opens_raw = q.get("open").and_then(Value::as_array).unwrap_or(&empty_vec);
    let highs_raw = q.get("high").and_then(Value::as_array).unwrap_or(&empty_vec);
    let lows_raw = q.get("low").and_then(Value::as_array).unwrap_or(&empty_vec);
    let vols_raw = q.get("volume").and_then(Value::as_array).unwrap_or(&empty_vec);

    let mut pts: Vec<(f64, f64, f64, f64, f64, f64)> = Vec::new();
    for i in 0..closes_raw.len() {
        let Some(c) = to_finite_f64(closes_raw.get(i)) else { continue };
        let o = to_finite_f64(opens_raw.get(i)).unwrap_or(c);
        let h = to_finite_f64(highs_raw.get(i)).unwrap_or(o).max(o).max(c);
        let lo = to_finite_f64(lows_raw.get(i)).unwrap_or(o).min(o).min(c);
        let ts = to_finite_f64(stamps.get(i)).unwrap_or(0.0);
        let vol = to_finite_f64(vols_raw.get(i)).unwrap_or(0.0);
        pts.push((ts, c, o, h, lo, vol));
    }
    if normalize_tf(tf) == "1D" && !include_prepost && is_us_meta(meta, symbol) {
        pts.retain(|p| p.0 <= 0.0 || bar_session(p.0).is_none());
    }
    if pts.len() < 2 {
        return Err("empty series".to_string());
    }
    if pts.len() > 150 {
        let step = (pts.len() - 1) as f64 / 149.0;
        let mut seen = HashSet::new();
        let mut sampled = Vec::with_capacity(150);
        for i in 0..150 {
            let idx = ((i as f64) * step).round() as usize;
            if idx < pts.len() && seen.insert(idx) {
                sampled.push(pts[idx]);
            }
        }
        pts = sampled;
    }
    Ok(SeriesData {
        symbol: symbol.to_string(),
        tf: tf.to_string(),
        closes: pts.iter().map(|p| p.1).collect(),
        times: pts.iter().map(|p| p.0).collect(),
        volumes: pts.iter().map(|p| p.5).collect(),
        ohlc: pts.iter().map(|p| [p.2, p.3, p.4, p.1]).collect(),
        prev_close,
        dividends: parse_dividends(events),
        splits: parse_splits(events),
    })
}

pub async fn fetch_series(
    client: &Client,
    caches: &MarketCaches,
    symbol: &str,
    tf: &str,
    force: bool,
    include_prepost: bool,
) -> Result<SeriesData, String> {
    let sym = clean_symbol(symbol).unwrap_or_else(|| symbol.trim().to_ascii_uppercase());
    let norm_tf = normalize_tf(tf);
    if !force {
        if let Some(hit) = caches.get_cached_series_ext(&sym, norm_tf, include_prepost) {
            return Ok(hit);
        }
    }
    let url = series_url(&sym, norm_tf, include_prepost);
    let resp = client
        .get(&url)
        .send()
        .await
        .map_err(|e| format!("Seri alınamadı: {e}"))?;
    if !resp.status().is_success() {
        return Err(format!("HTTP {}", resp.status().as_u16()));
    }
    let payload: Value = resp
        .json()
        .await
        .map_err(|e| format!("Seri JSON hatası: {e}"))?;
    let data = parse_yahoo_series_with_opts(&payload, &sym, norm_tf, include_prepost)?;
    caches.put_cached_series_ext(&sym, norm_tf, include_prepost, data.clone());
    Ok(data)
}

// --- Fundamentals with Yahoo Crumb + Cookie ---

fn fund_num(val: Option<&Value>) -> Option<f64> {
    let v = val?;
    if let Some(obj) = v.as_object() {
        return to_finite_f64(obj.get("raw"));
    }
    to_finite_f64(Some(v))
}

fn fund_text(val: Option<&Value>) -> String {
    let Some(v) = val else { return String::new() };
    let inner = if let Some(obj) = v.as_object() {
        obj.get("fmt").or_else(|| obj.get("raw"))
    } else {
        Some(v)
    };
    inner
        .and_then(Value::as_str)
        .unwrap_or("")
        .trim()
        .chars()
        .take(80)
        .collect()
}

pub fn parse_date_ts_value(val: Option<&Value>) -> Option<f64> {
    let v = val?;
    match v {
        Value::Object(obj) => {
            if let Some(ts) = parse_date_ts_value(obj.get("raw")) {
                return Some(ts);
            }
            parse_date_ts_value(obj.get("fmt"))
        }
        Value::Number(n) => {
            let mut f = n.as_f64()?;
            if !f.is_finite() || f <= 0.0 {
                return None;
            }
            if f > 1e11 {
                f /= 1000.0;
            }
            Some(f)
        }
        Value::String(s) => {
            let text = s.trim();
            if text.len() >= 10 && text.as_bytes().get(4) == Some(&b'-') && text.as_bytes().get(7) == Some(&b'-') {
                if let Ok(day) = NaiveDate::parse_from_str(&text[..10], "%Y-%m-%d") {
                    let dt = day.and_hms_opt(0, 0, 0)?;
                    return Some(Utc.from_utc_datetime(&dt).timestamp() as f64);
                }
            }
            let mut f = text.parse::<f64>().ok()?;
            if !f.is_finite() || f <= 0.0 {
                return None;
            }
            if f > 1e11 {
                f /= 1000.0;
            }
            Some(f)
        }
        _ => None,
    }
}

fn next_earnings_date(val: Option<&Value>) -> Option<f64> {
    let v = val?;
    if let Some(arr) = v.as_array() {
        return arr
            .iter()
            .filter_map(|item| parse_date_ts_value(Some(item)))
            .reduce(f64::min);
    }
    parse_date_ts_value(Some(v))
}

pub fn parse_fundamentals(payload: &Value, symbol: &str) -> Option<FundamentalsData> {
    let obj = payload.as_object()?;
    let root = obj
        .get("quoteSummary")
        .and_then(|q| q.get("result"))
        .and_then(Value::as_array)
        .and_then(|a| a.first())
        .and_then(Value::as_object)?;

    let summary = root
        .get("summaryDetail")
        .and_then(Value::as_object)
        .or_else(|| root.get("price").and_then(Value::as_object));
    let stats = root.get("defaultKeyStatistics").and_then(Value::as_object);
    let profile = root.get("assetProfile").and_then(Value::as_object);
    let price = root.get("price").and_then(Value::as_object);
    let cal = root.get("calendarEvents").and_then(Value::as_object);
    let cal_earnings = cal.and_then(|c| c.get("earnings")).and_then(Value::as_object);

    let pe = fund_num(summary.and_then(|m| m.get("trailingPE")));
    let forward_pe = fund_num(summary.and_then(|m| m.get("forwardPE")));
    let market_cap = fund_num(summary.and_then(|m| m.get("marketCap")))
        .or_else(|| fund_num(stats.and_then(|m| m.get("marketCap"))))
        .or_else(|| fund_num(price.and_then(|m| m.get("marketCap"))));
    let dividend_yield = fund_num(summary.and_then(|m| m.get("trailingAnnualDividendYield")))
        .or_else(|| fund_num(summary.and_then(|m| m.get("dividendYield"))));
    let beta = fund_num(summary.and_then(|m| m.get("beta")))
        .or_else(|| fund_num(stats.and_then(|m| m.get("beta"))));
    let earnings_date = next_earnings_date(cal_earnings.and_then(|e| e.get("earningsDate")));
    let earnings_eps = fund_num(cal_earnings.and_then(|e| e.get("earningsAverage")))
        .or_else(|| fund_num(cal_earnings.and_then(|e| e.get("epsEstimate"))));
    let ex_dividend_date = parse_date_ts_value(cal.and_then(|c| c.get("exDividendDate")))
        .or_else(|| parse_date_ts_value(summary.and_then(|s| s.get("exDividendDate"))));

    let meaningful = pe.is_some()
        || forward_pe.is_some()
        || market_cap.is_some()
        || dividend_yield.is_some()
        || beta.is_some()
        || earnings_date.is_some()
        || ex_dividend_date.is_some();
    if !meaningful {
        return None;
    }

    Some(FundamentalsData {
        symbol: symbol.trim().to_ascii_uppercase(),
        short_name: fund_text(price.and_then(|p| p.get("longName").or_else(|| p.get("shortName")))),
        currency: fund_text(price.and_then(|p| p.get("currency"))).to_ascii_uppercase(),
        trailing_pe: pe,
        forward_pe,
        market_cap,
        dividend_yield,
        beta,
        sector: fund_text(profile.and_then(|p| p.get("sector"))),
        industry: fund_text(profile.and_then(|p| p.get("industry"))),
        earnings_date,
        earnings_eps,
        ex_dividend_date,
        fifty_two_week_high: fund_num(summary.and_then(|s| s.get("fiftyTwoWeekHigh"))),
        fifty_two_week_low: fund_num(summary.and_then(|s| s.get("fiftyTwoWeekLow"))),
    })
}

async fn get_yahoo_crumb(client: &Client, caches: &MarketCaches, force: bool) -> Result<String, String> {
    let now = now_epoch();
    if !force {
        if let Ok(guard) = caches.crumb.lock() {
            if !guard.0.is_empty() && now - guard.1 < YAHOO_CRUMB_TTL {
                return Ok(guard.0.clone());
            }
        }
    }
    let _ = client.get("https://fc.yahoo.com").send().await;
    let resp = client
        .get("https://query1.finance.yahoo.com/v1/test/getcrumb")
        .send()
        .await
        .map_err(|e| format!("Yahoo crumb alınamadı: {e}"))?;
    if !resp.status().is_success() {
        return Err(format!("Crumb HTTP {}", resp.status().as_u16()));
    }
    let crumb = resp
        .text()
        .await
        .map_err(|e| format!("Crumb okunamadı: {e}"))?
        .trim()
        .to_string();
    if crumb.is_empty() || crumb.len() > 80 || crumb.contains('<') {
        return Err("Yahoo crumb geçersiz".to_string());
    }
    if let Ok(mut guard) = caches.crumb.lock() {
        *guard = (crumb.clone(), now);
    }
    Ok(crumb)
}

pub async fn fetch_fundamentals(
    client: &Client,
    caches: &MarketCaches,
    symbol: &str,
    force: bool,
) -> Result<FundamentalsData, String> {
    let sym = clean_symbol(symbol).unwrap_or_else(|| symbol.trim().to_ascii_uppercase());
    if force {
        caches.clear_fundamentals_cache(&sym);
    } else {
        if let Some(hit) = caches.get_cached_fundamentals(&sym) {
            return Ok(hit);
        }
        if caches.is_fundamentals_recently_failed(&sym) {
            return Err("Temel veriler yakın zamanda başarısız oldu.".to_string());
        }
    }

    let modules = "price,summaryDetail,defaultKeyStatistics,assetProfile,financialData,calendarEvents";
    let mut last_err = "Temel veriler boş.".to_string();
    for attempt in 0..2 {
        let crumb = match get_yahoo_crumb(client, caches, attempt > 0).await {
            Ok(c) => c,
            Err(e) => {
                last_err = e;
                continue;
            }
        };
        let url = format!(
            "https://query1.finance.yahoo.com/v10/finance/quoteSummary/{}?modules={modules}&crumb={}",
            urlencoding::encode(&sym),
            urlencoding::encode(&crumb)
        );
        match client.get(&url).send().await {
            Ok(resp) => {
                let code = resp.status().as_u16();
                if (code == 401 || code == 403) && attempt == 0 {
                    continue;
                }
                if code == 429 {
                    return Err("HTTP 429".to_string());
                }
                if !resp.status().is_success() {
                    last_err = format!("HTTP {code}");
                    continue;
                }
                if let Ok(payload) = resp.json::<Value>().await {
                    if let Some(data) = parse_fundamentals(&payload, &sym) {
                        caches.put_cached_fundamentals(&sym, data.clone());
                        return Ok(data);
                    }
                }
            }
            Err(e) => {
                last_err = format!("Ağ hatası: {e}");
            }
        }
    }
    caches.mark_fundamentals_failed(&sym);
    Err(last_err)
}

// --- RSS News (Google News + Yahoo Finance) ---

fn strip_html_tags(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    let mut in_tag = false;
    for ch in input.chars() {
        match ch {
            '<' => {
                in_tag = true;
                out.push(' ');
            }
            '>' => in_tag = false,
            _ if !in_tag => out.push(ch),
            _ => {}
        }
    }
    let unescaped = out
        .replace("&amp;", "&")
        .replace("&quot;", "\"")
        .replace("&#39;", "'")
        .replace("&apos;", "'")
        .replace("&lt;", "<")
        .replace("&gt;", ">");
    unescaped.split_whitespace().collect::<Vec<_>>().join(" ")
}

fn clean_news_title(title: &str, source: &str) -> String {
    let text = strip_html_tags(title);
    for suffix in [source, "Google News", "Yahoo Finance"] {
        if !suffix.is_empty() {
            let tail = format!(" - {suffix}");
            if text.to_lowercase().ends_with(&tail.to_lowercase()) {
                return text[..text.len() - tail.len()].trim_end().to_string();
            }
        }
    }
    text
}

fn parse_rfc2822_ts(s: &str) -> f64 {
    chrono::DateTime::parse_from_rfc2822(s.trim())
        .map(|dt| dt.timestamp() as f64)
        .unwrap_or(0.0)
}

fn is_news_relevant(title: &str, symbol: &str, company_name: &str) -> bool {
    let lower = title.to_lowercase();
    let base = symbol.split('.').next().unwrap_or(symbol).to_lowercase();
    if !base.is_empty() && lower.contains(&base) {
        return true;
    }
    let stop: HashSet<&str> = [
        "the", "and", "for", "with", "from", "inc", "corp", "corporation", "company", "limited",
        "ltd", "plc", "holding", "holdings", "group", "hisse", "stock", "stocks", "news",
    ]
    .into_iter()
    .collect();
    for word in company_name
        .split(|c: char| !c.is_alphanumeric())
        .filter(|w| w.len() >= 3)
    {
        let wl = word.to_lowercase();
        if !stop.contains(wl.as_str()) && lower.contains(&wl) {
            return true;
        }
    }
    false
}

pub fn parse_rss(
    xml_text: &str,
    symbol: &str,
    company_name: &str,
    limit: usize,
    default_source: &str,
    company_only: bool,
) -> Vec<NewsItem> {
    let Ok(doc) = roxmltree::Document::parse(xml_text) else {
        return Vec::new();
    };
    let mut items = Vec::new();
    let mut seen_titles = HashSet::new();
    for node in doc.descendants().filter(|n| n.has_tag_name("item")) {
        let title_raw = node
            .children()
            .find(|c| c.has_tag_name("title"))
            .and_then(|n| n.text())
            .unwrap_or("");
        let url_raw = node
            .children()
            .find(|c| c.has_tag_name("link"))
            .and_then(|n| n.text())
            .unwrap_or("");
        let source_raw = node
            .children()
            .find(|c| c.has_tag_name("source"))
            .and_then(|n| n.text())
            .unwrap_or(default_source);
        let pub_raw = node
            .children()
            .find(|c| c.has_tag_name("pubDate"))
            .and_then(|n| n.text())
            .unwrap_or("");

        let source = {
            let s = strip_html_tags(source_raw);
            if s.is_empty() { default_source.to_string() } else { s }
        };
        let title = clean_news_title(title_raw, &source);
        let url = strip_html_tags(url_raw);
        if title.is_empty() || url.is_empty() {
            continue;
        }
        let key: String = title
            .to_lowercase()
            .chars()
            .filter(|c| c.is_alphanumeric() || c.is_whitespace())
            .collect();
        if !seen_titles.insert(key) {
            continue;
        }
        let ts = parse_rfc2822_ts(pub_raw);
        let age_text = if ts > 0.0 {
            crate::market_time::rel_seconds((now_epoch() - ts).max(0.0))
        } else {
            String::new()
        };
        items.push(NewsItem {
            title,
            link: url,
            source,
            published_ts: if ts > 0.0 { Some(ts) } else { None },
            age_text,
        });
    }

    let relevant: Vec<NewsItem> = items
        .iter()
        .filter(|it| is_news_relevant(&it.title, symbol, company_name))
        .cloned()
        .collect();
    let chosen = if company_only || relevant.len() >= 2 {
        relevant
    } else {
        items
    };
    chosen.into_iter().take(limit).collect()
}

pub async fn fetch_news(
    client: &Client,
    caches: &MarketCaches,
    symbol: &str,
    company_name: &str,
    language: &str,
    company_only: bool,
    force: bool,
) -> Result<Vec<NewsItem>, String> {
    let sym = clean_symbol(symbol).unwrap_or_else(|| symbol.trim().to_ascii_uppercase());
    let key = (sym.clone(), company_only);
    let now = now_epoch();
    if !force {
        if let Ok(guard) = caches.news.lock() {
            if let Some((ts, cached)) = guard.get(&key) {
                if now - ts < NEWS_TTL {
                    return Ok(cached.clone());
                }
            }
        }
    }

    let base = sym.split('.').next().unwrap_or(&sym);
    let is_tr = sym.ends_with(".IS") || language == "tr";
    let word = if sym.ends_with("-USD") {
        "crypto"
    } else if is_tr {
        "hisse"
    } else {
        "stock"
    };
    let q = if !company_name.is_empty() && !company_name.eq_ignore_ascii_case(base) {
        format!("\"{base}\" OR \"{company_name}\" {word}")
    } else {
        format!("\"{base}\" {word}")
    };
    let google_url = if is_tr {
        format!(
            "https://news.google.com/rss/search?q={}&hl=tr&gl=TR&ceid=TR:tr",
            urlencoding::encode(&q)
        )
    } else {
        format!(
            "https://news.google.com/rss/search?q={}&hl=en-US&gl=US&ceid=US:en",
            urlencoding::encode(&q)
        )
    };
    let yahoo_url = format!(
        "https://feeds.finance.yahoo.com/rss/2.0/headline?s={}&region={}&lang={}",
        urlencoding::encode(&sym),
        if is_tr { "TR" } else { "US" },
        if is_tr { "tr-TR" } else { "en-US" }
    );

    let mut result = Vec::new();
    for (url, default_src) in [(&google_url, "Google News"), (&yahoo_url, "Yahoo Finance")] {
        if let Ok(resp) = client.get(url).send().await {
            if resp.status().is_success() {
                if let Ok(xml) = resp.text().await {
                    let parsed =
                        parse_rss(&xml, &sym, company_name, NEWS_MAX, default_src, company_only);
                    if !parsed.is_empty() {
                        result = parsed;
                        break;
                    }
                }
            }
        }
    }

    if let Ok(mut guard) = caches.news.lock() {
        guard.insert(key, (now, result.clone()));
    }
    Ok(result)
}

pub async fn fetch_macro_quotes(
    client: &Client,
    caches: &MarketCaches,
    force: bool,
) -> Result<HashMap<String, Quote>, String> {
    if !force {
        if let Some(hit) = caches.get_cached_macro() {
            return Ok(hit);
        }
    }
    let mut out = HashMap::new();
    for (idx, &sym) in MACRO_SYMBOLS.iter().enumerate() {
        if idx > 0 {
            tokio::time::sleep(Duration::from_millis(200)).await;
        }
        match fetch_yahoo_quote(client, sym, false).await {
            Ok(q) => {
                out.insert(sym.to_string(), q);
            }
            Err((Some(429), _)) => break,
            Err(_) => continue,
        }
    }
    if !out.is_empty() {
        caches.put_cached_macro(out.clone());
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parse_yahoo_quote_and_fundamentals() {
        let payload = json!({
            "chart": {
                "result": [{
                    "meta": {
                        "regularMarketPrice": 200.0,
                        "chartPreviousClose": 190.0,
                        "shortName": "Apple Inc.",
                        "currency": "USD",
                        "exchangeName": "NMS",
                        "exchangeTimezoneName": "America/New_York",
                        "instrumentType": "EQUITY"
                    },
                    "timestamp": [1712670000, 1712670300],
                    "indicators": {
                        "quote": [{
                            "close": [195.0, 200.0],
                            "open": [194.0, 196.0],
                            "high": [196.0, 201.0],
                            "low": [193.0, 195.0],
                            "volume": [1000, 1500]
                        }]
                    }
                }]
            }
        });
        let q = parse_yahoo_quote(&payload, "AAPL", true).unwrap();
        assert_eq!(q.symbol, "AAPL");
        assert!((q.price - 200.0).abs() < 1e-6);
        assert!((q.change_abs - 10.0).abs() < 1e-6);
        assert_eq!(q.spark.len(), 2);

        let fund_payload = json!({
            "quoteSummary": {
                "result": [{
                    "price": { "longName": "Apple Inc.", "currency": "USD", "marketCap": { "raw": 3.0e12 } },
                    "summaryDetail": { "trailingPE": { "raw": 31.5 }, "dividendYield": { "raw": 0.005 } },
                    "calendarEvents": {
                        "earnings": { "earningsDate": [{ "raw": 1777507200 }], "earningsAverage": { "raw": 1.62 } },
                        "exDividendDate": { "raw": 1778025600 }
                    }
                }]
            }
        });
        let f = parse_fundamentals(&fund_payload, "AAPL").unwrap();
        assert_eq!(f.trailing_pe, Some(31.5));
        assert_eq!(f.earnings_eps, Some(1.62));
        assert!(f.earnings_date.is_some());
        assert!(f.ex_dividend_date.is_some());
    }

    #[test]
    fn parse_rss_filters_and_dedupes() {
        let xml = r#"<rss><channel>
            <item><title>AAPL hits new record - Reuters</title><link>https://example.com/1</link><source>Reuters</source></item>
            <item><title>AAPL hits new record - Reuters</title><link>https://example.com/2</link><source>Reuters</source></item>
            <item><title>Apple launches new chip - CNBC</title><link>https://example.com/3</link><source>CNBC</source></item>
        </channel></rss>"#;
        let items = parse_rss(xml, "AAPL", "Apple Inc.", 5, "Google News", true);
        assert_eq!(items.len(), 2);
        assert_eq!(items[0].title, "AAPL hits new record");
        assert_eq!(items[0].source, "Reuters");
    }

    #[test]
    fn quote_and_series_urls_include_prepost_and_period_range() {
        let wed_pre = NaiveDate::from_ymd_opt(2026, 4, 8)
            .unwrap()
            .and_hms_opt(7, 0, 0)
            .unwrap();
        let (start, end) = session_epoch_range(Some(wed_pre));
        let p1 = format!("period1={start}");
        let p2 = format!("period2={end}");

        let q_ext = quote_url_at("AAPL", true, Some(wed_pre));
        assert!(q_ext.contains("interval=5m"));
        assert!(q_ext.contains(&p1));
        assert!(q_ext.contains(&p2));
        assert!(q_ext.contains("includePrePost=true"));
        assert!(!q_ext.contains("range=1d"));

        let q_reg = quote_url_at("AAPL", false, Some(wed_pre));
        assert!(q_reg.contains("includePrePost=false"));
        assert!(!q_reg.contains("includePrePost=true"));

        let s_ext = series_url_at("AAPL", "1D", true, Some(wed_pre));
        assert!(s_ext.contains("interval=5m"));
        assert!(s_ext.contains(&p1));
        assert!(s_ext.contains(&p2));
        assert!(s_ext.contains("includePrePost=true"));
        assert!(!s_ext.contains("range=1d"));

        let s_reg = series_url_at("AAPL", "1D", false, Some(wed_pre));
        assert!(s_reg.contains(&p1));
        assert!(s_reg.contains(&p2));
        assert!(s_reg.contains("includePrePost=false"));

        let s_1a = series_url_at("AAPL", "1A", true, Some(wed_pre));
        assert!(s_1a.contains("range=1mo&interval=1d"));
        assert!(!s_1a.contains("includePrePost"));

        let s_tr = series_url_at("THYAO.IS", "1D", true, Some(wed_pre));
        assert!(s_tr.contains("range=1d&interval=5m"));

        let s_crypto = series_url_at("BTC-USD", "1D", true, Some(wed_pre));
        assert!(s_crypto.contains("range=1d&interval=5m"));

        let s_fx = series_url_at("USDTRY=X", "1D", true, Some(wed_pre));
        assert!(s_fx.contains("range=1d&interval=5m"));
    }

    #[test]
    fn parse_quote_and_series_preserve_pre_and_post_market_bars() {
        let et_ts = |h: u32, m: u32| -> f64 {
            let naive = NaiveDate::from_ymd_opt(2026, 4, 8)
                .unwrap()
                .and_hms_opt(h, m, 0)
                .unwrap();
            New_York.from_local_datetime(&naive).single().unwrap().timestamp() as f64
        };
        let t_pre1 = et_ts(4, 0);
        let t_pre2 = et_ts(8, 30);
        let t_reg1 = et_ts(9, 30);
        let t_reg2 = et_ts(15, 55);
        let t_post = et_ts(17, 0);

        let payload = json!({
            "chart": {
                "result": [{
                    "meta": {
                        "regularMarketPrice": 200.0,
                        "chartPreviousClose": 195.0,
                        "shortName": "Apple Inc.",
                        "currency": "USD",
                        "exchangeName": "NMS",
                        "exchangeTimezoneName": "America/New_York",
                        "instrumentType": "EQUITY"
                    },
                    "timestamp": [t_pre1, t_pre2, t_reg1, t_reg2, t_post],
                    "indicators": {
                        "quote": [{
                            "close": [196.0, 197.5, 198.0, 200.0, 201.5],
                            "open": [195.5, 197.0, 197.8, 199.5, 200.5],
                            "high": [196.5, 198.0, 198.5, 200.5, 202.0],
                            "low": [195.0, 196.8, 197.5, 199.0, 200.0],
                            "volume": [100, 200, 5000, 6000, 400]
                        }]
                    }
                }]
            }
        });

        let q_ext = parse_yahoo_quote(&payload, "AAPL", true).unwrap();
        assert_eq!(q_ext.spark.len(), 5);
        assert_eq!(q_ext.spark_times.len(), 5);
        assert_eq!(q_ext.spark_volumes.len(), 5);
        assert_eq!(q_ext.spark_ohlc.len(), 5);
        assert!(q_ext.spark_times[0] < t_reg1);
        assert_eq!(q_ext.spark_times[0], t_pre1);
        assert_eq!(q_ext.spark_times[4], t_post);
        assert_eq!(q_ext.ext_session.as_deref(), Some("post"));
        assert_eq!(q_ext.ext_price, Some(201.5));

        let q_reg = parse_yahoo_quote(&payload, "AAPL", false).unwrap();
        assert_eq!(q_reg.spark.len(), 2);
        assert_eq!(q_reg.spark_times, vec![t_reg1, t_reg2]);
        assert_eq!(q_reg.ext_session, None);

        let s_ext = parse_yahoo_series_with_opts(&payload, "AAPL", "1D", true).unwrap();
        assert_eq!(s_ext.closes.len(), 5);
        assert_eq!(s_ext.times, vec![t_pre1, t_pre2, t_reg1, t_reg2, t_post]);
        assert!(s_ext.times[0] < t_reg1);

        let s_reg = parse_yahoo_series_with_opts(&payload, "AAPL", "1D", false).unwrap();
        assert_eq!(s_reg.closes.len(), 2);
        assert_eq!(s_reg.times, vec![t_reg1, t_reg2]);

        let caches = MarketCaches::default();
        caches.put_cached_series_ext("AAPL", "1D", true, s_ext);
        caches.put_cached_series_ext("AAPL", "1D", false, s_reg);
        assert_eq!(caches.get_cached_series_ext("AAPL", "1D", true).unwrap().closes.len(), 5);
        assert_eq!(caches.get_cached_series_ext("AAPL", "1D", false).unwrap().closes.len(), 2);
    }

    #[test]
    fn merge_early_session_spark_stitches_previous_tail_and_deduplicates() {
        let mut cur = Quote {
            spark: vec![101.0, 102.0],
            spark_times: vec![1000.0, 1300.0],
            spark_volumes: vec![500.0, 600.0],
            spark_ohlc: vec![[100.5, 101.5, 100.0, 101.0], [101.0, 102.2, 100.8, 102.0]],
            ..Default::default()
        };

        let prev = Quote {
            spark: vec![98.0, 99.0, 100.0, 101.0],
            spark_times: vec![400.0, 600.0, 800.0, 1000.0],
            spark_volumes: vec![100.0, 200.0, 300.0, 500.0],
            spark_ohlc: vec![
                [97.5, 98.5, 97.0, 98.0],
                [98.0, 99.5, 97.8, 99.0],
                [99.0, 100.5, 98.8, 100.0],
                [100.5, 101.5, 100.0, 101.0],
            ],
            ..Default::default()
        };

        merge_early_session_spark(&mut cur, &prev);
        // 3 non-overlapping previous bars + 2 current bars = 5
        assert_eq!(cur.spark, vec![98.0, 99.0, 100.0, 101.0, 102.0]);
        assert_eq!(cur.spark_times, vec![400.0, 600.0, 800.0, 1000.0, 1300.0]);
        assert_eq!(cur.spark_volumes.len(), 5);
        assert_eq!(cur.spark_ohlc.len(), 5);

        // Already-populated intraday series (>= 4 bars) must remain untouched
        let before = cur.spark.clone();
        merge_early_session_spark(&mut cur, &prev);
        assert_eq!(cur.spark, before);
    }
}
