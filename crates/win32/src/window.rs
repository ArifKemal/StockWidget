//! Native Win32 window styling, geometry, DPI, monitor bounds, drag, and visibility helpers.

use std::ffi::c_void;
use std::mem::size_of;
use std::sync::OnceLock;

use raw_window_handle::{HasWindowHandle, RawWindowHandle};
use windows::core::PCWSTR;
use windows::Win32::Foundation::{COLORREF, HWND, LPARAM, RECT, WPARAM};
use windows::Win32::Graphics::Dwm::{
    DwmExtendFrameIntoClientArea, DwmSetWindowAttribute, DWMWA_BORDER_COLOR,
    DWMWA_USE_IMMERSIVE_DARK_MODE, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_DONOTROUND,
};
use windows::Win32::Graphics::Gdi::{
    GetDC, GetDeviceCaps, GetMonitorInfoW, MonitorFromWindow, ReleaseDC, LOGPIXELSX, MONITORINFO,
    MONITOR_DEFAULTTONEAREST,
};
use windows::Win32::System::LibraryLoader::{GetModuleHandleW, GetProcAddress};
use windows::Win32::UI::Controls::MARGINS;
use windows::Win32::UI::Input::KeyboardAndMouse::ReleaseCapture;
use windows::Win32::UI::WindowsAndMessaging::{
    BringWindowToTop, FindWindowW, GetWindowLongPtrW, GetWindowRect, IsIconic, IsWindowVisible,
    PostMessageW, SetForegroundWindow, SetLayeredWindowAttributes, SetWindowLongPtrW, SetWindowPos,
    ShowWindow, GWL_EXSTYLE, GWL_STYLE, HTCAPTION, HWND_NOTOPMOST, HWND_TOPMOST, LWA_ALPHA,
    SWP_FRAMECHANGED, SWP_NOACTIVATE, SWP_NOMOVE, SWP_NOSIZE, SWP_NOZORDER, SW_HIDE, SW_RESTORE,
    SW_SHOW, WM_NCLBUTTONDOWN, WS_CAPTION, WS_EX_APPWINDOW, WS_EX_LAYERED,
    WS_EX_NOREDIRECTIONBITMAP, WS_EX_TOOLWINDOW, WS_MAXIMIZEBOX, WS_MINIMIZEBOX, WS_SYSMENU,
    WS_THICKFRAME,
};

/// Thread-safe, copyable wrapper around a native Win32 `HWND`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Default)]
pub struct NativeHwnd(pub isize);

impl NativeHwnd {
    /// Wraps a raw `HWND` integer value.
    #[inline]
    pub const fn new(raw: isize) -> Self {
        Self(raw)
    }

    /// Returns the underlying raw `HWND` integer value.
    #[inline]
    pub const fn as_raw(self) -> isize {
        self.0
    }

    /// Returns `true` when the handle value is non-null.
    #[inline]
    pub const fn is_valid(self) -> bool {
        self.0 != 0
    }

    /// Extracts a `NativeHwnd` from any `raw_window_handle::HasWindowHandle` implementor.
    pub fn from_window_handle(handle: &impl HasWindowHandle) -> Option<Self> {
        let wh = handle.window_handle().ok()?;
        match wh.as_raw() {
            RawWindowHandle::Win32(win32) => Some(Self(win32.hwnd.get())),
            _ => None,
        }
    }

    /// Finds a top-level window by its exact title via `FindWindowW`.
    pub fn find_by_title(title: &str) -> Option<Self> {
        if title.is_empty() {
            return None;
        }
        let wide = to_wide_null(title);
        // SAFETY: `wide` is a valid null-terminated UTF-16 string living for the call.
        let hwnd = unsafe { FindWindowW(PCWSTR::null(), PCWSTR(wide.as_ptr())) }.ok()?;
        let native = Self::from_hwnd(hwnd);
        native.is_valid().then_some(native)
    }

    #[inline]
    pub(crate) fn as_hwnd(self) -> HWND {
        HWND(self.0 as *mut c_void)
    }

    #[inline]
    pub(crate) fn from_hwnd(hwnd: HWND) -> Self {
        Self(hwnd.0 as isize)
    }
}

/// Screen-space rectangle in physical pixels.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct WinRect {
    pub x: i32,
    pub y: i32,
    pub width: i32,
    pub height: i32,
}

impl WinRect {
    /// Returns the exclusive right edge coordinate (`x + width`).
    #[inline]
    pub const fn right(self) -> i32 {
        self.x + self.width
    }

    /// Returns the exclusive bottom edge coordinate (`y + height`).
    #[inline]
    pub const fn bottom(self) -> i32 {
        self.y + self.height
    }

    #[inline]
    fn from_rect(r: RECT) -> Self {
        Self {
            x: r.left,
            y: r.top,
            width: r.right - r.left,
            height: r.bottom - r.top,
        }
    }
}

/// Applies native borderless widget styling, DWM rounded corners, dark mode, shadow,
/// taskbar visibility, and Z-order to `hwnd`.
pub fn apply_widget_style(hwnd: NativeHwnd, always_on_top: bool, hide_from_taskbar: bool) {
    if !hwnd.is_valid() {
        return;
    }
    let h = hwnd.as_hwnd();

    // Disable OS outer corner rounding & border stroke so GPU-drawn transparent
    // rounded cards float cleanly with zero white/gray rectangular backdrop.
    let corner_pref: i32 = DWMWCP_DONOTROUND.0;
    // SAFETY: `h` is a non-null HWND and pointer/size match an `i32` attribute value.
    unsafe {
        let _ = DwmSetWindowAttribute(
            h,
            DWMWA_WINDOW_CORNER_PREFERENCE,
            (&corner_pref as *const i32).cast::<c_void>(),
            size_of::<i32>() as u32,
        );
    }

    // DWMWA_COLOR_NONE (0xFFFFFFFE) hides the Windows 11 1px outer frame border.
    let no_border: u32 = 0xFFFF_FFFE;
    // SAFETY: `h` is a non-null HWND and pointer/size match a `u32` COLORREF attribute.
    unsafe {
        let _ = DwmSetWindowAttribute(
            h,
            DWMWA_BORDER_COLOR,
            (&no_border as *const u32).cast::<c_void>(),
            size_of::<u32>() as u32,
        );
    }

    // Immersive dark mode for DWM frame/shadow harmony.
    let dark_mode: i32 = 1;
    // SAFETY: `h` is a non-null HWND and pointer/size match a BOOL (`i32`) attribute value.
    unsafe {
        let _ = DwmSetWindowAttribute(
            h,
            DWMWA_USE_IMMERSIVE_DARK_MODE,
            (&dark_mode as *const i32).cast::<c_void>(),
            size_of::<i32>() as u32,
        );
    }

    // Strip standard window caption/frame chrome while keeping smooth DWM shadow.
    // SAFETY: Valid HWND calls with standard style indices.
    unsafe {
        let style = GetWindowLongPtrW(h, GWL_STYLE);
        let new_style = compute_widget_style(style);
        if new_style != style {
            SetWindowLongPtrW(h, GWL_STYLE, new_style);
        }

        let ex_style = GetWindowLongPtrW(h, GWL_EXSTYLE);
        let new_ex_style = compute_widget_ex_style(ex_style, hide_from_taskbar);
        if new_ex_style != ex_style {
            SetWindowLongPtrW(h, GWL_EXSTYLE, new_ex_style);
        }

        // Extend glass across the entire client area (-1) so transparent GPU pixels
        // composite cleanly against the desktop instead of showing an opaque white surface.
        let margins = MARGINS {
            cxLeftWidth: -1,
            cxRightWidth: -1,
            cyTopHeight: -1,
            cyBottomHeight: -1,
        };
        let _ = DwmExtendFrameIntoClientArea(h, &margins);

        let insert_after = if always_on_top {
            HWND_TOPMOST
        } else {
            HWND_NOTOPMOST
        };
        let _ = SetWindowPos(
            h,
            Some(insert_after),
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        );
    }
}

/// Toggles whether `hwnd` stays above normal non-topmost windows.
pub fn set_always_on_top(hwnd: NativeHwnd, enabled: bool) {
    if !hwnd.is_valid() {
        return;
    }
    let insert_after = if enabled {
        HWND_TOPMOST
    } else {
        HWND_NOTOPMOST
    };
    // SAFETY: Valid HWND and standard topmost flags.
    unsafe {
        let _ = SetWindowPos(
            hwnd.as_hwnd(),
            Some(insert_after),
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
        );
    }
}

/// Moves and resizes `hwnd` in physical screen coordinates without stealing focus or Z-order.
pub fn set_window_bounds(hwnd: NativeHwnd, x: i32, y: i32, w: i32, h: i32) {
    if !hwnd.is_valid() {
        return;
    }
    // SAFETY: Valid HWND and positive clamped dimensions.
    unsafe {
        let _ = SetWindowPos(
            hwnd.as_hwnd(),
            None,
            x,
            y,
            w.max(1),
            h.max(1),
            SWP_NOZORDER | SWP_NOACTIVATE,
        );
    }
}

/// Queries `hwnd`'s bounding rectangle in physical screen coordinates.
pub fn get_window_rect(hwnd: NativeHwnd) -> Option<WinRect> {
    if !hwnd.is_valid() {
        return None;
    }
    let mut rect = RECT::default();
    // SAFETY: `rect` is valid writable storage for `GetWindowRect`.
    unsafe { GetWindowRect(hwnd.as_hwnd(), &mut rect) }.ok()?;
    Some(WinRect::from_rect(rect))
}

/// Returns the DPI scale factor for `hwnd` (`1.0` at 96 DPI, `1.25` at 120 DPI, etc.).
///
/// Uses `user32!GetDpiForWindow` dynamically when available (Windows 10 1607+), falling back
/// to the primary display DC's `LOGPIXELSX`.
pub fn get_dpi_scale(hwnd: NativeHwnd) -> f32 {
    type GetDpiForWindowFn = unsafe extern "system" fn(HWND) -> u32;

    static FN_PTR: OnceLock<Option<GetDpiForWindowFn>> = OnceLock::new();
    let get_dpi_fn = *FN_PTR.get_or_init(|| {
        let user32 = to_wide_null("user32.dll");
        // SAFETY: Querying already-loaded system DLL `user32.dll` for `GetDpiForWindow`.
        unsafe {
            let module = GetModuleHandleW(PCWSTR(user32.as_ptr())).ok()?;
            let proc = GetProcAddress(module, windows::core::s!("GetDpiForWindow"))?;
            Some(std::mem::transmute::<
                unsafe extern "system" fn() -> isize,
                GetDpiForWindowFn,
            >(proc))
        }
    });

    if hwnd.is_valid() {
        if let Some(f) = get_dpi_fn {
            // SAFETY: Function signature matches Win32 `UINT GetDpiForWindow(HWND)`.
            let dpi = unsafe { f(hwnd.as_hwnd()) };
            if dpi > 0 {
                return dpi_to_scale(dpi);
            }
        }
    }

    // Fallback to system DC horizontal DPI.
    // SAFETY: Paired GetDC(None) and ReleaseDC(None, hdc).
    unsafe {
        let hdc = GetDC(None);
        if !hdc.is_invalid() {
            let dpi = GetDeviceCaps(Some(hdc), LOGPIXELSX);
            let _ = ReleaseDC(None, hdc);
            if dpi > 0 {
                return dpi_to_scale(dpi as u32);
            }
        }
    }

    1.0
}

/// Returns the work area (`rcWork`, excluding taskbar/appbars) of the monitor containing `hwnd`.
pub fn get_monitor_work_area(hwnd: NativeHwnd) -> Option<WinRect> {
    if !hwnd.is_valid() {
        return None;
    }
    // SAFETY: `MONITORINFO.cbSize` is initialized before calling `GetMonitorInfoW`.
    unsafe {
        let monitor = MonitorFromWindow(hwnd.as_hwnd(), MONITOR_DEFAULTTONEAREST);
        if monitor.is_invalid() {
            return None;
        }
        let mut info = MONITORINFO {
            cbSize: size_of::<MONITORINFO>() as u32,
            ..Default::default()
        };
        if GetMonitorInfoW(monitor, &mut info).as_bool() {
            Some(WinRect::from_rect(info.rcWork))
        } else {
            None
        }
    }
}

/// Starts a native OS window drag gesture from the current cursor position.
pub fn begin_window_drag(hwnd: NativeHwnd) {
    if !hwnd.is_valid() {
        return;
    }
    // SAFETY: Standard Win32 drag initiation sequence (`ReleaseCapture` + `WM_NCLBUTTONDOWN`).
    unsafe {
        let _ = ReleaseCapture();
        let _ = PostMessageW(
            Some(hwnd.as_hwnd()),
            WM_NCLBUTTONDOWN,
            WPARAM(HTCAPTION as usize),
            LPARAM(0),
        );
    }
}

/// Shows or hides `hwnd`.
pub fn show_window(hwnd: NativeHwnd, visible: bool) {
    if !hwnd.is_valid() {
        return;
    }
    // SAFETY: Valid HWND and standard `SW_*` command.
    unsafe {
        let _ = ShowWindow(hwnd.as_hwnd(), if visible { SW_SHOW } else { SW_HIDE });
    }
}

/// Returns `true` if `hwnd` currently has the `WS_VISIBLE` style.
pub fn is_window_visible(hwnd: NativeHwnd) -> bool {
    if !hwnd.is_valid() {
        return false;
    }
    // SAFETY: Valid HWND query.
    unsafe { IsWindowVisible(hwnd.as_hwnd()).as_bool() }
}

/// Restores (if minimized), shows, and attempts to bring `hwnd` to the foreground.
pub fn bring_to_front(hwnd: NativeHwnd) {
    if !hwnd.is_valid() {
        return;
    }
    let h = hwnd.as_hwnd();
    // SAFETY: Standard Win32 show/restore/foreground sequence.
    unsafe {
        if IsIconic(h).as_bool() {
            let _ = ShowWindow(h, SW_RESTORE);
        } else {
            let _ = ShowWindow(h, SW_SHOW);
        }
        let _ = BringWindowToTop(h);
        let _ = SetForegroundWindow(h);
    }
}

/// Adjusts window opacity in the range `0.0..=1.0` using `WS_EX_LAYERED` + `SetLayeredWindowAttributes`.
///
/// Values outside `0.0..=1.0` are clamped; `NaN` is treated as fully opaque (`1.0`).
pub fn set_window_opacity(hwnd: NativeHwnd, alpha_0_to_1: f32) {
    if !hwnd.is_valid() {
        return;
    }
    let alpha = alpha_to_byte(alpha_0_to_1);
    let h = hwnd.as_hwnd();

    // SAFETY: Standard layered window attribute update.
    unsafe {
        let ex_style = GetWindowLongPtrW(h, GWL_EXSTYLE);
        // DirectComposition (WS_EX_NOREDIRECTIONBITMAP) windows break per-pixel alpha
        // and render opaque white around transparent areas if WS_EX_LAYERED is applied.
        // Those windows handle opacity via GPU alpha blending instead.
        if (ex_style & (WS_EX_NOREDIRECTIONBITMAP.0 as isize)) != 0 {
            return;
        }
        let layered_flag = WS_EX_LAYERED.0 as isize;
        if alpha == 255 {
            if (ex_style & layered_flag) != 0 {
                let _ = SetLayeredWindowAttributes(h, COLORREF(0), 255, LWA_ALPHA);
                SetWindowLongPtrW(h, GWL_EXSTYLE, ex_style & !layered_flag);
            }
        } else {
            if (ex_style & layered_flag) == 0 {
                SetWindowLongPtrW(h, GWL_EXSTYLE, ex_style | layered_flag);
            }
            let _ = SetLayeredWindowAttributes(h, COLORREF(0), alpha, LWA_ALPHA);
        }
    }
}

#[inline]
pub(crate) fn to_wide_null(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(std::iter::once(0)).collect()
}

#[inline]
pub(crate) fn alpha_to_byte(alpha_0_to_1: f32) -> u8 {
    if alpha_0_to_1.is_nan() {
        return 255;
    }
    (alpha_0_to_1.clamp(0.0, 1.0) * 255.0).round() as u8
}

#[inline]
pub(crate) fn dpi_to_scale(dpi: u32) -> f32 {
    if dpi == 0 {
        1.0
    } else {
        dpi as f32 / 96.0
    }
}

#[inline]
pub(crate) fn compute_widget_style(current: isize) -> isize {
    let strip = (WS_CAPTION.0
        | WS_THICKFRAME.0
        | WS_MINIMIZEBOX.0
        | WS_MAXIMIZEBOX.0
        | WS_SYSMENU.0) as isize;
    current & !strip
}

#[inline]
pub(crate) fn compute_widget_ex_style(current: isize, hide_from_taskbar: bool) -> isize {
    let tool = WS_EX_TOOLWINDOW.0 as isize;
    let app = WS_EX_APPWINDOW.0 as isize;
    if hide_from_taskbar {
        (current | tool) & !app
    } else {
        (current & !tool) | app
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn native_hwnd_basics() {
        let null_h = NativeHwnd::default();
        assert!(!null_h.is_valid());
        assert_eq!(null_h.as_raw(), 0);

        let h = NativeHwnd::new(0x1234);
        assert!(h.is_valid());
        assert_eq!(h.as_raw(), 0x1234);
        assert_eq!(NativeHwnd::from_hwnd(h.as_hwnd()), h);
    }

    #[test]
    fn invalid_hwnd_operations_are_safe_noops() {
        let invalid = NativeHwnd::default();
        apply_widget_style(invalid, true, true);
        set_always_on_top(invalid, true);
        set_window_bounds(invalid, 10, 20, 300, 400);
        assert!(get_window_rect(invalid).is_none());
        assert!(get_monitor_work_area(invalid).is_none());
        begin_window_drag(invalid);
        show_window(invalid, false);
        assert!(!is_window_visible(invalid));
        bring_to_front(invalid);
        set_window_opacity(invalid, 0.5);
        assert!(NativeHwnd::find_by_title("").is_none());
        assert!(get_dpi_scale(invalid) > 0.0);
    }

    #[test]
    fn win_rect_edges() {
        let r = WinRect {
            x: 100,
            y: 50,
            width: 320,
            height: 480,
        };
        assert_eq!(r.right(), 420);
        assert_eq!(r.bottom(), 530);
    }

    #[test]
    fn alpha_clamping_and_nan() {
        assert_eq!(alpha_to_byte(0.0), 0);
        assert_eq!(alpha_to_byte(1.0), 255);
        assert_eq!(alpha_to_byte(0.5), 128);
        assert_eq!(alpha_to_byte(-2.0), 0);
        assert_eq!(alpha_to_byte(3.5), 255);
        assert_eq!(alpha_to_byte(f32::NAN), 255);
    }

    #[test]
    fn dpi_scale_conversion() {
        assert_eq!(dpi_to_scale(0), 1.0);
        assert!((dpi_to_scale(96) - 1.0).abs() < f32::EPSILON);
        assert!((dpi_to_scale(120) - 1.25).abs() < f32::EPSILON);
        assert!((dpi_to_scale(144) - 1.5).abs() < f32::EPSILON);
        assert!((dpi_to_scale(192) - 2.0).abs() < f32::EPSILON);
    }

    #[test]
    fn style_bit_transformations() {
        let base = (WS_CAPTION.0 | WS_THICKFRAME.0 | WS_SYSMENU.0 | WS_MINIMIZEBOX.0) as isize;
        assert_eq!(compute_widget_style(base), 0);

        let ex_app = WS_EX_APPWINDOW.0 as isize;
        let hidden = compute_widget_ex_style(ex_app, true);
        assert_ne!(hidden & (WS_EX_TOOLWINDOW.0 as isize), 0);
        assert_eq!(hidden & (WS_EX_APPWINDOW.0 as isize), 0);

        let shown = compute_widget_ex_style(hidden, false);
        assert_eq!(shown & (WS_EX_TOOLWINDOW.0 as isize), 0);
        assert_ne!(shown & (WS_EX_APPWINDOW.0 as isize), 0);
    }

    #[test]
    fn wide_null_encoding() {
        let wide = to_wide_null("StockWidget");
        assert_eq!(wide.last(), Some(&0));
        assert_eq!(wide.len(), "StockWidget".len() + 1);
    }
}
