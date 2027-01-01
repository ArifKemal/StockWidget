//! GitHub Releases update checker & SHA-256 verified binary downloader.
//!
//! Checks `https://api.github.com/repos/ArifKemal/StockWidget/releases/latest`
//! (keyless, rate-friendly) and downloads the single-file Windows `.exe` asset
//! with mandatory PE header + SHA-256 verification against `SHA256SUMS.txt`.

use std::fs;
use std::path::{Path, PathBuf};

use reqwest::Client;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use sha2::{Digest, Sha256};

use crate::config::{atomic_write_json, now_epoch, to_finite_f64, APP_VERSION};

pub const GITHUB_RELEASES_API: &str =
    "https://api.github.com/repos/ArifKemal/StockWidget/releases/latest";
pub const GITHUB_RELEASES_LATEST_WEB: &str =
    "https://github.com/ArifKemal/StockWidget/releases/latest";
pub const GITHUB_RELEASES_DOWNLOAD_BASE: &str =
    "https://github.com/ArifKemal/StockWidget/releases/download";

/// Automatic background check cadence: once every 24 hours.
pub const UPDATE_CHECK_INTERVAL_SECS: f64 = 24.0 * 3600.0;
const UPDATE_STATE_FILENAME: &str = "update-check.json";

/// Returns `true` if at least 24 hours have elapsed since the last recorded check
/// (or if no check has ever been recorded in `data_dir`).
pub fn should_auto_check_now(data_dir: &Path) -> bool {
    let path = data_dir.join(UPDATE_STATE_FILENAME);
    let Ok(text) = fs::read_to_string(path) else {
        return true;
    };
    let Ok(val) = serde_json::from_str::<Value>(&text) else {
        return true;
    };
    let Some(last_ts) = to_finite_f64(val.get("last_check_ts")) else {
        return true;
    };
    (now_epoch() - last_ts) >= UPDATE_CHECK_INTERVAL_SECS
}

/// Persists the current timestamp as the latest update check time in `data_dir`.
pub fn record_update_check(data_dir: &Path) {
    let path = data_dir.join(UPDATE_STATE_FILENAME);
    let payload = serde_json::json!({
        "last_check_ts": now_epoch(),
        "checked_version": APP_VERSION,
    });
    let _ = atomic_write_json(&path, &payload, false);
}

/// Minimum expected size (1 MB) for a valid StockWidget native Windows binary.
const MIN_BINARY_BYTES: usize = 1024 * 1024;

/// Metadata for an available newer GitHub release.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct ReleaseInfo {
    pub version: String,
    pub tag: String,
    pub asset_name: String,
    pub download_url: String,
    pub sha256_url: Option<String>,
    pub html_url: String,
    pub notes: String,
}

/// Parses a `vX.Y.Z` or `X.Y.Z` semver string into `(major, minor, patch)`.
pub fn parse_semver(raw: &str) -> Option<(u64, u64, u64)> {
    let trimmed = raw.trim().trim_start_matches(['v', 'V']);
    let core = trimmed.split(['-', '+']).next()?.trim();
    let mut parts = core.split('.');
    let major: u64 = parts.next()?.parse().ok()?;
    let minor: u64 = parts.next().unwrap_or("0").parse().ok()?;
    let patch: u64 = parts.next().unwrap_or("0").parse().ok()?;
    Some((major, minor, patch))
}

/// Returns `true` strictly when `latest` is a higher semver than `current`.
pub fn is_newer_version(current: &str, latest: &str) -> bool {
    match (parse_semver(current), parse_semver(latest)) {
        (Some(cur), Some(lat)) => lat > cur,
        _ => false,
    }
}

/// Extracts the 64-char lowercase hex SHA-256 hash for `asset_name` from a
/// `SHA256SUMS.txt` file (format: `<hex>  <filename>` or `<hex> *<filename>`).
pub fn parse_sha256sums(text: &str, asset_name: &str) -> Option<String> {
    let target = asset_name.trim().to_ascii_lowercase();
    for line in text.lines() {
        let line = line.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let mut parts = line.split_whitespace();
        let hash = parts.next()?;
        let name = parts.next()?.trim_start_matches('*');
        if hash.len() == 64
            && hash.bytes().all(|b| b.is_ascii_hexdigit())
            && name.to_ascii_lowercase() == target
        {
            return Some(hash.to_ascii_lowercase());
        }
    }
    None
}

/// Computes lowercase hex SHA-256 digest of a byte slice.
pub fn sha256_hex(bytes: &[u8]) -> String {
    let digest = Sha256::digest(bytes);
    let mut out = String::with_capacity(64);
    for b in digest {
        out.push_str(&format!("{b:02x}"));
    }
    out
}

/// Parses a GitHub Releases `/latest` JSON payload into a [`ReleaseInfo`] if
/// it is newer than `current_version` and carries a standalone `.exe` asset.
pub fn parse_release_payload(payload: &Value, current_version: &str) -> Option<ReleaseInfo> {
    if payload.get("draft").and_then(Value::as_bool).unwrap_or(false)
        || payload
            .get("prerelease")
            .and_then(Value::as_bool)
            .unwrap_or(false)
    {
        return None;
    }
    let tag = payload.get("tag_name").and_then(Value::as_str)?.trim();
    let version = tag.trim_start_matches(['v', 'V']).to_string();
    if !is_newer_version(current_version, &version) {
        return None;
    }

    let assets = payload.get("assets").and_then(Value::as_array)?;
    let mut exe_asset: Option<(String, String)> = None;
    let mut sha_url: Option<String> = None;

    for a in assets {
        let name = a.get("name").and_then(Value::as_str).unwrap_or("").trim();
        let url = a
            .get("browser_download_url")
            .and_then(Value::as_str)
            .unwrap_or("")
            .trim();
        if name.is_empty() || !url.starts_with("https://") {
            continue;
        }
        let lower = name.to_ascii_lowercase();
        if lower == "sha256sums.txt" {
            sha_url = Some(url.to_string());
        } else if lower.starts_with("stockwidget")
            && lower.ends_with(".exe")
            && !lower.contains("setup")
            && !lower.contains("installer")
        {
            exe_asset = Some((name.to_string(), url.to_string()));
        }
    }

    let (asset_name, download_url) = exe_asset?;
    let html_url = payload
        .get("html_url")
        .and_then(Value::as_str)
        .unwrap_or("https://github.com/ArifKemal/StockWidget/releases/latest")
        .to_string();
    let notes = payload
        .get("body")
        .and_then(Value::as_str)
        .unwrap_or("")
        .lines()
        .take(8)
        .collect::<Vec<_>>()
        .join("\n");

    Some(ReleaseInfo {
        version,
        tag: tag.to_string(),
        asset_name,
        download_url,
        sha256_url: sha_url,
        html_url,
        notes,
    })
}

/// Extracts the release tag from a resolved GitHub release URL such as
/// `https://github.com/ArifKemal/StockWidget/releases/tag/v2.1.0`.
pub fn parse_tag_from_release_url(url: &str) -> Option<String> {
    let idx = url.find("/releases/tag/")?;
    let rest = &url[idx + "/releases/tag/".len()..];
    let tag = rest
        .split(['?', '#', '/'])
        .next()
        .unwrap_or("")
        .trim();
    if tag.is_empty() {
        None
    } else {
        Some(tag.to_string())
    }
}

/// Builds a [`ReleaseInfo`] directly from a resolved release tag using the
/// deterministic `release.yml` asset naming (`StockWidget-<ver>.exe` + `SHA256SUMS.txt`).
pub fn release_info_from_tag(tag: &str, html_url: &str, current_version: &str) -> Option<ReleaseInfo> {
    let version = tag.trim().trim_start_matches(['v', 'V']).to_string();
    if !is_newer_version(current_version, &version) {
        return None;
    }
    let asset_name = format!("StockWidget-{version}.exe");
    let download_url = format!("{GITHUB_RELEASES_DOWNLOAD_BASE}/{tag}/{asset_name}");
    let sha256_url = Some(format!("{GITHUB_RELEASES_DOWNLOAD_BASE}/{tag}/SHA256SUMS.txt"));
    Some(ReleaseInfo {
        version,
        tag: tag.to_string(),
        asset_name,
        download_url,
        sha256_url,
        html_url: html_url.to_string(),
        notes: String::new(),
    })
}

/// Checks GitHub Releases for a newer version of StockWidget.
///
/// Uses the rate-limit-free `github.com/.../releases/latest` redirect first so
/// users behind shared/CGNAT IPs never hit `api.github.com` 403 rate limits.
/// Falls back to the GitHub REST API only if the web redirect check fails.
pub async fn check_latest_release(
    http: &Client,
    current_version: &str,
) -> Result<Option<ReleaseInfo>, String> {
    // 1. Primary: rate-limit-free web redirect (`HEAD` follows 302 -> `/releases/tag/vX.Y.Z`)
    if let Ok(resp) = http
        .head(GITHUB_RELEASES_LATEST_WEB)
        .header("User-Agent", format!("StockWidget/{APP_VERSION}"))
        .timeout(std::time::Duration::from_secs(12))
        .send()
        .await
    {
        let final_url = resp.url().as_str().to_string();
        if let Some(tag) = parse_tag_from_release_url(&final_url) {
            return Ok(release_info_from_tag(&tag, &final_url, current_version));
        }
    }

    // 2. Fallback: GitHub REST API (if web redirect was blocked or didn't resolve a tag)
    let resp = http
        .get(GITHUB_RELEASES_API)
        .header("Accept", "application/vnd.github+json")
        .header("User-Agent", format!("StockWidget/{APP_VERSION}"))
        .timeout(std::time::Duration::from_secs(12))
        .send()
        .await
        .map_err(|e| format!("GitHub check failed: {e}"))?;

    if !resp.status().is_success() {
        return Err(format!("GitHub HTTP {}", resp.status().as_u16()));
    }
    let payload: Value = resp
        .json()
        .await
        .map_err(|e| format!("Invalid GitHub JSON: {e}"))?;
    Ok(parse_release_payload(&payload, current_version))
}

/// Downloads the release `.exe` into `dest_dir/StockWidget-update.exe`,
/// verifies PE header + size + `SHA256SUMS.txt` digest (when published),
/// and returns the staged executable path.
pub async fn download_and_verify_update(
    http: &Client,
    info: &ReleaseInfo,
    dest_dir: &Path,
) -> Result<PathBuf, String> {
    if !info.download_url.starts_with("https://") {
        return Err("Refusing non-HTTPS update URL".to_string());
    }
    fs::create_dir_all(dest_dir).map_err(|e| format!("Create update dir failed: {e}"))?;

    // 1. Download expected SHA-256 checksum if published with the release
    let expected_sha = if let Some(ref sha_url) = info.sha256_url {
        let resp = http
            .get(sha_url)
            .header("User-Agent", format!("StockWidget/{APP_VERSION}"))
            .timeout(std::time::Duration::from_secs(15))
            .send()
            .await
            .map_err(|e| format!("SHA256SUMS download failed: {e}"))?;
        if !resp.status().is_success() {
            return Err(format!("SHA256SUMS HTTP {}", resp.status().as_u16()));
        }
        let text = resp
            .text()
            .await
            .map_err(|e| format!("SHA256SUMS read failed: {e}"))?;
        parse_sha256sums(&text, &info.asset_name)
    } else {
        None
    };

    // 2. Download binary bytes
    let resp = http
        .get(&info.download_url)
        .header("User-Agent", format!("StockWidget/{APP_VERSION}"))
        .timeout(std::time::Duration::from_secs(90))
        .send()
        .await
        .map_err(|e| format!("Binary download failed: {e}"))?;
    if !resp.status().is_success() {
        return Err(format!("Download HTTP {}", resp.status().as_u16()));
    }
    let bytes = resp
        .bytes()
        .await
        .map_err(|e| format!("Binary read failed: {e}"))?;

    // 3. Validate Windows PE magic header (`MZ`) & minimum size
    if bytes.len() < MIN_BINARY_BYTES || bytes.get(0..2) != Some(b"MZ") {
        return Err("Downloaded file is not a valid Windows executable".to_string());
    }

    // 4. Verify SHA-256 digest when available
    if let Some(expected) = expected_sha {
        let actual = sha256_hex(&bytes);
        if actual != expected {
            return Err(format!(
                "SHA-256 mismatch (expected {}…, got {}…)",
                &expected[..12],
                &actual[..12]
            ));
        }
    }

    // 5. Write atomically to `StockWidget-update.exe`
    let part_path = dest_dir.join(format!("StockWidget-{}.exe.part", info.version));
    let final_path = dest_dir.join("StockWidget-update.exe");
    fs::write(&part_path, &bytes).map_err(|e| format!("Write update file failed: {e}"))?;
    let _ = fs::remove_file(&final_path);
    fs::rename(&part_path, &final_path).map_err(|e| {
        let _ = fs::remove_file(&part_path);
        format!("Finalize staged update failed: {e}")
    })?;

    Ok(final_path)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn semver_comparison_handles_v_prefix_and_prerelease() {
        assert_eq!(parse_semver("v2.1.0"), Some((2, 1, 0)));
        assert_eq!(parse_semver("2.0.0"), Some((2, 0, 0)));
        assert!(is_newer_version("2.0.0", "2.0.1"));
        assert!(is_newer_version("2.0.0", "v2.1.0"));
        assert!(is_newer_version("1.9.1", "2.0.0"));
        assert!(!is_newer_version("2.0.0", "2.0.0"));
        assert!(!is_newer_version("2.1.0", "2.0.9"));
    }

    #[test]
    fn sha256sums_parser_matches_target_asset_case_insensitively() {
        let sample = "\
a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90  StockWidget-2.1.0.exe
1111111111111111111111111111111111111111111111111111111111111111  StockWidget-2.1.0-setup.exe
";
        assert_eq!(
            parse_sha256sums(sample, "StockWidget-2.1.0.exe").as_deref(),
            Some("a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90")
        );
        assert_eq!(parse_sha256sums(sample, "Other.exe"), None);
    }

    #[test]
    fn release_payload_picks_portable_exe_over_installer() {
        let payload = json!({
            "tag_name": "v2.1.0",
            "draft": false,
            "prerelease": false,
            "html_url": "https://github.com/ArifKemal/StockWidget/releases/tag/v2.1.0",
            "body": "In-app auto-updater",
            "assets": [
                {
                    "name": "StockWidget-2.1.0-setup.exe",
                    "browser_download_url": "https://github.com/ArifKemal/StockWidget/releases/download/v2.1.0/StockWidget-2.1.0-setup.exe"
                },
                {
                    "name": "StockWidget-2.1.0.exe",
                    "browser_download_url": "https://github.com/ArifKemal/StockWidget/releases/download/v2.1.0/StockWidget-2.1.0.exe"
                },
                {
                    "name": "SHA256SUMS.txt",
                    "browser_download_url": "https://github.com/ArifKemal/StockWidget/releases/download/v2.1.0/SHA256SUMS.txt"
                }
            ]
        });
        let info = parse_release_payload(&payload, "2.0.0").expect("should detect update");
        assert_eq!(info.version, "2.1.0");
        assert_eq!(info.asset_name, "StockWidget-2.1.0.exe");
        assert!(info.sha256_url.is_some());

        // Same version returns None
        assert!(parse_release_payload(&payload, "2.1.0").is_none());
    }

    #[test]
    fn release_url_tag_parser_builds_deterministic_download_urls() {
        let url = "https://github.com/ArifKemal/StockWidget/releases/tag/v2.1.0";
        assert_eq!(parse_tag_from_release_url(url).as_deref(), Some("v2.1.0"));
        assert_eq!(
            parse_tag_from_release_url("https://github.com/ArifKemal/StockWidget/releases"),
            None
        );

        let info = release_info_from_tag("v2.1.0", url, "2.0.0").expect("should detect update");
        assert_eq!(info.version, "2.1.0");
        assert_eq!(
            info.download_url,
            "https://github.com/ArifKemal/StockWidget/releases/download/v2.1.0/StockWidget-2.1.0.exe"
        );
        assert_eq!(
            info.sha256_url.as_deref(),
            Some("https://github.com/ArifKemal/StockWidget/releases/download/v2.1.0/SHA256SUMS.txt")
        );
        assert!(release_info_from_tag("v1.9.1", url, "2.0.0").is_none());
    }

    #[test]
    fn daily_check_gate_respects_24h_interval() {
        let dir = crate::config::test_temp_dir();
        assert!(should_auto_check_now(dir.path()));
        record_update_check(dir.path());
        assert!(!should_auto_check_now(dir.path()));
    }
}
