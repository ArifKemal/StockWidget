"""ChatCN esinli 8 yeni özellik paketi birim ve canlı UI testleri:

1. Duvar kağıdından / görselden tema paleti çıkarma (`theme_engine`, `dialogs_studio`)
2. Grafik Shift+Drag aralık ölçümü (`chart_math.measure_range`, `detail_panel`)
3. Portföy dağılımında Finviz tarzı Squarified Treemap (`chart_math.squarified_treemap`, `dialogs_allocation`)
4. Hover'da duraklayan 5 sn Geri Al (Undo) şeridi (`ui_kit.show_undo_toast`, `remove_symbol`, `clear_chart_alarms`)
5. Alarm geçmiş tetikleme önizlemesi (`chart_math.alarm_hit_count`, `detail_alarm_ui`)
6. Sürüm sonrası tek seferlik 'Neler yeni?' kartı (`updater.should_show_whats_new`, `updater_ui`)
7. Gruplanmış & aranabilir Klavye Kısayolları (? / F1) (`dialogs_palette.open_shortcuts_dialog`)
8. Canlı fiyat tick flash parlaması (`StockWidget._flash_price`)
"""

from __future__ import annotations

import gc
import os
import tempfile
import time
import tkinter as tk
import unittest
from unittest import mock

from PIL import Image

import chart_math
import config_store
import detail_alarm_ui
import i18n
import stock_widget as sw
import theme_engine
import ui_kit
import updater


class ChatcnMathAndLogicTest(unittest.TestCase):
    def test_extract_palette_from_dark_and_light_images(self) -> None:
        # Koyu mavi-mor arka plan + canlı turuncu vurgu görseli
        dark_img = Image.new("RGB", (96, 96), (18, 22, 38))
        for y in range(24, 56):
            for x in range(24, 56):
                dark_img.putpixel((x, y), (245, 130, 48))
        seeds, pal, err = theme_engine.extract_palette_from_image(dark_img)
        self.assertIsNone(err)
        assert seeds is not None and pal is not None
        self.assertEqual(set(pal.keys()), set(theme_engine.THEME_TOKEN_KEYS))
        ratio, level = theme_engine.wcag_level(pal["fg"], pal["card"])
        self.assertGreaterEqual(ratio, 4.5, (pal["fg"], pal["card"], level))
        self.assertLess(theme_engine.relative_luminance(pal["card"]), 0.35)

        # Açık bej arka plan + lacivert vurgu görseli
        light_img = Image.new("RGB", (96, 96), (242, 244, 248))
        for y in range(20, 50):
            for x in range(20, 50):
                light_img.putpixel((x, y), (32, 92, 220))
        seeds_l, pal_l, err_l = theme_engine.extract_palette_from_image(light_img)
        self.assertIsNone(err_l)
        assert seeds_l is not None and pal_l is not None
        ratio_l, _ = theme_engine.wcag_level(pal_l["fg"], pal_l["card"])
        self.assertGreaterEqual(ratio_l, 4.5)
        self.assertGreater(theme_engine.relative_luminance(pal_l["card"]), 0.5)

        # Geçersiz yol
        s_bad, p_bad, err_bad = theme_engine.extract_palette_from_image(
            "nonexistent-wallpaper-12345.png"
        )
        self.assertIsNone(s_bad)
        self.assertIsNone(p_bad)
        self.assertIsNotNone(err_bad)

    def test_measure_range_and_format_span(self) -> None:
        closes = [100.0, 105.0, 110.0, 120.0]
        times = [1_700_000_000 + i * 86400 for i in range(4)]
        m = chart_math.measure_range(closes, times, 3, 0)
        assert m is not None
        self.assertEqual(m["i1"], 0)
        self.assertEqual(m["i2"], 3)
        self.assertAlmostEqual(m["abs_diff"], 20.0)
        self.assertAlmostEqual(m["pct_diff"], 20.0)
        self.assertEqual(m["bars"], 3)
        self.assertEqual(m["seconds"], 3 * 86400)
        self.assertEqual(chart_math.format_span(3 * 86400, 3, english=False), "3g")
        self.assertEqual(chart_math.format_span(3 * 86400, 3, english=True), "3d")
        self.assertEqual(chart_math.format_span(7200, 4, english=False), "2sa")
        self.assertEqual(chart_math.format_span(7200, 4, english=True), "2h")
        self.assertIsNone(chart_math.measure_range(closes, times, 1, 1))

    def test_squarified_treemap_invariants(self) -> None:
        weights = [50.0, 30.0, 12.0, 8.0]
        rects = chart_math.squarified_treemap(weights, 10.0, 20.0, 400.0, 200.0)
        self.assertEqual(len(rects), len(weights))
        total_area = 0.0
        for _idx, x1, y1, x2, y2 in rects:
            self.assertGreaterEqual(x1, 10.0 - 1e-6)
            self.assertGreaterEqual(y1, 20.0 - 1e-6)
            self.assertLessEqual(x2, 410.0 + 1e-6)
            self.assertLessEqual(y2, 220.0 + 1e-6)
            self.assertGreater(x2, x1)
            self.assertGreater(y2, y1)
            total_area += (x2 - x1) * (y2 - y1)
        self.assertAlmostEqual(total_area, 400.0 * 200.0, places=2)
        self.assertEqual(chart_math.squarified_treemap([], 0, 0, 100, 100), [])
        self.assertEqual(chart_math.squarified_treemap([0.0, -2.0], 0, 0, 100, 100), [])

    def test_alarm_hit_count_crossing_logic(self) -> None:
        # 90 -> 105 (1) -> 95 -> 110 (2) -> 98 -> 102 (3)
        closes = [90.0, 105.0, 95.0, 110.0, 98.0, 102.0]
        self.assertEqual(chart_math.alarm_hit_count(closes, 100.0, "above"), 3)
        # 105 -> 95 (1) -> 110 -> 98 (2)
        self.assertEqual(chart_math.alarm_hit_count(closes, 100.0, "below"), 2)
        # Günlük >= %10 hareket sayısı
        self.assertGreaterEqual(chart_math.alarm_hit_count(closes, 10.0, "pct"), 3)
        self.assertEqual(chart_math.alarm_hit_count([100.0], 100.0, "above"), 0)

    def test_should_show_whats_new_and_config_alloc_chart(self) -> None:
        self.assertFalse(updater.should_show_whats_new("", "1.9.1"))
        self.assertFalse(updater.should_show_whats_new("1.9.1", "1.9.1"))
        self.assertFalse(updater.should_show_whats_new("2.0.0", "1.9.1"))
        self.assertTrue(updater.should_show_whats_new("1.9.0", "1.9.1"))
        self.assertTrue(updater.should_show_whats_new("1.8.5", "1.9.1"))

        cfg = config_store.normalize_config(
            {"alloc_chart": "treemap", "last_seen_version": "1.9.0"}, sw.PALETTES
        )
        self.assertEqual(cfg["alloc_chart"], "treemap")
        self.assertEqual(cfg["last_seen_version"], "1.9.0")


class ChatcnLiveUiTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="sw-chatcn-test-")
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

    def tearDown(self) -> None:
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
        sw.apply_palette("gece")
        ui_kit.sync_fonts(mono="Consolas", boost=0, ui_family="Segoe UI")
        i18n.set_language("tr")
        gc.collect()
        self._tmp.cleanup()

    def _make_app(self) -> sw.StockWidget:
        with mock.patch.object(sw, "hotkey_loop", lambda ev, st: ev.put("registered")):
            app = sw.StockWidget.__new__(sw.StockWidget)
            app.fetch_loop = lambda: None  # type: ignore[method-assign]
            sw.StockWidget.__init__(app)
        app.check_updates = lambda silent=False: None  # type: ignore[method-assign]
        app.refresh_now = lambda: None  # type: ignore[method-assign]
        app.stale = False
        app.offline = False
        app.last = {
            "AAPL": {
                "symbol": "AAPL",
                "name": "Apple Inc.",
                "price": 190.0,
                "prev_close": 185.0,
                "change_pct": 2.70,
                "currency": "USD",
                "spark": [182.0, 184.0, 186.0, 188.0, 189.0, 190.0],
            },
            "NVDA": {
                "symbol": "NVDA",
                "name": "NVIDIA Corp.",
                "price": 135.0,
                "prev_close": 138.0,
                "change_pct": -2.17,
                "currency": "USD",
                "spark": [140.0, 139.0, 137.0, 136.0, 135.5, 135.0],
            },
        }
        app.cfg["symbols"] = ["AAPL", "NVDA"]
        app.cfg["show_news"] = False
        app.cfg["positions"] = {
            "AAPL": {"qty": 10.0, "avg": 170.0},
            "NVDA": {"qty": 12.0, "avg": 120.0},
        }
        app._prev_prices = {"AAPL": 190.0, "NVDA": 135.0}
        app.build_ui()
        app.root.update()
        return app

    def _close_app(self, app: sw.StockWidget) -> None:
        app.stop_flag.set()
        app.wake.set()
        try:
            sw.cancel_after_events(app.root)
            sw.release_tk_variables(app)
            app.root.destroy()
        except Exception:
            pass
        gc.collect()

    def test_studio_extract_image_live_preview_and_revert(self) -> None:
        app = self._make_app()
        try:
            orig_card = sw.CARD
            img = Image.new("RGB", (64, 64), (16, 32, 24))
            for y in range(16, 40):
                for x in range(16, 40):
                    img.putpixel((x, y), (40, 220, 150))
            dlg = app.open_theme_studio()
            app.root.update()
            dlg._studio_extract_image(img, "Forest")  # type: ignore[attr-defined]
            app.root.update()
            self.assertNotEqual(sw.CARD, orig_card)
            dlg._studio_cancel()  # type: ignore[attr-defined]
            app.root.update()
            self.assertEqual(sw.CARD, orig_card)
        finally:
            self._close_app(app)

    def test_treemap_allocation_and_shortcuts_and_whats_new(self) -> None:
        app = self._make_app()
        try:
            # Treemap mode
            app.cfg["alloc_chart"] = "treemap"
            alloc = app.open_portfolio_allocation()
            app.root.update()
            self.assertIsNotNone(alloc)
            assert alloc is not None
            alloc.destroy()

            # Keyboard shortcuts dialog + live filter
            sdlg = app.open_shortcuts_dialog()
            app.root.update()
            full_count = sdlg._shortcuts_count  # type: ignore[attr-defined]
            self.assertGreater(full_count, 10)
            entry = sdlg._shortcuts_search  # type: ignore[attr-defined]
            entry.delete(0, "end")
            entry.insert(0, "Shift+Sürükle")
            sdlg._shortcuts_refilter()  # type: ignore[attr-defined]
            self.assertEqual(sdlg._shortcuts_count, 1)  # type: ignore[attr-defined]
            sdlg.destroy()

            # What's new dialog stamps last_seen_version on close
            app.cfg["last_seen_version"] = "1.9.0"
            wnd = app.open_whats_new()
            app.root.update()
            self.assertTrue(wnd.winfo_exists())
            # Trigger "Anladım" / close handler
            wnd._whats_new_ack()  # type: ignore[attr-defined]
            app.root.update()
            self.assertEqual(app.cfg["last_seen_version"], sw.APP_VERSION)
        finally:
            self._close_app(app)

    def test_undo_toast_remove_symbol_and_clear_alarms_and_pause_hover(self) -> None:
        app = self._make_app()
        try:
            # 1) Sembol kaldır + hover pause + Geri Al
            app.remove_symbol("AAPL")
            app.root.update()
            self.assertNotIn("AAPL", app.cfg["symbols"])
            toast = getattr(app, "_undo_toast", None)
            self.assertIsNotNone(toast)
            assert toast is not None
            st = toast._undo_state  # type: ignore[attr-defined]
            self.assertFalse(st["paused"])
            toast.event_generate("<Enter>")
            app.root.update()
            # Trigger undo directly
            toast._undo_trigger()  # type: ignore[attr-defined]
            app.root.update()
            self.assertEqual(app.cfg["symbols"][0], "AAPL")
            self.assertIn("AAPL", app.last)

            # 2) Alarm sil + Geri Al
            app.cfg["alarms"] = {"AAPL": {"above": 210.0}}
            app.clear_chart_alarms("AAPL")
            app.root.update()
            self.assertNotIn("AAPL", app.cfg.get("alarms") or {})
            toast2 = getattr(app, "_undo_toast", None)
            assert toast2 is not None
            toast2._undo_trigger()  # type: ignore[attr-defined]
            app.root.update()
            self.assertEqual(app.cfg["alarms"]["AAPL"]["above"], 210.0)
        finally:
            self._close_app(app)

    def test_detail_shift_drag_measure_and_alarm_history_hint_and_tick_flash(self) -> None:
        app = self._make_app()
        try:
            # Tick flash: ilk render aynı fiyat -> flash yok; canlı yeni fiyat -> flash çağrılır
            calls: list[tuple[str, bool]] = []
            orig_flash = app._flash_price

            def spy_flash(sym: str, up: bool) -> None:
                calls.append((sym, up))
                orig_flash(sym, up)

            app._flash_price = spy_flash  # type: ignore[method-assign]
            app._render_keys.clear()
            app._render_row("AAPL", app.last["AAPL"])
            self.assertEqual(calls, [])
            updated = dict(app.last["AAPL"], price=195.5, change_pct=5.6)
            app.last["AAPL"] = updated
            app._render_row("AAPL", updated)
            self.assertEqual(calls, [("AAPL", True)])

            # DetailPanel Shift+Drag measure + Alarm hit-count preview
            closes = [180.0, 185.0, 192.0, 184.0, 196.0, 188.0, 195.0]
            times = [1_700_000_000 + i * 86400 for i in range(len(closes))]
            with mock.patch.object(sw, "fetch_series", return_value=None):
                panel = sw.DetailPanel(app, "AAPL")
            panel.series["1A"] = {"closes": closes, "times": times}
            panel.series_ts["1A"] = time.time()
            panel.tf = "1A"
            panel.render()
            app.root.update()

            # Shift+Drag simülasyonu
            plot = panel._plot
            assert plot is not None
            cx1, cy1, cx2, cy2 = plot["x1"], plot["y1"], plot["x2"], plot["y2"]
            ev_down = type("E", (), {"x": int(cx1 + 10), "y": int((cy1 + cy2) / 2), "state": 0x0001})()
            ev_move = type("E", (), {"x": int(cx2 - 10), "y": int((cy1 + cy2) / 2), "state": 0x0001})()
            panel._press(ev_down)
            panel._drag(ev_move)
            panel._release(ev_move)
            app.root.update()
            self.assertTrue(len(panel.canvas.find_withtag("measure_ov")) > 0)

            # Shift+Drag ölçümü zaman dilimi değişince temizlenmeli
            panel.series["1Y"] = {"closes": closes, "times": times}
            panel.series_ts["1Y"] = time.time()
            panel.set_tf("1Y")
            app.root.update()
            self.assertIsNone(getattr(panel, "_measure_pinned", None))

            # Alarm diyaloğu geçmiş tetikleme önizlemesi (aktif sekme 1Y öncelikli)
            adlg = detail_alarm_ui.open_alarm_dialog(panel, price=190.0)
            app.root.update()
            labels = [
                w.cget("text")
                for w in adlg.winfo_children()
                if isinstance(w, tk.Label)
            ]
            self.assertTrue(any("1Y" in t and "kez geçildi" in t for t in labels), labels)
            adlg.destroy()
            panel.close(animate=False)
        finally:
            self._close_app(app)

    def test_i18n_en_translations_for_new_features(self) -> None:
        i18n.set_language("en")
        checks = {
            "Duvar kağıdımdan": "From wallpaper",
            "Görselden…": "From image…",
            "Geri Al": "Undo",
            "Neler yeni?": "What's new?",
            "Klavye kısayolları": "Keyboard shortcuts",
            "AAPL kaldırıldı": "AAPL removed",
            "AAPL alarmları kaldırıldı": "AAPL alarms cleared",
            "AAPL geri alındı.": "AAPL restored.",
            "Geçmiş (1M): bu seviye 1 kez geçildi": "History (1M): crossed 1 time",
            "Geçmiş (1M): bu seviye 3 kez geçildi": "History (1M): crossed 3 times",
            "Geçmiş (1M): bu seviye henüz geçilmedi": "History (1M): not crossed yet",
            "✦ Grafik Ölçüm & Treemap": "✦ Chart Measure & Treemap",
        }
        for src, expected in checks.items():
            self.assertEqual(i18n.tr(src), expected, src)


if __name__ == "__main__":
    unittest.main()
