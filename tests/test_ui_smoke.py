"""Gerçek Tk ile UI duman testleri — ağ erişimi yok, tepsi kapalı.

Bu testler `StockWidget`'i gerçekten kurar; diyalogların açıldığını,
çizim yollarının hatasız çalıştığını ve görsel sözleşmelerin (yükseklik
uyumu, dilim sayısı, palet erişimi) korunduğunu doğrular. Manuel doğrulama
scriptlerinin otomatikleşmiş halidir; coverage'ın UI tarafını besler.
"""

import os
import shutil
import tempfile
import unittest
from unittest import mock

_SMOKE_IMPORT_DIR = tempfile.mkdtemp(prefix="sw-ui-smoke-init-")
os.environ.setdefault("SW_DATA_DIR", _SMOKE_IMPORT_DIR)
os.environ.setdefault("SW_DISABLE_TRAY", "1")
os.environ.setdefault("SW_INSTANCE_SUFFIX", "testsmoke")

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


def _app():
    app = sw.StockWidget.__new__(sw.StockWidget)
    # Duman testi ağa çıkmasın: örnek özniteliği metodu gölgeler ve
    # __init__ içindeki Thread(target=self.fetch_loop) hiç-op alır.
    app.fetch_loop = lambda: None  # type: ignore[method-assign]
    sw.StockWidget.__init__(app)
    app.cfg["symbols"] = ["AAPL", "MSFT", "NVDA"]
    app.last = {
        "AAPL": {"price": 150.0, "change_pct": 1.2, "currency": "USD",
                 "spark": [148, 149, 150, 151, 152],
                 "spark_times": [1, 2, 3, 4, 5],
                 "spark_volumes": [100, 110, 105, 120, 500],
                 "ext_session": None},
        "MSFT": {"price": 300.0, "change_pct": -0.8, "currency": "USD",
                 "spark": [302, 301, 300, 299, 298],
                 "spark_times": [1, 2, 3, 4, 5],
                 "spark_volumes": [90, 95, 100, 98, 97],
                 "ext_session": None},
        "NVDA": {"price": 500.0, "change_pct": 2.1, "currency": "USD",
                 "spark": [490, 495, 500, 505, 510],
                 "spark_times": [1, 2, 3, 4, 5],
                 "spark_volumes": [200, 210, 190, 220, 230],
                 "ext_session": None},
    }
    return app


def tearDownModule():
    shutil.rmtree(_SMOKE_IMPORT_DIR, ignore_errors=True)


class UiSmokeTest(unittest.TestCase):
    def setUp(self):
        # Gerçek %APPDATA%\StockWidget yapılandırmasına asla dokunma!
        self._tmp_dir = tempfile.mkdtemp(prefix="sw-ui-smoke-")
        self._patches = [mock.patch.object(sw, "DATA_DIR", self._tmp_dir)]
        for attr, fname in _PATH_FILES:
            self._patches.append(
                mock.patch.object(sw, attr, os.path.join(self._tmp_dir, fname))
            )
        for p in self._patches:
            p.start()
        self.app = _app()

    def tearDown(self):
        try:
            self.app.stop_flag.set()
            sw.cancel_after_events(self.app.root)
            sw.release_tk_variables(self.app)
            self.app.root.destroy()
        except Exception:
            pass
        for p in reversed(self._patches):
            p.stop()
        shutil.rmtree(self._tmp_dir, ignore_errors=True)

    def pump(self, rounds=4):
        for _ in range(rounds):
            self.app.root.update()

    def test_popups_open_close(self):
        """Tüm sağ tık diyalogları hatasız açılır."""
        for name in ("open_settings_editor", "open_symbol_editor",
                     "open_group_editor", "open_portfolio_editor",
                     "open_alarm_editor", "open_portfolio_allocation",
                     "open_correlation_matrix"):
            with self.subTest(dialog=name):
                win = getattr(self.app, name)()
                self.pump()
                self.assertTrue(win.winfo_width() > 100)
                win.destroy()

    def test_alarm_editor_height_fits_content(self):
        """Alarm diyaloğu sabit devasa boşluk bırakmamalı."""
        win = self.app.open_alarm_editor()
        self.pump(8)
        # 3 sembol satırı + başlık + altlık: 565 px sabit yükseklik kalmamalı
        self.assertLess(win.winfo_height(), 450)
        win.destroy()

    def test_group_editor_height_fits_content(self):
        win = self.app.open_group_editor()
        self.pump(8)
        self.assertLess(win.winfo_height(), 350)
        win.destroy()

    def test_alloc_pie_full_circle_single_symbol(self):
        """Tek dilimli pasta tk tam-tur quirk'üne rağmen oval çizer."""
        self.app.cfg["alloc_chart"] = "pie"
        self.app.cfg["positions"] = {"AAPL": {"qty": 2, "avg": 100.0}}
        self.app.last.pop("MSFT", None)
        self.app.last.pop("NVDA", None)
        self.app.cfg["positions"] = {"AAPL": {"qty": 2, "avg": 100.0}}
        win = self.app.open_portfolio_allocation()
        self.pump()
        ovals = images = 0
        for item in win.winfo_children():
            if item.winfo_class() == "Canvas":
                for iid in item.find_all():
                    kind = item.type(iid)
                    if kind == "oval":
                        ovals += 1
                    elif kind == "image":
                        images += 1
        win.destroy()
        self.assertTrue(images >= 1 or ovals >= 2)  # PIL donut ya da tk oval yedeği

    def test_alloc_pie_multi_symbol_arcs(self):
        self.app.cfg["alloc_chart"] = "pie"
        self.app.cfg["positions"] = {
            "AAPL": {"qty": 2, "avg": 100.0},
            "MSFT": {"qty": 1, "avg": 250.0},
        }
        win = self.app.open_portfolio_allocation()
        self.pump()
        arcs = 0
        for item in win.winfo_children():
            if item.winfo_class() == "Canvas":
                for iid in item.find_all():
                    if item.type(iid) == "arc":
                        arcs += 1
        win.destroy()
        self.assertGreaterEqual(arcs, 2)

    def test_alloc_chart_palette_independent(self):
        """Grafik renkleri sembol renklerinden bağımsız kategorik palet."""
        self.assertTrue(sw.CHART_PALETTE)
        self.assertGreaterEqual(len(sw.CHART_PALETTE), 5)

    def test_command_palette_opens_and_toggles(self):
        dlg = self.app.toggle_command_palette()
        self.assertIsNotNone(dlg)
        self.pump()
        self.assertTrue(dlg.winfo_width() > 200)
        # ikinci çağrı kapatır
        again = self.app.toggle_command_palette()
        self.assertIsNone(again)

    def test_compare_uses_local_spark_for_watchlist_symbol(self):
        """1G + liste sembolü: ağ isteği olmadan bench dolar."""
        self.app.build_ui()
        self.pump()
        self.app.open_detail("AAPL")
        panel = self.app._detail
        self.assertIsNotNone(panel)
        panel.compare_sym_var.set("MSFT")
        panel.compare_var.set(True)
        panel.tf = "1D"
        panel._ensure_bench()
        self.assertIn("MSFT:1D", panel.bench)
        self.assertEqual(panel.bench["MSFT:1D"]["closes"],
                         [302, 301, 300, 299, 298])
        self.assertIsNone(panel.bench_loading)
        panel.close(animate=False)

    def test_menu_top_level_compact(self):
        """Ana menü 15'ten az tıklanabilir öğe içermeli (alt menülerde)."""
        menu = self.app.menu
        count = 0
        for i in range(menu.index("end") + 1):
            if menu.type(i) in ("command", "cascade", "checkbutton"):
                count += 1
        self.assertLessEqual(count, 15)
        self.assertGreaterEqual(self.app.portfolio_menu.index("end"), 3)
        self.assertGreaterEqual(self.app.alarm_menu.index("end"), 2)

    def test_detail_panel_renders_after_split(self):
        """detail_panel modülüne taşınan sınıf gerçek Tk'de çizilir."""
        self.app.build_ui()
        self.pump()
        self.app.open_detail("AAPL")
        panel = self.app._detail
        self.assertIsNotNone(panel)
        self.pump(6)
        items = panel.canvas.find_all()
        self.assertTrue(items)
        panel.close(animate=False)

    def test_detail_panel_oscillators_default_off_and_short_zoom(self):
        """Osilatörler varsayılan kapalı; açılıp <20 bara zoomlanınca da çizilir."""
        import i18n

        closes = [150.0 + (i % 9) * 0.4 - (i % 4) * 0.2 for i in range(60)]
        self.app.last["AAPL"]["spark"] = closes
        self.app.last["AAPL"]["spark_times"] = [1_700_000_000 + i * 300 for i in range(60)]
        self.app.last["AAPL"]["spark_volumes"] = [100 + i * 5 for i in range(60)]
        self.app.build_ui()
        self.pump()
        self.app.open_detail("AAPL")
        panel = self.app._detail
        self.assertIsNotNone(panel)
        self.assertFalse(panel.osc_rsi_var.get())
        self.assertFalse(panel.osc_macd_var.get())
        base_h = panel.HEIGHT

        panel.osc_rsi_var.set(True)
        panel.osc_macd_var.set(True)
        panel._toggle_osc()
        self.assertEqual(panel.HEIGHT, base_h + 64)

        # Kısa zoom (<20 görünür bar): tam seriden hesaplanan RSI/MACD çizilmeli.
        panel.zoom["1D"] = (0.85, 1.0)
        panel.render()
        self.pump(4)
        self.assertIsNotNone(panel._plot)
        self.assertLess(panel._plot["n"], 20)
        texts = [
            panel.canvas.itemcget(iid, "text")
            for iid in panel.canvas.find_all()
            if panel.canvas.type(iid) == "text"
        ]
        self.assertIn("RSI", texts)
        self.assertIn("MACD", texts)
        # Osilatör açıkken hover okuma çubuğu eksen bandında (chov) çizilir ve ID'ler yeniden kullanılır
        panel._draw_hover(1)
        self.assertTrue(panel.canvas.find_withtag("chov"))
        ids_before = (panel._hov_items["hline"], panel._hov_items["vline"], panel._hov_items["dot"])
        panel._draw_hover(2)
        ids_after = (panel._hov_items["hline"], panel._hov_items["vline"], panel._hov_items["dot"])
        self.assertEqual(ids_before, ids_after)
        # İngilizce çeviriler tanımlı
        prev_lang = i18n.get_language()
        try:
            i18n.set_language("en")
            self.assertEqual(i18n.tr("RSI paneli"), "RSI panel")
            self.assertEqual(i18n.tr("MACD paneli"), "MACD panel")
            self.assertEqual(i18n.tr("Seans bantları"), "Session bands")
            self.assertEqual(i18n.tr("↑ hedef $250.00"), "↑ target $250.00")
            self.assertEqual(i18n.tr("↓ maliyet $185.40"), "↓ cost $185.40")
        finally:
            i18n.set_language(prev_lang)
        panel.close(animate=False)

    def test_detail_panel_visual_overlays_candle_and_ticks(self):
        """VWAP/seans bantları varsayılan kapalı; açılınca + mumda SMA/prev + tikler ve dış hedef okları çizilir."""
        import datetime
        from zoneinfo import ZoneInfo

        et = ZoneInfo("America/New_York")
        base_dt = datetime.datetime(2026, 12, 15, 8, 30, tzinfo=et)
        closes = [150.0 + (i % 10) * 0.5 for i in range(40)]
        ohlc = [(c - 0.2, c + 0.4, c - 0.4, c) for c in closes]
        times = [(base_dt + datetime.timedelta(minutes=15 * i)).timestamp() for i in range(40)]
        vols = [1000 + i * 50 for i in range(40)]
        self.app.last["AAPL"].update({
            "exchange": "NasdaqGS",
            "timezone": "America/New_York",
            "prev_close": 151.0,
            "open": 150.5,
            "day_low": 149.0,
            "day_high": 155.5,
            "low_52w": 120.0,
            "high_52w": 200.0,
            "spark": closes,
            "spark_ohlc": ohlc,
            "spark_times": times,
            "spark_volumes": vols,
        })
        self.app.cfg["positions"] = {
            "AAPL": {"qty": 5, "avg": 130.0, "target": 180.0}
        }
        self.app.build_ui()
        self.pump()
        self.app.open_detail("AAPL")
        panel = self.app._detail
        self.assertIsNotNone(panel)
        # Kural gereği yeni katmanlar varsayılan kapalı
        self.assertFalse(panel.vwap_var.get())
        self.assertFalse(panel.session_bands_var.get())
        # Range bar tikleri + aralık dışı maliyet/hedef okları çizilir
        self.assertTrue(panel.canvas.find_withtag("rangetick"))
        pos_texts = [
            panel.canvas.itemcget(iid, "text")
            for iid in panel.canvas.find_withtag("posline")
            if panel.canvas.type(iid) == "text"
        ]
        self.assertTrue(any(t.startswith("↑ hedef") for t in pos_texts))
        self.assertTrue(any(t.startswith("↓ maliyet") for t in pos_texts))

        # Mum modunda VWAP + Seans bantları + SMA20 + önceki kapanış çizgisi
        panel.mode = "candle"
        panel.sma_var.set(True)
        panel.vwap_var.set(True)
        panel.session_bands_var.set(True)
        panel.render()
        self.pump(4)
        self.assertTrue(panel.canvas.find_withtag("sessionband"))
        self.assertTrue(panel.canvas.find_withtag("prevclose"))
        self.assertTrue(panel.canvas.find_withtag("smaline"))
        self.assertTrue(panel.canvas.find_withtag("vwapline"))
        panel.close(animate=False)

    def test_cyberpunk_themes_registered_and_render_in_settings(self):
        """Neon/Siber/Synth/Blade temaları tam palet anahtarlı, Ayarlar'da görünür ve uygulanır."""
        import i18n

        base_keys = set(sw.PALETTES["gece"].keys())
        for key in ("neon", "siber", "synth", "blade"):
            self.assertIn(key, sw.PALETTES)
            self.assertIn(key, sw.THEME_ORDER)
            self.assertIn(key, sw.THEME_LABEL)
            self.assertEqual(set(sw.PALETTES[key].keys()), base_keys)
            self.app.set_theme(key)
            self.assertEqual(self.app.cfg["theme"], key)
            self.assertEqual(sw.CARD, sw.PALETTES[key]["card"])
            self.assertEqual(sw.ACCENT, sw.PALETTES[key]["accent"])

        dlg = self.app.open_settings_editor()
        self.pump(6)
        self.assertLessEqual(dlg.winfo_reqwidth(), dlg.winfo_width() + 1)
        dlg.destroy()

        prev_lang = i18n.get_language()
        try:
            i18n.set_language("en")
            self.assertEqual(i18n.tr("Neon"), "Neon")
            self.assertEqual(i18n.tr("Siber"), "Cyber")
            self.assertEqual(i18n.tr("Synth"), "Synth")
            self.assertEqual(i18n.tr("Blade"), "Blade")
        finally:
            i18n.set_language(prev_lang)

    def test_cashflow_editor_opens_and_reuses_window(self):
        """Nakit ve temettü/realize defteri diyaloğu mevcut kayıtlarla açılır."""
        self.app.cfg["cash"] = {"USD": 1250.0, "TRY": 5000.0}
        self.app.cfg["dividends"] = [
            {"date": "2026-12-01", "symbol": "AAPL", "amount": 25.0, "currency": "USD"}
        ]
        self.app.cfg["realized"] = [
            {"date": "2026-12-02", "symbol": "MSFT", "amount": 120.5, "currency": "USD"}
        ]
        dlg = self.app.open_portfolio_cashflow_editor()
        self.pump(6)
        self.assertGreater(dlg.winfo_width(), 200)
        # İkinci çağrı aynı pencereyi öne getirir
        same = self.app.open_portfolio_cashflow_editor()
        self.assertIs(same, dlg)
        dlg.destroy()

    def test_fundamentals_panel_opens_and_fills(self):
        """Temel veri penceresi ağa çıkmadan açılır, veri ve hata durumlarını doldurur."""
        sample = {
            "currency": "USD",
            "pe": 31.4,
            "forward_pe": 27.2,
            "market_cap": 3_400_000_000_000,
            "dividend_yield": 0.0048,
            "beta": 1.24,
            "sector": "Technology",
            "industry": "Consumer Electronics",
        }
        self.app.build_ui()
        self.pump()
        self.app.open_detail("AAPL")
        panel = self.app._detail
        self.assertIsNotNone(panel)
        with mock.patch.object(sw, "fetch_fundamentals", return_value=sample):
            panel._open_fundamentals()
            self.pump(4)
            # İkinci çağrı mevcut diyaloğu öne getirir
            panel._open_fundamentals()
            panel._fill_fundamentals(sample)
            self.assertEqual(panel._fund_rows["pe"].cget("text"), "31.40")
            self.assertEqual(panel._fund_rows["beta"].cget("text"), "1.24")
            self.assertEqual(panel._fund_rows["sector"].cget("text"), "Technology")
            panel._fill_fundamentals(None)
            self.assertEqual(panel._fund_rows["pe"].cget("text"), "—")
            if panel._fund_dialog and panel._fund_dialog.winfo_exists():
                panel._fund_dialog.destroy()
        panel.close(animate=False)

    def test_theme_dataclass_and_chart_overlay_persistence(self):
        """Tipli Theme nesnesi senkron kalır ve grafik katmanı tercihleri hatırlanır."""
        self.app.set_theme("blade")
        self.assertIsInstance(self.app.theme, sw.Theme)
        self.assertEqual(self.app.theme.card, sw.PALETTES["blade"]["card"])
        self.assertEqual(self.app.theme.accent, sw.ACCENT)

        self.app.build_ui()
        self.pump()
        self.app.open_detail("AAPL")
        panel = self.app._detail
        self.assertIsNotNone(panel)
        self.assertFalse(panel.vwap_var.get())
        self.assertFalse(panel.osc_rsi_var.get())
        panel.vwap_var.set(True)
        panel._toggle_overlay()
        panel.osc_rsi_var.set(True)
        panel._toggle_osc()
        self.assertTrue(self.app.cfg["chart_vwap"])
        self.assertTrue(self.app.cfg["chart_osc_rsi"])
        panel.close(animate=False)

        # Yeniden açılınca tercihler geri yüklenir
        self.app.open_detail("AAPL")
        panel2 = self.app._detail
        self.assertIsNotNone(panel2)
        self.assertTrue(panel2.vwap_var.get())
        self.assertTrue(panel2.osc_rsi_var.get())
        self.assertFalse(panel2.osc_macd_var.get())
        panel2.close(animate=False)

    def test_volume_spike_badge_draws(self):
        """Hacim spike'ı olan satırda H rozeti ve mini barlar çizilir."""
        self.app.build_ui()
        self.pump()
        texts, rects = [], 0
        for item in self.app.canvas.find_all():
            if self.app.canvas.type(item) == "text":
                texts.append(self.app.canvas.itemcget(item, "text"))
            elif self.app.canvas.type(item) == "rectangle":
                rects += 1
        self.assertIn("H", texts)
        self.assertGreaterEqual(rects, 4)

    def test_pct_alarm_and_passive_update_badge_and_macro_strip(self):
        """Günlük ±% alarmı, pasif güncelleme rozeti ve opsiyonel makro şerit çalışır."""
        # 1. set_alarm_level / clear_alarm_level pct desteği
        rules = sw.set_alarm_level({}, "AAPL", "pct", 5.0)
        self.assertEqual(rules["AAPL"]["pct"], 5.0)
        rules = sw.clear_alarm_level(rules, "AAPL", "pct")
        self.assertNotIn("AAPL", rules)

        # 2. Makro şerit varsayılan kapalı (sıfır ekstra yükseklik)
        self.assertFalse(self.app.cfg.get("macro_strip", False))
        self.app.build_ui()
        self.pump()
        base_h = self.app._row_height()
        self.assertFalse(self.app.canvas.find_withtag("macro_strip"))

        # Makro şerit açılınca yükseklik artar ve özet etiketleri çizilir
        self.app._macro_quotes = {
            "SPY": {"price": 600.0, "change_pct": 0.8},
            "QQQ": {"price": 520.0, "change_pct": -0.4},
            "^VIX": {"price": 15.2, "change_pct": -2.1},
            "USDTRY=X": {"price": 35.12, "change_pct": 0.1},
        }
        with mock.patch.object(self.app, "_ensure_macro_quotes"):
            self.app.toggle_macro_strip()
        self.pump()
        self.assertTrue(self.app.cfg["macro_strip"])
        self.assertGreater(self.app._row_height(), base_h)
        macro_texts = [
            self.app.canvas.itemcget(iid, "text")
            for iid in self.app.canvas.find_withtag("macro_strip")
        ]
        self.assertTrue(any("SPY +0.8%" in t for t in macro_texts))
        self.assertTrue(any("VIX 15.2" in t for t in macro_texts))
        self.assertTrue(any("USD/TRY 35.12" in t for t in macro_texts))

        # 3. Pasif güncelleme rozeti alt çubukta görünür, güncel sürümde kaybolur
        with mock.patch.object(self.app, "_notify_update"):
            self.app._update_done(
                {"version": "9.9.9", "url": "https://github.com/ArifKemal/StockWidget/releases"},
                silent=True,
            )
        self.pump()
        badge_ids = self.app.canvas.find_withtag("upd_badge")
        self.assertTrue(badge_ids)
        self.assertEqual(self.app.canvas.itemcget(badge_ids[0], "text"), "↑ v9.9.9")

        self.app._update_done({"version": sw.APP_VERSION}, silent=True)
        self.pump()
        self.assertFalse(self.app.canvas.find_withtag("upd_badge"))

    def test_upgraded_allocation_portfolio_chart_correlation_and_fundamentals(self):
        """PIL donut dağılım, ayarlanabilir portföy grafiği, korelasyon hover ve KPI temel veriler."""
        self.app.cfg["positions"] = {
            "AAPL": {"qty": 10.0, "avg": 180.0},
            "MSFT": {"qty": 5.0, "avg": 380.0},
        }
        self.app.history = [
            {"date": "2026-12-01", "totals": {"USD": {"value": 3600.0}}},
            {"date": "2026-12-05", "totals": {"USD": {"value": 3720.0}}},
            {"date": "2026-12-10", "totals": {"USD": {"value": 3680.0}}},
            {"date": "2026-12-15", "totals": {"USD": {"value": 3910.0}}},
            {"date": "2026-12-17", "totals": {"USD": {"value": 4050.0}}},
        ]
        self.app.build_ui()
        self.pump()

        # 1. Portföy dağılımı (Pasta / PIL donut + Çubuk)
        self.app.cfg["alloc_chart"] = "pie"
        alloc_dlg = self.app.open_portfolio_allocation()
        self.pump()
        self.assertTrue(alloc_dlg.winfo_exists())
        self.assertTrue(getattr(alloc_dlg, "_alloc_photos", []))
        alloc_dlg.destroy()

        # 2. Portföy takip grafiği (aralık + mod + maliyet + dolgu)
        self.app.cfg["pf_chart_range"] = "30"
        self.app.cfg["pf_chart_mode"] = "pct"
        self.app.cfg["pf_chart_fill"] = True
        self.app.cfg["pf_chart_cost"] = True
        pf_dlg = self.app.open_portfolio_editor()
        self.pump()
        self.assertTrue(pf_dlg.winfo_exists())
        hc = getattr(pf_dlg, "_hist_canvas", None)
        self.assertIsNotNone(hc)
        pf_dlg._hist_draw()
        self.assertTrue(hc.find_all())
        pf_dlg.destroy()

        # 3. Korelasyon matrisi (muted diagonal + legend + hover)
        corr_dlg = self.app.open_correlation_matrix()
        self.pump()
        self.assertTrue(corr_dlg.winfo_exists())
        self.assertTrue(getattr(corr_dlg, "_corr_canvas").find_all())
        corr_dlg.destroy()

        # 4. Temel veriler (KPI kartları + Beta renklendirmesi)
        self.app.open_detail("AAPL")
        panel = self.app._detail
        self.assertIsNotNone(panel)
        with mock.patch("fundamentals_ui.fetch_fundamentals_worker"):
            panel._open_fundamentals()
            self.pump()
            panel._fill_fundamentals({
                "currency": "USD",
                "pe": 28.4,
                "forward_pe": 25.1,
                "market_cap": 3.4e12,
                "dividend_yield": 0.0052,
                "beta": 1.65,
                "sector": "Technology",
                "industry": "Consumer Electronics",
            })
            self.pump()
        self.assertEqual(panel._fund_rows["pe"].cget("text"), "28.40")
        self.assertEqual(panel._fund_rows["beta"].cget("text"), "1.65")
        panel._fund_dialog.destroy()
        panel.close(animate=False)

    def test_open_update_dialog_smoke(self):
        """Uygulama içi güncelleme penceresi temiz açılır ve kapanır."""
        self.app.build_ui()
        self.pump()
        dlg = self.app.open_update_dialog(
            {"version": "9.9.9", "url": "https://github.com/ArifKemal/StockWidget/releases"}
        )
        self.pump()
        self.assertIsNotNone(dlg)
        self.assertTrue(dlg.winfo_exists())
        dlg.destroy()

    def test_detail_panel_1a_hover_shows_readable_date_pill(self):
        """1A grafiğinde hover hem okunaklı tarih etiketi hem crosshair üstü tarih rozeti çizer."""
        import datetime

        t0 = datetime.datetime(2026, 12, 3, 16, 0).timestamp()
        t1 = datetime.datetime(2026, 12, 10, 16, 0).timestamp()
        t2 = datetime.datetime(2026, 12, 17, 16, 0).timestamp()
        self.app.build_ui()
        self.pump()
        self.app.open_detail("AAPL")
        panel = self.app._detail
        self.assertIsNotNone(panel)
        panel.series["1A"] = {
            "closes": [180.0, 186.0, 192.0],
            "times": [t0, t1, t2],
            "volumes": [100, 120, 140],
            "ohlc": [],
            "dividends": [],
            "splits": [],
        }
        panel.series_ts["1A"] = t2 + 10
        panel.tf = "1A"
        panel.render()
        self.pump()
        panel._draw_hover(0)
        self.assertEqual(panel._hover_label(0), "03 Ara")
        date_texts = [
            panel.canvas.itemcget(iid, "text")
            for iid in panel.canvas.find_withtag("chov_date")
            if panel.canvas.type(iid) == "text"
        ]
        self.assertIn("03 Ara", date_texts)
        panel.close(animate=False)

    def test_palette_dynamic_themes_and_commands_and_dialog_smoke(self):
        """Komut paleti tüm yeni komut + temaları içerir; sembol/grup/alarm ve boş portföy grafiği açılır."""
        self.app.build_ui()
        self.pump()

        # 1. Komut paleti: yeni komutlar + dinamik temalar
        pal = self.app.toggle_command_palette()
        self.pump()
        self.assertIsNotNone(pal)
        labels = [c[0] for c in getattr(pal, "_palette_commands", [])]
        for expected in (
            "Makro şerit",
            "Mini heatmap",
            "Nakit ve hareketler",
            "Portföy gizliliği",
            "Güncelleme denetle",
            "Tema: Blade",
            "Tema: Neon",
        ):
            self.assertIn(expected, labels)
        pal.destroy()

        # 2. Portföy 1-gün boş durum kartı
        self.app.history = [{"date": "2026-12-19", "totals": {"USD": {"value": 1000.0}}}]
        pf_dlg = self.app.open_portfolio_editor()
        self.pump()
        self.assertTrue(getattr(pf_dlg, "_hist_empty", False))
        pf_dlg.destroy()

        # 3. Sembol editörü, grup editörü ve alarm editörü smoke
        sym_dlg = self.app.open_symbol_editor()
        self.pump()
        self.assertTrue(sym_dlg.winfo_exists())
        sym_dlg.destroy()

        grp_dlg = self.app.open_group_editor()
        self.pump()
        self.assertTrue(grp_dlg.winfo_exists())
        grp_dlg.destroy()

        alm_dlg = self.app.open_alarm_editor()
        self.pump()
        self.assertTrue(alm_dlg.winfo_exists())
        alm_dlg.destroy()

        # 4. 12 sembollü korelasyon matrisi kompakt modda açılır
        self.app._view_symbols = [f"S{i}" for i in range(12)]
        corr_dlg = self.app.open_correlation_matrix()
        self.pump()
        self.assertTrue(corr_dlg.winfo_exists())
        corr_dlg.destroy()

    def test_sec_xray_dialog_smoke(self):
        """SEC Röntgen penceresi açılır, v2 sinyallerini kırpmadan sığdırır ve temiz kapanır."""
        self.app.build_ui()
        self.pump()
        sample = {
            "status": "ok",
            "symbol": "ONDS",
            "company_name": "Ondas Inc.",
            "cik": "0001646188",
            "cash": 788_000_000.0,
            "cash_date": "2026-09-30",
            "debt": 12_000_000.0,
            "monthly_ocf": -31_000_000.0,
            "runway_months": 25.4,
            "cash_positive": False,
            "dilution_1y_pct": 79.1,
            "dilution_count_180d": 3,
            "dilution_filings": [{"form": "424B7", "date": "2026-12-09", "url": "https://www.sec.gov/"}],
            "critical_8k_count_90d": 2,
            "critical_8k_90d": [
                {"form": "8-K", "date": "2026-12-01", "items_label": "3.02 Özel hisse satışı", "url": "https://www.sec.gov/"}
            ],
            "cash_history": [
                {"date": "2025-12-31", "value": 120_000_000.0},
                {"date": "2026-03-31", "value": 240_000_000.0},
                {"date": "2026-06-30", "value": 510_000_000.0},
                {"date": "2026-09-30", "value": 788_000_000.0},
            ],
            "shares_history": [
                {"date": "2025-12-31", "value": 85_000_000.0},
                {"date": "2026-03-31", "value": 105_000_000.0},
                {"date": "2026-06-30", "value": 132_000_000.0},
                {"date": "2026-09-30", "value": 152_000_000.0},
            ],
            "form4_90d": 5,
            "rule144_90d": 4,
            "insider_buy_usd_90d": 420_000.0,
            "insider_sell_usd_90d": 110_000.0,
            "recent_filings": [
                {"form": "8-K", "date": "2026-12-10", "items_label": "3.02 Özel hisse satışı", "critical": True, "url": "https://www.sec.gov/"},
                {"form": "424B7", "date": "2026-12-09", "url": "https://www.sec.gov/"},
                {"form": "10-Q", "date": "2026-11-12", "url": "https://www.sec.gov/"},
                {"form": "8-K", "date": "2026-11-01", "items_label": "2.02 Bilanço/sonuç", "url": "https://www.sec.gov/"},
                {"form": "10-K", "date": "2026-03-15", "url": "https://www.sec.gov/"},
            ],
            "edgar_url": "https://www.sec.gov/edgar/browse/?CIK=0001646188",
        }
        with mock.patch("sec_xray.fetch_sec_xray", return_value=sample):
            dlg = self.app.open_sec_xray("ONDS")
            self.pump()
            dlg._xray_fill(sample)
            self.pump()
        self.assertTrue(dlg.winfo_exists())
        self.assertIn("25.4", dlg._xray_rows["runway"].cget("text"))
        self.assertIn("+79.1%", dlg._xray_rows["dilution"].cget("text"))
        self.assertIn("+$420.0K", dlg._xray_rows["insider"].cget("text"))
        # Pencere veri dolduktan sonra kırpılmamalı
        self.assertGreaterEqual(dlg.winfo_width(), dlg.winfo_reqwidth())
        self.assertGreaterEqual(dlg.winfo_height(), dlg.winfo_reqheight())
        dlg.destroy()

    def test_borderless_dwm_win10_fallback_and_win11_path(self):
        """Win10'da DWM fallback False döner; Win11'de köşe/çerçeve ve tema güncellemesi çalışır."""
        import ui_kit

        with mock.patch.object(ui_kit, "is_win11", return_value=False):
            self.assertFalse(ui_kit.apply_borderless_dwm(self.app.root))

        calls: list[tuple[int, int]] = []

        def fake_dwm(hwnd, attr, ptr, size):
            calls.append((hwnd, attr))
            return 0

        fake_dwmapi = mock.Mock()
        fake_dwmapi.DwmSetWindowAttribute.side_effect = fake_dwm
        with (
            mock.patch.object(ui_kit, "is_win11", return_value=True),
            mock.patch.object(ui_kit, "_window_hwnd", return_value=0x1234),
            mock.patch.object(ui_kit.ctypes, "windll", create=True) as mock_windll,
        ):
            mock_windll.dwmapi = fake_dwmapi
            self.assertTrue(
                ui_kit.apply_borderless_dwm(self.app.root, border_color="#4c8dff", small_round=True)
            )
            ui_kit.update_borderless_dwm_border(self.app.root, border_color="#3ddc84")
        self.assertEqual(calls, [(0x1234, 33), (0x1234, 34), (0x1234, 34)])

        # Win10 yuvarlak bölge: Win11'de atlanır, Win10'da gerçek HWND'ye uygulanır
        with mock.patch.object(ui_kit, "is_win11", return_value=True):
            self.assertFalse(ui_kit.apply_win10_round_region(self.app.root, 300, 200, 14))
        with mock.patch.object(ui_kit, "is_win11", return_value=False):
            self.assertFalse(ui_kit.apply_win10_round_region(self.app.root, 0, 200, 14))
            if ui_kit.sys.platform == "win32":
                self.assertTrue(ui_kit.apply_win10_round_region(self.app.root, 300, 200, 14))


if __name__ == "__main__":
    unittest.main()
