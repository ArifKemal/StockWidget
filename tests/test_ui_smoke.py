"""Gerçek Tk ile UI duman testleri — ağ erişimi yok, tepsi kapalı.

Bu testler `StockWidget`'i gerçekten kurar; diyalogların açıldığını,
çizim yollarının hatasız çalıştığını ve görsel sözleşmelerin (yükseklik
uyumu, dilim sayısı, palet erişimi) korunduğunu doğrular. Manuel doğrulama
scriptlerinin otomatikleşmiş halidir; coverage'ın UI tarafını besler.
"""

import os
import unittest

os.environ.setdefault("SW_DISABLE_TRAY", "1")
os.environ.setdefault("SW_INSTANCE_SUFFIX", "testsmoke")

import stock_widget as sw  # noqa: E402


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


class UiSmokeTest(unittest.TestCase):
    def setUp(self):
        self.app = _app()

    def tearDown(self):
        try:
            self.app.stop_flag.set()
            sw.cancel_after_events(self.app.root)
            sw.release_tk_variables(self.app)
            self.app.root.destroy()
        except Exception:
            pass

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
        ovals = arcs = 0
        for item in win.winfo_children():
            if item.winfo_class() == "Canvas":
                for iid in item.find_all():
                    kind = item.type(iid)
                    if kind == "oval":
                        ovals += 1
                    elif kind == "arc":
                        arcs += 1
        win.destroy()
        self.assertGreaterEqual(ovals, 2)  # dilim ovali + delik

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


if __name__ == "__main__":
    unittest.main()
