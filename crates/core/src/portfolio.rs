//! Pure-Rust portfolio calculations, FX rate resolution + 30m disk cache,
//! CSV import/export, and alarm evaluation. Zero Tauri imports.

use crate::chart_math::{rsi, sma, volume_spike};
use crate::config::{
    atomic_write_json, clean_currency, clean_symbol, now_epoch, to_finite_f64, AlarmHistoryEntry,
    HistoryBucket, Position,
};
use crate::quotes::Quote;
use chrono::Timelike;
use reqwest::Client;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs;
use std::path::Path;

pub const FX_CACHE_TTL: f64 = 30.0 * 60.0;
pub const PORTFOLIO_CSV_MAX_ROWS: usize = 500;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CsvImportPreview {
    pub positions: BTreeMap<String, Position>,
    pub errors: Vec<String>,
    pub rows: usize,
}

#[derive(Debug, Clone, Default)]
pub struct AlarmState {
    pub flags: HashMap<String, HashMap<String, bool>>,
    pub sma_sign: HashMap<String, i8>,
}

// --- FX Rates ---

pub fn clean_base_currency(value: &str) -> String {
    let code = value.trim().to_ascii_uppercase();
    if matches!(code.as_str(), "" | "USD" | "TRY" | "EUR") {
        code
    } else {
        String::new()
    }
}

fn clean_cur3(value: &str) -> Option<String> {
    let c = value.trim().to_ascii_uppercase();
    if c.len() == 3 && c.bytes().all(|b| b.is_ascii_uppercase()) {
        Some(c)
    } else {
        None
    }
}

pub fn pair_key(symbol: &str) -> Option<String> {
    let raw = symbol.trim().to_ascii_uppercase();
    let stripped = raw.strip_suffix("=X").unwrap_or(&raw);
    let clean = stripped.replace(['/', '-'], "");
    if clean.len() == 6 && clean.bytes().all(|b| b.is_ascii_uppercase()) {
        Some(clean)
    } else {
        None
    }
}

pub fn normalize_fx_rates(rates: &HashMap<String, f64>) -> HashMap<String, f64> {
    let mut out = HashMap::new();
    for (k, &v) in rates {
        if v.is_finite() && v > 0.0 {
            if let Some(pk) = pair_key(k) {
                out.insert(pk, v);
            }
        }
    }
    out
}

fn direct_or_inverse(from_cur: &str, to_cur: &str, norm: &HashMap<String, f64>) -> Option<f64> {
    if from_cur == to_cur {
        return Some(1.0);
    }
    if let Some(&r) = norm.get(&format!("{from_cur}{to_cur}")) {
        if r > 0.0 {
            return Some(r);
        }
    }
    if let Some(&r) = norm.get(&format!("{to_cur}{from_cur}")) {
        if r > 0.0 {
            return Some(1.0 / r);
        }
    }
    None
}

pub fn get_fx_rate(from_cur: &str, to_cur: &str, rates: &HashMap<String, f64>) -> Option<f64> {
    let src = clean_cur3(from_cur)?;
    let dst = clean_cur3(to_cur)?;
    if src == dst {
        return Some(1.0);
    }
    let norm = normalize_fx_rates(rates);
    if let Some(r) = direct_or_inverse(&src, &dst, &norm) {
        return Some(r);
    }
    if src != "USD" && dst != "USD" {
        let to_usd = direct_or_inverse(&src, "USD", &norm)?;
        let usd_to_dst = direct_or_inverse("USD", &dst, &norm)?;
        let rate = to_usd * usd_to_dst;
        if rate.is_finite() && rate > 0.0 {
            return Some(rate);
        }
    }
    None
}

pub fn convert_amount(
    amount: f64,
    from_cur: &str,
    to_cur: &str,
    rates: &HashMap<String, f64>,
) -> Option<f64> {
    if !amount.is_finite() {
        return None;
    }
    let rate = get_fx_rate(from_cur, to_cur, rates)?;
    let res = amount * rate;
    if res.is_finite() { Some(res) } else { None }
}

fn canonical_pair_symbol(a: &str, b: &str) -> Option<&'static str> {
    match (a, b) {
        ("USD", "TRY") | ("TRY", "USD") => Some("USDTRY=X"),
        ("EUR", "USD") | ("USD", "EUR") => Some("EURUSD=X"),
        ("GBP", "USD") | ("USD", "GBP") => Some("GBPUSD=X"),
        ("USD", "JPY") | ("JPY", "USD") => Some("USDJPY=X"),
        ("USD", "CHF") | ("CHF", "USD") => Some("USDCHF=X"),
        ("USD", "CAD") | ("CAD", "USD") => Some("USDCAD=X"),
        ("AUD", "USD") | ("USD", "AUD") => Some("AUDUSD=X"),
        ("USD", "HKD") | ("HKD", "USD") => Some("USDHKD=X"),
        ("USD", "CNY") | ("CNY", "USD") => Some("USDCNY=X"),
        ("USD", "SEK") | ("SEK", "USD") => Some("USDSEK=X"),
        ("USD", "NOK") | ("NOK", "USD") => Some("USDNOK=X"),
        ("USD", "DKK") | ("DKK", "USD") => Some("USDDKK=X"),
        ("USD", "PLN") | ("PLN", "USD") => Some("USDPLN=X"),
        ("USD", "KRW") | ("KRW", "USD") => Some("USDKRW=X"),
        ("USD", "INR") | ("INR", "USD") => Some("USDINR=X"),
        ("USD", "BRL") | ("BRL", "USD") => Some("USDBRL=X"),
        _ => None,
    }
}

fn usd_pair_symbol(cur: &str) -> Option<String> {
    let c = clean_cur3(cur)?;
    if c == "USD" {
        return None;
    }
    if let Some(sym) = canonical_pair_symbol("USD", &c) {
        return Some(sym.to_string());
    }
    Some(format!("USD{c}=X"))
}

pub fn needed_fx_pairs(
    currencies: &[String],
    base_currency: &str,
    existing: &HashMap<String, f64>,
) -> Vec<String> {
    let Some(base) = clean_cur3(base_currency) else {
        return Vec::new();
    };
    let norm = normalize_fx_rates(existing);
    let mut pairs = Vec::new();
    let mut seen = HashSet::new();
    let mut add = |sym: Option<String>| {
        if let Some(s) = sym {
            if seen.insert(s.clone()) {
                pairs.push(s);
            }
        }
    };
    for raw in currencies {
        let Some(cur) = clean_cur3(raw) else { continue };
        if cur == base || get_fx_rate(&cur, &base, &norm).is_some() {
            continue;
        }
        if let Some(direct) = canonical_pair_symbol(&cur, &base) {
            add(Some(direct.to_string()));
            continue;
        }
        if cur == "USD" {
            add(usd_pair_symbol(&base));
        } else if base == "USD" {
            add(usd_pair_symbol(&cur));
        } else {
            if direct_or_inverse(&cur, "USD", &norm).is_none() {
                add(usd_pair_symbol(&cur));
            }
            if direct_or_inverse("USD", &base, &norm).is_none() {
                add(usd_pair_symbol(&base));
            }
        }
    }
    pairs
}

pub fn load_fx_cache(path: &Path, ttl: f64, now: Option<f64>) -> (HashMap<String, f64>, Option<f64>) {
    let Ok(text) = fs::read_to_string(path) else {
        return (HashMap::new(), None);
    };
    let Ok(Value::Object(root)) = serde_json::from_str::<Value>(&text) else {
        return (HashMap::new(), None);
    };
    let Some(ts) = to_finite_f64(root.get("ts")).filter(|&t| t > 0.0) else {
        return (HashMap::new(), None);
    };
    let current = now.unwrap_or_else(now_epoch);
    if current - ts >= ttl || ts > current + 300.0 {
        return (HashMap::new(), None);
    }
    let Some(Value::Object(rates_obj)) = root.get("rates") else {
        return (HashMap::new(), None);
    };
    let mut raw_rates = HashMap::new();
    for (k, v) in rates_obj {
        if let Some(f) = to_finite_f64(Some(v)) {
            raw_rates.insert(k.clone(), f);
        }
    }
    let clean = normalize_fx_rates(&raw_rates);
    if clean.is_empty() {
        (HashMap::new(), None)
    } else {
        (clean, Some(ts))
    }
}

pub fn save_fx_cache(path: &Path, rates: &HashMap<String, f64>, ts: Option<f64>) {
    let clean = normalize_fx_rates(rates);
    if clean.is_empty() {
        return;
    }
    let stamp = ts.filter(|t| t.is_finite() && *t > 0.0).unwrap_or_else(now_epoch);
    let _ = atomic_write_json(path, &json!({ "ts": stamp, "rates": clean }), false);
}

pub fn seed_rates_from_quotes(quotes: &HashMap<String, Quote>) -> HashMap<String, f64> {
    let mut out = HashMap::new();
    for (sym, q) in quotes {
        if sym.to_ascii_uppercase().ends_with("=X") && q.price.is_finite() && q.price > 0.0 {
            if let Some(pk) = pair_key(sym) {
                out.insert(pk, q.price);
            }
        }
    }
    out
}

fn extract_chart_fx_rate(payload: &Value) -> Option<f64> {
    let node = payload
        .get("chart")?
        .get("result")?
        .as_array()?
        .first()?;
    if let Some(meta) = node.get("meta") {
        for field in ["regularMarketPrice", "previousClose", "chartPreviousClose"] {
            if let Some(v) = to_finite_f64(meta.get(field)).filter(|&f| f > 0.0) {
                return Some(v);
            }
        }
    }
    let closes = node
        .get("indicators")?
        .get("quote")?
        .as_array()?
        .first()?
        .get("close")?
        .as_array()?;
    for item in closes.iter().rev() {
        if let Some(v) = to_finite_f64(Some(item)).filter(|&f| f > 0.0) {
            return Some(v);
        }
    }
    None
}

pub async fn fetch_fx_rates(
    client: &Client,
    currencies: &[String],
    base_currency: &str,
    existing: &HashMap<String, f64>,
    cache_path: Option<&Path>,
    force: bool,
) -> HashMap<String, f64> {
    let mut merged = HashMap::new();
    if !force {
        if let Some(path) = cache_path {
            let (cached, _) = load_fx_cache(path, FX_CACHE_TTL, None);
            merged.extend(cached);
        }
    }
    merged.extend(normalize_fx_rates(existing));

    let Some(base) = clean_cur3(base_currency) else {
        return merged;
    };
    let missing = needed_fx_pairs(currencies, &base, &merged);
    if missing.is_empty() {
        return merged;
    }

    let mut fetched_any = false;
    for sym in missing {
        let url = format!(
            "https://query1.finance.yahoo.com/v8/finance/chart/{}?range=1d&interval=5m",
            urlencoding::encode(&sym)
        );
        match client.get(&url).send().await {
            Ok(resp) => {
                if resp.status().as_u16() == 429 {
                    break;
                }
                if !resp.status().is_success() {
                    continue;
                }
                if let Ok(payload) = resp.json::<Value>().await {
                    if let (Some(rate), Some(pk)) = (extract_chart_fx_rate(&payload), pair_key(&sym)) {
                        merged.insert(pk, rate);
                        fetched_any = true;
                    }
                }
            }
            Err(_) => continue,
        }
    }
    if fetched_any {
        if let Some(path) = cache_path {
            save_fx_cache(path, &merged, None);
        }
    }
    merged
}

// --- Price & Portfolio Calculations ---

pub fn display_price(q: &Quote, extended: bool) -> f64 {
    if extended && matches!(q.ext_session.as_deref(), Some("pre" | "post")) {
        if let Some(ep) = q.ext_price {
            return ep;
        }
    }
    q.price
}

pub fn reference_close(q: &Quote, extended: bool) -> f64 {
    if extended && matches!(q.ext_session.as_deref(), Some("pre" | "post")) && q.ext_price.is_some()
    {
        return q.price;
    }
    q.prev_close
}

pub fn position_currency(pos: &Position, quote: Option<&Quote>) -> String {
    if let Some(ref c) = pos.currency {
        if let Some(clean) = clean_currency(c) {
            return clean;
        }
    }
    if let Some(q) = quote {
        if let Some(clean) = clean_currency(&q.currency) {
            return clean;
        }
    }
    "USD".to_string()
}

pub fn portfolio_by_currency(
    positions: &BTreeMap<String, Position>,
    quotes: &HashMap<String, Quote>,
    extended: bool,
) -> HashMap<String, HistoryBucket> {
    let mut totals: HashMap<String, HistoryBucket> = HashMap::new();
    for (sym, pos) in positions {
        let Some(q) = quotes.get(sym) else { continue };
        let price = display_price(q, extended);
        let prev = reference_close(q, extended);
        let cur = position_currency(pos, Some(q));
        let entry = totals.entry(cur).or_insert(HistoryBucket {
            value: 0.0,
            cost: 0.0,
            day: 0.0,
        });
        entry.value += pos.qty * price;
        entry.cost += pos.qty * pos.avg;
        entry.day += pos.qty * (price - prev);
    }
    totals
}

// --- CSV Import / Export ---

pub fn parse_csv_number(raw: &str) -> Option<f64> {
    let mut text = raw.trim().replace(['\u{00a0}', ' '], "");
    if let Some(stripped) = text.strip_prefix('\'') {
        text = stripped.to_string();
    }
    if text.is_empty() {
        return None;
    }
    if text.contains(',') && text.contains('.') {
        if text.rfind(',') > text.rfind('.') {
            text = text.replace('.', "").replace(',', ".");
        } else {
            text = text.replace(',', "");
        }
    } else if text.contains(',') {
        let count = text.matches(',').count();
        if count == 1 {
            text = text.replace(',', ".");
        } else {
            let parts: Vec<&str> = text.split(',').collect();
            if parts[0].len() <= 3 && parts[1..].iter().all(|p| p.len() == 3) {
                text = parts.concat();
            } else {
                return None;
            }
        }
    } else if text.matches('.').count() > 1 {
        let parts: Vec<&str> = text.split('.').collect();
        if parts[0].len() <= 3 && parts[1..].iter().all(|p| p.len() == 3) {
            text = parts.concat();
        } else {
            return None;
        }
    }
    text.parse::<f64>().ok().filter(|f| f.is_finite())
}

fn csv_safe_text(value: &str) -> String {
    if value.starts_with(['=', '+', '-', '@', '\t', '\r']) {
        format!("'{value}")
    } else {
        value.to_string()
    }
}

fn csv_import_text(value: &str) -> String {
    let trimmed = value.trim();
    if trimmed.len() > 1 {
        if let Some(rest) = trimmed.strip_prefix('\'') {
            if rest.starts_with(['=', '+', '-', '@', '\t', '\r']) {
                return rest.to_string();
            }
        }
    }
    trimmed.to_string()
}

fn split_csv_line(line: &str, delim: char) -> Vec<String> {
    let mut cells = Vec::new();
    let mut cur = String::new();
    let mut in_quotes = false;
    let mut chars = line.chars().peekable();
    while let Some(ch) = chars.next() {
        if ch == '"' {
            if in_quotes && chars.peek() == Some(&'"') {
                cur.push('"');
                chars.next();
            } else {
                in_quotes = !in_quotes;
            }
        } else if ch == delim && !in_quotes {
            cells.push(cur.trim().to_string());
            cur.clear();
        } else {
            cur.push(ch);
        }
    }
    cells.push(cur.trim().to_string());
    cells
}

pub fn parse_portfolio_csv_text(text: &str) -> CsvImportPreview {
    let mut positions = BTreeMap::new();
    let mut errors = Vec::new();
    let mut rows_seen = 0usize;
    let mut truncated = false;
    let cleaned_text = text.trim_start_matches('\u{feff}');

    for (idx, line) in cleaned_text.lines().enumerate() {
        let line_no = idx + 1;
        if rows_seen >= PORTFOLIO_CSV_MAX_ROWS {
            truncated = true;
            break;
        }
        let cells = split_csv_line(line, ';');
        if cells.iter().all(|c| c.is_empty()) {
            continue;
        }
        rows_seen += 1;
        let first_key = cells[0].trim().to_lowercase();
        if matches!(first_key.as_str(), "sembol" | "symbol") {
            continue;
        }
        if matches!(first_key.as_str(), "toplam" | "total") {
            break;
        }
        if cells.len() < 3 {
            errors.push(format!("Satır {line_no}: eksik sütun"));
            continue;
        }
        let Some(sym) = clean_symbol(&cells[0]) else {
            errors.push(format!("Satır {line_no}: geçersiz sembol"));
            continue;
        };
        if positions.contains_key(&sym) {
            errors.push(format!("Satır {line_no}: {sym} yineleniyor"));
            continue;
        }
        let Some(qty) = parse_csv_number(&cells[1]).filter(|&v| v > 0.0) else {
            errors.push(format!("Satır {line_no}: {sym} için geçersiz adet"));
            continue;
        };
        let Some(avg) = parse_csv_number(&cells[2]).filter(|&v| v >= 0.0) else {
            errors.push(format!("Satır {line_no}: {sym} için geçersiz ortalama"));
            continue;
        };
        if qty > 1e12 || avg > 1e12 {
            errors.push(format!("Satır {line_no}: {sym} için sayı sınırı aşıldı"));
            continue;
        }
        let target = if let Some(t_str) = cells.get(3).filter(|s| !s.is_empty()) {
            match parse_csv_number(t_str).filter(|&t| t > 0.0 && t <= 1e12) {
                Some(t) => Some(t),
                None => {
                    errors.push(format!("Satır {line_no}: {sym} için geçersiz hedef"));
                    continue;
                }
            }
        } else {
            None
        };
        let note = cells
            .get(4)
            .map(|s| {
                let unesc = csv_import_text(s);
                unesc
                    .split_whitespace()
                    .collect::<Vec<_>>()
                    .join(" ")
                    .chars()
                    .take(120)
                    .collect::<String>()
            })
            .filter(|s| !s.is_empty());
        let currency = if let Some(c_str) = cells.get(5).filter(|s| !s.is_empty()) {
            match clean_currency(c_str) {
                Some(c) => Some(c),
                None => {
                    errors.push(format!("Satır {line_no}: {sym} için geçersiz para birimi"));
                    continue;
                }
            }
        } else {
            None
        };

        positions.insert(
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

    if truncated {
        errors.push(format!(
            "CSV çok uzun; ilk {PORTFOLIO_CSV_MAX_ROWS} veri satırı okundu"
        ));
    }
    let rows = positions.len();
    CsvImportPreview {
        positions,
        errors,
        rows,
    }
}

pub fn export_portfolio_csv(
    positions: &BTreeMap<String, Position>,
    quotes: &HashMap<String, Quote>,
    extended: bool,
) -> String {
    let mut out = String::from(
        "Sembol;Adet;Ortalama;Hedef;Not;ParaBirimi;Fiyat;Deger;Maliyet;KarZarar;GunlukDegisim\n",
    );
    for (sym, pos) in positions {
        let quote = quotes.get(sym);
        let cur = position_currency(pos, quote);
        let cost = pos.qty * pos.avg;
        let (price_s, val_s, pnl_s, day_s) = if let Some(q) = quote {
            let p = display_price(q, extended);
            let prev = reference_close(q, extended);
            let val = pos.qty * p;
            let pnl = val - cost;
            let day = pos.qty * (p - prev);
            (
                format!("{p:.4}"),
                format!("{val:.4}"),
                format!("{pnl:.4}"),
                format!("{day:.4}"),
            )
        } else {
            (String::new(), String::new(), String::new(), String::new())
        };
        let target_s = pos.target.map(|t| format!("{t}")).unwrap_or_default();
        let note_s = csv_safe_text(pos.note.as_deref().unwrap_or("")).replace(';', ",");
        out.push_str(&format!(
            "{};{};{};{};{};{};{};{};{:.4};{};{}\n",
            csv_safe_text(sym),
            pos.qty,
            pos.avg,
            target_s,
            note_s,
            csv_safe_text(&cur),
            price_s,
            val_s,
            cost,
            pnl_s,
            day_s
        ));
    }
    out
}

// --- Alarm Evaluation ---

pub fn is_quiet_time_hour(hour: u32, start: i64, end: i64) -> bool {
    let s = start.rem_euclid(24) as u32;
    let e = end.rem_euclid(24) as u32;
    if s == e {
        return false;
    }
    if s < e {
        hour >= s && hour < e
    } else {
        hour >= s || hour < e
    }
}

pub fn is_quiet_time_now(start: i64, end: i64) -> bool {
    is_quiet_time_hour(chrono::Local::now().hour(), start, end)
}

fn fmt_money(value: f64, currency: &str) -> String {
    match currency {
        "USD" => format!("${value:.2}"),
        "TRY" => format!("₺{value:.2}"),
        "EUR" => format!("€{value:.2}"),
        "GBP" => format!("£{value:.2}"),
        "" => format!("{value:.2}"),
        other => format!("{value:.2} {other}"),
    }
}

/// Adds `AAA_BBB` underscore aliases alongside `AAABBB` for frontend FX lookup compatibility.
pub fn expand_fx_aliases(rates: &HashMap<String, f64>) -> HashMap<String, f64> {
    let mut out = normalize_fx_rates(rates);
    let pairs: Vec<(String, f64)> = out.iter().map(|(k, &v)| (k.clone(), v)).collect();
    for (k, v) in pairs {
        if k.len() == 6 {
            out.insert(format!("{}_{}", &k[..3], &k[3..]), v);
        }
    }
    out
}

pub fn evaluate_alarm(
    sym: &str,
    info: &Quote,
    rule: &Value,
    state: &mut AlarmState,
    extended: bool,
    position: Option<&Position>,
) -> Vec<AlarmHistoryEntry> {
    let mut events = Vec::new();
    let Some(rule_obj) = rule.as_object() else {
        return events;
    };
    let ts = now_epoch();
    let mut price = info.price;
    let mut pct = info.change_pct;
    if extended && matches!(info.ext_session.as_deref(), Some("pre" | "post")) {
        if let Some(ep) = info.ext_price {
            price = ep;
            if let Some(epct) = info.ext_change_pct {
                pct = epct;
            }
        }
    }
    let flags = state.flags.entry(sym.to_string()).or_default();
    let cur = &info.currency;

    let mut push = |kind: &str, message: String| {
        events.push(AlarmHistoryEntry {
            ts,
            symbol: sym.to_string(),
            kind: kind.to_string(),
            message,
        });
    };

    if let Some(above) = to_finite_f64(rule_obj.get("above")) {
        let active = price >= above;
        if active && !*flags.get("above").unwrap_or(&false) {
            push(
                "above",
                format!(
                    "{sym} {} üzerine çıktı (şimdi {})",
                    fmt_money(above, cur),
                    fmt_money(price, cur)
                ),
            );
        }
        flags.insert("above".into(), active);
    }
    if let Some(below) = to_finite_f64(rule_obj.get("below")) {
        let active = price <= below;
        if active && !*flags.get("below").unwrap_or(&false) {
            push(
                "below",
                format!(
                    "{sym} {} altına indi (şimdi {})",
                    fmt_money(below, cur),
                    fmt_money(price, cur)
                ),
            );
        }
        flags.insert("below".into(), active);
    }
    if let Some(pct_thr) = to_finite_f64(rule_obj.get("pct")) {
        let active = pct.abs() >= pct_thr;
        if active && !*flags.get("pct").unwrap_or(&false) {
            push(
                "pct",
                format!("{sym} günlük değişim {pct:+.2}% (eşik ±{pct_thr:.2}%)"),
            );
        }
        flags.insert("pct".into(), active);
    }
    if let Some(pos) = position {
        if pos.avg > 0.0 && pos.qty > 0.0 {
            let pl_pct = (price / pos.avg - 1.0) * 100.0;
            if let Some(profit) = to_finite_f64(rule_obj.get("profit")) {
                let active = pl_pct >= profit;
                if active && !*flags.get("profit").unwrap_or(&false) {
                    push(
                        "profit",
                        format!("{sym} maliyete göre kâr {pl_pct:+.2}% (eşik {profit:.1}%)"),
                    );
                }
                flags.insert("profit".into(), active);
            }
            if let Some(loss) = to_finite_f64(rule_obj.get("loss")) {
                let active = pl_pct <= -loss;
                if active && !*flags.get("loss").unwrap_or(&false) {
                    push(
                        "loss",
                        format!("{sym} maliyete göre zarar {pl_pct:+.2}% (eşik {loss:.1}%)"),
                    );
                }
                flags.insert("loss".into(), active);
            }
        }
    }
    if let Some(vol_thr) = to_finite_f64(rule_obj.get("vol_spike")) {
        let ratio = volume_spike(&info.spark_volumes, 20);
        let active = ratio.is_some_and(|r| r >= vol_thr);
        if active && !*flags.get("vol_spike").unwrap_or(&false) {
            if let Some(r) = ratio {
                push(
                    "vol_spike",
                    format!("{sym} hacim spike'ı {r:.1}x (eşik {vol_thr:.1}x)"),
                );
            }
        }
        flags.insert("vol_spike".into(), active);
    }
    if let Some(rsi_val) = rsi(&info.spark, 14) {
        if let Some(ra) = to_finite_f64(rule_obj.get("rsi_above")) {
            let active = rsi_val >= ra;
            if active && !*flags.get("rsi_above").unwrap_or(&false) {
                push(
                    "rsi_above",
                    format!("{sym} RSI {rsi_val:.0} üstüne çıktı (eşik {ra:.0})"),
                );
            }
            flags.insert("rsi_above".into(), active);
        }
        if let Some(rb) = to_finite_f64(rule_obj.get("rsi_below")) {
            let active = rsi_val <= rb;
            if active && !*flags.get("rsi_below").unwrap_or(&false) {
                push(
                    "rsi_below",
                    format!("{sym} RSI {rsi_val:.0} altına indi (eşik {rb:.0})"),
                );
            }
            flags.insert("rsi_below".into(), active);
        }
    }
    if rule_obj.get("sma_cross") == Some(&Value::Bool(true)) && info.spark.len() >= 21 {
        let line = sma(&info.spark, 20);
        if let Some(Some(sma_last)) = line.last() {
            let last_close = *info.spark.last().unwrap();
            let sign_now = if last_close >= *sma_last { 1i8 } else { -1i8 };
            if let Some(&prev_sign) = state.sma_sign.get(sym) {
                if prev_sign != sign_now {
                    let dir = if sign_now > 0 { "üzerine çıktı" } else { "altına indi" };
                    push(
                        "sma_cross",
                        format!(
                            "{sym} SMA20 {dir} (fiyat {}, SMA {})",
                            fmt_money(last_close, cur),
                            fmt_money(*sma_last, cur)
                        ),
                    );
                }
            }
            state.sma_sign.insert(sym.to_string(), sign_now);
        }
    }
    events
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fx_direct_inverse_and_usd_pivot() {
        let mut rates = HashMap::new();
        rates.insert("USDTRY".into(), 38.0);
        rates.insert("EURUSD".into(), 1.10);
        assert!((get_fx_rate("USD", "TRY", &rates).unwrap() - 38.0).abs() < 1e-6);
        assert!((get_fx_rate("TRY", "USD", &rates).unwrap() - (1.0 / 38.0)).abs() < 1e-6);
        let eur_try = get_fx_rate("EUR", "TRY", &rates).unwrap();
        assert!((eur_try - 41.8).abs() < 1e-6);

        let dir = crate::config::test_temp_dir();
        let path = dir.path().join("fx-cache.json");
        save_fx_cache(&path, &rates, Some(1000.0));
        let (loaded, ts) = load_fx_cache(&path, FX_CACHE_TTL, Some(1500.0));
        assert_eq!(ts, Some(1000.0));
        assert_eq!(loaded["USDTRY"], 38.0);
        let (expired, _) = load_fx_cache(&path, FX_CACHE_TTL, Some(1000.0 + FX_CACHE_TTL + 1.0));
        assert!(expired.is_empty());
    }

    #[test]
    fn csv_import_and_export_roundtrip() {
        let csv = "Sembol;Adet;Ortalama;Hedef;Not;ParaBirimi\nAAPL;10,5;150.25;220;'=SUM(1);USD\nBAD!;;10\nTOPLAM;100;100\n";
        let preview = parse_portfolio_csv_text(csv);
        assert_eq!(preview.rows, 1);
        assert_eq!(preview.errors.len(), 1);
        let pos = &preview.positions["AAPL"];
        assert!((pos.qty - 10.5).abs() < 1e-6);
        assert!((pos.avg - 150.25).abs() < 1e-6);
        assert_eq!(pos.note.as_deref(), Some("=SUM(1)"));

        let exported = export_portfolio_csv(&preview.positions, &HashMap::new(), true);
        assert!(exported.contains("AAPL;10.5;150.25;220;'=SUM(1);USD"));
    }

    #[test]
    fn alarm_triggers_once_and_rearms() {
        let mut q = Quote {
            symbol: "AAPL".into(),
            currency: "USD".into(),
            price: 205.0,
            prev_close: 195.0,
            change_pct: 5.13,
            ..Default::default()
        };
        let rule = json!({ "above": 200.0, "pct": 5.0 });
        let mut st = AlarmState::default();
        let ev1 = evaluate_alarm("AAPL", &q, &rule, &mut st, false, None);
        assert_eq!(ev1.len(), 2);
        let ev2 = evaluate_alarm("AAPL", &q, &rule, &mut st, false, None);
        assert!(ev2.is_empty());
        q.price = 195.0;
        let _ = evaluate_alarm("AAPL", &q, &rule, &mut st, false, None);
        q.price = 202.0;
        let ev3 = evaluate_alarm("AAPL", &q, &rule, &mut st, false, None);
        assert_eq!(ev3.len(), 1);
    }
}
