//! Display formatting, row stripe colors, and multi-currency portfolio summary
//! matching `tauri/src/format.ts` and `tauri/src/palettes.ts`.

use crate::config::{now_epoch, Config, Position};
use crate::i18n::{is_en, tr};
use crate::portfolio::{self, pair_key};
use crate::quotes::Quote;
use chrono::{Local, TimeZone};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::HashMap;

pub use crate::portfolio::{display_price, reference_close};

pub const ROW_STRIPE_COLORS: &[&str] = &[
    "#ff3d71", "#9b5de5", "#00d2b4", "#4c8dff", "#f59e0b", "#3ddc84",
];

pub const NAMED_ROW_COLORS: &[(&str, &str)] = &[
    ("blue", "#4c8dff"),
    ("turquoise", "#00d2b4"),
    ("pink", "#ff3d71"),
    ("green", "#3ddc84"),
    ("purple", "#9b5de5"),
];

pub fn named_row_color(name: &str) -> Option<&'static str> {
    let key = name.trim().to_ascii_lowercase();
    NAMED_ROW_COLORS
        .iter()
        .find(|&&(k, _)| k == key)
        .map(|&(_, hex)| hex)
}

pub fn row_stripe_color(symbol: &str, index: usize, cfg: &Config) -> String {
    if let Some(custom) = cfg
        .get("symbol_colors")
        .and_then(Value::as_object)
        .and_then(|m| m.get(symbol))
        .and_then(Value::as_str)
    {
        let trimmed = custom.trim();
        if trimmed.starts_with('#') {
            return trimmed.to_string();
        }
        if let Some(named) = named_row_color(trimmed) {
            return named.to_string();
        }
    }
    ROW_STRIPE_COLORS[index % ROW_STRIPE_COLORS.len()].to_string()
}

fn format_with_commas(abs: f64) -> String {
    let formatted = format!("{abs:.2}");
    let (int_part, frac_part) = formatted.split_once('.').unwrap_or((&formatted, "00"));
    let mut with_commas = String::with_capacity(int_part.len() + int_part.len() / 3);
    for (i, ch) in int_part.chars().enumerate() {
        if i > 0 && (int_part.len() - i) % 3 == 0 {
            with_commas.push(',');
        }
        with_commas.push(ch);
    }
    format!("{with_commas}.{frac_part}")
}

/// Formats a monetary amount matching `tauri/src/format.ts` (`$1,234.56`, `₺1,234.56`, etc.).
pub fn fmt_money(value: f64, currency: &str) -> String {
    if !value.is_finite() {
        return "—".to_string();
    }
    let cur = currency.trim().to_ascii_uppercase();
    let prefix = match cur.as_str() {
        "USD" => Some("$"),
        "EUR" => Some("€"),
        "GBP" => Some("£"),
        "TRY" => Some("₺"),
        _ => None,
    };
    let sign = if value < 0.0 { "-" } else { "" };
    let body = format_with_commas(value.abs());
    if let Some(pfx) = prefix {
        format!("{sign}{pfx}{body}")
    } else if !cur.is_empty() {
        format!("{sign}{body} {cur}")
    } else {
        format!("{sign}{body}")
    }
}

pub fn fmt_money_opt(value: Option<f64>, currency: &str) -> String {
    match value {
        Some(v) => fmt_money(v, currency),
        None => "—".to_string(),
    }
}

/// Formats a percentage with configurable decimal digits and optional leading `+` sign.
pub fn fmt_pct(value: f64, digits: usize, with_sign: bool) -> String {
    if !value.is_finite() {
        return "—".to_string();
    }
    let sign = if with_sign && value >= 0.0 { "+" } else { "" };
    format!("{sign}{value:.digits$}%")
}

pub fn fmt_pct_opt(value: Option<f64>, digits: usize, with_sign: bool) -> String {
    match value {
        Some(v) => fmt_pct(v, digits, with_sign),
        None => "—".to_string(),
    }
}

/// Formats volume compactly (`1.23B`, `4.5M`, `320K`, `850`).
pub fn fmt_vol(value: f64) -> String {
    if !value.is_finite() || value <= 0.0 {
        return "—".to_string();
    }
    if value >= 1e9 {
        format!("{:.2}B", value / 1e9)
    } else if value >= 1e6 {
        format!("{:.1}M", value / 1e6)
    } else if value >= 1e3 {
        format!("{}K", (value / 1e3).round() as i64)
    } else {
        format!("{}", value.round() as i64)
    }
}

pub fn fmt_vol_opt(value: Option<f64>) -> String {
    match value {
        Some(v) => fmt_vol(v),
        None => "—".to_string(),
    }
}

/// Formats large numeric values compactly (`$3.12T`, `₺45.2B`, `12.5M`, `4.2K`).
pub fn fmt_compact(value: f64, currency: &str) -> String {
    if !value.is_finite() {
        return "—".to_string();
    }
    let sign = if value < 0.0 { "-" } else { "" };
    let abs = value.abs();
    let prefix = match currency.trim().to_ascii_uppercase().as_str() {
        "USD" => "$",
        "EUR" => "€",
        "TRY" => "₺",
        "GBP" => "£",
        _ => "",
    };
    if abs >= 1e12 {
        format!("{sign}{prefix}{:.2}T", abs / 1e12)
    } else if abs >= 1e9 {
        format!("{sign}{prefix}{:.2}B", abs / 1e9)
    } else if abs >= 1e6 {
        format!("{sign}{prefix}{:.1}M", abs / 1e6)
    } else if abs >= 1e3 {
        format!("{sign}{prefix}{:.1}K", abs / 1e3)
    } else {
        format!("{sign}{prefix}{abs:.2}")
    }
}

/// Formats a timestamp's age relative to `now_sec` in the requested language (`"tr"` or `"en"`).
pub fn fmt_age_at(ts_sec: Option<f64>, now_sec: f64, lang: &str) -> String {
    let Some(ts) = ts_sec.filter(|t| t.is_finite() && *t > 0.0) else {
        return tr(lang, "az önce");
    };
    let diff = (now_sec - ts).max(0.0).floor() as u64;
    if diff < 60 {
        return tr(lang, "az önce");
    }
    let mins = diff / 60;
    if mins < 60 {
        return tr(lang, &format!("{mins} dk önce"));
    }
    let hrs = mins / 60;
    if hrs < 24 {
        return tr(lang, &format!("{hrs} sa önce"));
    }
    let days = hrs / 24;
    tr(lang, &format!("{days} gün önce"))
}

pub fn fmt_age(ts_sec: Option<f64>, lang: &str) -> String {
    fmt_age_at(ts_sec, now_epoch(), lang)
}

pub fn fmt_chart_time(ts_sec: f64, tf: &str, lang: &str) -> String {
    if !ts_sec.is_finite() || ts_sec <= 0.0 {
        return String::new();
    }
    let Some(local) = Local.timestamp_opt(ts_sec.floor() as i64, 0).single() else {
        return String::new();
    };
    let en = is_en(lang);
    let month_short = |m: u32| -> &'static str {
        if en {
            match m {
                1 => "Jan",
                2 => "Feb",
                3 => "Mar",
                4 => "Apr",
                5 => "May",
                6 => "Jun",
                7 => "Jul",
                8 => "Aug",
                9 => "Sep",
                10 => "Oct",
                11 => "Nov",
                12 => "Dec",
                _ => "",
            }
        } else {
            match m {
                1 => "Oca",
                2 => "Şub",
                3 => "Mar",
                4 => "Nis",
                5 => "May",
                6 => "Haz",
                7 => "Tem",
                8 => "Ağu",
                9 => "Eyl",
                10 => "Eki",
                11 => "Kas",
                12 => "Ara",
                _ => "",
            }
        }
    };
    use chrono::Datelike;
    match tf.trim().to_ascii_uppercase().as_str() {
        "1D" | "1G" => local.format("%H:%M").to_string(),
        "1H" | "1W" => format!(
            "{} {} {}",
            local.day(),
            month_short(local.month()),
            local.format("%H:%M")
        ),
        "1Y" => format!(
            "{} {} {}",
            local.day(),
            month_short(local.month()),
            local.format("%y")
        ),
        _ => format!("{} {}", local.day(), month_short(local.month())),
    }
}

pub fn display_change_pct(quote: &Quote, extended: bool) -> f64 {
    if extended && matches!(quote.ext_session.as_deref(), Some("pre" | "post")) {
        if let Some(epct) = quote.ext_change_pct.filter(|v| v.is_finite()) {
            return epct;
        }
    }
    quote.change_pct
}

pub fn display_change_abs(quote: &Quote, extended: bool) -> f64 {
    if extended && matches!(quote.ext_session.as_deref(), Some("pre" | "post")) {
        if let Some(eabs) = quote.ext_change_abs.filter(|v| v.is_finite()) {
            return eabs;
        }
    }
    quote.change_abs
}

pub fn previous_close_value(quote: &Quote, extended: bool) -> f64 {
    if extended && quote.ext_session.as_deref() == Some("pre") {
        return quote.price;
    }
    quote.prev_close
}

pub fn position_currency(pos: Option<&Position>, quote: Option<&Quote>) -> String {
    if let Some(p) = pos {
        if let Some(ref c) = p.currency {
            let trimmed = c.trim().to_ascii_uppercase();
            if !trimmed.is_empty() {
                return trimmed;
            }
        }
    }
    if let Some(q) = quote {
        let trimmed = q.currency.trim().to_ascii_uppercase();
        if !trimmed.is_empty() {
            return trimmed;
        }
    }
    "USD".to_string()
}

pub fn fx_convert(
    amount: f64,
    from_cur: &str,
    to_cur: &str,
    fx_rates: &HashMap<String, f64>,
) -> Option<f64> {
    if !amount.is_finite() {
        return None;
    }
    let f = from_cur.trim().to_ascii_uppercase();
    let t = to_cur.trim().to_ascii_uppercase();
    if f == t {
        return Some(amount);
    }
    // Normalize both `AAABBB` and `AAA_BBB` / `AAA/BBB` keys
    let mut normalized = HashMap::with_capacity(fx_rates.len());
    for (k, &v) in fx_rates {
        if v.is_finite() && v > 0.0 {
            let stripped = k.trim().to_ascii_uppercase().replace('_', "");
            if let Some(pk) = pair_key(&stripped) {
                normalized.insert(pk, v);
            }
        }
    }
    portfolio::convert_amount(amount, &f, &t, &normalized)
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct CurrencyBucket {
    pub currency: String,
    pub value: f64,
    pub cost: f64,
    pub day_change: f64,
    pub prev_total: f64,
    pub day_pct: f64,
    pub pl_abs: f64,
    pub pl_pct: f64,
    pub count: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct PortfolioSummary {
    pub buckets: Vec<CurrencyBucket>,
    pub unified: Option<CurrencyBucket>,
    pub base_currency: String,
    pub missing_fx: bool,
}

pub fn compute_portfolio_summary(
    cfg: &Config,
    quotes: &HashMap<String, Quote>,
    fx_rates: &HashMap<String, f64>,
) -> PortfolioSummary {
    let extended = cfg
        .get("extended_hours")
        .and_then(Value::as_bool)
        .unwrap_or(true);
    let positions = crate::config::clean_positions(cfg.get("positions"));

    let mut map: HashMap<String, CurrencyBucket> = HashMap::new();
    let mut order: Vec<String> = Vec::new();
    for (sym, pos) in &positions {
        if !pos.qty.is_finite() || pos.qty <= 0.0 {
            continue;
        }
        let Some(q) = quotes.get(sym) else {
            continue;
        };
        let px = display_price(q, extended);
        if !px.is_finite() || px <= 0.0 {
            continue;
        }
        let cur = position_currency(Some(pos), Some(q));
        let val = pos.qty * px;
        let cost = pos.qty * if pos.avg.is_finite() { pos.avg } else { 0.0 };
        let ref_px = reference_close(q, extended);
        let prev_val = if ref_px.is_finite() && ref_px > 0.0 {
            pos.qty * ref_px
        } else {
            val
        };
        let day_diff = val - prev_val;

        let entry = map.entry(cur.clone()).or_insert_with(|| {
            order.push(cur.clone());
            CurrencyBucket {
                currency: cur,
                value: 0.0,
                cost: 0.0,
                day_change: 0.0,
                prev_total: 0.0,
                day_pct: 0.0,
                pl_abs: 0.0,
                pl_pct: 0.0,
                count: 0,
            }
        });
        entry.value += val;
        entry.cost += cost;
        entry.day_change += day_diff;
        entry.prev_total += prev_val;
        entry.count += 1;
    }

    let buckets: Vec<CurrencyBucket> = order
        .into_iter()
        .filter_map(|cur| {
            let mut b = map.remove(&cur)?;
            b.day_pct = if b.prev_total > 0.0 {
                (b.day_change / b.prev_total) * 100.0
            } else {
                0.0
            };
            b.pl_abs = b.value - b.cost;
            b.pl_pct = if b.cost > 0.0 {
                (b.pl_abs / b.cost) * 100.0
            } else {
                0.0
            };
            Some(b)
        })
        .collect();

    let base = cfg
        .get("portfolio_base_currency")
        .and_then(Value::as_str)
        .unwrap_or("")
        .trim()
        .to_ascii_uppercase();

    if base.is_empty() || buckets.is_empty() {
        return PortfolioSummary {
            buckets,
            unified: None,
            base_currency: String::new(),
            missing_fx: false,
        };
    }

    let mut value = 0.0;
    let mut cost = 0.0;
    let mut day_change = 0.0;
    let mut prev_total = 0.0;
    let mut count = 0usize;
    let mut missing_fx = false;

    for b in &buckets {
        let cv = fx_convert(b.value, &b.currency, &base, fx_rates);
        let cc = fx_convert(b.cost, &b.currency, &base, fx_rates);
        let cd = fx_convert(b.day_change, &b.currency, &base, fx_rates);
        let cp = fx_convert(b.prev_total, &b.currency, &base, fx_rates);
        match (cv, cc, cd, cp) {
            (Some(v), Some(c), Some(d), Some(p)) => {
                value += v;
                cost += c;
                day_change += d;
                prev_total += p;
                count += b.count;
            }
            _ => {
                missing_fx = true;
            }
        }
    }

    if count == 0 {
        return PortfolioSummary {
            buckets,
            unified: None,
            base_currency: base,
            missing_fx: true,
        };
    }

    let unified = CurrencyBucket {
        currency: base.clone(),
        value,
        cost,
        day_change,
        prev_total,
        day_pct: if prev_total > 0.0 {
            (day_change / prev_total) * 100.0
        } else {
            0.0
        },
        pl_abs: value - cost,
        pl_pct: if cost > 0.0 {
            ((value - cost) / cost) * 100.0
        } else {
            0.0
        },
        count,
    };

    PortfolioSummary {
        buckets,
        unified: Some(unified),
        base_currency: base,
        missing_fx,
    }
}

pub fn clean_symbol_input(raw: &str) -> String {
    let mut s: String = raw
        .trim()
        .to_ascii_uppercase()
        .chars()
        .filter(|c| !c.is_whitespace())
        .collect();
    if let Some((pfx, rest)) = s.split_once(':') {
        if matches!(pfx, "BIST" | "IST" | "IMKB") {
            s = if rest.ends_with(".IS") {
                rest.to_string()
            } else {
                format!("{rest}.IS")
            };
        } else {
            s = rest.to_string();
        }
    }
    if let Some((head, tail)) = s.rsplit_once('.') {
        if !head.is_empty() && tail.len() == 1 {
            s = format!("{head}-{tail}");
        }
    }
    s
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn money_pct_vol_age_formatting() {
        assert_eq!(fmt_money(1234.5, "USD"), "$1,234.50");
        assert_eq!(fmt_money(-9876543.21, "TRY"), "-₺9,876,543.21");
        assert_eq!(fmt_money(10.0, "CHF"), "10.00 CHF");
        assert_eq!(fmt_money(f64::NAN, "USD"), "—");
        assert_eq!(fmt_pct(2.345, 2, true), "+2.35%");
        assert_eq!(fmt_pct(-1.2, 1, true), "-1.2%");
        assert_eq!(fmt_pct(1.2, 1, false), "1.2%");
        assert_eq!(fmt_vol(2_500_000_000.0), "2.50B");
        assert_eq!(fmt_vol(3_450_000.0), "3.5M");
        assert_eq!(fmt_vol(12_340.0), "12K");
        assert_eq!(fmt_vol(420.0), "420");
        assert_eq!(fmt_vol(0.0), "—");
        assert_eq!(fmt_age_at(Some(970.0), 1000.0, "tr"), "az önce");
        assert_eq!(fmt_age_at(Some(970.0), 1000.0, "en"), "just now");
        assert_eq!(fmt_age_at(Some(700.0), 1000.0, "tr"), "5 dk önce");
        assert_eq!(fmt_age_at(Some(700.0), 1000.0, "en"), "5 min ago");
        assert_eq!(fmt_compact(3_250_000_000_000.0, "USD"), "$3.25T");
    }

    #[test]
    fn extended_hours_and_portfolio_summary() {
        let mut quotes = HashMap::new();
        quotes.insert(
            "AAPL".into(),
            Quote {
                symbol: "AAPL".into(),
                currency: "USD".into(),
                price: 200.0,
                prev_close: 190.0,
                change_pct: 5.26,
                change_abs: 10.0,
                ext_session: Some("post".into()),
                ext_price: Some(204.0),
                ext_change_pct: Some(2.0),
                ext_change_abs: Some(4.0),
                ..Default::default()
            },
        );
        quotes.insert(
            "THYAO.IS".into(),
            Quote {
                symbol: "THYAO.IS".into(),
                currency: "TRY".into(),
                price: 300.0,
                prev_close: 290.0,
                change_pct: 3.45,
                change_abs: 10.0,
                ..Default::default()
            },
        );

        assert_eq!(display_price(&quotes["AAPL"], true), 204.0);
        assert_eq!(display_price(&quotes["AAPL"], false), 200.0);
        assert_eq!(display_change_pct(&quotes["AAPL"], true), 2.0);
        assert_eq!(display_change_pct(&quotes["AAPL"], false), 5.26);

        let cfg = json!({
            "extended_hours": true,
            "portfolio_base_currency": "TRY",
            "positions": {
                "AAPL": { "qty": 2, "avg": 150.0 },
                "THYAO.IS": { "qty": 10, "avg": 250.0 }
            },
            "symbol_colors": {
                "AAPL": "turquoise"
            }
        });
        let mut fx = HashMap::new();
        fx.insert("USD_TRY".into(), 38.0);
        let summary = compute_portfolio_summary(&cfg, &quotes, &fx);
        assert_eq!(summary.buckets.len(), 2);
        assert!(!summary.missing_fx);
        let u = summary.unified.unwrap();
        assert_eq!(u.currency, "TRY");
        // AAPL: 2 * 204 * 38 = 15504, THYAO: 10 * 300 = 3000 -> 18504
        assert!((u.value - 18504.0).abs() < 1e-6);
        assert_eq!(u.count, 2);

        assert_eq!(row_stripe_color("AAPL", 0, &cfg), "#00d2b4");
        assert_eq!(row_stripe_color("MSFT", 1, &cfg), ROW_STRIPE_COLORS[1]);
        assert_eq!(clean_symbol_input("bist:thyao"), "THYAO.IS");
        assert_eq!(clean_symbol_input("BRK.B"), "BRK-B");
    }
}
