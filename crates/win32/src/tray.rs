//! Native Win32 system tray icon and context menu running on a dedicated hidden window thread.

use std::ffi::c_void;
use std::mem::size_of;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{mpsc, Arc};
use std::thread::{self, JoinHandle};

use windows::core::PCWSTR;
use windows::Win32::Foundation::{GetLastError, ERROR_CLASS_ALREADY_EXISTS, HWND, LPARAM, LRESULT, POINT, WPARAM};
use windows::Win32::Graphics::Gdi::{
    CreateBitmap, CreateDIBSection, DeleteObject, BITMAPINFO, BITMAPINFOHEADER, BI_RGB,
    DIB_RGB_COLORS, HBITMAP, HGDIOBJ,
};
use windows::Win32::System::LibraryLoader::GetModuleHandleW;
use windows::Win32::UI::Shell::{
    Shell_NotifyIconW, NIF_ICON, NIF_INFO, NIF_MESSAGE, NIF_TIP, NIIF_INFO, NIM_ADD, NIM_DELETE,
    NIM_MODIFY, NOTIFYICONDATAW,
};
use windows::Win32::UI::WindowsAndMessaging::{
    AppendMenuW, CreateIconIndirect, CreatePopupMenu, CreateWindowExW, DefWindowProcW,
    DestroyIcon, DestroyMenu, DestroyWindow, DispatchMessageW, GetCursorPos, GetMessageW,
    GetWindowLongPtrW, LoadIconW, PostMessageW, PostQuitMessage, RegisterClassW,
    RegisterWindowMessageW, SetForegroundWindow, SetWindowLongPtrW, TrackPopupMenu,
    TranslateMessage, GWLP_USERDATA, HICON, ICONINFO, IDI_APPLICATION, MF_CHECKED, MF_SEPARATOR,
    MF_STRING, MF_UNCHECKED, MSG, TPM_NONOTIFY, TPM_RETURNCMD, TPM_RIGHTBUTTON, WINDOW_EX_STYLE,
    WM_APP, WM_CANCELMODE, WM_CLOSE, WM_CONTEXTMENU, WM_DESTROY, WM_LBUTTONUP, WM_NULL,
    WM_RBUTTONUP, WNDCLASSW, WS_OVERLAPPED,
};

use crate::window::{to_wide_null, NativeHwnd};

const TRAY_ICON_ID: u32 = 1;
const WM_TRAY_CALLBACK: u32 = WM_APP + 1;

const IDM_TOGGLE_VISIBILITY: usize = 1001;
const IDM_REFRESH: usize = 1002;
const IDM_TOGGLE_TOPMOST: usize = 1003;
const IDM_QUIT: usize = 1004;

/// Events emitted by the native Win32 system tray icon and popup menu.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TrayEvent {
    ToggleVisibility,
    Refresh,
    ToggleAlwaysOnTop,
    Quit,
}

/// Localized labels for the native tray context menu.
#[derive(Debug, Clone)]
pub struct TrayLabels {
    pub show_hide: String,
    pub refresh: String,
    pub always_on_top: String,
    pub quit: String,
}

impl Default for TrayLabels {
    fn default() -> Self {
        Self {
            show_hide: "Show / Hide".to_string(),
            refresh: "Refresh Now".to_string(),
            always_on_top: "Always on Top".to_string(),
            quit: "Quit".to_string(),
        }
    }
}

struct TrayState {
    hwnd: HWND,
    hicon: HICON,
    owns_icon: bool,
    taskbar_created_msg: u32,
    tooltip: String,
    labels: TrayLabels,
    always_on_top: Arc<AtomicBool>,
    on_event: Box<dyn Fn(TrayEvent) + Send + 'static>,
}

/// Active native system tray icon backed by a dedicated hidden message window thread.
///
/// Automatically removes the tray icon (`NIM_DELETE`), destroys the message window, and
/// joins the worker thread on drop.
pub struct SystemTray {
    thread: Option<JoinHandle<()>>,
    hwnd: NativeHwnd,
    always_on_top: Arc<AtomicBool>,
}

impl SystemTray {
    /// Creates a system tray icon with default English menu labels and the given tooltip.
    pub fn new<F>(tooltip: &str, on_event: F) -> Result<Self, String>
    where
        F: Fn(TrayEvent) + Send + 'static,
    {
        Self::with_labels(tooltip, TrayLabels::default(), true, on_event)
    }

    /// Creates a system tray icon with custom menu labels and initial always-on-top checkmark.
    pub fn with_labels<F>(
        tooltip: &str,
        labels: TrayLabels,
        always_on_top: bool,
        on_event: F,
    ) -> Result<Self, String>
    where
        F: Fn(TrayEvent) + Send + 'static,
    {
        let tooltip_owned = tooltip.to_string();
        let topmost_flag = Arc::new(AtomicBool::new(always_on_top));
        let topmost_thread = Arc::clone(&topmost_flag);
        let (ready_tx, ready_rx) = mpsc::sync_channel::<Result<NativeHwnd, String>>(1);

        let handle = thread::Builder::new()
            .name("stockwidget-tray".to_string())
            .spawn(move || {
                run_tray_thread(tooltip_owned, labels, topmost_thread, Box::new(on_event), ready_tx);
            })
            .map_err(|err| format!("Failed to spawn tray thread: {err}"))?;

        match ready_rx.recv() {
            Ok(Ok(hwnd)) => Ok(Self {
                thread: Some(handle),
                hwnd,
                always_on_top: topmost_flag,
            }),
            Ok(Err(err)) => {
                let _ = handle.join();
                Err(err)
            }
            Err(_) => {
                let _ = handle.join();
                Err("Tray thread terminated before reporting readiness".to_string())
            }
        }
    }

    /// Updates the checkmark state shown for the "Always on Top" context menu item.
    #[inline]
    pub fn set_always_on_top(&self, enabled: bool) {
        self.always_on_top.store(enabled, Ordering::Relaxed);
    }

    /// Shows a native Windows notification balloon/toast attached to the tray icon.
    pub fn show_notification(&self, title: &str, body: &str) {
        if !self.hwnd.is_valid() {
            return;
        }
        let mut nid = NOTIFYICONDATAW {
            cbSize: size_of::<NOTIFYICONDATAW>() as u32,
            hWnd: self.hwnd.as_hwnd(),
            uID: TRAY_ICON_ID,
            uFlags: NIF_INFO,
            dwInfoFlags: NIIF_INFO,
            ..Default::default()
        };
        write_wide_buf(&mut nid.szInfoTitle, title);
        write_wide_buf(&mut nid.szInfo, body);
        // SAFETY: `nid` is fully initialized with `cbSize` and valid tray `hWnd`/`uID`.
        unsafe {
            let _ = Shell_NotifyIconW(NIM_MODIFY, &nid);
        }
    }
}

impl Drop for SystemTray {
    fn drop(&mut self) {
        if let Some(handle) = self.thread.take() {
            if self.hwnd.is_valid() {
                let h = self.hwnd.as_hwnd();
                // SAFETY: Cancel any open context menu before closing so `TrackPopupMenu` unwinds.
                unsafe {
                    let _ = PostMessageW(Some(h), WM_CANCELMODE, WPARAM(0), LPARAM(0));
                    let _ = PostMessageW(Some(h), WM_CLOSE, WPARAM(0), LPARAM(0));
                }
            }
            let _ = handle.join();
        }
    }
}

fn run_tray_thread(
    tooltip: String,
    labels: TrayLabels,
    always_on_top: Arc<AtomicBool>,
    on_event: Box<dyn Fn(TrayEvent) + Send + 'static>,
    ready_tx: mpsc::SyncSender<Result<NativeHwnd, String>>,
) {
    let class_name = to_wide_null("StockWidget_TrayWindow");
    let window_title = to_wide_null("StockWidgetTray");
    let taskbar_msg_name = to_wide_null("TaskbarCreated");

    // SAFETY: Standard module handle lookup and window class registration.
    let hmodule = match unsafe { GetModuleHandleW(PCWSTR::null()) } {
        Ok(m) => m,
        Err(err) => {
            let _ = ready_tx.send(Err(format!("GetModuleHandleW failed: {err}")));
            return;
        }
    };

    let wnd_class = WNDCLASSW {
        lpfnWndProc: Some(tray_wnd_proc),
        hInstance: hmodule.into(),
        lpszClassName: PCWSTR(class_name.as_ptr()),
        ..Default::default()
    };

    // SAFETY: `class_name` remains alive for the duration of registration.
    let atom = unsafe { RegisterClassW(&wnd_class) };
    if atom == 0 {
        let last_err = unsafe { GetLastError() };
        if last_err != ERROR_CLASS_ALREADY_EXISTS {
            let _ = ready_tx.send(Err(format!("RegisterClassW failed: {last_err:?}")));
            return;
        }
    }

    // Use a hidden top-level window (not HWND_MESSAGE) so we receive `TaskbarCreated`.
    // SAFETY: Valid class name and module instance.
    let hwnd = match unsafe {
        CreateWindowExW(
            WINDOW_EX_STYLE(0),
            PCWSTR(class_name.as_ptr()),
            PCWSTR(window_title.as_ptr()),
            WS_OVERLAPPED,
            0,
            0,
            0,
            0,
            None,
            None,
            Some(hmodule.into()),
            None,
        )
    } {
        Ok(h) => h,
        Err(err) => {
            let _ = ready_tx.send(Err(format!("CreateWindowExW failed: {err}")));
            return;
        }
    };

    // SAFETY: Null-terminated UTF-16 message name.
    let taskbar_created_msg = unsafe { RegisterWindowMessageW(PCWSTR(taskbar_msg_name.as_ptr())) };

    let (hicon, owns_icon) = match create_chart_icon() {
        Some(icon) => (icon, true),
        None => {
            // SAFETY: Standard system fallback icon; must not be destroyed.
            let fallback = unsafe { LoadIconW(None, IDI_APPLICATION) }.unwrap_or_default();
            (fallback, false)
        }
    };

    let state = Box::new(TrayState {
        hwnd,
        hicon,
        owns_icon,
        taskbar_created_msg,
        tooltip,
        labels,
        always_on_top,
        on_event,
    });
    let state_ptr = Box::into_raw(state);

    // SAFETY: `state_ptr` stays valid until reclaimed after the message loop finishes.
    unsafe {
        SetWindowLongPtrW(hwnd, GWLP_USERDATA, state_ptr as isize);
        let state_ref = &*state_ptr;
        add_tray_icon(state_ref);
    }

    let _ = ready_tx.send(Ok(NativeHwnd::from_hwnd(hwnd)));

    let mut msg = MSG::default();
    loop {
        // SAFETY: Valid writable `MSG` buffer on the window's owning thread.
        let ret = unsafe { GetMessageW(&mut msg, None, 0, 0) };
        if ret.0 <= 0 {
            break;
        }
        // SAFETY: Standard message dispatch for the hidden tray window.
        unsafe {
            let _ = TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
    }

    // SAFETY: Reclaim `state_ptr` once no more window callbacks will touch it.
    unsafe {
        let state_ref = &*state_ptr;
        remove_tray_icon(state_ref.hwnd);
        SetWindowLongPtrW(hwnd, GWLP_USERDATA, 0);
        let _ = DestroyWindow(hwnd);
        let state_box = Box::from_raw(state_ptr);
        if state_box.owns_icon && !state_box.hicon.is_invalid() {
            let _ = DestroyIcon(state_box.hicon);
        }
    }
}

unsafe fn add_tray_icon(state: &TrayState) {
    let mut nid = NOTIFYICONDATAW {
        cbSize: size_of::<NOTIFYICONDATAW>() as u32,
        hWnd: state.hwnd,
        uID: TRAY_ICON_ID,
        uFlags: NIF_MESSAGE | NIF_ICON | NIF_TIP,
        uCallbackMessage: WM_TRAY_CALLBACK,
        hIcon: state.hicon,
        ..Default::default()
    };
    write_wide_buf(&mut nid.szTip, &state.tooltip);
    let _ = Shell_NotifyIconW(NIM_ADD, &nid);
}

unsafe fn remove_tray_icon(hwnd: HWND) {
    let nid = NOTIFYICONDATAW {
        cbSize: size_of::<NOTIFYICONDATAW>() as u32,
        hWnd: hwnd,
        uID: TRAY_ICON_ID,
        ..Default::default()
    };
    let _ = Shell_NotifyIconW(NIM_DELETE, &nid);
}

unsafe fn show_context_menu(state: &TrayState) {
    let Ok(hmenu) = CreatePopupMenu() else {
        return;
    };

    let show_w = to_wide_null(&state.labels.show_hide);
    let refresh_w = to_wide_null(&state.labels.refresh);
    let topmost_w = to_wide_null(&state.labels.always_on_top);
    let quit_w = to_wide_null(&state.labels.quit);

    let topmost_flags = if state.always_on_top.load(Ordering::Relaxed) {
        MF_STRING | MF_CHECKED
    } else {
        MF_STRING | MF_UNCHECKED
    };

    let _ = AppendMenuW(
        hmenu,
        MF_STRING,
        IDM_TOGGLE_VISIBILITY,
        PCWSTR(show_w.as_ptr()),
    );
    let _ = AppendMenuW(hmenu, MF_STRING, IDM_REFRESH, PCWSTR(refresh_w.as_ptr()));
    let _ = AppendMenuW(
        hmenu,
        topmost_flags,
        IDM_TOGGLE_TOPMOST,
        PCWSTR(topmost_w.as_ptr()),
    );
    let _ = AppendMenuW(hmenu, MF_SEPARATOR, 0, PCWSTR::null());
    let _ = AppendMenuW(hmenu, MF_STRING, IDM_QUIT, PCWSTR(quit_w.as_ptr()));

    let mut pt = POINT::default();
    let _ = GetCursorPos(&mut pt);
    // Required so clicking outside the popup menu dismisses it cleanly.
    let _ = SetForegroundWindow(state.hwnd);

    let cmd = TrackPopupMenu(
        hmenu,
        TPM_RIGHTBUTTON | TPM_NONOTIFY | TPM_RETURNCMD,
        pt.x,
        pt.y,
        Some(0),
        state.hwnd,
        None,
    );
    let _ = PostMessageW(Some(state.hwnd), WM_NULL, WPARAM(0), LPARAM(0));
    let _ = DestroyMenu(hmenu);

    let event = match cmd.0 as usize {
        IDM_TOGGLE_VISIBILITY => Some(TrayEvent::ToggleVisibility),
        IDM_REFRESH => Some(TrayEvent::Refresh),
        IDM_TOGGLE_TOPMOST => Some(TrayEvent::ToggleAlwaysOnTop),
        IDM_QUIT => Some(TrayEvent::Quit),
        _ => None,
    };
    if let Some(ev) = event {
        (state.on_event)(ev);
    }
}

unsafe extern "system" fn tray_wnd_proc(
    hwnd: HWND,
    msg: u32,
    wparam: WPARAM,
    lparam: LPARAM,
) -> LRESULT {
    let ptr = GetWindowLongPtrW(hwnd, GWLP_USERDATA) as *const TrayState;
    if !ptr.is_null() {
        let state = &*ptr;
        if msg == WM_TRAY_CALLBACK {
            let event = lparam.0 as u32;
            match event {
                WM_LBUTTONUP => {
                    (state.on_event)(TrayEvent::ToggleVisibility);
                    return LRESULT(0);
                }
                WM_RBUTTONUP | WM_CONTEXTMENU => {
                    show_context_menu(state);
                    return LRESULT(0);
                }
                _ => {}
            }
        } else if state.taskbar_created_msg != 0 && msg == state.taskbar_created_msg {
            add_tray_icon(state);
            return LRESULT(0);
        }
    }

    match msg {
        WM_CLOSE => {
            let _ = DestroyWindow(hwnd);
            LRESULT(0)
        }
        WM_DESTROY => {
            PostQuitMessage(0);
            LRESULT(0)
        }
        _ => DefWindowProcW(hwnd, msg, wparam, lparam),
    }
}

/// Copies a UTF-8 string into a fixed UTF-16 buffer, always leaving a null terminator.
pub(crate) fn write_wide_buf(buf: &mut [u16], text: &str) {
    if buf.is_empty() {
        return;
    }
    buf.fill(0);
    let max_units = buf.len() - 1;
    for (dst, ch) in buf.iter_mut().take(max_units).zip(text.encode_utf16()) {
        *dst = ch;
    }
}

/// Generates a crisp 32x32 green rising-chart icon in top-down BGRA format.
pub(crate) fn build_chart_icon_bgra(size: usize) -> Vec<u8> {
    let mut pixels = vec![0u8; size * size * 4];
    let s = size as f32;
    let radius = s * 0.22;

    // 1. Rounded dark slate tile background with subtle border.
    for y in 0..size {
        for x in 0..size {
            let px = x as f32 + 0.5;
            let py = y as f32 + 0.5;
            let inset = 1.0;
            let qx = (px - s * 0.5).abs() - (s * 0.5 - inset - radius);
            let qy = (py - s * 0.5).abs() - (s * 0.5 - inset - radius);
            let dist = (qx.max(0.0).powi(2) + qy.max(0.0).powi(2)).sqrt() + qx.max(qy).min(0.0)
                - radius;

            if dist <= 0.6 {
                let coverage = (0.6 - dist).clamp(0.0, 1.0);
                let is_border = dist > -1.3;
                let (r, g, b) = if is_border {
                    (34.0, 197.0, 94.0) // #22C55E subtle emerald rim
                } else {
                    // Subtle vertical dark gradient (#111827 -> #090D16).
                    let t = y as f32 / s;
                    (17.0 - 8.0 * t, 24.0 - 11.0 * t, 39.0 - 17.0 * t)
                };
                let alpha = if is_border {
                    coverage * 190.0
                } else {
                    coverage * 255.0
                };
                blend_bgra(&mut pixels, size, x, y, [r, g, b, alpha]);
            }
        }
    }

    // 2. Rising sparkline polyline (normalized coordinates in 0..1).
    let pts: &[(f32, f32)] = &[
        (0.18, 0.72),
        (0.36, 0.56),
        (0.52, 0.63),
        (0.70, 0.36),
        (0.84, 0.25),
    ];

    for seg in pts.windows(2) {
        let (x0, y0) = (seg[0].0 * s, seg[0].1 * s);
        let (x1, y1) = (seg[1].0 * s, seg[1].1 * s);
        for y in 0..size {
            for x in 0..size {
                let d = dist_to_segment(x as f32 + 0.5, y as f32 + 0.5, x0, y0, x1, y1);
                if d < 2.2 {
                    let a = ((2.2 - d) / 1.4).clamp(0.0, 1.0) * 255.0;
                    blend_bgra(&mut pixels, size, x, y, [74.0, 222.0, 128.0, a]); // #4ADE80
                }
            }
        }
    }

    // 3. Highlight dot at top-right peak.
    let (dx, dy) = (0.84 * s, 0.25 * s);
    for y in 0..size {
        for x in 0..size {
            let d = ((x as f32 + 0.5 - dx).powi(2) + (y as f32 + 0.5 - dy).powi(2)).sqrt();
            if d < 3.0 {
                let a = ((3.0 - d) / 1.0).clamp(0.0, 1.0) * 255.0;
                blend_bgra(&mut pixels, size, x, y, [187.0, 247.0, 208.0, a]); // #BBF7D0
            }
        }
    }

    pixels
}

fn dist_to_segment(px: f32, py: f32, x0: f32, y0: f32, x1: f32, y1: f32) -> f32 {
    let dx = x1 - x0;
    let dy = y1 - y0;
    let len_sq = dx * dx + dy * dy;
    let t = if len_sq > 0.0 {
        (((px - x0) * dx + (py - y0) * dy) / len_sq).clamp(0.0, 1.0)
    } else {
        0.0
    };
    let cx = x0 + t * dx;
    let cy = y0 + t * dy;
    ((px - cx).powi(2) + (py - cy).powi(2)).sqrt()
}

fn blend_bgra(buf: &mut [u8], size: usize, x: usize, y: usize, [r, g, b, a]: [f32; 4]) {
    let idx = (y * size + x) * 4;
    let src_a = (a / 255.0).clamp(0.0, 1.0);
    let dst_a = buf[idx + 3] as f32 / 255.0;
    let out_a = src_a + dst_a * (1.0 - src_a);
    if out_a <= 0.0 {
        return;
    }
    let out_b = (b * src_a + buf[idx] as f32 * dst_a * (1.0 - src_a)) / out_a;
    let out_g = (g * src_a + buf[idx + 1] as f32 * dst_a * (1.0 - src_a)) / out_a;
    let out_r = (r * src_a + buf[idx + 2] as f32 * dst_a * (1.0 - src_a)) / out_a;
    buf[idx] = out_b.clamp(0.0, 255.0).round() as u8;
    buf[idx + 1] = out_g.clamp(0.0, 255.0).round() as u8;
    buf[idx + 2] = out_r.clamp(0.0, 255.0).round() as u8;
    buf[idx + 3] = (out_a * 255.0).clamp(0.0, 255.0).round() as u8;
}

fn create_chart_icon() -> Option<HICON> {
    const SIZE: usize = 32;
    let bgra = build_chart_icon_bgra(SIZE);

    let bmi = BITMAPINFO {
        bmiHeader: BITMAPINFOHEADER {
            biSize: size_of::<BITMAPINFOHEADER>() as u32,
            biWidth: SIZE as i32,
            // Negative height denotes a top-down DIB matching our pixel buffer order.
            biHeight: -(SIZE as i32),
            biPlanes: 1,
            biBitCount: 32,
            biCompression: BI_RGB.0,
            ..Default::default()
        },
        ..Default::default()
    };

    // SAFETY: Creates a 32-bit alpha DIB color bitmap and a zeroed 1-bpp mask bitmap,
    // combines them into an `HICON`, and frees the temporary bitmap objects.
    unsafe {
        let mut bits: *mut c_void = std::ptr::null_mut();
        let hcolor: HBITMAP = CreateDIBSection(None, &bmi, DIB_RGB_COLORS, &mut bits, None, 0)
            .ok()?;
        if bits.is_null() {
            let _ = DeleteObject(HGDIOBJ(hcolor.0));
            return None;
        }
        std::ptr::copy_nonoverlapping(bgra.as_ptr(), bits.cast::<u8>(), bgra.len());

        let mask_bytes = [0u8; (SIZE / 8) * SIZE];
        let hmask = CreateBitmap(
            SIZE as i32,
            SIZE as i32,
            1,
            1,
            Some(mask_bytes.as_ptr().cast::<c_void>()),
        );
        if hmask.is_invalid() {
            let _ = DeleteObject(HGDIOBJ(hcolor.0));
            return None;
        }

        let icon_info = ICONINFO {
            fIcon: true.into(),
            xHotspot: 0,
            yHotspot: 0,
            hbmMask: hmask,
            hbmColor: hcolor,
        };
        let icon = CreateIconIndirect(&icon_info).ok();
        let _ = DeleteObject(HGDIOBJ(hmask.0));
        let _ = DeleteObject(HGDIOBJ(hcolor.0));
        icon
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn write_wide_buf_truncates_and_null_terminates() {
        let mut buf = [0xFFFFu16; 6];
        write_wide_buf(&mut buf, "StockWidget");
        assert_eq!(buf[5], 0);
        assert_eq!(
            String::from_utf16(&buf[..5]).expect("valid utf16"),
            "Stock"
        );
    }

    #[test]
    fn chart_icon_pixels_have_size_and_green_line() {
        let size = 32;
        let bgra = build_chart_icon_bgra(size);
        assert_eq!(bgra.len(), size * size * 4);
        // Center pixel should be opaque dark tile or green chart line.
        let center_a = bgra[((size / 2) * size + size / 2) * 4 + 3];
        assert!(center_a > 200);
        // Extreme corner (0, 0) should be transparent outside rounded tile.
        let corner_a = bgra[3];
        assert_eq!(corner_a, 0);
        // At least some pixels should have strong green dominance (chart stroke).
        let green_pixels = bgra
            .as_chunks::<4>()
            .0
            .iter()
            .filter(|px| px[3] > 200 && px[1] > px[2] + 40 && px[1] > 150)
            .count();
        assert!(green_pixels >= 10, "expected >=10 green pixels, got {green_pixels}");
    }

    #[test]
    fn chart_icon_handle_creates_and_destroys_cleanly() {
        let icon = create_chart_icon().expect("create_chart_icon should succeed");
        assert!(!icon.is_invalid());
        unsafe {
            DestroyIcon(icon).expect("DestroyIcon should succeed");
        }
    }

    #[test]
    fn default_labels_are_populated() {
        let labels = TrayLabels::default();
        assert!(!labels.show_hide.is_empty());
        assert!(!labels.refresh.is_empty());
        assert!(!labels.always_on_top.is_empty());
        assert!(!labels.quit.is_empty());
    }
}
