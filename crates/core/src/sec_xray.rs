//! Pure-Rust SEC EDGAR '5-Second X-Ray' engine: company_tickers, companyfacts,
//! submissions, Form 4 XML insider net summary, non-operating entity detection,
//! Markdown summary formatter, and 24h disk cache. Zero Tauri imports.

use crate::config::{atomic_write_json, now_epoch, to_finite_f64};
use chrono::{NaiveDate, Utc};
use reqwest::Client;
use serde_json::{json, Map, Value};
use std::collections::{BTreeMap, HashMap};
use std::fs;
use std::path::Path;
use std::sync::Mutex;
use std::time::{Duration, Instant};

pub const XRAY_TTL: f64 = 24.0 * 3600.0;
pub const XRAY_FAIL_TTL: f64 = 10.0 * 60.0;
pub const TICKERS_TTL: f64 = 24.0 * 3600.0;
pub const XRAY_CACHE_MAX: usize = 32;
pub const FORM4_SAMPLE_LIMIT: usize = 4;
pub const FORM4_BUDGET_SECS: f64 = 3.5;

pub const XRAY_CACHE_FILENAME: &str = "sec-xray-cache.json";
pub const TICKERS_CACHE_FILENAME: &str = "sec-tickers-cache.json";

const DILUTION_FORMS: &[&str] = &[
    "S-3", "S-3ASR", "S-3/A", "S-1", "S-1/A", "F-3", "F-3ASR", "424B3", "424B4", "424B5", "424B7",
];
const INSIDER_FORMS: &[&str] = &["4", "4/A"];
const RULE144_FORMS: &[&str] = &["144", "144/A"];
const PERIODIC_FORMS: &[&str] = &["10-Q", "10-K", "20-F", "6-K", "8-K", "8-K/A"];
const CRITICAL_8K_ITEMS: &[&str] = &["1.03", "2.06", "3.01", "3.02", "4.02"];

fn item_8k_label(code: &str) -> Option<&'static str> {
    match code {
        "1.01" => Some("Kritik anlaşma"),
        "1.02" => Some("Anlaşma feshi"),
        "1.03" => Some("İflas/konkordato"),
        "2.02" => Some("Bilanço/sonuç"),
        "2.06" => Some("Değer düşüklüğü"),
        "3.01" => Some("Kotasyon uyarısı"),
        "3.02" => Some("Özel hisse satışı"),
        "4.02" => Some("Tablo düzeltme"),
        "5.02" => Some("Yönetici değişikliği"),
        _ => None,
    }
}

pub fn sec_user_agent() -> String {
    std::env::var("SW_SEC_USER_AGENT")
        .ok()
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
        .unwrap_or_else(|| "StockWidgetDesktop arif162003@gmail.com".to_string())
}

pub fn is_sec_eligible_symbol(symbol: &str) -> bool {
    let sym = symbol.trim().to_ascii_uppercase();
    if sym.is_empty()
        || sym.starts_with('^')
        || sym.contains('=')
        || sym.ends_with(".IS")
        || sym.contains("-USD")
    {
        return false;
    }
    let bytes = sym.as_bytes();
    if let Some(pos) = bytes.iter().position(|&b| b == b'.' || b == b'-') {
        let head = &bytes[..pos];
        let tail = &bytes[pos + 1..];
        (1..=5).contains(&head.len())
            && head.iter().all(|b| b.is_ascii_uppercase())
            && tail.len() == 1
            && tail[0].is_ascii_uppercase()
    } else {
        (1..=5).contains(&bytes.len()) && bytes.iter().all(|b| b.is_ascii_uppercase())
    }
}

fn parse_date(val: Option<&Value>) -> Option<NaiveDate> {
    let s = val?.as_str()?;
    if s.len() < 10 {
        return None;
    }
    NaiveDate::parse_from_str(&s[..10], "%Y-%m-%d").ok()
}

fn latest_instant(section: &Map<String, Value>, tags: &[&str], unit_key: &str) -> (Option<f64>, Option<NaiveDate>) {
    let mut best_val: Option<f64> = None;
    let mut best_end: Option<NaiveDate> = None;
    let mut best_filed: Option<NaiveDate> = None;
    for &tag in tags {
        let Some(rows) = section
            .get(tag)
            .and_then(|n| n.get("units"))
            .and_then(|u| u.get(unit_key))
            .and_then(Value::as_array)
        else {
            continue;
        };
        for r in rows {
            let Some(val) = to_finite_f64(r.get("val")) else { continue };
            let Some(end) = parse_date(r.get("end")) else { continue };
            let filed = parse_date(r.get("filed")).unwrap_or(end);
            let better = match (best_end, best_filed) {
                (None, _) => true,
                (Some(be), _) if end > be => true,
                (Some(be), Some(bf)) if end == be && filed > bf => true,
                (Some(be), None) if end == be => true,
                _ => false,
            };
            if better {
                best_end = Some(end);
                best_filed = Some(filed);
                best_val = Some(val);
            }
        }
    }
    (best_val, best_end)
}

fn collect_instant_series(
    section: &Map<String, Value>,
    tags: &[&str],
    unit_key: &str,
) -> BTreeMap<NaiveDate, f64> {
    let mut by_date: BTreeMap<NaiveDate, (NaiveDate, f64)> = BTreeMap::new();
    for &tag in tags {
        let Some(rows) = section
            .get(tag)
            .and_then(|n| n.get("units"))
            .and_then(|u| u.get(unit_key))
            .and_then(Value::as_array)
        else {
            continue;
        };
        for r in rows {
            let Some(val) = to_finite_f64(r.get("val")) else { continue };
            let Some(end) = parse_date(r.get("end")) else { continue };
            let filed = parse_date(r.get("filed")).unwrap_or(end);
            match by_date.get(&end) {
                Some(&(prev_filed, _)) if filed <= prev_filed => {}
                _ => {
                    by_date.insert(end, (filed, val));
                }
            }
        }
    }
    by_date.into_iter().map(|(d, (_, v))| (d, v)).collect()
}

fn collect_share_series(facts: &Value) -> Vec<(NaiveDate, f64)> {
    let facts_root = facts.get("facts").and_then(Value::as_object);
    let gaap = facts_root
        .and_then(|f| f.get("us-gaap"))
        .and_then(Value::as_object);
    let dei = facts_root
        .and_then(|f| f.get("dei"))
        .and_then(Value::as_object);

    let mut by_date: BTreeMap<NaiveDate, (NaiveDate, f64)> = BTreeMap::new();
    let sources: [(Option<&Map<String, Value>>, &str); 3] = [
        (gaap, "CommonStockSharesOutstanding"),
        (dei, "EntityCommonStockSharesOutstanding"),
        (gaap, "WeightedAverageNumberOfSharesOutstandingBasic"),
    ];
    for (sec_opt, tag) in sources {
        let Some(sec) = sec_opt else { continue };
        let Some(rows) = sec
            .get(tag)
            .and_then(|n| n.get("units"))
            .and_then(|u| u.get("shares"))
            .and_then(Value::as_array)
        else {
            continue;
        };
        for r in rows {
            let Some(val) = to_finite_f64(r.get("val")).filter(|&v| v > 0.0) else {
                continue;
            };
            let Some(end) = parse_date(r.get("end")) else { continue };
            let filed = parse_date(r.get("filed")).unwrap_or(end);
            match by_date.get(&end) {
                Some(&(prev_filed, _)) if filed < prev_filed => {}
                _ => {
                    by_date.insert(end, (filed, val));
                }
            }
        }
        if by_date.len() >= 2 {
            break;
        }
    }
    by_date.into_iter().map(|(d, (_, v))| (d, v)).collect()
}

fn latest_ocf_monthly(gaap: &Map<String, Value>) -> (Option<f64>, Option<i64>, Option<NaiveDate>) {
    let Some(rows) = gaap
        .get("NetCashProvidedByUsedInOperatingActivities")
        .and_then(|n| n.get("units"))
        .and_then(|u| u.get("USD"))
        .and_then(Value::as_array)
    else {
        return (None, None, None);
    };
    let mut best_end: Option<NaiveDate> = None;
    let mut best_filed: Option<NaiveDate> = None;
    let mut best_span: i64 = 0;
    let mut best_val: Option<f64> = None;

    for r in rows {
        let Some(val) = to_finite_f64(r.get("val")) else { continue };
        let Some(start) = parse_date(r.get("start")) else { continue };
        let Some(end) = parse_date(r.get("end")) else { continue };
        let days = (end - start).num_days();
        if !(60..=400).contains(&days) {
            continue;
        }
        let filed = parse_date(r.get("filed")).unwrap_or(end);
        let better = match (best_end, best_filed) {
            (None, _) => true,
            (Some(be), _) if end > be => true,
            (Some(be), Some(bf)) if end == be && filed > bf => true,
            (Some(be), Some(bf)) if end == be && filed == bf && days < best_span => true,
            _ => false,
        };
        if better {
            best_end = Some(end);
            best_filed = Some(filed);
            best_span = days;
            best_val = Some(val);
        }
    }
    let Some(val) = best_val else {
        return (None, None, None);
    };
    if best_span <= 0 {
        return (None, None, None);
    }
    let months = (best_span as f64 / 30.4375).max(1.0);
    (Some(val / months), Some(months.round() as i64), best_end)
}

fn quarterly_tail(series: &[(NaiveDate, f64)], limit: usize, min_gap_days: i64) -> Vec<Value> {
    let mut picked: Vec<(NaiveDate, f64)> = Vec::new();
    for &(dt, val) in series.iter().rev() {
        if let Some(&(last_d, _)) = picked.last() {
            if (last_d - dt).num_days() < min_gap_days {
                continue;
            }
        }
        picked.push((dt, val));
        if picked.len() >= limit {
            break;
        }
    }
    picked.reverse();
    picked
        .into_iter()
        .map(|(d, v)| json!({ "date": d.format("%Y-%m-%d").to_string(), "value": v }))
        .collect()
}

pub fn parse_company_facts(facts: &Value) -> Map<String, Value> {
    let empty = Map::new();
    let gaap = facts
        .get("facts")
        .and_then(|f| f.get("us-gaap"))
        .and_then(Value::as_object)
        .unwrap_or(&empty);

    let cash_tags = &[
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    ];
    let sti_tags = &["ShortTermInvestments", "MarketableSecuritiesCurrent"];

    let (cash, cash_end) = latest_instant(gaap, cash_tags, "USD");
    let (sti, sti_end) = latest_instant(gaap, sti_tags, "USD");
    let mut total_cash = cash;
    if let (Some(c), Some(s), Some(ce), Some(se)) = (cash, sti, cash_end, sti_end) {
        if (ce - se).num_days().abs() <= 10 {
            total_cash = Some(c + s);
        }
    }

    let (lt_debt, lt_end) = latest_instant(gaap, &["LongTermDebtNoncurrent", "LongTermDebt"], "USD");
    let (st_debt, st_end) =
        latest_instant(gaap, &["LongTermDebtCurrent", "ShortTermBorrowings", "DebtCurrent"], "USD");
    let mut total_debt: Option<f64> = None;
    for (dval, dend) in [(lt_debt, lt_end), (st_debt, st_end)] {
        if let (Some(v), Some(d)) = (dval, dend) {
            if let Some(ref_end) = cash_end {
                if (ref_end - d).num_days() > 420 {
                    continue;
                }
            }
            total_debt = Some(total_debt.unwrap_or(0.0) + v);
        }
    }

    let (monthly_ocf, ocf_months, ocf_end) = latest_ocf_monthly(gaap);
    let mut runway_months: Option<f64> = None;
    let mut cash_positive = false;
    if let Some(mocf) = monthly_ocf {
        if mocf >= 0.0 {
            cash_positive = true;
        } else if let Some(tc) = total_cash {
            if tc > 0.0 {
                runway_months = Some(tc / mocf.abs());
            }
        }
    }

    let shares_series = collect_share_series(facts);
    let mut shares_latest: Option<f64> = None;
    let mut dilution_1y_pct: Option<f64> = None;
    if let Some(&(latest_d, sl)) = shares_series.last() {
        shares_latest = Some(sl);
        let target_d = latest_d - chrono::Duration::days(365);
        let mut best_prev: Option<(i64, f64)> = None;
        for &(d, v) in &shares_series[..shares_series.len() - 1] {
            let span = (latest_d - d).num_days();
            if (180..=500).contains(&span) {
                let dist = (d - target_d).num_days().abs();
                if best_prev.is_none_or(|(bd, _)| dist < bd) {
                    best_prev = Some((dist, v));
                }
            }
        }
        if let Some((_, prev_s)) = best_prev {
            if prev_s > 0.0 {
                dilution_1y_pct = Some((sl / prev_s - 1.0) * 100.0);
            }
        }
    }

    let cash_map = collect_instant_series(gaap, cash_tags, "USD");
    let sti_map = collect_instant_series(gaap, sti_tags, "USD");
    let combined_cash: Vec<(NaiveDate, f64)> = cash_map
        .into_iter()
        .map(|(dt, c)| {
            let extra = sti_map
                .iter()
                .find(|(&sdt, _)| (dt - sdt).num_days().abs() <= 10)
                .map(|(_, &v)| v)
                .unwrap_or(0.0);
            (dt, c + extra)
        })
        .collect();
    let cash_history = quarterly_tail(&combined_cash, 4, 45);
    let shares_history = quarterly_tail(&shares_series, 4, 45);

    let mut out = Map::new();
    out.insert("cash".into(), json!(total_cash));
    out.insert(
        "cash_date".into(),
        json!(cash_end.map(|d| d.format("%Y-%m-%d").to_string())),
    );
    out.insert("debt".into(), json!(total_debt));
    out.insert("monthly_ocf".into(), json!(monthly_ocf));
    out.insert("ocf_months".into(), json!(ocf_months));
    out.insert(
        "ocf_date".into(),
        json!(ocf_end.map(|d| d.format("%Y-%m-%d").to_string())),
    );
    out.insert("runway_months".into(), json!(runway_months));
    out.insert("cash_positive".into(), json!(cash_positive));
    out.insert("shares".into(), json!(shares_latest));
    out.insert("dilution_1y_pct".into(), json!(dilution_1y_pct));
    out.insert("cash_history".into(), Value::Array(cash_history));
    out.insert("shares_history".into(), Value::Array(shares_history));
    out
}

fn format_8k_items(raw: Option<&Value>) -> (String, bool) {
    let codes: Vec<String> = match raw {
        Some(Value::String(s)) => s
            .split(',')
            .map(str::trim)
            .filter(|c| !c.is_empty())
            .map(String::from)
            .collect(),
        Some(Value::Array(arr)) => arr
            .iter()
            .filter_map(Value::as_str)
            .map(str::trim)
            .filter(|c| !c.is_empty())
            .map(String::from)
            .collect(),
        _ => Vec::new(),
    };
    let critical = codes.iter().any(|c| CRITICAL_8K_ITEMS.contains(&c.as_str()));
    let labeled: Vec<String> = codes
        .iter()
        .filter_map(|c| item_8k_label(c).map(|lbl| format!("{c} {lbl}")))
        .take(2)
        .collect();
    if !labeled.is_empty() {
        return (labeled.join(" · "), critical);
    }
    let non_ex: Vec<&str> = codes
        .iter()
        .map(String::as_str)
        .filter(|&c| c != "9.01")
        .take(2)
        .collect();
    (non_ex.join(", "), critical)
}

pub fn parse_submissions(
    subs: &Value,
    cik: &str,
    today: Option<NaiveDate>,
) -> (Map<String, Value>, Vec<String>) {
    let now_d = today.unwrap_or_else(|| Utc::now().date_naive());
    let recent = subs
        .get("filings")
        .and_then(|f| f.get("recent"))
        .and_then(Value::as_object);
    let empty_vec: Vec<Value> = Vec::new();
    let forms = recent
        .and_then(|r| r.get("form"))
        .and_then(Value::as_array)
        .unwrap_or(&empty_vec);
    let dates = recent
        .and_then(|r| r.get("filingDate"))
        .and_then(Value::as_array)
        .unwrap_or(&empty_vec);
    let accns = recent
        .and_then(|r| r.get("accessionNumber"))
        .and_then(Value::as_array)
        .unwrap_or(&empty_vec);
    let docs = recent
        .and_then(|r| r.get("primaryDocument"))
        .and_then(Value::as_array)
        .unwrap_or(&empty_vec);
    let items_list = recent
        .and_then(|r| r.get("items"))
        .and_then(Value::as_array)
        .unwrap_or(&empty_vec);

    let cik_num = cik.trim_start_matches('0');
    let cik_num = if cik_num.is_empty() { "0" } else { cik_num };

    let mut dilution_hits = Vec::new();
    let mut critical_8k_hits = Vec::new();
    let mut form4_90d = 0usize;
    let mut form4_xml_urls = Vec::new();
    let mut rule144_90d = 0usize;
    let mut recent_filings = Vec::new();

    let n = forms.len().min(dates.len());
    for (i, form_val) in forms.iter().enumerate().take(n) {
        let form = form_val.as_str().unwrap_or("").trim().to_ascii_uppercase();
        let Some(fdate) = parse_date(dates.get(i)) else { continue };
        if form.is_empty() {
            continue;
        }
        let age = (now_d - fdate).num_days();
        if age > 365 {
            break;
        }
        let accn = accns.get(i).and_then(Value::as_str).unwrap_or("");
        let doc = docs.get(i).and_then(Value::as_str).unwrap_or("");
        let url = if !accn.is_empty() && !doc.is_empty() {
            format!(
                "https://www.sec.gov/Archives/edgar/data/{cik_num}/{}/{doc}",
                accn.replace('-', "")
            )
        } else {
            format!("https://www.sec.gov/edgar/browse/?CIK={cik}")
        };
        let (items_label, is_crit_8k) = if matches!(form.as_str(), "8-K" | "8-K/A") {
            format_8k_items(items_list.get(i))
        } else {
            (String::new(), false)
        };

        let date_str = fdate.format("%Y-%m-%d").to_string();
        if age <= 180 && DILUTION_FORMS.contains(&form.as_str()) {
            dilution_hits.push(json!({ "form": form, "date": date_str, "url": url }));
        }
        if age <= 90 && is_crit_8k {
            critical_8k_hits.push(json!({
                "form": form,
                "date": date_str,
                "items_label": items_label,
                "url": url,
            }));
        }
        if age <= 90 && INSIDER_FORMS.contains(&form.as_str()) {
            form4_90d += 1;
            if form4_xml_urls.len() < FORM4_SAMPLE_LIMIT && !accn.is_empty() && !doc.is_empty() {
                let raw_doc = doc.rsplit('/').next().unwrap_or(doc);
                if raw_doc.to_ascii_lowercase().ends_with(".xml") {
                    form4_xml_urls.push(format!(
                        "https://www.sec.gov/Archives/edgar/data/{cik_num}/{}/{raw_doc}",
                        accn.replace('-', "")
                    ));
                }
            }
        }
        if age <= 90 && RULE144_FORMS.contains(&form.as_str()) {
            rule144_90d += 1;
        }
        if recent_filings.len() < 6
            && (PERIODIC_FORMS.contains(&form.as_str()) || DILUTION_FORMS.contains(&form.as_str()))
        {
            let mut rec = json!({
                "form": form,
                "date": date_str,
                "url": url,
                "description": items_label,
            });
            if let Some(m) = rec.as_object_mut() {
                if !items_label.is_empty() {
                    m.insert("items_label".into(), json!(items_label));
                }
                if is_crit_8k {
                    m.insert("critical".into(), json!(true));
                }
            }
            recent_filings.push(rec);
        }
    }

    let tickers_count = subs
        .get("tickers")
        .and_then(Value::as_array)
        .map(Vec::len)
        .unwrap_or(0);

    let dil_count = dilution_hits.len();
    let crit_count = critical_8k_hits.len();
    dilution_hits.truncate(5);
    critical_8k_hits.truncate(5);

    let mut out = Map::new();
    out.insert(
        "company_name".into(),
        json!(subs.get("name").and_then(Value::as_str).unwrap_or("")),
    );
    out.insert("cik".into(), json!(cik));
    out.insert(
        "sic".into(),
        json!(subs.get("sic").and_then(Value::as_str).unwrap_or("").trim()),
    );
    out.insert(
        "sic_desc".into(),
        json!(subs.get("sicDescription").and_then(Value::as_str).unwrap_or("").trim()),
    );
    out.insert(
        "entity_type".into(),
        json!(subs.get("entityType").and_then(Value::as_str).unwrap_or("").trim()),
    );
    out.insert("tickers_count".into(), json!(tickers_count));
    out.insert("dilution_filings".into(), Value::Array(dilution_hits));
    out.insert("dilution_count_180d".into(), json!(dil_count));
    out.insert("critical_8k_90d".into(), Value::Array(critical_8k_hits));
    out.insert("critical_8k_count_90d".into(), json!(crit_count));
    out.insert("form4_90d".into(), json!(form4_90d));
    out.insert("rule144_90d".into(), json!(rule144_90d));
    out.insert("recent_filings".into(), Value::Array(recent_filings));
    out.insert(
        "edgar_url".into(),
        json!(format!("https://www.sec.gov/edgar/browse/?CIK={cik}")),
    );
    (out, form4_xml_urls)
}

fn xml_child_text<'a>(mut node: roxmltree::Node<'a, 'a>, path: &[&str]) -> String {
    for &name in path {
        let Some(next) = node.children().find(|c| c.tag_name().name() == name) else {
            return String::new();
        };
        node = next;
    }
    node.text().unwrap_or("").trim().to_string()
}

pub fn parse_form4_xml(xml_text: &str) -> (f64, f64, usize, usize) {
    let Ok(doc) = roxmltree::Document::parse(xml_text) else {
        return (0.0, 0.0, 0, 0);
    };
    let (mut buy_usd, mut sell_usd) = (0.0, 0.0);
    let (mut buy_cnt, mut sell_cnt) = (0usize, 0usize);
    for node in doc
        .descendants()
        .filter(|n| n.tag_name().name() == "nonDerivativeTransaction")
    {
        let code = xml_child_text(node, &["transactionCoding", "transactionCode"]).to_ascii_uppercase();
        if code != "P" && code != "S" {
            continue;
        }
        let sh_s = xml_child_text(node, &["transactionAmounts", "transactionShares", "value"]);
        let pr_s = xml_child_text(
            node,
            &["transactionAmounts", "transactionPricePerShare", "value"],
        );
        let (Ok(shares), Ok(price)) = (sh_s.parse::<f64>(), pr_s.parse::<f64>()) else {
            continue;
        };
        if shares <= 0.0 || price <= 0.0 || !shares.is_finite() || !price.is_finite() {
            continue;
        }
        let usd = shares * price;
        if code == "P" {
            buy_usd += usd;
            buy_cnt += 1;
        } else {
            sell_usd += usd;
            sell_cnt += 1;
        }
    }
    (buy_usd, sell_usd, buy_cnt, sell_cnt)
}

pub fn detect_non_operating_warning(
    facts_data: &Map<String, Value>,
    subs_data: &Map<String, Value>,
    instrument_type: &str,
) -> String {
    let itype = instrument_type.trim().to_ascii_uppercase();
    let sic = subs_data.get("sic").and_then(Value::as_str).unwrap_or("").trim();
    let sic_desc = subs_data
        .get("sic_desc")
        .and_then(Value::as_str)
        .unwrap_or("")
        .to_lowercase();
    let tickers_count = subs_data
        .get("tickers_count")
        .and_then(Value::as_u64)
        .unwrap_or(0);

    if matches!(itype.as_str(), "ETF" | "MUTUALFUND" | "INDEX")
        || matches!(sic, "6722" | "6726")
        || ["investment office", "management investment", "etf", "etn"]
            .iter()
            .any(|kw| sic_desc.contains(kw))
    {
        return "etf_etn".to_string();
    }
    if sic.starts_with("60") && tickers_count >= 5 {
        return "etn_issuer".to_string();
    }
    if facts_data.get("cash").is_none_or(Value::is_null)
        && facts_data.get("monthly_ocf").is_none_or(Value::is_null)
        && facts_data.get("shares").is_none_or(Value::is_null)
    {
        return "no_xbrl".to_string();
    }
    String::new()
}

fn compact_num(val: Option<f64>, prefix: &str) -> String {
    let Some(v) = val.filter(|f| f.is_finite()) else {
        return "—".to_string();
    };
    let neg = if v < 0.0 { "-" } else { "" };
    let a = v.abs();
    let txt = if a >= 1e12 {
        format!("{:.2}T", a / 1e12)
    } else if a >= 1e9 {
        format!("{:.2}B", a / 1e9)
    } else if a >= 1e6 {
        format!("{:.1}M", a / 1e6)
    } else if a >= 1e3 {
        format!("{:.1}K", a / 1e3)
    } else {
        format!("{a:.0}")
    };
    format!("{neg}{prefix}{txt}")
}

pub fn format_xray_summary(data: &Value) -> String {
    if data.get("status").and_then(Value::as_str) != Some("ok") {
        return String::new();
    }
    let sym = data.get("symbol").and_then(Value::as_str).unwrap_or("").to_ascii_uppercase();
    let cname = data.get("company_name").and_then(Value::as_str).unwrap_or(&sym);
    let mut lines = vec![format!("### SEC Röntgen · {sym} ({cname})")];
    let cash_s = compact_num(to_finite_f64(data.get("cash")), "$");
    let debt_s = compact_num(to_finite_f64(data.get("debt")), "$");
    let cdate = data.get("cash_date").and_then(Value::as_str).unwrap_or("—");
    lines.push(format!("- **Nakit / Borç ({cdate}):** {cash_s} / {debt_s}"));

    let runway_s = if data.get("cash_positive").and_then(Value::as_bool).unwrap_or(false) {
        "Nakit üretiyor".to_string()
    } else if let Some(rm) = to_finite_f64(data.get("runway_months")) {
        format!("{rm:.1} ay")
    } else {
        "—".to_string()
    };
    let ocf_s = match to_finite_f64(data.get("monthly_ocf")) {
        Some(m) => {
            let sign = if m >= 0.0 { "+" } else { "-" };
            format!("{sign}{}/ay", compact_num(Some(m.abs()), "$"))
        }
        None => "—".to_string(),
    };
    lines.push(format!("- **Runway / Aylık OCF:** {runway_s} ({ocf_s})"));

    let dil_s = match to_finite_f64(data.get("dilution_1y_pct")) {
        Some(d) => format!("{d:+.1}%"),
        None => "—".to_string(),
    };
    lines.push(format!("- **1Y Seyreltme:** {dil_s}"));

    let edgar = data.get("edgar_url").and_then(Value::as_str).unwrap_or("");
    if !edgar.is_empty() {
        lines.push(format!("- **EDGAR:** {edgar}"));
    }
    lines.join("\n")
}

// --- In-memory + Disk Cache ---

type TickerMap = HashMap<String, (String, String)>;

#[derive(Default)]
pub struct SecXrayCache {
    tickers: Mutex<(f64, TickerMap)>,
    xray: Mutex<Vec<(String, f64, Value)>>,
    fail: Mutex<HashMap<String, f64>>,
}

impl SecXrayCache {
    fn load_xray_from_disk(&self, data_dir: &Path, sym: &str, now: f64) -> Option<Value> {
        let path = data_dir.join(XRAY_CACHE_FILENAME);
        let text = fs::read_to_string(path).ok()?;
        let root: Value = serde_json::from_str(&text).ok()?;
        let rec = root.get("entries")?.get(sym)?;
        let ts = to_finite_f64(rec.get("ts"))?;
        if now - ts >= XRAY_TTL {
            return None;
        }
        let data = rec.get("data")?.clone();
        if data.get("status").and_then(Value::as_str) != Some("ok") {
            return None;
        }
        self.put_xray_mem(sym, ts, data.clone());
        Some(data)
    }

    fn put_xray_mem(&self, sym: &str, ts: f64, data: Value) {
        if let Ok(mut g) = self.xray.lock() {
            g.retain(|(s, _, _)| s != sym);
            while g.len() >= XRAY_CACHE_MAX {
                g.remove(0);
            }
            g.push((sym.to_string(), ts, data));
        }
    }

    fn save_xray_to_disk(&self, data_dir: &Path) {
        let mut entries = Map::new();
        if let Ok(g) = self.xray.lock() {
            for (sym, ts, data) in g.iter() {
                if data.get("status").and_then(Value::as_str) == Some("ok") {
                    entries.insert(sym.clone(), json!({ "ts": ts, "data": data }));
                }
            }
        }
        let _ = atomic_write_json(&data_dir.join(XRAY_CACHE_FILENAME), &json!({ "entries": entries }), false);
    }

    async fn load_ticker_map(
        &self,
        client: &Client,
        data_dir: &Path,
        ua: &str,
    ) -> Result<HashMap<String, (String, String)>, String> {
        let now = now_epoch();
        if let Ok(g) = self.tickers.lock() {
            if !g.1.is_empty() && now - g.0 < TICKERS_TTL {
                return Ok(g.1.clone());
            }
        }
        let path = data_dir.join(TICKERS_CACHE_FILENAME);
        if let Ok(text) = fs::read_to_string(&path) {
            if let Ok(Value::Object(root)) = serde_json::from_str::<Value>(&text) {
                if let Some(ts) = to_finite_f64(root.get("ts")).filter(|&t| now - t < TICKERS_TTL) {
                    if let Some(Value::Object(m)) = root.get("map") {
                        let mut parsed = HashMap::new();
                        for (k, v) in m {
                            if let Some(arr) = v.as_array() {
                                if arr.len() == 2 {
                                    if let (Some(c), Some(t)) = (arr[0].as_str(), arr[1].as_str()) {
                                        parsed.insert(k.to_ascii_uppercase(), (c.to_string(), t.to_string()));
                                    }
                                }
                            }
                        }
                        if !parsed.is_empty() {
                            if let Ok(mut g) = self.tickers.lock() {
                                *g = (ts, parsed.clone());
                            }
                            return Ok(parsed);
                        }
                    }
                }
            }
        }

        let resp = client
            .get("https://www.sec.gov/files/company_tickers.json")
            .header("User-Agent", ua)
            .header("Accept", "application/json")
            .send()
            .await
            .map_err(|e| format!("SEC tickers alınamadı: {e}"))?;
        if !resp.status().is_success() {
            return Err(format!("SEC tickers HTTP {}", resp.status().as_u16()));
        }
        let raw: Value = resp.json().await.map_err(|e| format!("SEC tickers JSON: {e}"))?;
        let mut mapping = HashMap::new();
        let mut disk_map = Map::new();
        if let Some(obj) = raw.as_object() {
            for rec in obj.values() {
                let tk = rec
                    .get("ticker")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .trim()
                    .to_ascii_uppercase();
                let title = rec
                    .get("title")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .trim()
                    .to_string();
                let cik_num = rec.get("cik_str").and_then(Value::as_u64);
                if !tk.is_empty() {
                    if let Some(cn) = cik_num {
                        let cik = format!("{cn:010}");
                        disk_map.insert(tk.clone(), json!([cik, title]));
                        mapping.insert(tk, (cik, title));
                    }
                }
            }
        }
        if let Ok(mut g) = self.tickers.lock() {
            *g = (now, mapping.clone());
        }
        let _ = atomic_write_json(&path, &json!({ "ts": now, "map": disk_map }), false);
        Ok(mapping)
    }
}

pub async fn fetch_sec_xray(
    client: &Client,
    cache: &SecXrayCache,
    data_dir: &Path,
    symbol: &str,
    force: bool,
    instrument_type: &str,
) -> Value {
    let sym = symbol.trim().to_ascii_uppercase();
    if !is_sec_eligible_symbol(&sym) {
        return json!({ "status": "not_us", "symbol": sym });
    }
    let now = now_epoch();
    if !force {
        if let Ok(g) = cache.xray.lock() {
            if let Some((_, ts, data)) = g.iter().find(|(s, _, _)| s == &sym) {
                if now - ts < XRAY_TTL {
                    return data.clone();
                }
            }
        }
        if let Some(disk_hit) = cache.load_xray_from_disk(data_dir, &sym, now) {
            return disk_hit;
        }
        if let Ok(f) = cache.fail.lock() {
            if let Some(&fts) = f.get(&sym) {
                if now - fts < XRAY_FAIL_TTL {
                    return json!({
                        "status": "error",
                        "symbol": sym,
                        "message": "SEC geçici olarak yanıt vermedi."
                    });
                }
            }
        }
    }

    let ua = sec_user_agent();
    let tmap = match cache.load_ticker_map(client, data_dir, &ua).await {
        Ok(m) => m,
        Err(e) => {
            if let Ok(mut f) = cache.fail.lock() {
                f.insert(sym.clone(), now);
            }
            return json!({ "status": "error", "symbol": sym, "message": e });
        }
    };
    let entry = tmap
        .get(&sym)
        .or_else(|| tmap.get(&sym.replace('.', "-")));
    let Some((cik, title)) = entry else {
        return json!({ "status": "not_found", "symbol": sym });
    };

    let facts_url = format!("https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json");
    let subs_url = format!("https://data.sec.gov/submissions/CIK{cik}.json");

    let r_facts = client
        .get(&facts_url)
        .header("User-Agent", &ua)
        .header("Accept", "application/json")
        .send()
        .await;
    let r_subs = client
        .get(&subs_url)
        .header("User-Agent", &ua)
        .header("Accept", "application/json")
        .send()
        .await;

    let (facts_json, subs_json) = match (r_facts, r_subs) {
        (Ok(rf), Ok(rs)) if rf.status().is_success() && rs.status().is_success() => {
            match (rf.json::<Value>().await, rs.json::<Value>().await) {
                (Ok(fj), Ok(sj)) => (fj, sj),
                _ => {
                    if let Ok(mut f) = cache.fail.lock() {
                        f.insert(sym.clone(), now);
                    }
                    return json!({ "status": "error", "symbol": sym, "message": "SEC JSON ayrıştırılamadı." });
                }
            }
        }
        _ => {
            if let Ok(mut f) = cache.fail.lock() {
                f.insert(sym.clone(), now);
            }
            return json!({ "status": "error", "symbol": sym, "message": "SEC EDGAR yanıt vermedi." });
        }
    };

    let facts_data = parse_company_facts(&facts_json);
    let (subs_data, form4_urls) = parse_submissions(&subs_json, cik, None);
    let warning = detect_non_operating_warning(&facts_data, &subs_data, instrument_type);

    let (mut buy_usd, mut sell_usd) = (0.0, 0.0);
    let (mut buy_cnt, mut sell_cnt, mut sampled) = (0usize, 0usize, 0usize);
    if warning.is_empty() && !form4_urls.is_empty() {
        let start = Instant::now();
        for (idx, url) in form4_urls.iter().take(FORM4_SAMPLE_LIMIT).enumerate() {
            if start.elapsed().as_secs_f64() >= FORM4_BUDGET_SECS {
                break;
            }
            if idx > 0 {
                tokio::time::sleep(Duration::from_millis(110)).await;
            }
            if let Ok(resp) = client
                .get(url)
                .header("User-Agent", &ua)
                .header("Accept", "application/xml, text/xml, */*")
                .timeout(Duration::from_secs(4))
                .send()
                .await
            {
                if resp.status().is_success() {
                    if let Ok(xml) = resp.text().await {
                        let (bu, su, bc, sc) = parse_form4_xml(&xml);
                        buy_usd += bu;
                        sell_usd += su;
                        buy_cnt += bc;
                        sell_cnt += sc;
                        sampled += 1;
                    }
                }
            }
        }
    }

    let mut out = Map::new();
    out.insert("status".into(), json!("ok"));
    out.insert("symbol".into(), json!(sym));
    let company_name = subs_data
        .get("company_name")
        .and_then(Value::as_str)
        .filter(|s| !s.is_empty())
        .unwrap_or(title.as_str())
        .to_string();
    out.insert("company_name".into(), json!(company_name));
    out.insert("entity_name".into(), json!(company_name));
    out.insert("cik".into(), json!(cik));
    out.insert("non_operating_warning".into(), json!(warning));
    out.insert(
        "warning".into(),
        if warning.is_empty() { Value::Null } else { json!(warning) },
    );
    let cash_trend: Vec<f64> = facts_data
        .get("cash_history")
        .and_then(Value::as_array)
        .map(|a| a.iter().filter_map(|x| to_finite_f64(x.get("value"))).collect())
        .unwrap_or_default();
    let shares_trend: Vec<f64> = facts_data
        .get("shares_history")
        .and_then(Value::as_array)
        .map(|a| a.iter().filter_map(|x| to_finite_f64(x.get("value"))).collect())
        .unwrap_or_default();
    let s3_cnt = subs_data.get("dilution_count_180d").cloned().unwrap_or(json!(0));
    let c8k_cnt = subs_data.get("critical_8k_count_90d").cloned().unwrap_or(json!(0));
    let f4_cnt = subs_data.get("form4_90d").cloned().unwrap_or(json!(0));
    let latest_filing_date = subs_data
        .get("recent_filings")
        .and_then(Value::as_array)
        .and_then(|a| a.first())
        .and_then(|x| x.get("date"))
        .cloned()
        .unwrap_or(Value::Null);
    for (k, v) in facts_data {
        out.insert(k, v);
    }
    for (k, v) in subs_data {
        out.insert(k, v);
    }
    out.insert("cash_trend".into(), json!(cash_trend));
    out.insert("shares_trend".into(), json!(shares_trend));
    out.insert("s3_424b_180d".into(), s3_cnt);
    out.insert("critical_8k_90d".into(), c8k_cnt);
    out.insert("insider_form4_count".into(), f4_cnt);
    out.insert("insider_buys_90d".into(), json!(buy_cnt));
    out.insert("insider_sells_90d".into(), json!(sell_cnt));
    out.insert("latest_filing_date".into(), latest_filing_date);
    out.insert("insider_buy_usd_90d".into(), json!(buy_usd));
    out.insert("insider_sell_usd_90d".into(), json!(sell_usd));
    out.insert("insider_buy_count_90d".into(), json!(buy_cnt));
    out.insert("insider_sell_count_90d".into(), json!(sell_cnt));
    out.insert("insider_sampled_90d".into(), json!(sampled));

    let val = Value::Object(out.clone());
    let summary_md = format_xray_summary(&val);
    out.insert("summary_md".into(), json!(summary_md));
    out.insert("summary_markdown".into(), json!(summary_md));
    let final_val = Value::Object(out);

    cache.put_xray_mem(&sym, now, final_val.clone());
    if let Ok(mut f) = cache.fail.lock() {
        f.remove(&sym);
    }
    cache.save_xray_to_disk(data_dir);
    final_val
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn eligibility_and_form4_xml() {
        assert!(is_sec_eligible_symbol("AAPL"));
        assert!(is_sec_eligible_symbol("BRK-B"));
        assert!(!is_sec_eligible_symbol("THYAO.IS"));
        assert!(!is_sec_eligible_symbol("BTC-USD"));
        assert!(!is_sec_eligible_symbol("^GSPC"));

        let xml = r#"<ownershipDocument><nonDerivativeTable>
            <nonDerivativeTransaction>
                <transactionCoding><transactionCode>P</transactionCode></transactionCoding>
                <transactionAmounts>
                    <transactionShares><value>1000</value></transactionShares>
                    <transactionPricePerShare><value>50.5</value></transactionPricePerShare>
                </transactionAmounts>
            </nonDerivativeTransaction>
            <nonDerivativeTransaction>
                <transactionCoding><transactionCode>A</transactionCode></transactionCoding>
                <transactionAmounts>
                    <transactionShares><value>5000</value></transactionShares>
                    <transactionPricePerShare><value>50.0</value></transactionPricePerShare>
                </transactionAmounts>
            </nonDerivativeTransaction>
            <nonDerivativeTransaction>
                <transactionCoding><transactionCode>S</transactionCode></transactionCoding>
                <transactionAmounts>
                    <transactionShares><value>200</value></transactionShares>
                    <transactionPricePerShare><value>60.0</value></transactionPricePerShare>
                </transactionAmounts>
            </nonDerivativeTransaction>
        </nonDerivativeTable></ownershipDocument>"#;
        let (buy, sell, bc, sc) = parse_form4_xml(xml);
        assert!((buy - 50_500.0).abs() < 1e-6);
        assert!((sell - 12_000.0).abs() < 1e-6);
        assert_eq!(bc, 1);
        assert_eq!(sc, 1);
    }

    #[test]
    fn parse_facts_and_submissions_and_summary() {
        let facts = json!({
            "facts": {
                "us-gaap": {
                    "CashAndCashEquivalentsAtCarryingValue": {
                        "units": { "USD": [{ "end": "2026-03-31", "filed": "2026-04-20", "val": 100_000_000.0 }] }
                    },
                    "NetCashProvidedByUsedInOperatingActivities": {
                        "units": { "USD": [{ "start": "2026-01-01", "end": "2026-03-31", "filed": "2026-04-20", "val": -30_000_000.0 }] }
                    },
                    "CommonStockSharesOutstanding": {
                        "units": { "shares": [
                            { "end": "2025-03-31", "filed": "2025-04-20", "val": 10_000_000.0 },
                            { "end": "2026-03-31", "filed": "2026-04-20", "val": 12_000_000.0 }
                        ] }
                    }
                }
            }
        });
        let f = parse_company_facts(&facts);
        assert_eq!(f["cash"], json!(100_000_000.0));
        assert_eq!(f["cash_positive"], json!(false));
        let runway = f["runway_months"].as_f64().unwrap();
        assert!((runway - 9.85).abs() < 0.5);
        assert!((f["dilution_1y_pct"].as_f64().unwrap() - 20.0).abs() < 0.01);

        let subs = json!({
            "name": "Test Corp",
            "sic": "3571",
            "sicDescription": "Electronic Computers",
            "filings": {
                "recent": {
                    "form": ["S-3", "8-K", "4"],
                    "filingDate": ["2026-04-01", "2026-04-10", "2026-04-15"],
                    "accessionNumber": ["0001-26-000001", "0001-26-000002", "0001-26-000003"],
                    "primaryDocument": ["s3.htm", "k8.htm", "f4.xml"],
                    "items": ["", "3.01,9.01", ""]
                }
            }
        });
        let today = NaiveDate::from_ymd_opt(2026, 4, 25).unwrap();
        let (s, urls) = parse_submissions(&subs, "0000320193", Some(today));
        assert_eq!(s["dilution_count_180d"], json!(1));
        assert_eq!(s["critical_8k_count_90d"], json!(1));
        assert_eq!(s["form4_90d"], json!(1));
        assert_eq!(urls.len(), 1);
    }
}
