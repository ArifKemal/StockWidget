//! Native Win32 system utilities: URL launcher, HKCU Run autostart, and single-instance mutex.

use std::ffi::c_void;

use windows::core::{w, PCWSTR};
use windows::Win32::Foundation::{
    CloseHandle, GetLastError, ERROR_ALREADY_EXISTS, ERROR_FILE_NOT_FOUND, ERROR_SUCCESS, HANDLE,
};
use windows::Win32::System::Registry::{
    RegCloseKey, RegCreateKeyExW, RegDeleteValueW, RegOpenKeyExW, RegQueryValueExW, RegSetValueExW,
    HKEY, HKEY_CURRENT_USER, KEY_QUERY_VALUE, KEY_SET_VALUE, REG_EXPAND_SZ, REG_OPTION_NON_VOLATILE,
    REG_SZ, REG_VALUE_TYPE,
};
use windows::Win32::System::Threading::CreateMutexW;
use windows::Win32::UI::Shell::ShellExecuteW;
use windows::Win32::UI::WindowsAndMessaging::SW_SHOWNORMAL;

use crate::window::to_wide_null;

const RUN_SUBKEY: PCWSTR = w!(r"Software\Microsoft\Windows\CurrentVersion\Run");

/// Default mutex name preventing duplicate StockWidget instances.
pub const DEFAULT_MUTEX_NAME: &str = r"Global\StockWidget_SingleInstance";

/// Opens an `http://`, `https://`, or `mailto:` URL using the system default handler.
pub fn open_url(url: &str) -> Result<(), String> {
    validate_url(url)?;
    let wide = to_wide_null(url);
    // SAFETY: `wide` is null-terminated and valid for the duration of `ShellExecuteW`.
    let result = unsafe {
        ShellExecuteW(
            None,
            w!("open"),
            PCWSTR(wide.as_ptr()),
            PCWSTR::null(),
            PCWSTR::null(),
            SW_SHOWNORMAL,
        )
    };
    let code = result.0 as isize;
    if code <= 32 {
        Err(format!("ShellExecuteW failed with code {code}"))
    } else {
        Ok(())
    }
}

/// Enables or disables Windows autostart under `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`.
pub fn set_autostart(app_name: &str, exe_path: &str, enabled: bool) -> Result<(), String> {
    if app_name.trim().is_empty() {
        return Err("Autostart app name must not be empty".to_string());
    }
    let name_w = to_wide_null(app_name);

    if enabled {
        if exe_path.trim().is_empty() {
            return Err("Executable path must not be empty when enabling autostart".to_string());
        }
        let value = format_autostart_value(exe_path);
        let value_w = to_wide_null(&value);
        let byte_len = value_w.len() * std::mem::size_of::<u16>();
        let byte_slice =
            // SAFETY: `value_w` is a contiguous `u16` buffer viewed as raw bytes for `RegSetValueExW`.
            unsafe { std::slice::from_raw_parts(value_w.as_ptr().cast::<u8>(), byte_len) };

        let mut hkey = HKEY::default();
        // SAFETY: Standard HKCU Run key creation/open with `KEY_SET_VALUE`.
        let open_status = unsafe {
            RegCreateKeyExW(
                HKEY_CURRENT_USER,
                RUN_SUBKEY,
                Some(0),
                PCWSTR::null(),
                REG_OPTION_NON_VOLATILE,
                KEY_SET_VALUE,
                None,
                &mut hkey,
                None,
            )
        };
        if open_status != ERROR_SUCCESS {
            return Err(format!("RegCreateKeyExW failed: {open_status:?}"));
        }

        // SAFETY: `hkey` is valid and `byte_slice` includes the trailing UTF-16 null terminator.
        let set_status = unsafe {
            RegSetValueExW(
                hkey,
                PCWSTR(name_w.as_ptr()),
                Some(0),
                REG_SZ,
                Some(byte_slice),
            )
        };
        unsafe {
            let _ = RegCloseKey(hkey);
        }
        if set_status != ERROR_SUCCESS {
            return Err(format!("RegSetValueExW failed: {set_status:?}"));
        }
        Ok(())
    } else {
        let mut hkey = HKEY::default();
        // SAFETY: Standard HKCU Run key open with `KEY_SET_VALUE`.
        let open_status =
            unsafe { RegOpenKeyExW(HKEY_CURRENT_USER, RUN_SUBKEY, Some(0), KEY_SET_VALUE, &mut hkey) };
        if open_status == ERROR_FILE_NOT_FOUND {
            return Ok(());
        }
        if open_status != ERROR_SUCCESS {
            return Err(format!("RegOpenKeyExW failed: {open_status:?}"));
        }

        // SAFETY: `hkey` is valid and `name_w` is null-terminated.
        let del_status = unsafe { RegDeleteValueW(hkey, PCWSTR(name_w.as_ptr())) };
        unsafe {
            let _ = RegCloseKey(hkey);
        }
        if del_status == ERROR_SUCCESS || del_status == ERROR_FILE_NOT_FOUND {
            Ok(())
        } else {
            Err(format!("RegDeleteValueW failed: {del_status:?}"))
        }
    }
}

/// Checks whether `app_name` is configured to autostart under `HKCU\...\Run`.
pub fn is_autostart_enabled(app_name: &str) -> bool {
    if app_name.trim().is_empty() {
        return false;
    }
    let name_w = to_wide_null(app_name);
    let mut hkey = HKEY::default();

    // SAFETY: Read-only HKCU Run key open.
    let open_status =
        unsafe { RegOpenKeyExW(HKEY_CURRENT_USER, RUN_SUBKEY, Some(0), KEY_QUERY_VALUE, &mut hkey) };
    if open_status != ERROR_SUCCESS {
        return false;
    }

    let mut value_type = REG_VALUE_TYPE::default();
    let mut size: u32 = 0;
    // SAFETY: First call queries required byte size and value type.
    let query_status = unsafe {
        RegQueryValueExW(
            hkey,
            PCWSTR(name_w.as_ptr()),
            None,
            Some(&mut value_type),
            None,
            Some(&mut size),
        )
    };
    unsafe {
        let _ = RegCloseKey(hkey);
    }

    query_status == ERROR_SUCCESS
        && (value_type == REG_SZ || value_type == REG_EXPAND_SZ)
        && size > std::mem::size_of::<u16>() as u32
}

/// OS mutex guard enforcing a single running application instance.
///
/// Releases the mutex handle automatically when dropped.
pub struct SingleInstanceGuard {
    handle: isize,
}

impl SingleInstanceGuard {
    /// Attempts to acquire the default `Global\StockWidget_SingleInstance` mutex.
    ///
    /// Returns `None` if another instance already holds the mutex or creation fails.
    pub fn acquire_default() -> Option<Self> {
        Self::acquire(DEFAULT_MUTEX_NAME)
    }

    /// Attempts to acquire a named Win32 mutex.
    ///
    /// Returns `None` if the mutex already exists (`ERROR_ALREADY_EXISTS`) or creation fails.
    pub fn acquire(name: &str) -> Option<Self> {
        if name.is_empty() {
            return None;
        }
        let wide = to_wide_null(name);
        // SAFETY: `wide` is null-terminated; handle is closed immediately on conflict or on Drop.
        unsafe {
            let handle = CreateMutexW(None, false, PCWSTR(wide.as_ptr())).ok()?;
            if handle.is_invalid() {
                return None;
            }
            if GetLastError() == ERROR_ALREADY_EXISTS {
                let _ = CloseHandle(handle);
                return None;
            }
            Some(Self {
                handle: handle.0 as isize,
            })
        }
    }
}

impl Drop for SingleInstanceGuard {
    fn drop(&mut self) {
        if self.handle != 0 {
            // SAFETY: Valid owned OS handle returned by `CreateMutexW`.
            unsafe {
                let _ = CloseHandle(HANDLE(self.handle as *mut c_void));
            }
            self.handle = 0;
        }
    }
}

pub(crate) fn validate_url(url: &str) -> Result<(), String> {
    let trimmed = url.trim();
    if trimmed.is_empty() {
        return Err("URL must not be empty".to_string());
    }
    if trimmed.contains('\0') {
        return Err("URL must not contain null bytes".to_string());
    }
    let lower = trimmed.to_ascii_lowercase();
    if lower.starts_with("https://") || lower.starts_with("http://") || lower.starts_with("mailto:")
    {
        Ok(())
    } else {
        Err(format!("Unsupported URL scheme in '{trimmed}'"))
    }
}

pub(crate) fn format_autostart_value(exe_path: &str) -> String {
    let trimmed = exe_path.trim();
    if trimmed.starts_with('"') && trimmed.ends_with('"') {
        trimmed.to_string()
    } else if trimmed.contains(' ') {
        format!("\"{trimmed}\"")
    } else {
        trimmed.to_string()
    }
}

/// Removes any leftover `*.exe.old` backup created by a previous in-app self-update.
pub fn cleanup_old_update_binary() {
    if let Ok(cur) = std::env::current_exe() {
        let old = old_backup_path(&cur);
        if old.exists() {
            let _ = std::fs::remove_file(old);
        }
    }
}

pub(crate) fn old_backup_path(exe_path: &std::path::Path) -> std::path::PathBuf {
    let mut os = exe_path.as_os_str().to_os_string();
    os.push(".old");
    std::path::PathBuf::from(os)
}

/// Atomically swaps the running Windows executable with `staged_exe` (with
/// automatic rollback on copy failure) and schedules a detached relaunch of the
/// updated binary after a ~1s delay so the single-instance mutex is released.
///
/// Caller should immediately exit the current process when this returns `Ok(())`.
pub fn apply_self_update_and_restart(staged_exe: &std::path::Path) -> Result<(), String> {
    use std::os::windows::process::CommandExt;

    if !staged_exe.is_file() {
        return Err("Staged update executable does not exist".to_string());
    }
    let current_exe = std::env::current_exe()
        .map_err(|e| format!("Cannot resolve current executable path: {e}"))?;
    let old_exe = old_backup_path(&current_exe);

    if old_exe.exists() {
        let _ = std::fs::remove_file(&old_exe);
    }

    // Windows allows renaming a running executable on the same volume.
    std::fs::rename(&current_exe, &old_exe).map_err(|e| {
        format!("Cannot move current executable (folder may be read-only): {e}")
    })?;

    if let Err(copy_err) = std::fs::copy(staged_exe, &current_exe) {
        // Automatic rollback so the installation is never left broken.
        let _ = std::fs::rename(&old_exe, &current_exe);
        return Err(format!("Failed to install updated executable: {copy_err}"));
    }
    let _ = std::fs::remove_file(staged_exe);

    // Launch a windowless delayed starter so this process can exit & drop the single-instance mutex.
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    const DETACHED_PROCESS: u32 = 0x0000_0008;
    let exe_str = current_exe.to_string_lossy().replace('"', "");
    let script = format!("ping -n 2 127.0.0.1 >nul & start \"\" \"{exe_str}\"");
    std::process::Command::new("cmd.exe")
        .args(["/C", &script])
        .creation_flags(CREATE_NO_WINDOW | DETACHED_PROCESS)
        .spawn()
        .map_err(|e| format!("Updated binary installed, but relaunch failed: {e}"))?;

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn url_validation_allows_http_https_mailto_and_rejects_others() {
        assert!(validate_url("https://finance.yahoo.com/quote/AAPL").is_ok());
        assert!(validate_url("http://example.com").is_ok());
        assert!(validate_url("mailto:test@example.com").is_ok());
        assert!(validate_url("  HTTPS://EXAMPLE.COM ").is_ok());

        assert!(validate_url("").is_err());
        assert!(validate_url("   ").is_err());
        assert!(validate_url("javascript:alert(1)").is_err());
        assert!(validate_url("cmd.exe /c whoami").is_err());
        assert!(validate_url("https://example.com/\0bad").is_err());
    }

    #[test]
    fn autostart_value_quotes_paths_with_spaces() {
        assert_eq!(
            format_autostart_value(r"C:\Apps\StockWidget.exe"),
            r"C:\Apps\StockWidget.exe"
        );
        assert_eq!(
            format_autostart_value(r"C:\Program Files\Stock Widget\StockWidget.exe"),
            r#""C:\Program Files\Stock Widget\StockWidget.exe""#
        );
        assert_eq!(
            format_autostart_value(r#""C:\Program Files\Stock Widget\StockWidget.exe""#),
            r#""C:\Program Files\Stock Widget\StockWidget.exe""#
        );
    }

    #[test]
    fn autostart_rejects_empty_inputs_without_touching_registry() {
        assert!(set_autostart("", r"C:\a.exe", true).is_err());
        assert!(set_autostart("StockWidget", "", true).is_err());
        assert!(!is_autostart_enabled(""));
    }

    #[test]
    fn single_instance_guard_blocks_duplicate_and_releases_on_drop() {
        let name = format!(
            r"Local\StockWidget_Test_{}_{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map(|d| d.as_nanos())
                .unwrap_or(0)
        );
        let first = SingleInstanceGuard::acquire(&name).expect("first acquire should succeed");
        assert!(
            SingleInstanceGuard::acquire(&name).is_none(),
            "second acquire while held must return None"
        );
        drop(first);
        let second = SingleInstanceGuard::acquire(&name)
            .expect("re-acquire after drop should succeed");
        drop(second);
    }

    #[test]
    fn single_instance_guard_rejects_empty_name() {
        assert!(SingleInstanceGuard::acquire("").is_none());
    }
}
