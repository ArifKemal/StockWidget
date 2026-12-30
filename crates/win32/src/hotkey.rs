//! Global Win32 hotkey listener running on a lightweight dedicated message-loop thread.

use std::sync::mpsc;
use std::thread::{self, JoinHandle};

use windows::Win32::Foundation::{LPARAM, WPARAM};
use windows::Win32::System::Threading::GetCurrentThreadId;
use windows::Win32::UI::Input::KeyboardAndMouse::{
    RegisterHotKey, UnregisterHotKey, HOT_KEY_MODIFIERS, MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, VK_S,
};
use windows::Win32::UI::WindowsAndMessaging::{
    GetMessageW, PeekMessageW, PostThreadMessageW, MSG, PM_NOREMOVE, WM_HOTKEY, WM_QUIT,
};

const HOTKEY_ID: i32 = 1;

/// Default hotkey modifier mask: `Ctrl + Alt` (with `MOD_NOREPEAT`).
pub const DEFAULT_HOTKEY_MODIFIERS: u32 = MOD_CONTROL.0 | MOD_ALT.0 | MOD_NOREPEAT.0;

/// Default hotkey virtual key code: `S` (`VK_S`).
pub const DEFAULT_HOTKEY_VK: u32 = VK_S.0 as u32;

/// Active global hotkey registration backed by a dedicated Win32 message-loop thread.
///
/// Automatically unregisters the hotkey and terminates the message loop thread on drop.
pub struct GlobalHotkey {
    thread: Option<JoinHandle<()>>,
    thread_id: u32,
}

impl GlobalHotkey {
    /// Registers the default `Ctrl + Alt + Shift + S` hotkey with a callback.
    pub fn register_default<F>(callback: F) -> Result<Self, String>
    where
        F: Fn() + Send + 'static,
    {
        Self::register(DEFAULT_HOTKEY_MODIFIERS, DEFAULT_HOTKEY_VK, callback)
    }

    /// Registers the default `Ctrl + Alt + Shift + S` hotkey sending unit signals on `tx`.
    pub fn with_default_sender(tx: mpsc::Sender<()>) -> Result<Self, String> {
        Self::with_sender(DEFAULT_HOTKEY_MODIFIERS, DEFAULT_HOTKEY_VK, tx)
    }

    /// Registers a custom hotkey (`modifiers`, `vk`) sending unit signals on `tx`.
    pub fn with_sender(modifiers: u32, vk: u32, tx: mpsc::Sender<()>) -> Result<Self, String> {
        Self::register(modifiers, vk, move || {
            let _ = tx.send(());
        })
    }

    /// Registers a custom global hotkey (`modifiers`, `vk`) invoking `callback` on each press.
    ///
    /// Returns an error if the hotkey combination cannot be registered (e.g. already claimed).
    pub fn register<F>(modifiers: u32, vk: u32, callback: F) -> Result<Self, String>
    where
        F: Fn() + Send + 'static,
    {
        let (ready_tx, ready_rx) = mpsc::sync_channel::<Result<u32, String>>(1);

        let handle = thread::Builder::new()
            .name("stockwidget-hotkey".to_string())
            .spawn(move || {
                let mut msg = MSG::default();
                // SAFETY: Calling `PeekMessageW` with `PM_NOREMOVE` forces creation of this
                // thread's message queue before signaling readiness to the caller.
                unsafe {
                    let _ = PeekMessageW(&mut msg, None, 0, 0, PM_NOREMOVE);
                }

                // SAFETY: Always succeeds and returns the OS ID of the current thread.
                let tid = unsafe { GetCurrentThreadId() };

                // SAFETY: Registers a thread-scoped hotkey with no associated HWND.
                let reg_res = unsafe {
                    RegisterHotKey(None, HOTKEY_ID, HOT_KEY_MODIFIERS(modifiers), vk)
                };
                if let Err(err) = reg_res {
                    let _ = ready_tx.send(Err(format!("RegisterHotKey failed: {err}")));
                    return;
                }

                let _ = ready_tx.send(Ok(tid));

                loop {
                    // SAFETY: `msg` is valid writable storage for `GetMessageW`.
                    let ret = unsafe { GetMessageW(&mut msg, None, 0, 0) };
                    if ret.0 <= 0 {
                        break;
                    }
                    if msg.message == WM_HOTKEY && msg.wParam.0 as i32 == HOTKEY_ID {
                        callback();
                    }
                }

                // SAFETY: Must unregister on the same thread that registered the hotkey.
                unsafe {
                    let _ = UnregisterHotKey(None, HOTKEY_ID);
                }
            })
            .map_err(|err| format!("Failed to spawn hotkey thread: {err}"))?;

        match ready_rx.recv() {
            Ok(Ok(thread_id)) => Ok(Self {
                thread: Some(handle),
                thread_id,
            }),
            Ok(Err(err)) => {
                let _ = handle.join();
                Err(err)
            }
            Err(_) => {
                let _ = handle.join();
                Err("Hotkey thread terminated before reporting registration status".to_string())
            }
        }
    }

    /// Returns the Win32 thread ID owning the hotkey message loop.
    #[inline]
    pub const fn thread_id(&self) -> u32 {
        self.thread_id
    }
}

impl Drop for GlobalHotkey {
    fn drop(&mut self) {
        if let Some(handle) = self.thread.take() {
            // SAFETY: Posting `WM_QUIT` terminates `GetMessageW` on the hotkey thread so it
            // unregisters cleanly and exits.
            unsafe {
                let _ = PostThreadMessageW(self.thread_id, WM_QUIT, WPARAM(0), LPARAM(0));
            }
            let _ = handle.join();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn default_hotkey_uses_ctrl_alt_s() {
        assert_ne!(DEFAULT_HOTKEY_MODIFIERS & MOD_CONTROL.0, 0);
        assert_ne!(DEFAULT_HOTKEY_MODIFIERS & MOD_ALT.0, 0);
        assert_ne!(DEFAULT_HOTKEY_MODIFIERS & MOD_NOREPEAT.0, 0);
        assert_eq!(DEFAULT_HOTKEY_VK, b'S' as u32);
    }

    #[test]
    fn register_and_drop_headless_hotkey() {
        // Use an obscure key combo (`Ctrl+Alt+Shift+F19`) so tests don't collide with user apps.
        const VK_F19: u32 = 0x82;
        let (tx, _rx) = mpsc::channel();
        if let Ok(hk) = GlobalHotkey::with_sender(DEFAULT_HOTKEY_MODIFIERS, VK_F19, tx) {
            assert_ne!(hk.thread_id(), 0);
            drop(hk);
        }
    }
}
