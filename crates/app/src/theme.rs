//! StockWidget `PaletteMap` -> GPUI `Hsla` color helpers and typography constants.

use gpui_kit::{hsla, Hsla, Rgba};
use stock_widget_core::PaletteMap;

pub const FONT_UI_DEFAULT: &str = "Segoe UI";
pub const FONT_MONO_DEFAULT: &str = "Cascadia Mono";

/// Strongly-typed resolved GPUI colors corresponding 1:1 to StockWidget's 20 theme tokens.
#[derive(Debug, Clone, Copy)]
pub struct ThemeColors {
    pub card: Hsla,
    pub fg: Hsla,
    pub muted: Hsla,
    pub dim: Hsla,
    pub divider: Hsla,
    pub hover: Hsla,
    pub green: Hsla,
    pub green_dim: Hsla,
    pub red: Hsla,
    pub red_dim: Hsla,
    pub amber: Hsla,
    pub accent: Hsla,
    pub raised: Hsla,
    pub track: Hsla,
    pub menu_bg: Hsla,
    pub menu_active: Hsla,
    pub btn: Hsla,
    pub btn_hover: Hsla,
    pub accent_hover: Hsla,
    pub entry_border: Hsla,
    #[allow(dead_code)]
    pub is_light: bool,
}

impl ThemeColors {
    /// Builds a `ThemeColors` instance from a core `PaletteMap`, falling back to `gece` defaults.
    pub fn from_palette(p: &PaletteMap) -> Self {
        let get = |key: &str, fallback: &str| -> Hsla {
            p.get(key)
                .map(String::as_str)
                .and_then(parse_hex_rgba)
                .or_else(|| parse_hex_rgba(fallback))
                .map(Into::into)
                .unwrap_or_else(|| Hsla::from(Rgba { r: 0.08, g: 0.09, b: 0.11, a: 1.0 }))
        };
        let card = get("card", "#14161b");
        let is_light = card.l > 0.55;
        Self {
            card,
            fg: get("fg", "#f2f3f5"),
            muted: get("muted", "#8b909b"),
            dim: get("dim", "#5f6570"),
            divider: get("divider", "#22262e"),
            hover: get("hover", "#1a1d24"),
            green: get("green", "#3ddc84"),
            green_dim: get("green_dim", "#12301f"),
            red: get("red", "#ff5a5f"),
            red_dim: get("red_dim", "#33181c"),
            amber: get("amber", "#e8b13f"),
            accent: get("accent", "#4c8dff"),
            raised: get("raised", "#1e222a"),
            track: get("track", "#252a34"),
            menu_bg: get("menu_bg", "#1b1e25"),
            menu_active: get("menu_active", "#2b3038"),
            btn: get("btn", "#242833"),
            btn_hover: get("btn_hover", "#2e333f"),
            accent_hover: get("accent_hover", "#3b7bff"),
            entry_border: get("entry_border", "#2c313a"),
            is_light,
        }
    }
}

/// Parses `#RRGGBB`, `#RGB`, or `#RRGGBBAA` into a GPUI `Rgba`.
pub fn parse_hex_rgba(raw: &str) -> Option<Rgba> {
    let s = raw.trim().strip_prefix('#').unwrap_or(raw.trim());
    let (r, g, b, a) = match s.len() {
        3 => {
            let r = u8::from_str_radix(&s[0..1], 16).ok()?;
            let g = u8::from_str_radix(&s[1..2], 16).ok()?;
            let b = u8::from_str_radix(&s[2..3], 16).ok()?;
            (r * 17, g * 17, b * 17, 255)
        }
        6 => {
            let r = u8::from_str_radix(&s[0..2], 16).ok()?;
            let g = u8::from_str_radix(&s[2..4], 16).ok()?;
            let b = u8::from_str_radix(&s[4..6], 16).ok()?;
            (r, g, b, 255)
        }
        8 => {
            let r = u8::from_str_radix(&s[0..2], 16).ok()?;
            let g = u8::from_str_radix(&s[2..4], 16).ok()?;
            let b = u8::from_str_radix(&s[4..6], 16).ok()?;
            let a = u8::from_str_radix(&s[6..8], 16).ok()?;
            (r, g, b, a)
        }
        _ => return None,
    };
    Some(Rgba {
        r: r as f32 / 255.0,
        g: g as f32 / 255.0,
        b: b as f32 / 255.0,
        a: a as f32 / 255.0,
    })
}

/// Parses a hex color string to `Hsla`, falling back to `fallback`.
pub fn hex_to_hsla(raw: &str, fallback: Hsla) -> Hsla {
    parse_hex_rgba(raw).map(Into::into).unwrap_or(fallback)
}

/// Returns `c` with its alpha replaced (clamped to `0.0..=1.0`).
#[inline]
pub fn with_alpha(c: Hsla, alpha: f32) -> Hsla {
    hsla(c.h, c.s, c.l, alpha.clamp(0.0, 1.0))
}

/// Linearly mixes two `Hsla` colors in RGB space (matching Tauri `mixHex`).
pub fn mix_hsla(a: Hsla, b: Hsla, t: f32) -> Hsla {
    let t = t.clamp(0.0, 1.0);
    let ra: Rgba = a.into();
    let rb: Rgba = b.into();
    let out = Rgba {
        r: ra.r + (rb.r - ra.r) * t,
        g: ra.g + (rb.g - ra.g) * t,
        b: ra.b + (rb.b - ra.b) * t,
        a: ra.a + (rb.a - ra.a) * t,
    };
    out.into()
}

/// Human-friendly label for each built-in or custom theme key.
pub fn theme_display_label(key: &str, lang: &str) -> String {
    let en = stock_widget_core::is_en(lang);
    let label = match key {
        "gece" => {
            if en {
                "Night"
            } else {
                "Gece"
            }
        }
        "slate" => "Slate",
        "grafit" => {
            if en {
                "Graphite"
            } else {
                "Grafit"
            }
        }
        "acik" => {
            if en {
                "Light"
            } else {
                "Açık"
            }
        }
        "kontrast" => {
            if en {
                "Contrast"
            } else {
                "Kontrast"
            }
        }
        "neon" => "Neon",
        "siber" => {
            if en {
                "Cyber"
            } else {
                "Siber"
            }
        }
        "synth" => "Synthwave",
        "blade" => "Blade",
        other => {
            if let Some(rest) = other.strip_prefix("custom:") {
                return rest.to_string();
            }
            return other.to_string();
        }
    };
    label.to_string()
}

#[cfg(test)]
mod tests {
    use super::*;
    use stock_widget_core::builtin_palettes;

    #[core::prelude::v1::test]
    fn parses_hex_variants() {
        let c6 = parse_hex_rgba("#4c8dff").expect("6-digit hex");
        assert!((c6.r - 0x4c as f32 / 255.0).abs() < 1e-4);
        assert!((c6.g - 0x8d as f32 / 255.0).abs() < 1e-4);
        assert!((c6.b - 0xff as f32 / 255.0).abs() < 1e-4);
        assert_eq!(c6.a, 1.0);

        let c3 = parse_hex_rgba("#0f8").expect("3-digit hex");
        assert!((c3.g - 1.0).abs() < 1e-4);

        let c8 = parse_hex_rgba("#11223380").expect("8-digit hex");
        assert!((c8.a - 128.0 / 255.0).abs() < 1e-4);

        assert!(parse_hex_rgba("not-a-color").is_none());
    }

    #[core::prelude::v1::test]
    fn mix_hsla_interpolates_rgb_endpoints() {
        let a: Hsla = parse_hex_rgba("#000000").unwrap().into();
        let b: Hsla = parse_hex_rgba("#ffffff").unwrap().into();
        let mid: Rgba = mix_hsla(a, b, 0.5).into();
        assert!((mid.r - 0.5).abs() < 0.02);
        assert!((mid.g - 0.5).abs() < 0.02);
        assert!((mid.b - 0.5).abs() < 0.02);
    }

    #[core::prelude::v1::test]
    fn all_builtin_palettes_resolve_and_detect_light() {
        let pals = builtin_palettes();
        assert_eq!(pals.len(), 9);
        for (key, pal) in &pals {
            let colors = ThemeColors::from_palette(pal);
            if key == "acik" {
                assert!(colors.is_light, "acik theme should be detected as light");
            } else {
                assert!(!colors.is_light, "{key} theme should be dark");
            }
        }
    }
}
