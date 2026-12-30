//! Pure-Rust market calendar, NYSE/BIST/crypto phases, session windows,
//! countdowns, and data-age text helpers. Zero Tauri imports.

use chrono::{Datelike, Duration, NaiveDate, NaiveDateTime, NaiveTime, TimeZone, Timelike, Utc, Weekday};
use chrono_tz::America::New_York;
use serde::{Deserialize, Serialize};
use std::collections::{HashMap, HashSet};

pub const DATA_FRESH_SECONDS: f64 = 20.0 * 60.0;

const US_EXCHANGE_CODES: &[&str] = &[
    "NMS", "NGM", "NCM", "NAS", "NYQ", "NYE", "NYS", "ASE", "PCX", "BTS", "CBO", "CHX", "NSX",
    "ARCX", "XNAS", "XNYS", "IEX", "MEMX", "OTC", "PNK", "OQX", "OQB",
];
const US_EXCHANGE_NAMES: &[&str] = &["nasdaq", "nyse", "amex", "arca", "cboe", "bats"];
const TR_EXCHANGE_CODES: &[&str] = &["IST", "BIST", "XIST"];
const CRYPTO_CODES: &[&str] = &["CCC", "CRYPTOCURRENCY"];

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct MarketSummary {
    pub phase: String,
    pub label: String,
    pub clock: String,
    pub tooltip: String,
    pub details: Vec<String>,
    pub countdowns: Vec<String>,
}

pub fn et_now() -> NaiveDateTime {
    Utc::now().with_timezone(&New_York).naive_local()
}

pub fn tr_now_from_utc(utc: chrono::DateTime<Utc>) -> NaiveDateTime {
    (utc + Duration::hours(3)).naive_utc()
}

pub fn tr_now() -> NaiveDateTime {
    tr_now_from_utc(Utc::now())
}

fn weekday_num_mon0(d: NaiveDate) -> i64 {
    d.weekday().num_days_from_monday() as i64
}

pub fn nth_weekday(year: i32, month: u32, weekday_mon0: i64, n: i64) -> NaiveDate {
    let first = NaiveDate::from_ymd_opt(year, month, 1).expect("valid date");
    let offset = (weekday_mon0 - weekday_num_mon0(first)).rem_euclid(7) + (n - 1) * 7;
    first + Duration::days(offset)
}

pub fn last_weekday(year: i32, month: u32, weekday_mon0: i64) -> NaiveDate {
    let last = if month == 12 {
        NaiveDate::from_ymd_opt(year, 12, 31).expect("valid date")
    } else {
        NaiveDate::from_ymd_opt(year, month + 1, 1).expect("valid date") - Duration::days(1)
    };
    let offset = (weekday_num_mon0(last) - weekday_mon0).rem_euclid(7);
    last - Duration::days(offset)
}

pub fn easter(year: i32) -> NaiveDate {
    let a = year % 19;
    let b = year / 100;
    let c = year % 100;
    let d = b / 4;
    let e = b % 4;
    let f = (b + 8) / 25;
    let g = (b - f + 1) / 3;
    let h = (19 * a + b - d - g + 15) % 30;
    let i = c / 4;
    let k = c % 4;
    let ell = (32 + 2 * e + 2 * i - h - k) % 7;
    let m = (a + 11 * h + 22 * ell) / 451;
    let month = ((h + ell - 7 * m + 114) / 31) as u32;
    let day = (((h + ell - 7 * m + 114) % 31) + 1) as u32;
    NaiveDate::from_ymd_opt(year, month, day).expect("valid easter")
}

pub fn observed(year: i32, month: u32, day: u32) -> NaiveDate {
    let d = NaiveDate::from_ymd_opt(year, month, day).expect("valid date");
    match d.weekday() {
        Weekday::Sat => d - Duration::days(1),
        Weekday::Sun => d + Duration::days(1),
        _ => d,
    }
}

pub fn market_holidays(year: i32) -> Vec<NaiveDate> {
    let mut days = vec![
        observed(year, 1, 1),                      // New Year's Day
        nth_weekday(year, 1, 0, 3),                // MLK Day
        nth_weekday(year, 2, 0, 3),                // Presidents Day
        easter(year) - Duration::days(2),          // Good Friday
        last_weekday(year, 5, 0),                  // Memorial Day
        observed(year, 7, 4),                      // Independence Day
        nth_weekday(year, 9, 0, 1),                // Labor Day
        nth_weekday(year, 11, 3, 4),               // Thanksgiving
        observed(year, 12, 25),                    // Christmas
    ];
    if year >= 2022 {
        days.push(observed(year, 6, 19)); // Juneteenth
    }
    days.sort();
    days.dedup();
    days
}

pub fn is_market_holiday(day: NaiveDate) -> bool {
    market_holidays(day.year()).contains(&day) || market_holidays(day.year() + 1).contains(&day)
}

pub fn early_closes(year: i32) -> HashSet<NaiveDate> {
    let holidays: HashSet<NaiveDate> = market_holidays(year).into_iter().collect();
    let thanksgiving = nth_weekday(year, 11, 3, 4);
    let mut days = HashSet::new();
    days.insert(thanksgiving + Duration::days(1));
    for (month, day) in [(7, 3), (12, 24)] {
        if let Some(d) = NaiveDate::from_ymd_opt(year, month, day) {
            if d.weekday().num_days_from_monday() < 5 && !holidays.contains(&d) {
                days.insert(d);
            }
        }
    }
    days
}

pub fn market_phase_at(et: NaiveDateTime) -> Option<&'static str> {
    if et.weekday().num_days_from_monday() >= 5 {
        return None;
    }
    let day = et.date();
    if is_market_holiday(day) {
        return None;
    }
    let t = et.hour() * 60 + et.minute();
    if (4 * 60..9 * 60 + 30).contains(&t) {
        return Some("pre");
    }
    let early = early_closes(day.year()).contains(&day);
    let close = if early { 13 * 60 } else { 16 * 60 };
    let post_end = if early { 17 * 60 } else { 20 * 60 };
    if (9 * 60 + 30..close).contains(&t) {
        return Some("regular");
    }
    if (close..post_end).contains(&t) {
        return Some("post");
    }
    None
}

pub fn market_phase() -> Option<&'static str> {
    market_phase_at(et_now())
}

pub fn bar_session(ts: f64) -> Option<&'static str> {
    let secs = ts.floor() as i64;
    let dt = Utc.timestamp_opt(secs, 0).single()?;
    let et = dt.with_timezone(&New_York).naive_local();
    let t = et.hour() * 60 + et.minute();
    let early = early_closes(et.year()).contains(&et.date());
    let close = if early { 13 * 60 } else { 16 * 60 };
    let post_end = if early { 17 * 60 + 5 } else { 20 * 60 + 5 };
    if (4 * 60..9 * 60 + 30).contains(&t) {
        Some("pre")
    } else if (close..post_end).contains(&t) {
        Some("post")
    } else {
        None
    }
}

pub fn us_quiet_hours_at(et: NaiveDateTime) -> bool {
    if et.weekday().num_days_from_monday() >= 5 || is_market_holiday(et.date()) {
        return true;
    }
    let minutes = et.hour() * 60 + et.minute();
    let quiet_at = if early_closes(et.year()).contains(&et.date()) {
        17 * 60 + 5
    } else {
        20 * 60 + 5
    };
    minutes >= quiet_at || minutes < 4 * 60
}

pub fn us_quiet_hours() -> bool {
    us_quiet_hours_at(et_now())
}

pub fn trading_day(et: NaiveDateTime) -> NaiveDate {
    let mut day = et.date();
    if et.hour() * 60 + et.minute() < 4 * 60 {
        day -= Duration::days(1);
    }
    for _ in 0..14 {
        if day.weekday().num_days_from_monday() < 5 && !is_market_holiday(day) {
            break;
        }
        day -= Duration::days(1);
    }
    day
}

pub fn session_epoch_range(et: Option<NaiveDateTime>) -> (i64, i64) {
    let et = et.unwrap_or_else(et_now);
    let day = trading_day(et);
    let early = early_closes(day.year()).contains(&day);
    let (end_h, end_m) = if early { (17, 5) } else { (20, 5) };
    let epoch = |h: u32, m: u32| -> i64 {
        let naive = day.and_hms_opt(h, m, 0).expect("valid hms");
        New_York
            .from_local_datetime(&naive)
            .earliest()
            .or_else(|| New_York.from_local_datetime(&naive).latest())
            .map(|dt| dt.timestamp())
            .unwrap_or_else(|| Utc::now().timestamp())
    };
    (epoch(4, 0), epoch(end_h, end_m))
}

// --- BIST (Turkish Exchange) calendar ---

fn tr_religious_holidays(year: i32) -> &'static [(u32, u32)] {
    match year {
        2024 => &[(4, 10), (4, 11), (4, 12), (6, 16), (6, 17), (6, 18), (6, 19)],
        2025 => &[(3, 30), (3, 31), (4, 1), (6, 6), (6, 7), (6, 8), (6, 9)],
        2026 => &[(3, 20), (3, 21), (3, 22), (5, 27), (5, 28), (5, 29), (5, 30)],
        2027 => &[(3, 9), (3, 10), (3, 11), (5, 17), (5, 18), (5, 19), (5, 20)],
        2028 => &[(2, 26), (2, 27), (2, 28), (5, 5), (5, 6), (5, 7), (5, 8)],
        2029 => &[(2, 14), (2, 15), (2, 16), (4, 24), (4, 25), (4, 26), (4, 27)],
        2030 => &[(2, 4), (2, 5), (2, 6), (4, 13), (4, 14), (4, 15), (4, 16)],
        _ => &[],
    }
}

fn tr_half_day_pairs(year: i32) -> &'static [(u32, u32)] {
    match year {
        2024 => &[(4, 9), (6, 15)],
        2025 => &[(3, 29), (6, 5)],
        2026 => &[(3, 19), (5, 26)],
        2027 => &[(3, 8), (5, 16)],
        2028 => &[(2, 25), (5, 4)],
        2029 => &[(2, 13), (4, 23)],
        2030 => &[(2, 3), (4, 12)],
        _ => &[],
    }
}

pub fn tr_holidays(year: i32) -> HashSet<NaiveDate> {
    let fixed = [(1, 1), (4, 23), (5, 1), (5, 19), (7, 15), (8, 30), (10, 29)];
    let mut out = HashSet::new();
    for (m, d) in fixed.iter().chain(tr_religious_holidays(year).iter()) {
        if let Some(day) = NaiveDate::from_ymd_opt(year, *m, *d) {
            out.insert(day);
        }
    }
    out
}

pub fn tr_half_days(year: i32) -> HashSet<NaiveDate> {
    let mut out = HashSet::new();
    for &(m, d) in tr_half_day_pairs(year) {
        if let Some(day) = NaiveDate::from_ymd_opt(year, m, d) {
            out.insert(day);
        }
    }
    out
}

pub fn tr_phase_at(local: NaiveDateTime) -> Option<&'static str> {
    if local.weekday().num_days_from_monday() >= 5 {
        return None;
    }
    let day = local.date();
    if tr_holidays(day.year()).contains(&day) {
        return None;
    }
    let t = local.time();
    let open = NaiveTime::from_hms_opt(10, 0, 0).expect("valid");
    let close = NaiveTime::from_hms_opt(18, 0, 0).expect("valid");
    let half_close = NaiveTime::from_hms_opt(13, 0, 0).expect("valid");
    if tr_half_days(day.year()).contains(&day) && t >= half_close {
        return None;
    }
    if t >= open && t < close {
        Some("regular")
    } else {
        None
    }
}

pub fn tr_phase() -> Option<&'static str> {
    tr_phase_at(tr_now())
}

pub fn crypto_phase() -> &'static str {
    "regular"
}

pub fn exchange_profile(
    exchange_code: &str,
    exchange_name: &str,
    timezone: &str,
    instrument_type: &str,
    symbol: &str,
) -> &'static str {
    let code = exchange_code.trim().to_ascii_uppercase();
    let tz = timezone.trim().to_ascii_lowercase();
    let full = exchange_name.trim().to_ascii_lowercase();
    let inst = instrument_type.trim().to_ascii_uppercase();
    let sym = symbol.trim().to_ascii_uppercase();

    if inst == "CRYPTOCURRENCY"
        || CRYPTO_CODES.contains(&code.as_str())
        || sym.ends_with("-USD")
    {
        return "crypto";
    }
    if TR_EXCHANGE_CODES.contains(&code.as_str())
        || tz == "europe/istanbul"
        || sym.ends_with(".IS")
    {
        return "tr";
    }
    if US_EXCHANGE_CODES.contains(&code.as_str())
        || tz == "america/new_york"
        || US_EXCHANGE_NAMES.iter().any(|n| full.contains(n))
    {
        return "us";
    }
    "generic"
}

pub fn market_state_phase(state: &str) -> Option<&'static str> {
    match state.trim().to_ascii_uppercase().as_str() {
        "PRE" | "PREPRE" => Some("pre"),
        "REGULAR" => Some("regular"),
        "POST" | "POSTPOST" => Some("post"),
        _ => None,
    }
}

pub fn profile_label(profile: &str) -> &'static str {
    match profile {
        "us" => "ABD",
        "tr" => "BIST",
        "crypto" => "Kripto",
        _ => "Borsa",
    }
}

pub fn phase_label(phase: Option<&str>, profile: &str) -> &'static str {
    if phase == Some("regular") {
        return if profile == "crypto" { "24s" } else { "açık" };
    }
    if profile == "us" {
        if phase == Some("pre") {
            return "PÖ";
        }
        if phase == Some("post") {
            return "PS";
        }
    }
    "kapalı"
}

pub fn fmt_duration(seconds: f64) -> String {
    let total = seconds.max(0.0) as u64;
    let hours = total / 3600;
    let minutes = (total % 3600) / 60;
    if hours > 0 {
        format!("{hours}s {minutes:02}dk")
    } else {
        format!("{minutes}dk")
    }
}

fn next_trading_day<F: Fn(NaiveDate) -> bool>(mut day: NaiveDate, is_holiday: F) -> NaiveDate {
    day += Duration::days(1);
    while day.weekday().num_days_from_monday() >= 5 || is_holiday(day) {
        day += Duration::days(1);
    }
    day
}

pub fn us_countdown(et: NaiveDateTime) -> String {
    let day = et.date();
    let close_hour = if early_closes(day.year()).contains(&day) {
        13
    } else {
        16
    };
    let open_dt = day.and_hms_opt(9, 30, 0).expect("valid");
    let close_dt = day.and_hms_opt(close_hour, 0, 0).expect("valid");
    let tradable = et.weekday().num_days_from_monday() < 5 && !is_market_holiday(day);
    if tradable && et < open_dt {
        return format!("ABD açılış {}", fmt_duration((open_dt - et).num_seconds() as f64));
    }
    if tradable && et < close_dt {
        return format!("ABD kapanış {}", fmt_duration((close_dt - et).num_seconds() as f64));
    }
    let nd = next_trading_day(day, is_market_holiday);
    let target = nd.and_hms_opt(9, 30, 0).expect("valid");
    format!("ABD açılış {}", fmt_duration((target - et).num_seconds() as f64))
}

pub fn tr_countdown(tr: NaiveDateTime) -> String {
    let day = tr.date();
    let close_t = if tr_half_days(day.year()).contains(&day) {
        NaiveTime::from_hms_opt(13, 0, 0).expect("valid")
    } else {
        NaiveTime::from_hms_opt(18, 0, 0).expect("valid")
    };
    let open_dt = day.and_hms_opt(10, 0, 0).expect("valid");
    let close_dt = day.and_time(close_t);
    let tradable = tr.weekday().num_days_from_monday() < 5 && !tr_holidays(day.year()).contains(&day);
    if tradable && tr < open_dt {
        return format!("BIST açılış {}", fmt_duration((open_dt - tr).num_seconds() as f64));
    }
    if tradable && tr < close_dt {
        return format!("BIST kapanış {}", fmt_duration((close_dt - tr).num_seconds() as f64));
    }
    let nd = next_trading_day(day, |d| tr_holidays(d.year()).contains(&d));
    let target = nd.and_hms_opt(10, 0, 0).expect("valid");
    format!("BIST açılış {}", fmt_duration((target - tr).num_seconds() as f64))
}

pub fn market_countdowns() -> Vec<String> {
    vec![us_countdown(et_now()), tr_countdown(tr_now())]
}

pub fn rel_seconds(seconds: f64) -> String {
    let d = seconds.max(0.0) as u64;
    if d < 60 {
        "az önce".to_string()
    } else if d < 3600 {
        format!("{} dk önce", d / 60)
    } else if d < 86400 {
        format!("{} sa önce", d / 3600)
    } else {
        format!("{} gün önce", d / 86400)
    }
}

pub fn data_age_text(age: Option<f64>, phase: Option<&str>) -> String {
    let Some(age) = age else {
        return "güncelleniyor…".to_string();
    };
    let rel = rel_seconds(age);
    if age >= DATA_FRESH_SECONDS {
        if matches!(phase, Some("pre" | "post")) {
            return format!("işlem yok · son veri {rel}");
        }
        return format!("son veri {rel}");
    }
    format!("son güncelleme {rel}")
}

/// Build overall market summary for a set of symbols + metadata tuples
/// `(symbol, exchange_code, exchange_name, timezone, instrument_type, market_state)`.
pub fn build_market_summary(
    symbols: &[String],
    meta_by_symbol: &HashMap<String, (&str, &str, &str, &str, &str)>,
    extended_hours: bool,
) -> MarketSummary {
    let mut profile_order: Vec<&'static str> = Vec::new();
    let mut profiles: HashMap<&'static str, Option<&'static str>> = HashMap::new();

    for sym in symbols {
        let (profile, phase) = if let Some(&(ex_code, ex_name, tz, itype, mstate)) =
            meta_by_symbol.get(sym)
        {
            let p = exchange_profile(ex_code, ex_name, tz, itype, sym);
            let ph = match p {
                "tr" => tr_phase(),
                "crypto" => Some(crypto_phase()),
                "us" => market_phase(),
                _ => market_state_phase(mstate),
            };
            (p, ph)
        } else {
            let p = exchange_profile("", "", "", "", sym);
            let effective_p = if p == "generic" { "us" } else { p };
            let ph = match effective_p {
                "tr" => tr_phase(),
                "crypto" => Some(crypto_phase()),
                _ => market_phase(),
            };
            (effective_p, ph)
        };
        if !profiles.contains_key(profile) {
            profile_order.push(profile);
            profiles.insert(profile, phase);
        }
    }

    if profiles.is_empty() {
        profile_order.push("us");
        profiles.insert("us", market_phase());
    }

    let phases: Vec<Option<&str>> = profiles.values().copied().collect();
    let any_phase = if phases.contains(&Some("regular")) {
        "regular".to_string()
    } else if phases.contains(&Some("pre")) {
        "pre".to_string()
    } else if phases.contains(&Some("post")) {
        "post".to_string()
    } else {
        "closed".to_string()
    };

    let details: Vec<String> = profile_order
        .iter()
        .map(|&p| {
            let ph = profiles[p];
            format!("{}: {}", profile_label(p), phase_label(ph, p))
        })
        .collect();

    let label = if profile_order.len() == 1 {
        let p = profile_order[0];
        let ph = profiles[p];
        if p == "us" && matches!(ph, Some("pre" | "post")) && !extended_hours {
            String::new()
        } else {
            phase_label(ph, p).to_string()
        }
    } else {
        "çoklu".to_string()
    };

    let countdowns = market_countdowns();
    let mut tip_parts = details.clone();
    tip_parts.extend(countdowns.clone());
    let tooltip = tip_parts.join(" · ");
    let clock = chrono::Local::now().format("%H:%M").to_string();

    MarketSummary {
        phase: any_phase,
        label,
        clock,
        tooltip,
        details,
        countdowns,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn nyse_holidays_and_phases() {
        // 2026-07-04 is Saturday -> observed Friday 2026-07-03
        assert!(is_market_holiday(NaiveDate::from_ymd_opt(2026, 7, 3).unwrap()));
        // Regular weekday trading
        let wed_open = NaiveDate::from_ymd_opt(2026, 4, 8)
            .unwrap()
            .and_hms_opt(10, 0, 0)
            .unwrap();
        assert_eq!(market_phase_at(wed_open), Some("regular"));
        let wed_pre = NaiveDate::from_ymd_opt(2026, 4, 8)
            .unwrap()
            .and_hms_opt(7, 30, 0)
            .unwrap();
        assert_eq!(market_phase_at(wed_pre), Some("pre"));
        let wed_post = NaiveDate::from_ymd_opt(2026, 4, 8)
            .unwrap()
            .and_hms_opt(17, 30, 0)
            .unwrap();
        assert_eq!(market_phase_at(wed_post), Some("post"));
        let sat = NaiveDate::from_ymd_opt(2026, 4, 11)
            .unwrap()
            .and_hms_opt(12, 0, 0)
            .unwrap();
        assert_eq!(market_phase_at(sat), None);
    }

    #[test]
    fn bist_holidays_and_half_days() {
        let apr23 = NaiveDate::from_ymd_opt(2026, 4, 23)
            .unwrap()
            .and_hms_opt(11, 0, 0)
            .unwrap();
        assert_eq!(tr_phase_at(apr23), None); // National holiday

        let half_morning = NaiveDate::from_ymd_opt(2026, 3, 19)
            .unwrap()
            .and_hms_opt(11, 30, 0)
            .unwrap();
        assert_eq!(tr_phase_at(half_morning), Some("regular"));

        let half_afternoon = NaiveDate::from_ymd_opt(2026, 3, 19)
            .unwrap()
            .and_hms_opt(14, 0, 0)
            .unwrap();
        assert_eq!(tr_phase_at(half_afternoon), None);
    }

    #[test]
    fn exchange_profiles_and_data_age() {
        assert_eq!(exchange_profile("NMS", "NasdaqGS", "America/New_York", "EQUITY", "AAPL"), "us");
        assert_eq!(exchange_profile("IST", "Istanbul", "Europe/Istanbul", "EQUITY", "THYAO.IS"), "tr");
        assert_eq!(exchange_profile("CCC", "CCC", "UTC", "CRYPTOCURRENCY", "BTC-USD"), "crypto");
        assert_eq!(data_age_text(Some(30.0), Some("regular")), "son güncelleme az önce");
        assert_eq!(data_age_text(Some(1800.0), Some("pre")), "işlem yok · son veri 30 dk önce");
    }

    #[test]
    fn session_epoch_range_spans_pre_to_post_and_early_close() {
        let et_epoch = |y: i32, mo: u32, d: u32, h: u32, mi: u32| -> i64 {
            let naive = NaiveDate::from_ymd_opt(y, mo, d)
                .unwrap()
                .and_hms_opt(h, mi, 0)
                .unwrap();
            New_York.from_local_datetime(&naive).single().unwrap().timestamp()
        };

        // Regular weekday during pre-market (Wed 2026-04-08 07:00 ET)
        let wed_pre = NaiveDate::from_ymd_opt(2026, 4, 8)
            .unwrap()
            .and_hms_opt(7, 0, 0)
            .unwrap();
        let (p1, p2) = session_epoch_range(Some(wed_pre));
        assert_eq!(p1, et_epoch(2026, 4, 8, 4, 0));
        assert_eq!(p2, et_epoch(2026, 4, 8, 20, 5));

        // Before 04:00 ET rolls back to previous trading day
        let wed_night = NaiveDate::from_ymd_opt(2026, 4, 8)
            .unwrap()
            .and_hms_opt(2, 30, 0)
            .unwrap();
        let (p1, p2) = session_epoch_range(Some(wed_night));
        assert_eq!(p1, et_epoch(2026, 4, 7, 4, 0));
        assert_eq!(p2, et_epoch(2026, 4, 7, 20, 5));

        // Weekend rolls back to Friday
        let sat = NaiveDate::from_ymd_opt(2026, 4, 11)
            .unwrap()
            .and_hms_opt(12, 0, 0)
            .unwrap();
        let (p1, p2) = session_epoch_range(Some(sat));
        assert_eq!(p1, et_epoch(2026, 4, 10, 4, 0));
        assert_eq!(p2, et_epoch(2026, 4, 10, 20, 5));

        // Early close day (day after Thanksgiving 2026-11-27 -> 17:05 ET)
        let black_fri = NaiveDate::from_ymd_opt(2026, 11, 27)
            .unwrap()
            .and_hms_opt(10, 0, 0)
            .unwrap();
        let (p1, p2) = session_epoch_range(Some(black_fri));
        assert_eq!(p1, et_epoch(2026, 11, 27, 4, 0));
        assert_eq!(p2, et_epoch(2026, 11, 27, 17, 5));

        // bar_session classifies pre / regular / post
        assert_eq!(bar_session(et_epoch(2026, 4, 8, 4, 0) as f64), Some("pre"));
        assert_eq!(bar_session(et_epoch(2026, 4, 8, 9, 25) as f64), Some("pre"));
        assert_eq!(bar_session(et_epoch(2026, 4, 8, 9, 30) as f64), None);
        assert_eq!(bar_session(et_epoch(2026, 4, 8, 15, 55) as f64), None);
        assert_eq!(bar_session(et_epoch(2026, 4, 8, 16, 0) as f64), Some("post"));
        assert_eq!(bar_session(et_epoch(2026, 4, 8, 19, 55) as f64), Some("post"));
    }
}
