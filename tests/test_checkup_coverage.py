"""Checkup kapsam güçlendirme testleri: win32_screen, tray_ui, detail_alarm_ui."""

from __future__ import annotations

import os
import tempfile
import tkinter as tk
import types
from typing import Any
import unittest
from unittest import mock

import detail_alarm_ui
import stock_widget as sw
import tray_ui
import win32_screen


def _find_widgets(root: tk.Misc, cls: type[tk.Widget]) -> list[Any]:
    out: list[Any] = []
    for child in root.winfo_children():
        if isinstance(child, cls):
            out.append(child)
        out.extend(_find_widgets(child, cls))
    return out


class Win32ScreenTest(unittest.TestCase):
    def test_virtual_screen_normal_and_fallbacks(self) -> None:
        # Çoklu monitör (solda ikincil ekran: x=-1920)
        vals = {76: -1920, 77: 0, 78: 3840, 79: 1080}
        with mock.patch("win32_screen.ctypes.windll.user32.GetSystemMetrics", side_effect=lambda k: vals[k]):
            self.assertEqual(win32_screen.virtual_screen(), (-1920, 0, 3840, 1080))

        # Sanal genişlik 0 dönerse birincil ekran metriklerine düşer
        vals_zero = {76: 0, 77: 0, 78: 0, 79: 0, 0: 2560, 1: 1440}
        with mock.patch("win32_screen.ctypes.windll.user32.GetSystemMetrics", side_effect=lambda k: vals_zero[k]):
            self.assertEqual(win32_screen.virtual_screen(), (0, 0, 2560, 1440))

        # ctypes tamamen hata verirse 1920x1080 yedek
        with mock.patch("win32_screen.ctypes.windll.user32.GetSystemMetrics", side_effect=OSError("no display")):
            self.assertEqual(win32_screen.virtual_screen(), (0, 0, 1920, 1080))

    def test_monitor_work_area_live_and_fallback(self) -> None:
        x, y, w, h = win32_screen.monitor_work_area(100, 100)
        self.assertGreater(w, 0)
        self.assertGreater(h, 0)
        self.assertIsInstance(x, int)
        self.assertIsInstance(y, int)

        with (
            mock.patch("win32_screen.ctypes.windll.user32.MonitorFromPoint", side_effect=OSError("fail")),
            mock.patch("win32_screen.virtual_screen", return_value=(10, 20, 1600, 900)),
        ):
            self.assertEqual(win32_screen.monitor_work_area(50, 50), (10, 20, 1600, 900))

    def test_clamp_to_screen_bounds(self) -> None:
        with mock.patch("win32_screen.virtual_screen", return_value=(-1920, 0, 3840, 1080)):
            # Sağdan ve alttan taşma
            cx, cy = win32_screen.clamp_to_screen(5000, 2000, 300, 240)
            self.assertEqual(cx, -1920 + 3840 - 80)
            self.assertEqual(cy, 1080 - 40)
            # Soldan ve üstten taşma
            cx2, cy2 = win32_screen.clamp_to_screen(-5000, -100, 300, 240)
            self.assertEqual(cx2, -1920 - (300 - 80))
            self.assertEqual(cy2, 0)


class TrayAndDetailAlarmUiTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="sw-checkup-test-")
        self._old_env = os.environ.get("SW_DATA_DIR")
        self._old_tray = os.environ.get("SW_DISABLE_TRAY")
        os.environ["SW_DATA_DIR"] = self._tmp.name
        os.environ["SW_DISABLE_TRAY"] = "1"
        self._orig_cfg = sw.CONFIG_FILE
        self._orig_snap = sw.SNAPSHOT_FILE
        self._orig_hist = sw.HISTORY_FILE
        self._orig_ahist = sw.ALARM_HISTORY_FILE
        self._orig_stats = sw.API_STATS_FILE
        sw.CONFIG_FILE = os.path.join(self._tmp.name, "config.json")
        sw.SNAPSHOT_FILE = os.path.join(self._tmp.name, "snapshot.json")
        sw.HISTORY_FILE = os.path.join(self._tmp.name, "history.json")
        sw.ALARM_HISTORY_FILE = os.path.join(self._tmp.name, "alarm_history.json")
        sw.API_STATS_FILE = os.path.join(self._tmp.name, "api_stats.json")

        with mock.patch.object(sw, "hotkey_loop", lambda ev, st: ev.put("registered")):
            self.app = sw.StockWidget()
        self.app.check_updates = lambda silent=False: None  # type: ignore[method-assign]
        self.app.last["AAPL"] = {
            "symbol": "AAPL",
            "name": "Apple Inc.",
            "currency": "USD",
            "exchange": "NasdaqGS",
            "market_state": "REGULAR",
            "price": 225.50,
            "prev_close": 220.0,
            "change_pct": 2.5,
            "change_abs": 5.5,
            "open": 221.0,
            "day_high": 227.0,
            "day_low": 219.5,
            "high_52w": 250.0,
            "low_52w": 165.0,
            "volume": 35_000_000,
            "spark": [220.0 + i * 0.2 for i in range(30)],
            "spark_times": [1700000000 + i * 300 for i in range(30)],
            "spark_volumes": [500_000] * 30,
            "spark_ohlc": [(220.0 + i * 0.2, 220.5 + i * 0.2, 219.8 + i * 0.2, 220.1 + i * 0.2) for i in range(30)],
        }
        self.app.root.update()

    def tearDown(self) -> None:
        self.app.stop_flag.set()
        self.app.wake.set()
        try:
            sw.cancel_after_events(self.app.root)
            self.app.root.destroy()
        except Exception:
            pass
        sw.CONFIG_FILE = self._orig_cfg
        sw.SNAPSHOT_FILE = self._orig_snap
        sw.HISTORY_FILE = self._orig_hist
        sw.ALARM_HISTORY_FILE = self._orig_ahist
        sw.API_STATS_FILE = self._orig_stats
        if self._old_env is None:
            os.environ.pop("SW_DATA_DIR", None)
        else:
            os.environ["SW_DATA_DIR"] = self._old_env
        if self._old_tray is None:
            os.environ.pop("SW_DISABLE_TRAY", None)
        else:
            os.environ["SW_DISABLE_TRAY"] = self._old_tray
        self._tmp.cleanup()

    def test_tray_image_icon_and_lifecycle(self) -> None:
        img = self.app._tray_image()
        self.assertEqual(img.size, (64, 64))
        self.assertEqual(img.mode, "RGBA")

        # Sahte pystray ile _create_tray_icon menü yapısını doğrula
        created: dict[str, Any] = {}

        class FakeMenuItem:
            def __init__(self, text: str, action: Any, default: bool = False, checked: Any = None) -> None:
                self.text = text
                self.action = action
                self.default = default
                self.checked = checked

        class FakeMenu:
            SEPARATOR = "---"

            def __init__(self, *items: Any) -> None:
                self.items = items

        class FakeIcon:
            def __init__(self, name: str, icon: Any, title: str, menu: Any) -> None:
                self.name = name
                self.icon = icon
                self.title = title
                self.menu = menu
                self.visible = True
                self.updated = False
                created["icon"] = self

            def update_menu(self) -> None:
                self.updated = True

            def run(self) -> None:
                raise RuntimeError("tray boom")

        fake_pystray = types.SimpleNamespace(Menu=FakeMenu, MenuItem=FakeMenuItem, Icon=FakeIcon)
        with (
            mock.patch.object(sw, "pystray", fake_pystray),
            mock.patch.object(sw, "startup_enabled", return_value=True),
            mock.patch.object(sw, "set_startup") as set_startup_mock,
        ):
            icon = self.app._create_tray_icon()
            self.assertIn(sw.APP_VERSION, icon.title)
            self.assertGreater(len(icon.menu.items), 10)
            # checked callback'lerini çağır
            for item in icon.menu.items:
                if isinstance(item, FakeMenuItem) and callable(item.checked):
                    self.assertIsInstance(item.checked(item), bool)

            self.app.tray_icon = icon
            self.app._tray_toggle_startup()
            set_startup_mock.assert_called_once_with(False)
            self.assertTrue(icon.updated)

            self.app._log_tray_state()
            self.app._tray_run()
            self.assertFalse(self.app._tray_ok)

    def test_tray_visibility_and_close_window_paths(self) -> None:
        # Stüdyo açıksa hide_window onu da temiz kapatmalı
        studio = self.app.open_theme_studio()
        self.app.root.update()
        self.assertTrue(studio.winfo_exists())

        with mock.patch.object(sw, "anim_enabled", return_value=False):
            self.app.hide_window()
            self.app.root.update()
            self.assertFalse(studio.winfo_exists())

            self.app.show_window()
            self.app.root.update()
            self.app._end_fade(self.app._fade_gen)
            self.app._end_fade(-999)  # eski gen yok sayılır
            self.app._finish_hide(-999)  # eski gen yok sayılır
            self.app._finish_hide(self.app._fade_gen)

        # close_window: close_to_tray=True + hotkey_ok=True -> hide_window
        self.app.cfg["close_to_tray"] = True
        self.app._tray_ok = False
        self.app.hotkey_ok = True
        with mock.patch.object(self.app, "hide_window") as hide_mock:
            self.app.close_window()
            hide_mock.assert_called_once()

        # close_to_tray=False -> exit_app
        self.app.cfg["close_to_tray"] = False
        with mock.patch.object(self.app, "exit_app") as exit_mock:
            self.app.close_window()
            exit_mock.assert_called_once()

        # _patch_tray_message_filter OSError yutma testi
        tray_ui._patch_tray_message_filter()

    def test_detail_alarm_context_menu_and_dialog_submit_paths(self) -> None:
        with mock.patch.object(sw, "fetch_news", return_value={"source": "Mock", "items": []}):
            self.app.open_detail("AAPL")
            self.app.root.update()
            panel = self.app._detail
            assert panel is not None

            # 1) Grafik sağ tık menüsü (mevcut alarm varken + tk_popup mock)
            self.app.cfg["alarms"] = {"AAPL": {"above": 240.0, "pct": 4.0}}
            ev = types.SimpleNamespace(y=panel.s(170), x_root=100, y_root=100)
            with mock.patch.object(tk.Menu, "tk_popup") as popup_mock:
                detail_alarm_ui.on_chart_right_click(panel, ev)
                popup_mock.assert_called_once_with(100, 100)
            self.assertIsNotNone(getattr(panel, "_chart_menu", None))

            # 2) Elle fiyat alarm diyaloğu: geçersiz -> hata, geçerli -> set_chart_alarm
            dlg = detail_alarm_ui.open_alarm_dialog(panel, price=230.25)
            self.app.root.update()
            # İkinci çağrı aynı pencereyi döndürmeli
            self.assertIs(detail_alarm_ui.open_alarm_dialog(panel, price=230.25), dlg)

            entries = _find_widgets(dlg, tk.Entry)
            buttons = _find_widgets(dlg, tk.Button)
            self.assertGreaterEqual(len(entries), 2)
            price_entry, pct_entry = entries[0], entries[1]
            self.assertEqual(price_entry.get(), "230.25")
            self.assertEqual(pct_entry.get(), "4")

            btn_by_text = {str(b.cget("text")): b for b in buttons}

            # Geçersiz fiyat -> alarm kurulmaz, pencere açık kalır
            price_entry.delete(0, "end")
            price_entry.insert(0, "-5")
            with mock.patch.object(self.app, "set_chart_alarm") as alarm_mock:
                btn_by_text["Üstünde alarm kur"].invoke()
                alarm_mock.assert_not_called()
            self.assertTrue(dlg.winfo_exists())

            # Geçersiz yüzde -> alarm kurulmaz
            pct_entry.delete(0, "end")
            pct_entry.insert(0, "2000")
            with mock.patch.object(self.app, "set_chart_alarm") as alarm_mock:
                btn_by_text["±% Kur"].invoke()
                alarm_mock.assert_not_called()
            self.assertTrue(dlg.winfo_exists())

            # Geçerli fiyat -> "Altında alarm kur"
            price_entry.delete(0, "end")
            price_entry.insert(0, "215,50")
            with mock.patch.object(self.app, "set_chart_alarm") as alarm_mock:
                btn_by_text["Altında alarm kur"].invoke()
                alarm_mock.assert_called_once_with("AAPL", "below", 215.5)
            self.assertFalse(dlg.winfo_exists())

            # 3) Preset ±%5 butonu testi
            dlg2 = detail_alarm_ui.open_alarm_dialog(panel, price=None)
            self.app.root.update()
            btns2 = {str(b.cget("text")): b for b in _find_widgets(dlg2, tk.Button)}
            with mock.patch.object(self.app, "set_chart_alarm") as alarm_mock:
                btns2["±%5"].invoke()
                alarm_mock.assert_called_once_with("AAPL", "pct", 5.0)
            self.assertFalse(dlg2.winfo_exists())

            panel.close(animate=False)


if __name__ == "__main__":
    unittest.main()
