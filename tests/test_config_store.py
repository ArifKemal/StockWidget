"""Yapılandırma, snapshot, geçmiş, yedekleme ve geçiş testleri."""
import datetime
import json
import logging
import os
import shutil
import tempfile
import threading
import unittest
from unittest import mock

import stock_widget as sw


class ConfigTest(unittest.TestCase):
    def _load_with(self, payload):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                         encoding="utf-8") as f:
            json.dump(payload, f)
            path = f.name
        old = sw.CONFIG_FILE
        try:
            sw.CONFIG_FILE = path
            return sw.load_config()
        finally:
            sw.CONFIG_FILE = old
            os.unlink(path)

    def test_defaults(self):
        cfg = self._load_with({})
        self.assertEqual(cfg["theme"], "gece")
        self.assertEqual(cfg["density"], "normal")
        self.assertAlmostEqual(cfg["opacity"], 0.97)
        self.assertTrue(cfg["symbols"])

    def test_invalid_values(self):
        cfg = self._load_with({"theme": "yok", "opacity": 5,
                               "density": "x"})
        self.assertEqual(cfg["theme"], "gece")
        self.assertEqual(cfg["opacity"], 1.0)
        self.assertEqual(cfg["density"], "normal")

    def test_settings_defaults(self):
        cfg = self._load_with({})
        self.assertTrue(cfg["always_on_top"])
        self.assertTrue(cfg["close_to_tray"])
        self.assertFalse(cfg["pause_when_closed"])
        self.assertTrue(cfg["extended_hours"])
        self.assertEqual(cfg["refresh_open"], 15)
        self.assertEqual(cfg["refresh_closed"], 60)
        self.assertTrue(cfg["news_enabled"])
        self.assertEqual(cfg["news_side"], "right")

    def test_settings_invalid(self):
        cfg = self._load_with({
            "always_on_top": "belki",
            "close_to_tray": "hayır",
            "pause_when_closed": "evet",
            "refresh_open": "x",
            "refresh_closed": 9999,
            "news_enabled": "belki",
            "news_side": "üst",
        })
        self.assertTrue(cfg["always_on_top"])
        self.assertFalse(cfg["close_to_tray"])
        self.assertTrue(cfg["pause_when_closed"])
        self.assertEqual(cfg["refresh_open"], 15)
        self.assertEqual(cfg["refresh_closed"], 1440)
        self.assertTrue(cfg["news_enabled"])
        self.assertEqual(cfg["news_side"], "right")



class ConfigRobustnessTest(unittest.TestCase):
    """Bozuk config uygulamayı kilitlememeli; yazma atomik olmalı."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="swcfg-")
        self.old = sw.CONFIG_FILE
        sw.CONFIG_FILE = os.path.join(self.dir, "config.json")
        sw._CONFIG_FROM_BACKUP = False
        self._log_level = sw.log.level
        sw.log.setLevel(logging.CRITICAL)

    def tearDown(self):
        sw.log.setLevel(self._log_level)
        sw.CONFIG_FILE = self.old
        sw._CONFIG_FROM_BACKUP = False
        for name in os.listdir(self.dir):
            os.unlink(os.path.join(self.dir, name))
        os.rmdir(self.dir)

    def _write(self, payload, path=None, raw=None):
        path = path or sw.CONFIG_FILE
        with open(path, "w", encoding="utf-8") as f:
            if raw is not None:
                f.write(raw)
            else:
                json.dump(payload, f)

    def test_payload_fuzz_never_raises(self):
        payloads = [
            [], None, 5, "metin", {"theme": []}, {"theme": {}},
            {"x": "abc", "y": "abc"}, {"x": [], "y": {}},
            {"symbols": [1, None, "aapl", "", "AAPL"]},
            {"positions": {"A": {"qty": "5"}}},
            {"positions": {"A": [1]}}, {"positions": []},
            {"opacity": []}, {"density": []}, {"refresh_open": []},
            {"extended_hours": []},
        ]
        for payload in payloads:
            self._write(payload)
            cfg = sw.load_config()
            self.assertIsInstance(cfg, dict)
            self.assertIsInstance(cfg["symbols"], list)
            self.assertTrue(all(isinstance(x, str) for x in cfg["symbols"]))
            self.assertIsInstance(cfg["positions"], dict)
            self.assertIn(cfg["theme"], sw.PALETTES)
            self.assertIsNone(cfg["x"])

    def test_bom_and_truncated_file(self):
        self._write(None, raw="\ufeff" + json.dumps({"theme": "slate"}))
        self.assertEqual(sw.load_config()["theme"], "slate")
        self._write(None, raw='{"theme": "sl')
        self.assertEqual(sw.load_config()["theme"], "gece")

    def test_backup_recovery(self):
        self._write({"theme": "slate", "symbols": ["ONS"]},
                    path=sw.CONFIG_FILE + ".bak")
        self._write(None, raw="{ bozuk")
        cfg = sw.load_config()
        self.assertEqual(cfg["theme"], "slate")
        self.assertEqual(cfg["symbols"], ["ONS"])
        self.assertTrue(sw._CONFIG_FROM_BACKUP)

    def test_save_is_atomic_and_keeps_backup(self):
        self.assertTrue(sw.save_config({"theme": "gece"}))
        self.assertTrue(sw.save_config({"theme": "slate"}))
        with open(sw.CONFIG_FILE, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["theme"], "slate")
        with open(sw.CONFIG_FILE + ".bak", encoding="utf-8") as f:
            self.assertEqual(json.load(f)["theme"], "gece")

    def test_save_failure_keeps_old_file(self):
        self.assertTrue(sw.save_config({"theme": "gece"}))
        with mock.patch.object(sw.os, "replace", side_effect=OSError("disk")):
            self.assertFalse(sw.save_config({"theme": "slate"}))
        with open(sw.CONFIG_FILE, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["theme"], "gece")

    def test_save_does_not_clobber_backup_after_recovery(self):
        self._write({"theme": "slate"}, path=sw.CONFIG_FILE + ".bak")
        self._write(None, raw="{ bozuk")
        cfg = sw.load_config()
        self.assertTrue(sw._CONFIG_FROM_BACKUP)
        sw.save_config(cfg)
        with open(sw.CONFIG_FILE + ".bak", encoding="utf-8") as f:
            self.assertEqual(json.load(f)["theme"], "slate")



class ConfigExtraTest(unittest.TestCase):
    def test_new_settings_are_sanitized(self):
        with tempfile.TemporaryDirectory(prefix="swcfg2-") as d:
            old = sw.CONFIG_FILE
            sw.CONFIG_FILE = os.path.join(d, "config.json")
            sw._CONFIG_FROM_BACKUP = False
            try:
                with open(sw.CONFIG_FILE, "w", encoding="utf-8") as f:
                    json.dump({
                        "symbols": ["AAPL", "GARAN.IS"],
                        "quiet_enabled": "evet",
                        "quiet_start": 99,
                        "quiet_end": -3,
                        "focus_mode": "belki",
                        "focus_symbol": "yok",
                        "symbol_groups": {"AAPL": "  Teknoloji ",
                                          "BAD": "x", "GARAN.IS": 5},
                        "group_filter": 7,
                        "language": "de",
                        "hide_portfolio_amount": "evet",
                    }, f)
                cfg = sw.load_config()
                self.assertTrue(cfg["quiet_enabled"])
                self.assertEqual(cfg["quiet_start"], 23)
                self.assertEqual(cfg["quiet_end"], 0)
                self.assertFalse(cfg["focus_mode"])
                self.assertEqual(cfg["focus_symbol"], "")
                self.assertEqual(cfg["symbol_groups"],
                                 {"AAPL": "Teknoloji"})
                self.assertEqual(cfg["group_filter"], "")
                self.assertEqual(cfg["language"], "tr")
                self.assertTrue(cfg["hide_portfolio_amount"])
            finally:
                sw.CONFIG_FILE = old
                sw._CONFIG_FROM_BACKUP = False



class SnapshotTest(unittest.TestCase):
    """Açılışta son fiyatlar gösterilebilmeli; bozuk dosya sorun çıkarmamalı."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="swsnap-")
        self.path = os.path.join(self.dir, "snapshot.json")
        self._patch = mock.patch.object(sw, "SNAPSHOT_FILE", self.path)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    @staticmethod
    def _quote(**over):
        info = {"price": "10.5", "prev_close": "10.0",
                "change_pct": "5.0", "change_abs": "0.5",
                "spark": [1, 2], "spark_times": [0, 60],
                "spark_volumes": [], "spark_ohlc": [], "name": "Test"}
        info.update(over)
        return info

    def test_roundtrip_filters_and_coerces(self):
        sw.save_snapshot({"AAPL": self._quote(), "MSFT": self._quote(),
                          "BAD": self._quote(price=None)})
        quotes, ts = sw.load_snapshot(["AAPL", "EXIT"])
        self.assertEqual(sorted(quotes), ["AAPL"])
        self.assertEqual(quotes["AAPL"]["price"], 10.5)
        self.assertEqual(quotes["AAPL"]["change_pct"], 5.0)
        self.assertEqual(quotes["AAPL"]["spark"], [1, 2])
        self.assertIsInstance(ts, float)
        self.assertGreater(ts, 0)

    def test_empty_snapshot_is_not_written(self):
        sw.save_snapshot({})
        self.assertFalse(os.path.exists(self.path))
        self.assertEqual(sw.load_snapshot(["AAPL"]), ({}, None))

    def test_corrupt_snapshot_is_ignored(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{ bozuk")
        self.assertEqual(sw.load_snapshot(["AAPL"]), ({}, None))
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"quotes": []}, f)
        self.assertEqual(sw.load_snapshot(["AAPL"]), ({}, None))

    def test_corrupt_fields_are_sanitized(self):
        sw.save_snapshot({"AAPL": {
            "price": 10, "prev_close": 9, "change_pct": 1,
            "spark": ["x", None, "11", 12],
            "spark_times": [1, "a"],
            "spark_ohlc": [[1, 2, 3, 4], [1, 2], "x",
                           [1, 2, None, 4], [9, 8, 7, 6]],
            "name": 5, "currency": None, "ext_session": "after"}})
        q = sw.load_snapshot(["AAPL"])[0]["AAPL"]
        # Paralel liste uzunlukları uyuşmayınca seri kaydırılmaz, güvenli biçimde atılır.
        self.assertEqual(q["spark"], [])
        self.assertEqual(q["spark_times"], [])
        self.assertEqual(q["spark_ohlc"], [])
        self.assertEqual(q["name"], "AAPL")
        self.assertEqual(q["currency"], "")
        self.assertIsNone(q["ext_session"])

    def test_event_lists_roundtrip(self):
        sw.save_snapshot({"AAPL": self._quote(
            dividends=[[1700000000, 0.25]], splits=[[1700000001, 4, 1]])})
        q = sw.load_snapshot(["AAPL"])[0]["AAPL"]
        self.assertEqual(q["dividends"], [(1700000000.0, 0.25)])
        self.assertEqual(q["splits"], [(1700000001.0, 4.0, 1.0)])

    def test_bar_timestamp_roundtrip(self):
        sw.save_snapshot({"AAPL": self._quote(bar_ts=1795208400)})
        q = sw.load_snapshot(["AAPL"])[0]["AAPL"]
        self.assertEqual(q["bar_ts"], 1795208400.0)

    def test_source_badge_roundtrip(self):
        sw.save_snapshot({"AAPL": self._quote(
            source="nasdaq", source_label="Nasdaq", delayed=True)})
        q = sw.load_snapshot(["AAPL"])[0]["AAPL"]
        self.assertEqual(q["source"], "nasdaq")
        self.assertEqual(q["source_label"], "Nasdaq")
        self.assertTrue(q["delayed"])

    def test_legacy_snapshot_defaults_to_yahoo(self):
        sw.save_snapshot({"AAPL": self._quote()})
        q = sw.load_snapshot(["AAPL"])[0]["AAPL"]
        self.assertEqual(q["source"], "yahoo")
        self.assertFalse(q["delayed"])

    def test_zero_prev_close_rejected(self):
        # Sıfıra bölme değişim yüzdesinde çökme demek
        sw.save_snapshot({"AAPL": self._quote(prev_close=0)})
        self.assertEqual(sw.load_snapshot(["AAPL"])[0], {})

    def test_missing_spark_lists_default_empty(self):
        sw.save_snapshot({"AAPL": {"price": 1, "prev_close": 1,
                                   "change_pct": 0,
                                   "spark": "bozuk"}})
        quotes, _ = sw.load_snapshot(["AAPL"])
        self.assertEqual(quotes["AAPL"]["spark"], [])
        self.assertEqual(quotes["AAPL"]["spark_times"], [])
        self.assertEqual(quotes["AAPL"]["change_abs"], 0.0)



class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="swhist-")
        self.path = os.path.join(self.dir, "history.json")
        self._patch = mock.patch.object(sw, "HISTORY_FILE", self.path)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_record_and_series(self):
        entries = sw.record_history([], {"USD": {"value": 100, "cost": 80,
                                                 "day": 2}},
                                    datetime.date(2026, 11, 1))
        entries = sw.record_history(entries, {"USD": {"value": 110,
                                                       "cost": 80, "day": -1}},
                                    datetime.date(2026, 11, 2))
        entries = sw.record_history(entries, {"EUR": {"value": 50}},
                                    datetime.date(2026, 11, 3))
        self.assertEqual(len(entries), 3)
        series = sw.history_series(entries, "USD", 30)
        self.assertEqual([v for _d, v in series], [100.0, 110.0])
        self.assertAlmostEqual(sw.history_change(series), 10.0)
        self.assertIsNone(sw.history_change([("2026-11-01", 100)]))

    def test_same_day_same_totals_is_noop(self):
        first = sw.record_history([], {"USD": {"value": 100}},
                                  datetime.date(2026, 11, 1))
        second = sw.record_history(first, {"USD": {"value": 100}},
                                   datetime.date(2026, 11, 1))
        self.assertEqual(first, second)
        self.assertEqual(first[0]["ts"], second[0]["ts"])

    def test_clean_history_rejects_garbage(self):
        value = [{"date": "bozuk", "totals": {"USD": {"value": 1}}},
                 {"date": "2026-11-01", "totals": []},
                 {"date": "2026-11-02", "totals": {"USD": {"value": "x"}}},
                 {"date": "2026-11-03",
                  "totals": {"USD": {"value": "12.5", "cost": "1"}}}]
        out = sw.clean_history(value)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["totals"]["USD"]["value"], 12.5)
        self.assertEqual(sw.clean_history("nope"), [])

    def test_save_and_load(self):
        entries = sw.record_history([], {"USD": {"value": 100}},
                                    datetime.date(2026, 11, 1))
        self.assertTrue(sw.save_history(entries))
        self.assertEqual(sw.load_history(), entries)



class BackupTest(unittest.TestCase):
    def test_backup_payload_roundtrip(self):
        cfg = dict(sw.SETTINGS_DEFAULTS)
        cfg.update({
            "symbols": ["AAPL", "MSFT"],
            "positions": {"AAPL": {"qty": 2, "avg": 100}},
            "alarms": {"AAPL": {"above": 200}},
            "watchlists": {"ana": ["AAPL"]},
        })
        hist = [{"date": "2026-12-01", "ts": 1,
                 "totals": {"USD": {"value": 220, "cost": 200, "day": 3}}}]
        alarms = [{"ts": 2, "message": "AAPL üzerine çıktı"}]
        stats = {"date": datetime.date.today().isoformat(),
                 "counts": {"yahoo": 3}, "last_429": None}
        payload = sw.build_backup_payload(
            cfg, hist, alarms, stats, app_version="1.5.3", now=1700000000)
        parsed, error = sw.parse_backup_payload(payload, sw.PALETTES)
        self.assertIsNone(error)
        self.assertEqual(parsed["config"]["positions"]["AAPL"]["qty"], 2)
        self.assertEqual(parsed["history"][0]["totals"]["USD"]["value"], 220)
        self.assertEqual(parsed["alarm_history"][0]["message"],
                         "AAPL üzerine çıktı")
        self.assertEqual(parsed["api_stats"]["counts"]["yahoo"], 3)
        self.assertEqual(parsed["app_version"], "1.5.3")

    def test_backup_payload_rejects_wrong_file(self):
        parsed, error = sw.parse_backup_payload({"app": "other"}, sw.PALETTES)
        self.assertIsNone(parsed)
        self.assertIn("StockWidget", error)
        payload = sw.build_backup_payload(dict(sw.SETTINGS_DEFAULTS))
        payload["backup_version"] = 99
        parsed, error = sw.parse_backup_payload(payload, sw.PALETTES)
        self.assertIsNone(parsed)
        self.assertIn("yedek sürümü", error)

    def test_restore_backup_applies_state_and_writes_safety_copy(self):
        cfg = dict(sw.SETTINGS_DEFAULTS)
        cfg.update({
            "symbols": ["MSFT"],
            "positions": {"MSFT": {"qty": 3, "avg": 200}},
            "alarms": {}, "symbol_groups": {}, "symbol_colors": {},
            "watchlists": {},
        })
        hist = [{"date": "2026-12-01", "ts": 1,
                 "totals": {"USD": {"value": 600, "cost": 600, "day": 0}}}]
        payload = sw.build_backup_payload(
            cfg, hist, [{"ts": 2, "message": "alarm"}],
            app_version="1.5.3")
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = dict(sw.SETTINGS_DEFAULTS)
        app.history = []
        app.alarm_history = []
        app._api_stats = None
        app._alarm_state = {"MSFT": {"above": True}}
        app._alarm_msg = "stale"
        app.root = object()
        app.build_ui = mock.Mock()
        app._restore_position = mock.Mock()
        app._refresh_settings = mock.Mock()
        app.wake = threading.Event()
        app._force_refresh = False
        with tempfile.TemporaryDirectory() as tmp:
            backup_path = os.path.join(tmp, "backup.json")
            with open(backup_path, "w", encoding="utf-8") as f:
                json.dump(payload, f)
            patches = [
                mock.patch.object(sw, "DATA_DIR", tmp),
                mock.patch.object(sw, "CONFIG_FILE",
                                  os.path.join(tmp, "config.json")),
                mock.patch.object(sw, "HISTORY_FILE",
                                  os.path.join(tmp, "portfolio-history.json")),
                mock.patch.object(sw, "ALARM_HISTORY_FILE",
                                  os.path.join(tmp, "alarm-history.json")),
                mock.patch.object(sw, "API_STATS_FILE",
                                  os.path.join(tmp, "api_stats.json")),
                mock.patch.object(sw.filedialog, "askopenfilename",
                                  return_value=backup_path),
                mock.patch.object(sw.messagebox, "askyesno", return_value=True),
                mock.patch.object(sw.messagebox, "showinfo"),
            ]
            with patches[0], patches[1], patches[2], patches[3], patches[4], \
                    patches[5], patches[6], patches[7]:
                app.restore_backup()
                safety = [name for name in os.listdir(tmp)
                          if name.startswith("backup-before-restore-")]
                self.assertEqual(len(safety), 1)
                self.assertTrue(os.path.exists(os.path.join(tmp, "config.json")))
        self.assertEqual(app.cfg["symbols"], ["MSFT"])
        self.assertEqual(app.cfg["positions"]["MSFT"]["qty"], 3)
        self.assertEqual(app.history[0]["totals"]["USD"]["value"], 600)
        self.assertEqual(app.alarm_history[0]["message"], "alarm")
        self.assertEqual(app._alarm_state, {})
        self.assertEqual(app._alarm_msg, "")
        app.build_ui.assert_called_once_with()
        self.assertTrue(app.wake.is_set())

    def test_restore_config_failure_does_not_write_histories(self):
        payload = sw.build_backup_payload(dict(sw.SETTINGS_DEFAULTS))
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = dict(sw.SETTINGS_DEFAULTS)
        app.root = object()
        with tempfile.TemporaryDirectory() as tmp:
            backup_path = os.path.join(tmp, "backup.json")
            with open(backup_path, "w", encoding="utf-8") as f:
                json.dump(payload, f)
            with (
                mock.patch.object(sw, "DATA_DIR", tmp),
                mock.patch.object(sw, "CONFIG_FILE", os.path.join(tmp, "config.json")),
                mock.patch.object(sw, "write_config_file", return_value=False),
                mock.patch.object(sw, "save_history_file") as hist_mock,
                mock.patch.object(sw, "save_alarm_history_file") as alarm_mock,
                mock.patch.object(sw.filedialog, "askopenfilename", return_value=backup_path),
                mock.patch.object(sw.messagebox, "askyesno", return_value=True),
                mock.patch.object(sw.messagebox, "showwarning"),
            ):
                app.restore_backup()
        hist_mock.assert_not_called()
        alarm_mock.assert_not_called()

    def test_backup_metadata_is_validated(self):
        payload = sw.build_backup_payload(dict(sw.SETTINGS_DEFAULTS))
        payload["created_at"] = "not-a-date" + "x" * 500
        payload["app_version"] = "1" * 100
        parsed, error = sw.parse_backup_payload(payload, sw.PALETTES)
        self.assertIsNone(error)
        self.assertEqual(parsed["created_at"], "")
        self.assertEqual(len(parsed["app_version"]), 40)

    def test_restore_backup_deep_json_does_not_crash(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.root = object()
        with tempfile.TemporaryDirectory() as tmp:
            backup_path = os.path.join(tmp, "backup.json")
            with open(backup_path, "w", encoding="utf-8") as f:
                f.write("[" * 3000 + "]" * 3000)
            with (
                mock.patch.object(sw.filedialog, "askopenfilename", return_value=backup_path),
                mock.patch.object(sw.messagebox, "showwarning") as warn,
            ):
                app.restore_backup()
        warn.assert_called_once()

    def test_restore_backup_cancel_leaves_state(self):
        payload = sw.build_backup_payload(dict(sw.SETTINGS_DEFAULTS))
        app = sw.StockWidget.__new__(sw.StockWidget)
        before = dict(sw.SETTINGS_DEFAULTS)
        before["symbols"] = ["AAPL"]
        app.cfg = dict(before)
        app.root = object()
        with tempfile.TemporaryDirectory() as tmp:
            backup_path = os.path.join(tmp, "backup.json")
            with open(backup_path, "w", encoding="utf-8") as f:
                json.dump(payload, f)
            with mock.patch.object(sw.filedialog, "askopenfilename",
                                   return_value=backup_path), \
                    mock.patch.object(sw.messagebox, "askyesno",
                                      return_value=False), \
                    mock.patch.object(sw, "write_config_file") as write_mock:
                app.restore_backup()
        self.assertEqual(app.cfg, before)
        write_mock.assert_not_called()



class LegacyMigrationTest(unittest.TestCase):
    def test_legacy_config_is_copied_once(self):
        with tempfile.TemporaryDirectory() as d:
            legacy = os.path.join(d, "legacy-config.json")
            target = os.path.join(d, "data", "config.json")
            os.makedirs(os.path.dirname(target))
            with open(legacy, "w", encoding="utf-8") as f:
                json.dump({"theme": "slate", "symbols": ["ASELS.IS"]}, f)
            with mock.patch.object(sw, "CONFIG_FILE", target),                     mock.patch.object(sw, "LEGACY_CONFIG", legacy):
                sw.migrate_legacy_config()
                with open(target, encoding="utf-8") as f:
                    self.assertEqual(json.load(f)["theme"], "slate")

    def test_existing_config_wins_over_legacy(self):
        with tempfile.TemporaryDirectory() as d:
            legacy = os.path.join(d, "legacy-config.json")
            target = os.path.join(d, "config.json")
            with open(legacy, "w", encoding="utf-8") as f:
                json.dump({"theme": "slate"}, f)
            with open(target, "w", encoding="utf-8") as f:
                json.dump({"theme": "gece"}, f)
            with mock.patch.object(sw, "CONFIG_FILE", target),                     mock.patch.object(sw, "LEGACY_CONFIG", legacy):
                sw.migrate_legacy_config()
                with open(target, encoding="utf-8") as f:
                    self.assertEqual(json.load(f)["theme"], "gece")

    def test_copy_failure_is_silent(self):
        with tempfile.TemporaryDirectory() as d:
            legacy = os.path.join(d, "legacy-config.json")
            target = os.path.join(d, "config.json")
            with open(legacy, "w", encoding="utf-8") as f:
                json.dump({"theme": "slate"}, f)
            with mock.patch.object(sw, "CONFIG_FILE", target),                     mock.patch.object(sw, "LEGACY_CONFIG", legacy),                     mock.patch.object(sw.shutil, "copy2",
                                      side_effect=OSError("kilitli")):
                sw.migrate_legacy_config()
            self.assertFalse(os.path.exists(target))



class WatchlistTest(unittest.TestCase):
    """Takip listesi profili sözleşmeleri."""

    def test_switch_watchlist_replaces_symbols(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"symbols": ["AAA"],
                   "watchlists": {"ABD": ["AAPL", "MSFT"]},
                   "focus_symbol": "AAA", "focus_mode": True}
        app._render_keys = {}
        rebuilt = []
        app.build_ui = lambda: rebuilt.append(1)
        app._restore_position = lambda: None
        app.refresh_now = lambda: None
        with mock.patch.object(sw, "save_config") as save:
            app.switch_watchlist("ABD")
        self.assertEqual(app.cfg["symbols"], ["AAPL", "MSFT"])
        self.assertEqual(app.cfg["focus_symbol"], "")
        self.assertFalse(app.cfg["focus_mode"])
        save.assert_called_once()
        self.assertEqual(rebuilt, [1])

    def test_switch_watchlist_unknown_is_noop(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"symbols": ["AAA"], "watchlists": {}}
        app.build_ui = lambda: (_ for _ in ()).throw(AssertionError())
        app.switch_watchlist("yok")
        self.assertEqual(app.cfg["symbols"], ["AAA"])

    def test_delete_watchlist(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"watchlists": {"ABD": ["AAPL"], "Kripto": ["BTC-USD"]}}
        app._refresh_watchlist_menu = lambda: None
        with mock.patch.object(sw, "save_config"):
            app.delete_watchlist("ABD")
        self.assertEqual(list(app.cfg["watchlists"]), ["Kripto"])

    def test_watchlist_config_roundtrip(self):
        cfg = sw.normalize_config(
            {"watchlists": {"ABD": ["aapl", "MSFT"], "x	bad": ["A"]}},
            valid_themes=set(sw.PALETTES))
        self.assertEqual(cfg["watchlists"], {"ABD": ["AAPL", "MSFT"]})



if __name__ == "__main__":
    unittest.main()
