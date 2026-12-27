"""Tema & Düzen Stüdyosu (theme_engine + config + canlı UI) birim testleri."""

from __future__ import annotations

import gc
import os
import tempfile
import unittest
from unittest import mock

import config_store
import i18n
import stock_widget as sw
import theme_engine
import ui_kit


class ThemeEngineTest(unittest.TestCase):
    def test_hex_and_contrast_helpers(self) -> None:
        self.assertEqual(theme_engine.normalize_hex("4C8DFF"), "#4c8dff")
        self.assertEqual(theme_engine.normalize_hex(" #AbCdEf "), "#abcdef")
        self.assertIsNone(theme_engine.normalize_hex("#123"))
        self.assertIsNone(theme_engine.normalize_hex("not-hex"))

        ratio, level = theme_engine.wcag_level("#ffffff", "#000000")
        self.assertAlmostEqual(ratio, 21.0, places=1)
        self.assertEqual(level, "AAA")

        low_ratio, low_level = theme_engine.wcag_level("#777777", "#666666")
        self.assertLess(low_ratio, 4.5)
        self.assertEqual(low_level, "LOW")

    def test_derive_palette_dark_and_light_and_overrides(self) -> None:
        dark = theme_engine.derive_palette(
            {
                "card": "#101218",
                "fg": "#f0f2f5",
                "accent": "#3b82f6",
                "green": "#22c55e",
                "red": "#ef4444",
                "amber": "#f59e0b",
            }
        )
        self.assertEqual(set(dark.keys()), set(theme_engine.THEME_TOKEN_KEYS))
        for val in dark.values():
            self.assertTrue(theme_engine.is_valid_hex(val), val)
        # Koyu arka planda raised, card'dan biraz daha açık olmalı
        self.assertGreater(
            theme_engine.relative_luminance(dark["raised"]),
            theme_engine.relative_luminance(dark["card"]),
        )

        light = theme_engine.derive_palette(
            {
                "card": "#f6f7fa",
                "fg": "#111827",
                "accent": "#2563eb",
                "green": "#16a34a",
                "red": "#dc2626",
                "amber": "#d97706",
            },
            overrides={"divider": "#aabbcc", "bad_key": "#000000", "hover": "invalid"},
        )
        self.assertEqual(light["divider"], "#aabbcc")
        self.assertNotIn("bad_key", light)
        self.assertTrue(theme_engine.is_valid_hex(light["hover"]))
        # Açık arka planda raised, card'dan biraz daha koyu olmalı
        self.assertLess(
            theme_engine.relative_luminance(light["raised"]),
            theme_engine.relative_luminance(light["card"]),
        )

    def test_slugify_and_clean_custom_themes_cap(self) -> None:
        self.assertEqual(theme_engine.slugify_theme_name("Gece ÖZEL 2!"), "custom:gece-ozel-2")
        self.assertEqual(theme_engine.slugify_theme_name("   "), "custom:ozel")

        raw = {
            f"custom:t{i}": {
                "label": f"Tema {i}",
                "palette": {"card": "#111111", "fg": "#eeeeee"},
            }
            for i in range(25)
        }
        raw["bad_entry"] = "not-a-dict"  # type: ignore[assignment]
        cleaned = theme_engine.clean_custom_themes(raw)
        self.assertEqual(len(cleaned), theme_engine.MAX_CUSTOM_THEMES)
        for k, entry in cleaned.items():
            self.assertTrue(k.startswith("custom:"))
            self.assertEqual(set(entry["palette"].keys()), set(theme_engine.THEME_TOKEN_KEYS))

    def test_json_export_import_roundtrip_and_errors(self) -> None:
        pal = theme_engine.derive_palette({"card": "#0e141b", "fg": "#e6f1ff", "accent": "#00d4ff"})
        blob = theme_engine.export_theme_json("Nordic Ice", pal)
        label, loaded, err = theme_engine.import_theme_json(blob)
        self.assertIsNone(err)
        self.assertEqual(label, "Nordic Ice")
        self.assertEqual(loaded, pal)

        for bad in ("", "{broken", "[]", '{"label":"x"}'):
            lbl, p2, e2 = theme_engine.import_theme_json(bad)
            self.assertIsNone(lbl)
            self.assertIsNone(p2)
            self.assertIsNotNone(e2)


class StudioConfigTest(unittest.TestCase):
    def test_normalize_config_custom_theme_and_layout_bounds(self) -> None:
        raw = {
            "theme": "custom:nord",
            "custom_themes": {
                "custom:nord": {
                    "label": "Nord",
                    "palette": {"card": "#2e3440", "fg": "#eceff4", "accent": "#88c0d0"},
                }
            },
            "card_width": 999,
            "corner_radius": -5,
            "badge_style": "square",
            "ui_font_family": "  Calibri  ",
            "mono_font_family": "Consolas",
            "show_sparkline": False,
            "show_company_name": "off",
        }
        cfg = config_store.normalize_config(raw, sw.PALETTES)
        self.assertEqual(cfg["theme"], "custom:nord")
        self.assertIn("custom:nord", cfg["custom_themes"])
        self.assertEqual(cfg["card_width"], 380)
        self.assertEqual(cfg["corner_radius"], 0)
        self.assertEqual(cfg["badge_style"], "square")
        self.assertEqual(cfg["ui_font_family"], "Calibri")
        self.assertEqual(cfg["mono_font_family"], "Consolas")
        self.assertFalse(cfg["show_sparkline"])
        self.assertFalse(cfg["show_company_name"])
        self.assertTrue(cfg["show_row_pl"])

    def test_backup_payload_preserves_custom_themes(self) -> None:
        cfg = config_store.normalize_config(
            {
                "theme": "custom:gold",
                "custom_themes": {
                    "custom:gold": {
                        "label": "Midnight Gold",
                        "palette": {"card": "#12100d", "fg": "#fff7e6", "accent": "#f5b700"},
                    }
                },
                "card_width": 340,
                "badge_style": "minimal",
            },
            sw.PALETTES,
        )
        payload = config_store.build_backup_payload(cfg, app_version="1.9.1")
        parsed, err = config_store.parse_backup_payload(payload, sw.PALETTES)
        self.assertIsNone(err)
        assert parsed is not None
        parsed_cfg = parsed["config"]
        self.assertEqual(parsed_cfg["theme"], "custom:gold")
        self.assertIn("custom:gold", parsed_cfg["custom_themes"])
        self.assertEqual(parsed_cfg["card_width"], 340)
        self.assertEqual(parsed_cfg["badge_style"], "minimal")


class StudioLiveUiTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="sw-studio-test-")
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

    def test_live_preview_cancel_reverts_and_save_persists(self) -> None:
        app = self._make_app()
        try:
            orig_card = sw.CARD
            orig_width = app.cfg["card_width"]

            # 1) Canlı önizleme + İptal -> tamamen geri almalı
            dlg = app.open_theme_studio()
            app.root.update()
            dlg._studio_set_color("card", "#221133", True)  # type: ignore[attr-defined]
            dlg._studio_apply_preset("minimal")  # type: ignore[attr-defined]
            app.root.update()
            self.assertEqual(sw.CARD, "#221133")
            self.assertEqual(app.cfg["card_width"], 244)
            self.assertEqual(app.cfg["badge_style"], "minimal")

            dlg._studio_cancel()  # type: ignore[attr-defined]
            app.root.update()
            self.assertEqual(sw.CARD, orig_card)
            self.assertEqual(app.cfg["card_width"], orig_width)
            self.assertEqual(app.cfg["badge_style"], "pill")

            # 2) Özel tema + Trader şablonu kaydet -> config'e ve Ctrl+K'ya yansımalı
            dlg2 = app.open_theme_studio(initial_tab="layout")
            app.root.update()
            dlg2._studio_apply_preset("trader")  # type: ignore[attr-defined]
            dlg2._studio_switch_tab("theme")  # type: ignore[attr-defined]
            dlg2._studio_set_color("card", "#0d1b2a", True)  # type: ignore[attr-defined]
            dlg2._studio_set_color("accent", "#e0aaff", True)  # type: ignore[attr-defined]
            dlg2._studio_apply()  # type: ignore[attr-defined]
            app.root.update()

            self.assertTrue(app.cfg["theme"].startswith("custom:"))
            self.assertEqual(app.cfg["card_width"], 352)
            self.assertEqual(app.cfg["badge_style"], "square")
            self.assertEqual(sw.CARD, "#0d1b2a")

            # Ctrl+K paletinde hem Stüdyo hem de yeni özel tema yer almalı
            pal_dlg = app.toggle_command_palette()
            assert pal_dlg is not None
            labels = [lbl for lbl, _k, _fn in pal_dlg._palette_commands]  # type: ignore[attr-defined]
            self.assertIn("Tema & Düzen Stüdyosu", labels)
            self.assertTrue(
                any(lbl.startswith("Tema: ") and "Özel" in lbl or "Custom" in lbl for lbl in labels),
                labels,
            )
            pal_dlg.destroy()

            # EN çevirisi doğrulama
            i18n.set_language("en")
            self.assertEqual(i18n.tr("Tema & Düzen Stüdyosu"), "Theme & Layout Studio")
            self.assertEqual(i18n.tr("Uygula ve Kaydet"), "Apply & Save")
            self.assertEqual(
                i18n.tr("Özel tema hazır: Midnight"), "Custom theme ready: Midnight"
            )
        finally:
            self._close_app(app)


if __name__ == "__main__":
    unittest.main()
