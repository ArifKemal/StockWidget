"""Grafik fiyat seviyeleri, yatay çizgi hit-test ve dikey alarm/seviye sürükleme testleri."""
import gc
import math
import os
import shutil
import tempfile
import types
import unittest
from unittest import mock

_INIT_DIR = tempfile.mkdtemp(prefix="sw-levels-init-")
os.environ.setdefault("SW_DATA_DIR", _INIT_DIR)
os.environ.setdefault("SW_DISABLE_TRAY", "1")
os.environ.setdefault("SW_INSTANCE_SUFFIX", "testlevels")

import chart_levels  # noqa: E402
import config_store  # noqa: E402
import stock_widget as sw  # noqa: E402

_PATH_FILES = (
    ("CONFIG_FILE", "config.json"),
    ("LOG_FILE", "sw.log"),
    ("SNAPSHOT_FILE", "snapshot.json"),
    ("UPDATE_FILE", "update.json"),
    ("HISTORY_FILE", "portfolio-history.json"),
    ("ALARM_HISTORY_FILE", "alarm-history.json"),
    ("API_STATS_FILE", "api_stats.json"),
    ("SERIES_CACHE_FILE", "series-cache.json"),
    ("LEGACY_CONFIG", "legacy-config.json"),
)


def tearDownModule():
    shutil.rmtree(_INIT_DIR, ignore_errors=True)


class ChartLevelsUnitTest(unittest.TestCase):
    """Saf chart_levels doğrulama, hit-test ve fiyat dönüşüm testleri."""

    def test_constants_and_presets(self):
        self.assertEqual(chart_levels.MAX_LEVELS_PER_SYMBOL, 8)
        self.assertEqual(
            chart_levels.LEVEL_PRESETS,
            (
                ("Destek", "#3ddc84"),
                ("Direnç", "#ff5a5f"),
                ("Giriş", "#4c8dff"),
                ("Not", "#e8b13f"),
            ),
        )

    def test_clean_chart_levels_validates_and_caps(self):
        self.assertEqual(chart_levels.clean_chart_levels(None), {})
        self.assertEqual(chart_levels.clean_chart_levels(["bad"]), {})

        raw = {
            " aapl ": [
                {"id": "a1", "price": 190.5, "label": "  Destek \n seviyesi  ", "color": "#3DDC84"},
                {"id": "a1", "price": "210.25", "label": "X" * 40, "color": "invalid"},
                {"id": "", "price": 0, "label": "sıfır"},
                {"price": -10, "label": "negatif"},
                {"price": float("nan"), "label": "nan"},
                {"price": float("inf"), "label": "inf"},
                {"price": True, "label": "bool"},
                "not-a-dict",
            ] + [{"id": f"extra_{i}", "price": 100.0 + i, "label": f"L{i}", "color": "#4c8dff"} for i in range(10)],
            "BIST:ASELS": [{"id": "b1", "price": 55.2, "label": "Giriş", "color": "#4c8dff"}],
            "BRK.B": [{"price": 420.0, "label": None, "color": "#ff5a5f"}],
            "BAD SYMBOL!": [{"price": 10.0}],
            "MSFT": [{"price": -1.0}],
        }
        cleaned = chart_levels.clean_chart_levels(raw)
        self.assertEqual(sorted(cleaned.keys()), ["AAPL", "ASELS.IS", "BRK-B"])
        aapl = cleaned["AAPL"]
        self.assertEqual(len(aapl), chart_levels.MAX_LEVELS_PER_SYMBOL)
        self.assertEqual(aapl[0], {
            "id": "a1",
            "price": 190.5,
            "label": "Destek seviyesi",
            "color": "#3ddc84",
        })
        # Duplicate id regenerated, label truncated <=24, invalid color replaced
        self.assertNotEqual(aapl[1]["id"], "a1")
        self.assertEqual(aapl[1]["price"], 210.25)
        self.assertEqual(len(aapl[1]["label"]), 24)
        self.assertEqual(aapl[1]["color"], chart_levels.DEFAULT_LEVEL_COLOR)
        self.assertEqual(cleaned["ASELS.IS"][0]["price"], 55.2)
        self.assertEqual(cleaned["BRK-B"][0]["label"], "")

    def test_hit_test_horizontal_lines(self):
        lines = [
            {"kind": "alarm_above", "y": 150.0, "price": 215.0},
            {"kind": "level", "id": "l1", "y": 158.0, "price": 205.0},
            {"kind": "alarm_below", "y": 190.0, "price": 180.0},
            {"kind": "level", "y": None},
        ]
        # Exact hit
        hit = chart_levels.hit_test_horizontal_lines(150.0, lines, tol_px=6.0)
        self.assertIsNotNone(hit)
        self.assertEqual(hit["kind"], "alarm_above")
        # Closest wins when within tolerance of multiple lines
        hit_mid = chart_levels.hit_test_horizontal_lines(155.0, lines, tol_px=6.0)
        self.assertIsNotNone(hit_mid)
        self.assertEqual(hit_mid["kind"], "level")
        # Boundary tolerance
        self.assertIsNotNone(chart_levels.hit_test_horizontal_lines(196.0, lines, tol_px=6.0))
        self.assertIsNone(chart_levels.hit_test_horizontal_lines(196.1, lines, tol_px=6.0))
        # Invalid inputs
        self.assertIsNone(chart_levels.hit_test_horizontal_lines(float("nan"), lines))
        self.assertIsNone(chart_levels.hit_test_horizontal_lines(150.0, []))
        self.assertIsNone(chart_levels.hit_test_horizontal_lines(150.0, lines, tol_px=-1.0))

    def test_y_to_clamped_price_linear_and_log(self):
        # Linear
        self.assertAlmostEqual(
            chart_levels.y_to_clamped_price(100, 100, 200, 10, 110, log=False), 110.0
        )
        self.assertAlmostEqual(
            chart_levels.y_to_clamped_price(200, 100, 200, 10, 110, log=False), 10.0
        )
        self.assertAlmostEqual(
            chart_levels.y_to_clamped_price(150, 100, 200, 10, 110, log=False), 60.0
        )
        # Clamping outside [y1, y2]
        self.assertAlmostEqual(
            chart_levels.y_to_clamped_price(50, 100, 200, 10, 110, log=False), 110.0
        )
        self.assertAlmostEqual(
            chart_levels.y_to_clamped_price(260, 100, 200, 10, 110, log=False), 10.0
        )
        # Log10
        self.assertAlmostEqual(
            chart_levels.y_to_clamped_price(100, 100, 200, 10, 1000, log=True), 1000.0
        )
        self.assertAlmostEqual(
            chart_levels.y_to_clamped_price(200, 100, 200, 10, 1000, log=True), 10.0
        )
        self.assertAlmostEqual(
            chart_levels.y_to_clamped_price(150, 100, 200, 10, 1000, log=True), 100.0
        )
        self.assertAlmostEqual(
            chart_levels.y_to_clamped_price(-20, 100, 200, 10, 1000, log=True), 1000.0
        )
        self.assertAlmostEqual(
            chart_levels.y_to_clamped_price(999, 100, 200, 10, 1000, log=True), 10.0
        )
        # Invalid bounds
        self.assertIsNone(chart_levels.y_to_clamped_price(150, 200, 100, 10, 100))
        self.assertIsNone(chart_levels.y_to_clamped_price(150, 100, 200, 100, 100))
        self.assertIsNone(chart_levels.y_to_clamped_price(150, 100, 200, 0, 100, log=True))
        self.assertIsNone(chart_levels.y_to_clamped_price(math.nan, 100, 200, 10, 100))


class ChartLevelsConfigStoreTest(unittest.TestCase):
    """config_store varsayılanları, normalize, yedekleme ve gizlilik (redaction)."""

    def test_defaults_normalize_backup_and_redact(self):
        self.assertEqual(config_store.SETTINGS_DEFAULTS["chart_levels"], {})
        raw = {
            "symbols": ["AAPL"],
            "chart_levels": {
                "aapl": [
                    {"id": "s1", "price": 190.0, "label": "Destek", "color": "#3ddc84"},
                    {"id": "bad", "price": -5},
                ]
            },
        }
        cfg = config_store.normalize_config(raw, sw.PALETTES)
        self.assertEqual(
            cfg["chart_levels"],
            {"AAPL": [{"id": "s1", "price": 190.0, "label": "Destek", "color": "#3ddc84"}]},
        )

        payload = config_store.build_backup_payload(cfg, app_version="2.0.0", now=1_700_000_000)
        parsed, err = config_store.parse_backup_payload(payload, sw.PALETTES)
        self.assertIsNone(err)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["config"]["chart_levels"], cfg["chart_levels"])

        redacted = config_store.redact_config(cfg)
        self.assertNotIn("chart_levels", redacted)
        self.assertEqual(redacted["chart_levels_count"], 1)


class DetailPanelLevelsTkTest(unittest.TestCase):
    """Gerçek Tk DetailPanel ile dikey alarm sürükleme ve fiyat seviyesi etkileşimleri."""

    def setUp(self):
        self._tmp_dir = tempfile.mkdtemp(prefix="sw-levels-tk-")
        self._patches = [
            mock.patch.object(sw, "DATA_DIR", self._tmp_dir),
            mock.patch.object(sw, "fetch_series", return_value=None),
        ]
        for attr, fname in _PATH_FILES:
            self._patches.append(
                mock.patch.object(sw, attr, os.path.join(self._tmp_dir, fname))
            )
        for p in self._patches:
            p.start()

        app = sw.StockWidget.__new__(sw.StockWidget)
        app.fetch_loop = lambda: None  # type: ignore[method-assign]
        sw.StockWidget.__init__(app)
        app.cfg["symbols"] = ["AAPL"]
        app.cfg["news_enabled"] = False
        app.cfg["alarms"] = {}
        app.cfg["chart_levels"] = {}
        app.last = {
            "AAPL": {
                "name": "Apple Inc.",
                "price": 205.0,
                "prev_close": 200.0,
                "change_pct": 2.5,
                "change_abs": 5.0,
                "currency": "USD",
                "spark": [190.0, 198.0, 205.0, 212.0, 203.0, 214.0, 206.0, 220.0],
                "spark_times": [1_700_000_000 + i * 300 for i in range(8)],
                "spark_volumes": [100 + i * 10 for i in range(8)],
                "ext_session": None,
            }
        }
        app.build_ui()
        self.app = app
        self.pump()

    def tearDown(self):
        try:
            detail = getattr(self.app, "_detail", None)
            if detail is not None:
                detail.close(animate=False)
            self.app.stop_flag.set()
            sw.cancel_after_events(self.app.root)
            sw.release_tk_variables(self.app)
            self.app.root.destroy()
        except Exception:
            pass
        for p in reversed(self._patches):
            p.stop()
        shutil.rmtree(self._tmp_dir, ignore_errors=True)
        gc.collect()

    def pump(self, rounds=4):
        for _ in range(rounds):
            self.app.root.update()

    def _open_panel(self):
        self.app.open_detail("AAPL")
        panel = self.app._detail
        self.assertIsNotNone(panel)
        self.pump()
        return panel

    def test_alarm_vertical_drag_updates_alarm_without_zoom(self):
        self.app.cfg["alarms"] = {"AAPL": {"above": 210.0, "extended": False}}
        panel = self._open_panel()
        self.assertIsNotNone(panel._plot)
        alarm_lines = [h for h in panel._hlines if h.get("kind") == "alarm_above"]
        self.assertEqual(len(alarm_lines), 1)
        self.assertTrue(panel.canvas.find_withtag("alarm_grip"))

        alarm_y = alarm_lines[0]["y"]
        mid_x = (panel._plot["x1"] + panel._plot["x2"]) / 2.0
        target_y = panel._plot["y1"] + (panel._plot["y2"] - panel._plot["y1"]) * 0.15

        # Hover over alarm line switches cursor to vertical resize arrow
        panel._on_motion(types.SimpleNamespace(x=mid_x, y=alarm_y))
        self.assertEqual(panel.canvas.cget("cursor"), "sb_v_double_arrow")

        # Press -> Drag -> Release updates alarm and does NOT trigger zoom
        panel._press(types.SimpleNamespace(x=mid_x, y=alarm_y, state=0))
        self.assertEqual(panel._drag_mode, "alarm_drag")
        self.assertIsNone(panel._zoom_sel)

        panel._drag(types.SimpleNamespace(x=mid_x, y=target_y))
        drag_items = panel.canvas.find_withtag("linedrag")
        self.assertTrue(drag_items)
        drag_texts = [
            panel.canvas.itemcget(iid, "text")
            for iid in drag_items
            if panel.canvas.type(iid) == "text"
        ]
        self.assertTrue(any("Üst alarm" in txt and "kez" in txt for txt in drag_texts))

        panel._release(types.SimpleNamespace(x=mid_x, y=target_y))
        self.pump()
        new_above = self.app.cfg["alarms"]["AAPL"]["above"]
        self.assertGreater(new_above, 210.0)
        self.assertLessEqual(new_above, 220.0)
        self.assertEqual(panel.zoom, {})
        self.assertFalse(panel.canvas.find_withtag("linedrag"))

    def test_escape_cancels_alarm_drag_without_mutating_config(self):
        self.app.cfg["alarms"] = {"AAPL": {"above": 210.0, "extended": False}}
        panel = self._open_panel()
        alarm_y = next(h["y"] for h in panel._hlines if h["kind"] == "alarm_above")
        mid_x = (panel._plot["x1"] + panel._plot["x2"]) / 2.0
        target_y = panel._plot["y1"] + 4

        panel._press(types.SimpleNamespace(x=mid_x, y=alarm_y, state=0))
        panel._drag(types.SimpleNamespace(x=mid_x, y=target_y))
        self.assertEqual(panel._drag_mode, "alarm_drag")

        res = panel._on_escape()
        self.assertEqual(res, "break")
        self.assertFalse(panel._closed)
        self.assertIsNone(panel._drag_mode)
        self.assertFalse(panel.canvas.find_withtag("linedrag"))
        self.assertAlmostEqual(self.app.cfg["alarms"]["AAPL"]["above"], 210.0)

    def test_custom_levels_add_render_drag_dialog_and_clear(self):
        panel = self._open_panel()
        added = panel._add_chart_level(198.0, "Destek", "#3ddc84")
        self.assertIsNotNone(added)
        self.pump()
        self.assertEqual(len(self.app.cfg["chart_levels"]["AAPL"]), 1)
        self.assertTrue(panel.canvas.find_withtag("chart_level"))

        # Check level renders across another timeframe (1A) too
        panel.series["1A"] = {
            "closes": [185.0, 195.0, 205.0, 215.0],
            "times": [1_700_000_000 + i * 86400 for i in range(4)],
            "volumes": [100, 120, 130, 140],
            "ohlc": [],
            "dividends": [],
            "splits": [],
        }
        panel.series_ts["1A"] = 9_999_999_999.0
        panel.set_tf("1A")
        self.pump()
        self.assertTrue(panel.canvas.find_withtag("chart_level"))

        # Drag custom level upward
        lvl_line = next(h for h in panel._hlines if h.get("kind") == "level")
        mid_x = (panel._plot["x1"] + panel._plot["x2"]) / 2.0
        new_y = panel._plot["y1"] + (panel._plot["y2"] - panel._plot["y1"]) * 0.2
        panel._press(types.SimpleNamespace(x=mid_x, y=lvl_line["y"], state=0))
        self.assertEqual(panel._drag_mode, "level_drag")
        panel._drag(types.SimpleNamespace(x=mid_x, y=new_y))
        self.assertTrue(panel.canvas.find_withtag("linedrag"))
        panel._release(types.SimpleNamespace(x=mid_x, y=new_y))
        self.pump()
        updated_price = self.app.cfg["chart_levels"]["AAPL"][0]["price"]
        self.assertGreater(updated_price, 198.0)
        self.assertEqual(panel.zoom, {})

        # Mini level dialog opens and closes cleanly
        dlg = panel._open_level_dialog(202.5)
        self.pump()
        self.assertTrue(dlg.winfo_exists())
        dlg.destroy()
        self.pump()

        # Clear custom levels triggers undo toast and undo restores them
        with mock.patch.object(self.app, "show_undo_toast") as toast:
            panel._clear_chart_levels()
        self.pump()
        self.assertNotIn("AAPL", self.app.cfg["chart_levels"])
        self.assertFalse(panel.canvas.find_withtag("chart_level"))
        toast.assert_called_once()
        msg, undo_cb = toast.call_args[0]
        self.assertEqual(msg, "AAPL seviyeleri temizlendi")
        undo_cb()
        self.pump()
        self.assertEqual(len(self.app.cfg["chart_levels"]["AAPL"]), 1)
        self.assertTrue(panel.canvas.find_withtag("chart_level"))
