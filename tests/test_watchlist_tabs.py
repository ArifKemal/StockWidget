"""Başlık altı sekme şeridi, config normalizasyonu, atomik yazım ve canlı Tk testleri."""

from __future__ import annotations

import gc
import json
import os
import tempfile
import threading
import unittest
from unittest import mock

import config_store
import dialogs_palette
import i18n
import stock_widget as sw
import ui_kit
import watchlist_tabs


class WatchlistTabsPureTest(unittest.TestCase):
    def test_resolve_tabs_auto_empty_for_single_list_no_groups(self) -> None:
        cfg = {
            "tab_strip_mode": "auto",
            "symbols": ["AAPL", "MSFT"],
            "watchlists": {"Tek": ["AAPL", "MSFT"]},
            "symbol_groups": {},
        }
        mode, tabs = watchlist_tabs.resolve_tabs(cfg)
        self.assertEqual(mode, "")
        self.assertEqual(tabs, [])

    def test_resolve_tabs_auto_groups_when_under_two_watchlists(self) -> None:
        cfg = {
            "tab_strip_mode": "auto",
            "symbols": ["AAPL", "ASELS.IS", "MSFT"],
            "watchlists": {"Tek": ["AAPL", "MSFT"]},
            "symbol_groups": {"AAPL": "US", "ASELS.IS": "BIST"},
            "group_filter": "BIST",
        }
        mode, tabs = watchlist_tabs.resolve_tabs(cfg)
        self.assertEqual(mode, "groups")
        self.assertEqual([t["label"] for t in tabs], ["Tümü", "BIST", "US"])
        self.assertEqual([t["id"] for t in tabs], ["", "BIST", "US"])
        self.assertEqual([t["active"] for t in tabs], [False, True, False])
        self.assertTrue(all(t["kind"] == "group" for t in tabs))

    def test_resolve_tabs_auto_prefers_watchlists_when_two_or_more(self) -> None:
        cfg = {
            "tab_strip_mode": "auto",
            "symbols": ["BTC-USD", "ETH-USD"],
            "watchlists": {
                "US Tech": ["AAPL", "MSFT"],
                "Kripto": ["BTC-USD", "ETH-USD"],
            },
            "symbol_groups": {"BTC-USD": "Coin"},
        }
        mode, tabs = watchlist_tabs.resolve_tabs(cfg)
        self.assertEqual(mode, "watchlists")
        self.assertEqual([t["id"] for t in tabs], ["Kripto", "US Tech"])
        self.assertEqual([t["active"] for t in tabs], [True, False])
        self.assertTrue(all(t["kind"] == "watchlist" for t in tabs))

    def test_resolve_tabs_explicit_modes(self) -> None:
        cfg = {
            "symbols": ["AAPL", "ASELS.IS"],
            "watchlists": {"Ana": ["AAPL", "ASELS.IS"]},
            "symbol_groups": {"AAPL": "US"},
            "group_filter": "",
        }
        self.assertEqual(watchlist_tabs.resolve_tabs({**cfg, "tab_strip_mode": "off"}), ("", []))
        mode_w, tabs_w = watchlist_tabs.resolve_tabs({**cfg, "tab_strip_mode": "watchlists"})
        self.assertEqual(mode_w, "watchlists")
        self.assertEqual(len(tabs_w), 1)
        self.assertTrue(tabs_w[0]["active"])

        mode_g, tabs_g = watchlist_tabs.resolve_tabs({**cfg, "tab_strip_mode": "groups"})
        self.assertEqual(mode_g, "groups")
        self.assertEqual([t["label"] for t in tabs_g], ["Tümü", "US"])
        self.assertTrue(tabs_g[0]["active"])

    def test_fit_tabs_all_fit_and_narrow_overflow(self) -> None:
        tabs = [
            {"id": "", "label": "Tümü", "kind": "group", "active": True},
            {"id": "BIST", "label": "BIST", "kind": "group", "active": False},
            {"id": "US Tech", "label": "US Tech", "kind": "group", "active": False},
            {"id": "Kripto", "label": "Kripto", "kind": "group", "active": False},
        ]
        measure = lambda text: float(len(text) * 7)  # noqa: E731

        # Geniş kart: hepsi sığar, taşma yok
        vis_wide, ov_wide = watchlist_tabs.fit_tabs(
            tabs, max_width=340, measure_fn=measure, pad_x=7, gap=4, overflow_w=20
        )
        self.assertEqual(len(vis_wide), 4)
        self.assertEqual(ov_wide, [])

        # Dar kart (240px kart içi ~208px): sadece sığanlar + ⋯ taşma
        vis_narrow, ov_narrow = watchlist_tabs.fit_tabs(
            tabs, max_width=130, measure_fn=measure, pad_x=7, gap=4, overflow_w=20
        )
        self.assertGreaterEqual(len(vis_narrow), 1)
        self.assertGreaterEqual(len(ov_narrow), 1)
        self.assertEqual(vis_narrow + ov_narrow, tabs)
        used = sum(measure(t["label"]) + 14 for t in vis_narrow) + 4 * len(vis_narrow) + 20
        self.assertLessEqual(used, 130)

        # Çok dar genişlik: güvenli biçimde hepsi taşmaya gider
        vis_tiny, ov_tiny = watchlist_tabs.fit_tabs(
            tabs, max_width=15, measure_fn=measure, pad_x=7, gap=4, overflow_w=20
        )
        self.assertEqual(vis_tiny, [])
        self.assertEqual(ov_tiny, tabs)


class ConfigAndAtomicWriteTest(unittest.TestCase):
    def test_normalize_new_config_fields(self) -> None:
        defaults = config_store.normalize_config({}, sw.PALETTES)
        self.assertEqual(defaults["tab_strip_mode"], "auto")
        self.assertEqual(defaults["portfolio_base_currency"], "")
        self.assertEqual(defaults["treemap_color_mode"], "daily")

        valid = config_store.normalize_config(
            {
                "tab_strip_mode": "groups",
                "portfolio_base_currency": " try ",
                "treemap_color_mode": "pl",
            },
            sw.PALETTES,
        )
        self.assertEqual(valid["tab_strip_mode"], "groups")
        self.assertEqual(valid["portfolio_base_currency"], "TRY")
        self.assertEqual(valid["treemap_color_mode"], "pl")

        invalid = config_store.normalize_config(
            {
                "tab_strip_mode": "invalid",
                "portfolio_base_currency": "GBP",
                "treemap_color_mode": "unknown",
            },
            sw.PALETTES,
        )
        self.assertEqual(invalid["tab_strip_mode"], "auto")
        self.assertEqual(invalid["portfolio_base_currency"], "")
        self.assertEqual(invalid["treemap_color_mode"], "daily")

    def test_atomic_write_json_concurrent_threads_windows_safe(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sw-atomic-") as tmp:
            target = os.path.join(tmp, "concurrent.json")
            errors: list[Exception] = []
            results: list[bool] = []
            lock = threading.Lock()

            def worker(tid: int) -> None:
                try:
                    for step in range(15):
                        ok = config_store._atomic_write_json(
                            target, {"thread": tid, "step": step}
                        )
                        with lock:
                            results.append(ok)
                except Exception as exc:
                    with lock:
                        errors.append(exc)

            threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            self.assertEqual(errors, [])
            self.assertTrue(all(results))
            with open(target, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.assertIn("thread", data)
            self.assertIn("step", data)
            leftovers = [name for name in os.listdir(tmp) if name.endswith(".tmp")]
            self.assertEqual(leftovers, [])

    def test_i18n_new_translations(self) -> None:
        old_lang = i18n.get_language()
        try:
            i18n.set_language("en")
            self.assertEqual(i18n.tr("Sekme şeridi"), "Tab strip")
            self.assertEqual(i18n.tr("Kapalı"), "Off")
            self.assertEqual(
                i18n.tr("Sekme şeridinde liste / grup değiştir"),
                "Switch watchlist / group tab",
            )
            self.assertEqual(i18n.tr("Ayrı"), "Separate")
            self.assertEqual(i18n.tr("Günlük %"), "Daily %")
            self.assertEqual(i18n.tr("K/Z %"), "P/L %")
            self.assertEqual(i18n.tr("kur yok"), "no FX")
            self.assertEqual(i18n.tr("Baz para birimi"), "Base currency")
            self.assertEqual(i18n.tr("Grup: Tümü"), "Group: All")
            self.assertEqual(i18n.tr("Liste: US Tech"), "Watchlist: US Tech")
            self.assertEqual(i18n.tr("Kur 38.42"), "FX 38.42")
            self.assertEqual(
                i18n.tr("Alan: ağırlık · Renk: K/Z %"),
                "Area: weight · Color: P/L %",
            )
            self.assertEqual(
                i18n.tr("TRY · 3 varlık · Kur USD/TRY 38.42"),
                "TRY · 3 assets · FX USD/TRY 38.42",
            )
        finally:
            i18n.set_language(old_lang)


class WatchlistTabsLiveTkTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="sw-tabs-test-")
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

    def test_tab_strip_geometry_activation_palette_and_shortcuts(self) -> None:
        app = self._make_app()
        try:
            # 1) Tek liste + 0 grup -> şerit gizli (mevcut geometri %100 korunur)
            self.assertEqual(app._tab_strip_height(), 0)
            self.assertEqual(app._fx_rates, {})
            base_row0_y = app._row_y(0)
            base_h = app._row_height()

            # 2) Grup eklenince şerit görünür ve satır y-koordinatı tam olarak kayar
            app.cfg["symbols"] = ["AAPL", "MSFT", "ASELS.IS"]
            app.cfg["symbol_groups"] = {"AAPL": "US", "ASELS.IS": "BIST"}
            app.cfg["watchlists"] = {"US Tech": ["AAPL", "MSFT"]}
            app.build_ui()
            app.root.update()

            strip_h = app._tab_strip_height()
            self.assertGreater(strip_h, 0)
            self.assertEqual(app._row_y(0), base_row0_y + strip_h)
            self.assertEqual(app._drop_index(app._row_y(0)), 0)
            self.assertEqual(app._drop_index(app._row_y(1)), 1)
            self.assertGreater(len(app._tab_hits), 0)

            # Ctrl+1..9 ile sekme değiştir (index 1 -> "BIST", index 0 -> "")
            self.assertTrue(app._activate_tab_index(1))
            self.assertEqual(app.cfg["group_filter"], "BIST")
            self.assertEqual(app._view_symbols, ["ASELS.IS"])
            self.assertTrue(app._activate_tab_index(0))
            self.assertEqual(app.cfg["group_filter"], "")
            self.assertEqual(len(app._view_symbols), 3)
            self.assertFalse(app._activate_tab_index(99))

            # Odak modunda şerit gizlenir
            app.cfg["focus_mode"] = True
            app.cfg["focus_symbol"] = "AAPL"
            self.assertEqual(app._tab_strip_height(), 0)
            app.cfg["focus_mode"] = False
            app.cfg["focus_symbol"] = ""

            # 3) Ctrl+K komut paleti listeleri ve grupları içerir
            pal = app.toggle_command_palette()
            assert pal is not None
            labels = [lbl for lbl, _k, _fn in pal._palette_commands]  # type: ignore[attr-defined]
            self.assertIn("Liste: US Tech", labels)
            self.assertIn("Grup: Tümü", labels)
            self.assertIn("Grup: BIST", labels)
            self.assertIn("Grup: US", labels)
            pal.destroy()

            # 4) ? / F1 kısayol listesi Ctrl+1..9 içerir
            all_keys = [
                k for _grp, items in dialogs_palette._SHORTCUT_GROUPS for k, _desc in items
            ]
            self.assertIn("Ctrl+1..9", all_keys)

            # 5) Stüdyo Düzen sekmesinde Sekme şeridi "Kapalı" yapınca şerit kalkar
            studio = app.open_theme_studio(initial_tab="layout")
            app.root.update()
            studio._studio_state["layout"]["tab_strip_mode"] = "off"  # type: ignore[attr-defined]
            studio._studio_apply()  # type: ignore[attr-defined]
            app.root.update()
            self.assertEqual(app.cfg["tab_strip_mode"], "off")
            self.assertEqual(app._tab_strip_height(), 0)
            self.assertEqual(app._row_y(0), base_row0_y)
            self.assertLess(app._row_height(), base_h + strip_h)
        finally:
            self._close_app(app)

    def test_tab_click_overflow_menu_and_double_click_guard(self) -> None:
        app = self._make_app()
        try:
            app.cfg["card_width"] = 240
            app.cfg["symbols"] = ["AAPL", "MSFT"]
            app.cfg["watchlists"] = {
                "US Tech Leaders": ["AAPL", "MSFT"],
                "BIST 30 Endeks": ["ASELS.IS", "THYAO.IS"],
                "Kripto Sepeti": ["BTC-USD", "ETH-USD"],
                "Enerji & Emtia": ["XOM", "CVX"],
            }
            app.cfg["tab_strip_mode"] = "auto"
            app.build_ui()
            app.root.update()

            self.assertEqual(app._tab_mode, "watchlists")
            self.assertGreater(len(app._tab_hits), 1)
            # Dar kartta taşma ⋯ hapı görünmeli
            overflow_hits = [h for h in app._tab_hits if h[4].get("kind") == "overflow"]
            self.assertEqual(len(overflow_hits), 1)

            # İlk sekmeye tıklama watchlists arasında geçiş yapar (BIST 30 Endeks)
            x1, y1, x2, y2, first_tab = app._tab_hits[0]
            cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            ev = mock.Mock(x=cx, y=cy, x_root=100, y_root=100)
            with mock.patch.object(app, "refresh_now"):
                app._press(ev)
                app._release(ev)
            self.assertEqual(app.cfg["symbols"], app.cfg["watchlists"][first_tab["id"]])

            # Sekmeye çift tıklama sembol editörünü açmamalı
            with mock.patch.object(app, "open_symbol_editor") as edit_mock:
                app._on_double_click(ev)
                edit_mock.assert_not_called()

            # Taşma ⋯ hapına tıklama watchlist menüsünü açar
            ox1, oy1, ox2, oy2, _ov = [
                h for h in app._tab_hits if h[4].get("kind") == "overflow"
            ][0]
            oev = mock.Mock(x=(ox1 + ox2) / 2.0, y=(oy1 + oy2) / 2.0, x_root=120, y_root=120)
            with mock.patch.object(app.watchlist_menu, "tk_popup") as popup_mock:
                app._press(oev)
                app._release(oev)
                popup_mock.assert_called_once_with(120, 120)
        finally:
            self._close_app(app)

    def test_spark_cache_lru_and_cursor_guard(self) -> None:
        app = self._make_app()
        try:
            # 1) _spark_cache LRU: 64 sınırı aşıldığında yeni kullanılan anahtar korunur
            if sw.PIL_AVAILABLE:
                app.cfg["symbols"] = ["AAPL"]
                app.build_ui()
                app.root.update()
                sw_px, sh_px = app.s(72), app.ro(16)
                # 64 farklı seri doldur (key_0 .. key_63)
                hot_spark = [100.0, 101.0, 102.0]
                info_hot = {
                    "price": 102.0,
                    "prev_close": 100.0,
                    "change_pct": 2.0,
                    "spark": hot_spark,
                    "currency": "USD",
                    "name": "Apple",
                }
                app._render_row("AAPL", info_hot)
                hot_key = (tuple(hot_spark), sw_px, sh_px, sw.GREEN)
                self.assertIn(hot_key, app._spark_cache)
                # 63 ek sentetik girdi ekle (toplam 64)
                for idx in range(63):
                    app._spark_cache[("synthetic", idx)] = object()
                self.assertEqual(len(app._spark_cache), 64)
                # hot_spark tekrar kullanıldığında LRU sonuna taşınmalı
                app._render_keys.clear()
                app._render_row("AAPL", info_hot)
                # 65. yeni seri eklendiğinde en eski sentetik silinir, hot_key kalır!
                new_spark = [200.0, 205.0, 210.0]
                app._render_row("AAPL", {**info_hot, "price": 210.0, "spark": new_spark})
                self.assertEqual(len(app._spark_cache), 64)
                self.assertIn(hot_key, app._spark_cache)
                self.assertNotIn(("synthetic", 0), app._spark_cache)

            # 2) Cursor guard: aynı satırda art arda hareketlerde canvas.config tekrar çağrılmaz
            app.cfg["symbols"] = ["AAPL", "MSFT"]
            app.build_ui()
            app.root.update()
            row0_mid = (app.row_bounds[0][0] + app.row_bounds[0][1]) // 2
            with mock.patch.object(app.canvas, "config", wraps=app.canvas.config) as cfg_mock:
                app._on_motion(mock.Mock(x=app.PAD + 10, y=row0_mid))
                app._on_motion(mock.Mock(x=app.PAD + 12, y=row0_mid))
                app._on_motion(mock.Mock(x=app.PAD + 15, y=row0_mid))
                self.assertEqual(cfg_mock.call_count, 1)
                app._on_leave()
                app._on_leave()
                self.assertEqual(cfg_mock.call_count, 2)
        finally:
            self._close_app(app)

    def test_unified_main_card_portfolio_stats_with_base_currency(self) -> None:
        app = self._make_app()
        try:
            app.cfg["symbols"] = ["AAPL", "ASELS.IS"]
            app.cfg["positions"] = {
                "AAPL": {"qty": 2.0, "avg": 100.0, "currency": "USD"},
                "ASELS.IS": {"qty": 10.0, "avg": 50.0, "currency": "TRY"},
            }
            app.last = {
                "AAPL": {
                    "price": 110.0,
                    "prev_close": 100.0,
                    "change_pct": 10.0,
                    "currency": "USD",
                    "name": "Apple",
                },
                "ASELS.IS": {
                    "price": 60.0,
                    "prev_close": 55.0,
                    "change_pct": 9.09,
                    "currency": "TRY",
                    "name": "Aselsan",
                },
            }

            # Baz "" (ayrı): karışık para birimi davranışı korunur
            app.cfg["portfolio_base_currency"] = ""
            ok_sep, _v, _c, _d, _cur, mixed_sep = app._portfolio_stats()
            self.assertTrue(ok_sep)
            self.assertTrue(mixed_sep)

            # Baz "TRY" + injected _fx_rates: tek TRY toplam + günlük değişim
            app.cfg["portfolio_base_currency"] = "TRY"
            app._fx_rates = {"USDTRY": 40.0}
            ok_u, val_u, cost_u, day_u, cur_u, mixed_u = app._portfolio_stats()
            self.assertTrue(ok_u)
            self.assertFalse(mixed_u)
            self.assertEqual(cur_u, "TRY")
            # AAPL: 2*110*40 = 8800 TRY + ASELS: 10*60 = 600 TRY -> 9400 TRY
            self.assertAlmostEqual(val_u, 9400.0, places=2)
            # Cost: 2*100*40 = 8000 + 10*50 = 500 -> 8500 TRY
            self.assertAlmostEqual(cost_u, 8500.0, places=2)
            # Day: 2*(110-100)*40 = 800 + 10*(60-55) = 50 -> 850 TRY
            self.assertAlmostEqual(day_u, 850.0, places=2)

            # Kart alt şeridi hatasız çizilir
            app.build_ui()
            app.root.update()
            pf_texts = [
                app.canvas.itemcget(item, "text")
                for item in app.canvas.find_withtag("pf")
                if app.canvas.type(item) == "text"
            ]
            self.assertTrue(any("%" in t for t in pf_texts), pf_texts)

            # Kur yoksa güvenle ayrı kovaya (mixed=True) geri düşer
            app._fx_rates = {}
            ok_fb, _v2, _c2, _d2, _cur2, mixed_fb = app._portfolio_stats()
            self.assertTrue(ok_fb)
            self.assertTrue(mixed_fb)
        finally:
            self._close_app(app)


if __name__ == "__main__":
    unittest.main()
