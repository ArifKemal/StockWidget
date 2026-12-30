//! Pure-Rust theme engine: 9 built-in palettes, 6-seed -> 20-token derivation,
//! WCAG 2.1 contrast calculation, custom theme normalization, and image/wallpaper
//! palette extraction. Zero Tauri imports.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use std::collections::{BTreeMap, HashMap};
use std::path::Path;

pub const THEME_TOKEN_KEYS: &[&str] = &[
    "card",
    "fg",
    "muted",
    "dim",
    "divider",
    "hover",
    "green",
    "green_dim",
    "red",
    "red_dim",
    "amber",
    "accent",
    "raised",
    "track",
    "menu_bg",
    "menu_active",
    "btn",
    "btn_hover",
    "accent_hover",
    "entry_border",
];

pub const SEED_KEYS: &[&str] = &["card", "fg", "accent", "green", "red", "amber"];

pub const CUSTOM_PREFIX: &str = "custom:";
pub const MAX_CUSTOM_THEMES: usize = 20;

pub const THEME_ORDER: &[&str] = &[
    "gece", "slate", "grafit", "acik", "kontrast", "neon", "siber", "synth", "blade",
];

pub type PaletteMap = HashMap<String, String>;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct CustomThemeEntry {
    pub label: String,
    pub palette: PaletteMap,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ThemeDerived {
    pub palette: PaletteMap,
    pub contrast_ratio: f64,
    pub wcag_level: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ExtractedTheme {
    pub seeds: PaletteMap,
    pub palette: PaletteMap,
    pub contrast_ratio: f64,
    pub wcag_level: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub source: Option<String>,
}

fn make_palette(entries: &[(&str, &str)]) -> PaletteMap {
    entries
        .iter()
        .map(|(k, v)| ((*k).to_string(), (*v).to_string()))
        .collect()
}

pub fn default_seeds() -> PaletteMap {
    make_palette(&[
        ("card", "#14161b"),
        ("fg", "#f2f3f5"),
        ("accent", "#4c8dff"),
        ("green", "#3ddc84"),
        ("red", "#f26464"),
        ("amber", "#e8b13f"),
    ])
}

/// Exact 9 built-in StockWidget palettes matching Python `stock_widget.py` PALETTES.
pub fn builtin_palettes() -> HashMap<String, PaletteMap> {
    let mut out = HashMap::new();
    out.insert(
        "gece".to_string(),
        make_palette(&[
            ("card", "#14161b"),
            ("fg", "#f2f3f5"),
            ("muted", "#8b909b"),
            ("dim", "#5f6570"),
            ("divider", "#22262e"),
            ("hover", "#1a1d24"),
            ("green", "#3ddc84"),
            ("green_dim", "#12301f"),
            ("red", "#ff5a5f"),
            ("red_dim", "#33181c"),
            ("amber", "#e8b13f"),
            ("accent", "#4c8dff"),
            ("raised", "#1e222a"),
            ("track", "#252a34"),
            ("menu_bg", "#1b1e25"),
            ("menu_active", "#2b3038"),
            ("btn", "#242833"),
            ("btn_hover", "#2e333f"),
            ("accent_hover", "#3b7bff"),
            ("entry_border", "#2c313a"),
        ]),
    );
    out.insert(
        "slate".to_string(),
        make_palette(&[
            ("card", "#11151c"),
            ("fg", "#e6edf3"),
            ("muted", "#8b98a9"),
            ("dim", "#5b6676"),
            ("divider", "#1e2733"),
            ("hover", "#17202b"),
            ("green", "#34d399"),
            ("green_dim", "#0d2b22"),
            ("red", "#f87171"),
            ("red_dim", "#331a1a"),
            ("amber", "#fbbf24"),
            ("accent", "#60a5fa"),
            ("raised", "#18202a"),
            ("track", "#22303f"),
            ("menu_bg", "#151c25"),
            ("menu_active", "#22303f"),
            ("btn", "#1d2a36"),
            ("btn_hover", "#263646"),
            ("accent_hover", "#4b93f0"),
            ("entry_border", "#263646"),
        ]),
    );
    out.insert(
        "grafit".to_string(),
        make_palette(&[
            ("card", "#1a1a1c"),
            ("fg", "#ececec"),
            ("muted", "#9a9a9e"),
            ("dim", "#6a6a6e"),
            ("divider", "#2a2a2e"),
            ("hover", "#222226"),
            ("green", "#4ade80"),
            ("green_dim", "#14301f"),
            ("red", "#ef4444"),
            ("red_dim", "#331616"),
            ("amber", "#eab308"),
            ("accent", "#818cf8"),
            ("raised", "#242428"),
            ("track", "#2e2e33"),
            ("menu_bg", "#1f1f22"),
            ("menu_active", "#2e2e33"),
            ("btn", "#28282c"),
            ("btn_hover", "#323238"),
            ("accent_hover", "#6f7ae8"),
            ("entry_border", "#333338"),
        ]),
    );
    out.insert(
        "acik".to_string(),
        make_palette(&[
            ("card", "#f4f5f8"),
            ("fg", "#171a20"),
            ("muted", "#5b6472"),
            ("dim", "#98a0ad"),
            ("divider", "#e2e5ea"),
            ("hover", "#e9ecf1"),
            ("green", "#0f9d58"),
            ("green_dim", "#d7f2e3"),
            ("red", "#d93025"),
            ("red_dim", "#fbe3e1"),
            ("amber", "#a86400"),
            ("accent", "#1a73e8"),
            ("raised", "#eef1f5"),
            ("track", "#dfe3ea"),
            ("menu_bg", "#ffffff"),
            ("menu_active", "#e8eefc"),
            ("btn", "#e9ecf1"),
            ("btn_hover", "#dde3ec"),
            ("accent_hover", "#1565d8"),
            ("entry_border", "#c9ced8"),
        ]),
    );
    out.insert(
        "kontrast".to_string(),
        make_palette(&[
            ("card", "#000000"),
            ("fg", "#ffffff"),
            ("muted", "#e0e0e0"),
            ("dim", "#c0c0c0"),
            ("divider", "#ffffff"),
            ("hover", "#222222"),
            ("green", "#00ff66"),
            ("green_dim", "#003314"),
            ("red", "#ff3333"),
            ("red_dim", "#330000"),
            ("amber", "#ffff00"),
            ("accent", "#00ccff"),
            ("raised", "#111111"),
            ("track", "#333333"),
            ("menu_bg", "#000000"),
            ("menu_active", "#333333"),
            ("btn", "#111111"),
            ("btn_hover", "#333333"),
            ("accent_hover", "#66e5ff"),
            ("entry_border", "#ffffff"),
        ]),
    );
    out.insert(
        "neon".to_string(),
        make_palette(&[
            ("card", "#0b0a14"),
            ("fg", "#f3f1ff"),
            ("muted", "#a198cc"),
            ("dim", "#6b6296"),
            ("divider", "#271f47"),
            ("hover", "#151226"),
            ("green", "#00f5a0"),
            ("green_dim", "#093326"),
            ("red", "#ff3366"),
            ("red_dim", "#3b0f22"),
            ("amber", "#fcee0a"),
            ("accent", "#d91b8a"),
            ("raised", "#121022"),
            ("track", "#221c3d"),
            ("menu_bg", "#100e1f"),
            ("menu_active", "#261f47"),
            ("btn", "#1b1733"),
            ("btn_hover", "#29224d"),
            ("accent_hover", "#f02da0"),
            ("entry_border", "#3a2d6b"),
        ]),
    );
    out.insert(
        "siber".to_string(),
        make_palette(&[
            ("card", "#090e14"),
            ("fg", "#ecfbff"),
            ("muted", "#82a9bd"),
            ("dim", "#4e7387"),
            ("divider", "#162d3d"),
            ("hover", "#101b26"),
            ("green", "#00ff9f"),
            ("green_dim", "#073324"),
            ("red", "#ff2e63"),
            ("red_dim", "#380e1f"),
            ("amber", "#f7d002"),
            ("accent", "#0088b8"),
            ("raised", "#0f1822"),
            ("track", "#182b3a"),
            ("menu_bg", "#0d151e"),
            ("menu_active", "#172c3d"),
            ("btn", "#142330"),
            ("btn_hover", "#1d3346"),
            ("accent_hover", "#00a3db"),
            ("entry_border", "#1f3e54"),
        ]),
    );
    out.insert(
        "synth".to_string(),
        make_palette(&[
            ("card", "#120b1a"),
            ("fg", "#fdf2ff"),
            ("muted", "#b494c9"),
            ("dim", "#78588f"),
            ("divider", "#2f1c42"),
            ("hover", "#1c1129"),
            ("green", "#38f2af"),
            ("green_dim", "#0f332c"),
            ("red", "#ff4d6d"),
            ("red_dim", "#3d1324"),
            ("amber", "#ff9e00"),
            ("accent", "#7b2cbf"),
            ("raised", "#190f24"),
            ("track", "#29183b"),
            ("menu_bg", "#160d20"),
            ("menu_active", "#2d1a42"),
            ("btn", "#221433"),
            ("btn_hover", "#311c4a"),
            ("accent_hover", "#9d4edd"),
            ("entry_border", "#442663"),
        ]),
    );
    out.insert(
        "blade".to_string(),
        make_palette(&[
            ("card", "#09090b"),
            ("fg", "#fff7ed"),
            ("muted", "#b89f8c"),
            ("dim", "#756154"),
            ("divider", "#2b1d14"),
            ("hover", "#1a1614"),
            ("green", "#00f59b"),
            ("green_dim", "#073022"),
            ("red", "#ff2e4c"),
            ("red_dim", "#380d16"),
            ("amber", "#ff9e1b"),
            ("accent", "#d45000"),
            ("raised", "#111114"),
            ("track", "#241a14"),
            ("menu_bg", "#0e0c0b"),
            ("menu_active", "#291a10"),
            ("btn", "#1c1410"),
            ("btn_hover", "#2b1e16"),
            ("accent_hover", "#ff7315"),
            ("entry_border", "#4a2914"),
        ]),
    );
    out
}

pub fn all_palettes(custom_themes: Option<&Value>) -> HashMap<String, PaletteMap> {
    let mut out = builtin_palettes();
    let cleaned = clean_custom_themes(custom_themes);
    for (k, entry) in cleaned {
        out.insert(k, entry.palette);
    }
    out
}

pub fn theme_order_with_customs(custom_themes: Option<&Value>) -> Vec<String> {
    let mut order: Vec<String> = THEME_ORDER.iter().map(|s| (*s).to_string()).collect();
    let cleaned = clean_custom_themes(custom_themes);
    let mut custom_keys: Vec<String> = cleaned.keys().cloned().collect();
    custom_keys.sort();
    order.extend(custom_keys);
    order
}

pub fn normalize_hex(value: &str) -> Option<String> {
    let trimmed = value.trim();
    let hex = trimmed.strip_prefix('#').unwrap_or(trimmed);
    if hex.len() != 6 || !hex.bytes().all(|b| b.is_ascii_hexdigit()) {
        return None;
    }
    Some(format!("#{}", hex.to_ascii_lowercase()))
}

pub fn is_valid_hex(value: &str) -> bool {
    normalize_hex(value).is_some()
}

pub fn hex_to_rgb(hex_color: &str) -> (u8, u8, u8) {
    let norm = normalize_hex(hex_color).unwrap_or_else(|| "#14161b".to_string());
    let r = u8::from_str_radix(&norm[1..3], 16).unwrap_or(0x14);
    let g = u8::from_str_radix(&norm[3..5], 16).unwrap_or(0x16);
    let b = u8::from_str_radix(&norm[5..7], 16).unwrap_or(0x1b);
    (r, g, b)
}

pub fn rgb_to_hex(r: f64, g: f64, b: f64) -> String {
    let ri = r.round().clamp(0.0, 255.0) as u8;
    let gi = g.round().clamp(0.0, 255.0) as u8;
    let bi = b.round().clamp(0.0, 255.0) as u8;
    format!("#{ri:02x}{gi:02x}{bi:02x}")
}

pub fn mix_hex(a: &str, b: &str, t: f64) -> String {
    let t = t.clamp(0.0, 1.0);
    let (ar, ag, ab) = hex_to_rgb(a);
    let (br, bg, bb) = hex_to_rgb(b);
    rgb_to_hex(
        f64::from(ar) + (f64::from(br) - f64::from(ar)) * t,
        f64::from(ag) + (f64::from(bg) - f64::from(ag)) * t,
        f64::from(ab) + (f64::from(bb) - f64::from(ab)) * t,
    )
}

pub fn relative_luminance(hex_color: &str) -> f64 {
    let (r, g, b) = hex_to_rgb(hex_color);
    let lin = |ch: u8| -> f64 {
        let c = f64::from(ch) / 255.0;
        if c <= 0.03928 {
            c / 12.92
        } else {
            ((c + 0.055) / 1.055).powf(2.4)
        }
    };
    0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
}

pub fn contrast_ratio(c1: &str, c2: &str) -> f64 {
    let l1 = relative_luminance(c1);
    let l2 = relative_luminance(c2);
    let (hi, lo) = if l1 >= l2 { (l1, l2) } else { (l2, l1) };
    (hi + 0.05) / (lo + 0.05)
}

pub fn is_light_bg(hex_color: &str) -> bool {
    relative_luminance(hex_color) > 0.36
}

pub fn wcag_level(fg: &str, bg: &str) -> (f64, &'static str) {
    let ratio = contrast_ratio(fg, bg);
    let level = if ratio >= 7.0 {
        "AAA"
    } else if ratio >= 4.5 {
        "AA"
    } else {
        "LOW"
    };
    (ratio, level)
}

pub fn extract_seeds(palette: &PaletteMap) -> PaletteMap {
    let defaults = default_seeds();
    let mut out = HashMap::new();
    for &k in SEED_KEYS {
        let val = palette
            .get(k)
            .and_then(|s| normalize_hex(s))
            .unwrap_or_else(|| defaults[k].clone());
        out.insert(k.to_string(), val);
    }
    out
}

pub fn derive_palette(
    seeds: &PaletteMap,
    overrides: Option<&PaletteMap>,
) -> PaletteMap {
    let s = extract_seeds(seeds);
    let card = &s["card"];
    let fg = &s["fg"];
    let accent = &s["accent"];
    let green = &s["green"];
    let red = &s["red"];
    let amber = &s["amber"];
    let light = is_light_bg(card);

    let (
        raised,
        hover,
        divider,
        muted,
        dim,
        green_dim,
        red_dim,
        track,
        menu_bg,
        menu_active,
        btn,
        btn_hover,
        accent_hover,
        entry_border,
    ) = if light {
        (
            mix_hex(card, "#000000", 0.04),
            mix_hex(card, "#000000", 0.07),
            mix_hex(card, fg, 0.14),
            mix_hex(fg, card, 0.36),
            mix_hex(fg, card, 0.56),
            mix_hex(card, green, 0.18),
            mix_hex(card, red, 0.15),
            mix_hex(card, fg, 0.12),
            mix_hex(card, "#ffffff", 0.60),
            mix_hex(card, accent, 0.14),
            mix_hex(card, fg, 0.08),
            mix_hex(card, fg, 0.14),
            mix_hex(accent, "#000000", 0.14),
            mix_hex(card, fg, 0.22),
        )
    } else {
        (
            mix_hex(card, "#ffffff", 0.045),
            mix_hex(card, "#ffffff", 0.075),
            mix_hex(card, fg, 0.13),
            mix_hex(fg, card, 0.38),
            mix_hex(fg, card, 0.58),
            mix_hex(card, green, 0.18),
            mix_hex(card, red, 0.18),
            mix_hex(card, "#ffffff", 0.10),
            mix_hex(card, "#ffffff", 0.03),
            mix_hex(card, accent, 0.22),
            mix_hex(card, "#ffffff", 0.085),
            mix_hex(card, "#ffffff", 0.14),
            mix_hex(accent, "#ffffff", 0.14),
            mix_hex(card, fg, 0.20),
        )
    };

    let mut out = HashMap::new();
    out.insert("card".into(), card.clone());
    out.insert("fg".into(), fg.clone());
    out.insert("muted".into(), muted);
    out.insert("dim".into(), dim);
    out.insert("divider".into(), divider);
    out.insert("hover".into(), hover);
    out.insert("green".into(), green.clone());
    out.insert("green_dim".into(), green_dim);
    out.insert("red".into(), red.clone());
    out.insert("red_dim".into(), red_dim);
    out.insert("amber".into(), amber.clone());
    out.insert("accent".into(), accent.clone());
    out.insert("raised".into(), raised);
    out.insert("track".into(), track);
    out.insert("menu_bg".into(), menu_bg);
    out.insert("menu_active".into(), menu_active);
    out.insert("btn".into(), btn);
    out.insert("btn_hover".into(), btn_hover);
    out.insert("accent_hover".into(), accent_hover);
    out.insert("entry_border".into(), entry_border);

    if let Some(ov) = overrides {
        for (k, v) in ov {
            if out.contains_key(k) {
                if let Some(norm) = normalize_hex(v) {
                    out.insert(k.clone(), norm);
                }
            }
        }
    }
    out
}

pub fn derive_theme_with_wcag(
    seeds: &PaletteMap,
    overrides: Option<&PaletteMap>,
) -> ThemeDerived {
    let palette = derive_palette(seeds, overrides);
    let fg = palette.get("fg").map(String::as_str).unwrap_or("#f2f3f5");
    let card = palette.get("card").map(String::as_str).unwrap_or("#14161b");
    let (ratio, level) = wcag_level(fg, card);
    ThemeDerived {
        palette,
        contrast_ratio: (ratio * 100.0).round() / 100.0,
        wcag_level: level.to_string(),
    }
}

pub fn slugify_theme_name(name: &str) -> String {
    let raw = name.trim().to_lowercase();
    let mapped: String = raw
        .chars()
        .map(|c| match c {
            'ç' => 'c',
            'ğ' => 'g',
            'ı' => 'i',
            'ö' => 'o',
            'ş' => 's',
            'ü' => 'u',
            other => other,
        })
        .collect();
    let mut slug = String::new();
    let mut prev_dash = true;
    for ch in mapped.chars() {
        if ch.is_ascii_lowercase() || ch.is_ascii_digit() {
            slug.push(ch);
            prev_dash = false;
        } else if !prev_dash {
            slug.push('-');
            prev_dash = true;
        }
    }
    let slug = slug.trim_matches('-');
    let slug = if slug.is_empty() { "ozel" } else { slug };
    let truncated: String = slug.chars().take(28).collect();
    format!("{CUSTOM_PREFIX}{truncated}")
}

fn value_map_to_palette(map: &Map<String, Value>) -> PaletteMap {
    let mut out = HashMap::new();
    for (k, v) in map {
        if let Some(s) = v.as_str() {
            out.insert(k.clone(), s.to_string());
        }
    }
    out
}

pub fn clean_custom_themes(raw: Option<&Value>) -> BTreeMap<String, CustomThemeEntry> {
    let mut out = BTreeMap::new();
    let Some(obj) = raw.and_then(Value::as_object) else {
        return out;
    };
    for (key, entry_val) in obj {
        if out.len() >= MAX_CUSTOM_THEMES {
            break;
        }
        let Some(entry) = entry_val.as_object() else {
            continue;
        };
        let label = entry
            .get("label")
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(|s| s.chars().take(24).collect::<String>())
            .unwrap_or_else(|| {
                key.strip_prefix(CUSTOM_PREFIX)
                    .unwrap_or(key)
                    .replace('-', " ")
                    .chars()
                    .take(24)
                    .collect()
            });
        if label.is_empty() {
            continue;
        }
        let lower_key = key.trim().to_lowercase();
        let norm_key = if lower_key.starts_with(CUSTOM_PREFIX)
            && lower_key.len() > CUSTOM_PREFIX.len()
        {
            lower_key
        } else {
            slugify_theme_name(&label)
        };
        let raw_pal_obj = entry
            .get("palette")
            .and_then(Value::as_object)
            .unwrap_or(entry);
        let raw_pal = value_map_to_palette(raw_pal_obj);
        let seeds = extract_seeds(&raw_pal);
        let palette = derive_palette(&seeds, Some(&raw_pal));
        out.insert(norm_key, CustomThemeEntry { label, palette });
    }
    out
}

pub fn custom_themes_to_value(themes: &BTreeMap<String, CustomThemeEntry>) -> Value {
    let mut map = Map::new();
    for (k, entry) in themes {
        if let Ok(v) = serde_json::to_value(entry) {
            map.insert(k.clone(), v);
        }
    }
    Value::Object(map)
}

fn rgb_to_hls(r: u8, g: u8, b: u8) -> (f64, f64, f64) {
    let rf = f64::from(r) / 255.0;
    let gf = f64::from(g) / 255.0;
    let bf = f64::from(b) / 255.0;
    let maxc = rf.max(gf).max(bf);
    let minc = rf.min(gf).min(bf);
    let l = (minc + maxc) / 2.0;
    if (maxc - minc).abs() < 1e-12 {
        return (0.0, l, 0.0);
    }
    let s = if l <= 0.5 {
        (maxc - minc) / (maxc + minc)
    } else {
        (maxc - minc) / (2.0 - maxc - minc)
    };
    let rc = (maxc - rf) / (maxc - minc);
    let gc = (maxc - gf) / (maxc - minc);
    let bc = (maxc - bf) / (maxc - minc);
    let mut h = if (rf - maxc).abs() < 1e-12 {
        bc - gc
    } else if (gf - maxc).abs() < 1e-12 {
        2.0 + rc - bc
    } else {
        4.0 + gc - rc
    };
    h = (h / 6.0).rem_euclid(1.0);
    (h, l, s)
}

fn hls_to_rgb(h: f64, l: f64, s: f64) -> (f64, f64, f64) {
    if s <= 1e-12 {
        return (l, l, l);
    }
    let m2 = if l <= 0.5 {
        l * (1.0 + s)
    } else {
        l + s - (l * s)
    };
    let m1 = 2.0 * l - m2;
    let v = |mut hue: f64| -> f64 {
        hue = hue.rem_euclid(1.0);
        if hue < 1.0 / 6.0 {
            m1 + (m2 - m1) * hue * 6.0
        } else if hue < 0.5 {
            m2
        } else if hue < 2.0 / 3.0 {
            m1 + (m2 - m1) * (2.0 / 3.0 - hue) * 6.0
        } else {
            m1
        }
    };
    (v(h + 1.0 / 3.0), v(h), v(h - 1.0 / 3.0))
}

fn tune_accent_for_bg(accent_hex: &str, card_hex: &str) -> String {
    if contrast_ratio(accent_hex, card_hex) >= 3.2 {
        return accent_hex.to_string();
    }
    let (r, g, b) = hex_to_rgb(accent_hex);
    let (h, lum, mut sat) = rgb_to_hls(r, g, b);
    let light_bg = is_light_bg(card_hex);
    sat = sat.max(0.55);
    for step in 1..14 {
        let cand_l = if light_bg {
            (lum - f64::from(step) * 0.05).max(0.22)
        } else {
            (lum + f64::from(step) * 0.05).min(0.76)
        };
        let (cr, cg, cb) = hls_to_rgb(h, cand_l, sat);
        let cand = rgb_to_hex(cr * 255.0, cg * 255.0, cb * 255.0);
        if contrast_ratio(&cand, card_hex) >= 3.4 {
            return cand;
        }
    }
    if light_bg {
        "#1a73e8".to_string()
    } else {
        "#58a6ff".to_string()
    }
}

/// Simple median-cut quantization into up to `k` clusters returning `(count, (r, g, b))` sorted descending by count.
fn median_cut_quantize(pixels: &[[u8; 3]], k: usize) -> Vec<(usize, (u8, u8, u8))> {
    if pixels.is_empty() || k == 0 {
        return Vec::new();
    }
    let mut buckets: Vec<Vec<[u8; 3]>> = vec![pixels.to_vec()];
    while buckets.len() < k {
        // Find bucket with largest color channel range (and >1 pixels)
        let mut best_idx = None;
        let mut best_range = 0u8;
        let mut best_ch = 0usize;
        for (i, b) in buckets.iter().enumerate() {
            if b.len() < 2 {
                continue;
            }
            for ch in 0..3 {
                let mut mn = 255u8;
                let mut mx = 0u8;
                for px in b {
                    mn = mn.min(px[ch]);
                    mx = mx.max(px[ch]);
                }
                let range = mx - mn;
                if range > best_range {
                    best_range = range;
                    best_idx = Some(i);
                    best_ch = ch;
                }
            }
        }
        let Some(idx) = best_idx else {
            break;
        };
        if best_range == 0 {
            break;
        }
        let mut bucket = buckets.swap_remove(idx);
        bucket.sort_unstable_by_key(|px| px[best_ch]);
        let mid = bucket.len() / 2;
        let right = bucket.split_off(mid);
        buckets.push(bucket);
        buckets.push(right);
    }

    let mut ranked: Vec<(usize, (u8, u8, u8))> = buckets
        .into_iter()
        .filter(|b| !b.is_empty())
        .map(|b| {
            let n = b.len() as u64;
            let (mut sr, mut sg, mut sb) = (0u64, 0u64, 0u64);
            for px in &b {
                sr += u64::from(px[0]);
                sg += u64::from(px[1]);
                sb += u64::from(px[2]);
            }
            (
                b.len(),
                ((sr / n) as u8, (sg / n) as u8, (sb / n) as u8),
            )
        })
        .collect();
    ranked.sort_by_key(|a| std::cmp::Reverse(a.0));
    ranked
}

pub fn extract_palette_from_rgb_pixels(
    pixels: &[[u8; 3]],
    source_path: Option<String>,
) -> Result<ExtractedTheme, String> {
    let ranked = median_cut_quantize(pixels, 12);
    if ranked.is_empty() {
        return Err("Görselden renk çıkarılamadı.".to_string());
    }
    let dom_rgb = ranked[0].1;
    let dom_hex = rgb_to_hex(f64::from(dom_rgb.0), f64::from(dom_rgb.1), f64::from(dom_rgb.2));
    let light_mode = relative_luminance(&dom_hex) > 0.42;
    let (card, fg, green, red, amber) = if light_mode {
        (
            mix_hex(&dom_hex, "#f6f7fa", 0.62),
            "#161920".to_string(),
            "#0f9d58".to_string(),
            "#d93025".to_string(),
            "#b26a00".to_string(),
        )
    } else {
        (
            mix_hex(&dom_hex, "#0e1015", 0.52),
            "#f2f4f8".to_string(),
            "#3ddc84".to_string(),
            "#ff5a5f".to_string(),
            "#e8b13f".to_string(),
        )
    };

    let mut best_accent = if light_mode {
        "#1a73e8".to_string()
    } else {
        "#4c8dff".to_string()
    };
    let mut best_score = -1.0_f64;
    let card_lum = relative_luminance(&card);
    for (count, (r, g, b)) in &ranked {
        let (_, _, sat) = rgb_to_hls(*r, *g, *b);
        let c_hex = rgb_to_hex(f64::from(*r), f64::from(*g), f64::from(*b));
        let dist = (relative_luminance(&c_hex) - card_lum).abs();
        let score = sat * 1.4 + dist * 0.6 + if *count > 120 { 0.15 } else { 0.0 };
        if sat >= 0.22 && score > best_score {
            best_score = score;
            best_accent = c_hex;
        }
    }
    let accent = tune_accent_for_bg(&best_accent, &card);

    let mut seeds = HashMap::new();
    seeds.insert("card".into(), card);
    seeds.insert("fg".into(), fg);
    seeds.insert("accent".into(), accent);
    seeds.insert("green".into(), green);
    seeds.insert("red".into(), red);
    seeds.insert("amber".into(), amber);

    let derived = derive_theme_with_wcag(&seeds, None);
    Ok(ExtractedTheme {
        seeds,
        palette: derived.palette,
        contrast_ratio: derived.contrast_ratio,
        wcag_level: derived.wcag_level,
        source: source_path,
    })
}

pub fn extract_palette_from_image_path(path: &str) -> Result<ExtractedTheme, String> {
    let trimmed = path.trim();
    if trimmed.is_empty() || !Path::new(trimmed).is_file() {
        return Err("Görsel dosyası bulunamadı.".to_string());
    }
    let img = image::open(trimmed).map_err(|e| format!("Görsel okunamadı: {e}"))?;
    let small = img.resize_exact(96, 96, image::imageops::FilterType::Triangle).to_rgb8();
    let pixels: Vec<[u8; 3]> = small.pixels().map(|p| p.0).collect();
    extract_palette_from_rgb_pixels(&pixels, Some(trimmed.to_string()))
}

#[cfg(windows)]
pub fn get_windows_wallpaper_path() -> Option<String> {
    const SPI_GETDESKWALLPAPER: u32 = 0x0073;
    #[link(name = "user32")]
    extern "system" {
        fn SystemParametersInfoW(
            ui_action: u32,
            ui_param: u32,
            pv_param: *mut u16,
            f_win_ini: u32,
        ) -> i32;
    }
    let mut buf = vec![0u16; 520];
    // SAFETY: `buf` is a valid mutable UTF-16 buffer of length 520 passed to Win32 API.
    let ok = unsafe {
        SystemParametersInfoW(
            SPI_GETDESKWALLPAPER,
            buf.len() as u32,
            buf.as_mut_ptr(),
            0,
        )
    };
    if ok == 0 {
        return None;
    }
    let end = buf.iter().position(|&c| c == 0).unwrap_or(buf.len());
    let path = String::from_utf16_lossy(&buf[..end]).trim().to_string();
    if !path.is_empty() && Path::new(&path).is_file() {
        Some(path)
    } else {
        None
    }
}

#[cfg(not(windows))]
pub fn get_windows_wallpaper_path() -> Option<String> {
    None
}

pub fn extract_palette_from_wallpaper() -> Result<ExtractedTheme, String> {
    let path = get_windows_wallpaper_path()
        .ok_or_else(|| "Windows masaüstü duvar kağıdı bulunamadı.".to_string())?;
    extract_palette_from_image_path(&path)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn builtin_palettes_have_all_nine_and_20_tokens() {
        let pals = builtin_palettes();
        assert_eq!(pals.len(), 9);
        assert_eq!(THEME_ORDER.len(), 9);
        for &name in THEME_ORDER {
            let p = pals.get(name).expect("missing builtin theme");
            assert_eq!(p.len(), THEME_TOKEN_KEYS.len());
            for &tok in THEME_TOKEN_KEYS {
                assert!(is_valid_hex(&p[tok]), "{name}.{tok} invalid");
            }
        }
        assert_eq!(pals["gece"]["card"], "#14161b");
        assert_eq!(pals["acik"]["card"], "#f4f5f8");
        assert_eq!(pals["blade"]["accent"], "#d45000");
    }

    #[test]
    fn wcag_contrast_and_derivation() {
        let (ratio, level) = wcag_level("#ffffff", "#000000");
        assert!((ratio - 21.0).abs() < 0.01);
        assert_eq!(level, "AAA");

        let dark_seeds = default_seeds();
        let dark = derive_theme_with_wcag(&dark_seeds, None);
        assert_eq!(dark.palette.len(), 20);
        assert_eq!(dark.wcag_level, "AAA");

        let mut light_seeds = default_seeds();
        light_seeds.insert("card".into(), "#f4f5f8".into());
        light_seeds.insert("fg".into(), "#171a20".into());
        let light = derive_theme_with_wcag(&light_seeds, None);
        assert_eq!(light.wcag_level, "AAA");
        assert!(is_light_bg(&light.palette["card"]));
    }

    #[test]
    fn slugify_and_clean_custom_themes() {
        assert_eq!(slugify_theme_name("Gece Mavisi!"), "custom:gece-mavisi");
        assert_eq!(slugify_theme_name("Şafak Öncesi"), "custom:safak-oncesi");

        let raw = serde_json::json!({
            "custom:nord": {
                "label": "Nord",
                "palette": { "card": "#2e3440", "fg": "#eceff4", "accent": "#88c0d0" }
            }
        });
        let cleaned = clean_custom_themes(Some(&raw));
        assert!(cleaned.contains_key("custom:nord"));
        assert_eq!(cleaned["custom:nord"].palette.len(), 20);
        assert_eq!(cleaned["custom:nord"].palette["card"], "#2e3440");
    }

    #[test]
    fn extract_palette_from_synthetic_pixels() {
        let mut pixels = vec![[15, 20, 35]; 500];
        pixels.extend(vec![[220, 60, 120]; 150]);
        let res = extract_palette_from_rgb_pixels(&pixels, None).unwrap();
        assert_eq!(res.seeds.len(), 6);
        assert_eq!(res.palette.len(), 20);
        assert!(res.contrast_ratio >= 7.0);
    }
}
