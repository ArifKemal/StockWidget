"""Satır çizimi, detay paneli, haber, ticker ve i18n testleri."""
import math
import queue
import time
import unittest
from unittest import mock

import stock_widget as sw
import widget_features
from tests._helpers import _FakeCanvas, _StubFont


class RowRenderTest(unittest.TestCase):
    """Kart satırı yenilenirken eski çizimler tuvalde kalmamalı."""

    def _widget(self):
        w = sw.StockWidget.__new__(sw.StockWidget)
        w.canvas = _FakeCanvas()
        w.items = {"AAA": {"tag": "row_AAA", "y": 0, "price": None}}
        w.cfg = {"extended_hours": True, "symbols": ["AAA"]}
        w.W = 300
        w.PAD = 10
        w.offline = False
        w.S = 1.0
        w._row_photos = {}
        w.font_pct = _StubFont()
        w.font_name = _StubFont()
        w.f_pct = ("Segoe UI", 8, "bold")
        w.f_name = ("Segoe UI", 7)
        w.ro = lambda v: int(round(v))
        w.s = lambda v: int(round(v))
        w._ellipsize = lambda text, font, px: text
        return w

    def _info(self, **over):
        info = {"change_pct": 7.14, "change_abs": 0.34, "price": 5.10,
                "currency": "USD", "name": "Test Inc", "spark": [],
                "ext_session": "post", "ext_price": 5.10,
                "ext_change_pct": 7.14}
        info.update(over)
        return info

    def test_row_shows_position_pnl(self):
        w = self._widget()
        w.cfg["positions"] = {"AAA": {"qty": 2, "avg": 100}}
        # K/Z gösterilen (PÖ/PS) fiyata göre: 150/100 = +50%, 120 değil.
        w._render_row("AAA", self._info(price=120, ext_price=150,
                                        change_pct=1.0,
                                        ext_change_pct=25.0))
        texts = [it for it in w.canvas.items
                 if it["kind"] == "text"
                 and it["opts"].get("text") == "+50.0%"]
        self.assertTrue(texts)
        self.assertEqual(texts[-1]["opts"]["fill"], sw.GREEN)

    def test_row_badge_cleared_between_refreshes(self):
        w = self._widget()
        w._render_row("AAA", self._info())
        first = len(w.canvas.items)
        # Rozet metni kısalıp rengi değişince eski rozet silinmeli
        w._render_row("AAA", self._info(ext_change_pct=-3.61,
                                        ext_price=4.40,
                                        change_pct=-6.79))
        self.assertEqual(len(w.canvas.items), first)
        for it in w.canvas.items:
            self.assertIn("row_AAA", it["tags"])

    def test_spark_color_follows_ext_session(self):
        """PÖ/PS rozeti kırmızıysa sparkline da kırmızı olmalı."""
        w = self._widget()
        with mock.patch.object(sw, "PIL_AVAILABLE", False):
            w._render_row("AAA", self._info(change_pct=3.0,
                                            ext_change_pct=-1.5,
                                            ext_price=4.0,
                                            spark=[1, 2, 3]))
        lines = [it for it in w.canvas.items
                 if it["kind"] == "line" and it["tags"] == ("row_AAA",)]
        self.assertTrue(lines)
        self.assertEqual(lines[-1]["opts"]["fill"], sw.RED)

    def test_spark_color_follows_regular_session(self):
        w = self._widget()
        with mock.patch.object(sw, "PIL_AVAILABLE", False):
            w._render_row("AAA", self._info(change_pct=3.0,
                                            ext_change_pct=-1.5,
                                            ext_session=None,
                                            spark=[1, 2, 3]))
        lines = [it for it in w.canvas.items
                 if it["kind"] == "line" and it["tags"] == ("row_AAA",)]
        self.assertEqual(lines[-1]["opts"]["fill"], sw.GREEN)

    def test_nasdaq_source_badge_and_footer(self):
        w = self._widget()
        w._view_symbols = ["AAA"]
        w.last = {"AAA": self._info(source="nasdaq", delayed=True)}
        w.src_id = w.canvas.create_text(0, 0, text="Yahoo Finance")
        w._render_row("AAA", w.last["AAA"])
        texts = [it["opts"].get("text") for it in w.canvas.items
                 if it["kind"] == "text" and "row_AAA" in it["tags"]]
        self.assertTrue(any(t.startswith("NQ ") for t in texts))
        w._refresh_source_footer()
        footer = next(it for it in w.canvas.items if it["id"] == w.src_id)
        self.assertIn("NQ gecikmeli", footer["opts"]["text"])
        w.last = {"AAA": self._info(source="nasdaq", delayed=False)}
        w._refresh_source_footer()
        footer = next(it for it in w.canvas.items if it["id"] == w.src_id)
        self.assertIn("Yahoo Finance · Nasdaq", footer["opts"]["text"])
        self.assertNotIn("gecikmeli", footer["opts"]["text"])



class SortingTest(unittest.TestCase):
    def _app(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"symbols": ["B", "A", "C"], "sort_mode": "manual",
                   "positions": {"C": {"qty": 2, "avg": 1}}}
        app.last = {"A": {"change_pct": 5.0, "price": 10},
                    "B": {"change_pct": -1.0, "price": 20},
                    "C": {"change_pct": 2.0, "price": 30}}
        return app

    def test_modes(self):
        app = self._app()
        self.assertEqual(app._ordered_symbols(), ["B", "A", "C"])
        app.cfg["sort_mode"] = "change"
        self.assertEqual(app._ordered_symbols(), ["A", "C", "B"])
        app.cfg["sort_mode"] = "symbol"
        self.assertEqual(app._ordered_symbols(), ["A", "B", "C"])
        app.cfg["sort_mode"] = "value"
        self.assertEqual(app._ordered_symbols(), ["C", "B", "A"])

    def test_missing_data_sorts_last(self):
        app = self._app()
        app.last.pop("A")
        app.cfg["sort_mode"] = "change"
        self.assertEqual(app._ordered_symbols(), ["C", "B", "A"])



class RenderCacheTest(unittest.TestCase):
    def test_unchanged_row_is_not_redrawn(self):
        helper = RowRenderTest("test_row_badge_cleared_between_refreshes")
        w = helper._widget()
        info = helper._info()
        w._render_row("AAA", info)
        count = len(w.canvas.items)
        w._render_row("AAA", dict(info))
        self.assertEqual(len(w.canvas.items), count)
        info["change_pct"] = -9.9
        w._render_row("AAA", info)
        self.assertEqual(len(w.canvas.items), count)



class FocusGroupTest(unittest.TestCase):
    def _app(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {
            "symbols": ["AAPL", "MSFT", "GARAN.IS"],
            "symbol_groups": {"AAPL": "Teknoloji",
                              "MSFT": "Teknoloji", "GARAN.IS": "BIST"},
            "focus_mode": False, "focus_symbol": "",
            "group_filter": "", "sort_mode": "manual",
        }
        app.last = {}
        return app

    def test_focus_and_group_filter(self):
        app = self._app()
        app.cfg["group_filter"] = "Teknoloji"
        self.assertEqual(app._ordered_symbols(), ["AAPL", "MSFT"])
        app.cfg["focus_mode"] = True
        app.cfg["focus_symbol"] = "GARAN.IS"
        self.assertEqual(app._ordered_symbols(), ["GARAN.IS"])
        app.cfg["focus_mode"] = False
        app.cfg["group_filter"] = ""
        self.assertEqual(app._ordered_symbols(),
                         ["AAPL", "MSFT", "GARAN.IS"])

    def test_unknown_group_falls_back_to_all(self):
        app = self._app()
        app.cfg["group_filter"] = "Yok"
        self.assertEqual(len(app._ordered_symbols()), 3)



class I18nTest(unittest.TestCase):
    def tearDown(self):
        sw.i18n.set_language("tr")

    def test_direct_and_pattern_translation(self):
        sw.i18n.set_language("en")
        self.assertEqual(sw.T("Yenile"), "Refresh")
        self.assertEqual(sw.T("PÖ"), "PRE")
        self.assertEqual(sw.T("son güncelleme 12 dk önce"),
                         "last update 12 min ago")
        self.assertEqual(sw.T("AAPL · Alarm kur…"), "AAPL · Set alarm…")
        self.assertEqual(sw.T("Yeni sürüm: 2.0.1"), "New version: 2.0.1")
        self.assertEqual(sw.T("Yahoo Finance · NQ gecikmeli"),
                         "Yahoo Finance · NQ delayed")
        self.assertEqual(
            sw.T("Kaynak: Yahoo Finance; yedek: Nasdaq."),
            "Source: Yahoo Finance; fallback: Nasdaq.")
        self.assertEqual(sw.T("karışık"), "mixed")
        self.assertEqual(sw.T("Takip listesi boş."), "Watchlist is empty.")
        self.assertEqual(
            sw.T("Takip listesi boş.\nSağ tık → Sembol ekle ile başla."),
            "Watchlist is empty.\nRight-click → Add symbol to start.")
        self.assertEqual(sw.T("Devam edilsin mi?"), "Continue?")
        self.assertEqual(sw.T("CSV içe aktar"), "Import CSV")
        self.assertEqual(sw.T("3 pozisyon bulundu: 2 yeni, 1 güncellenecek."),
                         "3 positions found: 2 new, 1 will be updated.")
        self.assertEqual(
            sw.T("Alarmlar ve sembol grupları da silinir."),
            "Alarms and symbol groups will also be deleted.")
        sw.i18n.set_language("tr")
        self.assertEqual(sw.T("Yenile"), "Yenile")

    def test_unknown_text_passes_through(self):
        sw.i18n.set_language("en")
        self.assertEqual(sw.T("AAPL"), "AAPL")
        self.assertEqual(sw.T(None), None)

    def test_offline_status_translation(self):
        sw.i18n.set_language("en")
        self.assertEqual(sw.T("çevrimdışı · deneniyor…"),
                         "offline · trying…")
        self.assertEqual(sw.T("çevrimdışı · son başarılı az önce"),
                         "offline · last success just now")
        self.assertEqual(sw.T("çevrimdışı · son başarılı 5 dk önce"),
                         "offline · last success 5 min ago")
        self.assertEqual(sw.T("çevrimdışı · son başarılı 2 sa önce"),
                         "offline · last success 2 h ago")



class SearchReorderTest(unittest.TestCase):
    def test_filter_symbols_by_symbol_and_name(self):
        quotes = {"AAPL": {"name": "Apple Inc."},
                  "MSFT": {"name": "Microsoft Corporation"}}
        symbols = ["AAPL", "MSFT", "NVDA"]
        self.assertEqual(sw.filter_symbols(symbols, quotes, "app"), ["AAPL"])
        self.assertEqual(sw.filter_symbols(symbols, quotes, "MICRO"), ["MSFT"])
        self.assertEqual(sw.filter_symbols(symbols, quotes, "nv"), ["NVDA"])
        self.assertEqual(sw.filter_symbols(symbols, quotes, "  "), symbols)
        self.assertEqual(sw.filter_symbols(symbols, quotes, "zzz"), [])

    def test_reorder_symbols_before_target(self):
        # Aşağı sürükleme hedefin sonrasına, yukarı sürükleme öncesine geçer.
        self.assertEqual(sw.reorder_symbols(["A", "B", "C"], "A", "C"),
                         (["B", "C", "A"], True))
        self.assertEqual(sw.reorder_symbols(["A", "B", "C"], "C", "A"),
                         (["C", "A", "B"], True))
        self.assertEqual(sw.reorder_symbols(["A", "B"], "A", "A"),
                         (["A", "B"], False))
        self.assertEqual(sw.reorder_symbols(["A"], "X", "A"), (["A"], False))

    def test_reorder_symbols_to_end(self):
        self.assertEqual(sw.reorder_symbols(["A", "B", "C"], "A", None),
                         (["B", "C", "A"], True))
        self.assertEqual(sw.reorder_symbols(["A", "B", "C"], "C", None),
                         (["A", "B", "C"], False))



class ChartInteractionTest(unittest.TestCase):
    def test_zoom_bounds(self):
        self.assertEqual(sw.zoom_bounds(101, 0.10, 0.50), (10, 50))
        self.assertEqual(sw.zoom_bounds(101, 0.50, 0.10), (10, 50))
        self.assertIsNone(sw.zoom_bounds(3, 0.0, 1.0))
        self.assertIsNone(sw.zoom_bounds(101, 0.10, 0.11))
        self.assertEqual(sw.zoom_bounds(101, -1.0, 2.0), (0, 100))

    def test_sma(self):
        values = [1, 2, 3, 4, 5]
        result = sw.sma(values, 3)
        self.assertEqual(result[:2], [None, None])
        self.assertEqual(result[2], 2.0)
        self.assertEqual(result[4], 4.0)
        self.assertEqual(len(result), len(values))

    def test_benchmark_symbol(self):
        self.assertEqual(sw.benchmark_symbol("us"), "SPY")
        self.assertEqual(sw.benchmark_symbol("tr"), "XU100.IS")
        self.assertEqual(sw.benchmark_symbol("crypto"), "BTC-USD")
        self.assertEqual(sw.benchmark_symbol("generic"), "SPY")

    def test_chart_price_at_log(self):
        self.assertAlmostEqual(sw.chart_price_at(0, 0, 100, 10, 1000, log=True), 1000)
        self.assertAlmostEqual(sw.chart_price_at(100, 0, 100, 10, 1000, log=True), 10)
        self.assertAlmostEqual(sw.chart_price_at(50, 0, 100, 10, 1000, log=True), 100)



class DetailPanelInteractionTest(unittest.TestCase):
    """Grafik paneli sürükleme/zoom davranışının kalıcı regresyon testleri."""

    def _panel(self):
        panel = sw.DetailPanel.__new__(sw.DetailPanel)
        panel.s = lambda value: int(round(value))
        panel._closed = False
        panel._plot = {"x1": 10, "x2": 100, "y1": 140, "y2": 200, "n": 101}
        panel.win = mock.Mock()
        panel.win.winfo_pointerx.return_value = 500
        panel.win.winfo_pointery.return_value = 300
        panel.win.winfo_rootx.return_value = 100
        panel.win.winfo_rooty.return_value = 50
        panel.canvas = _FakeCanvas()
        panel.app = mock.Mock()
        panel.app.S = 1.0
        panel.tf = "1A"
        panel.zoom = {}
        panel._hover_idx = 2
        panel.render = mock.Mock()
        return panel

    def test_only_header_drags_window(self):
        panel = self._panel()
        panel._press(mock.Mock(x=20, y=50))
        self.assertEqual(panel._drag_mode, "window")
        self.assertEqual((panel._dx, panel._dy), (400, 250))
        panel._drag(mock.Mock(x_root=510, y_root=310))
        panel.win.geometry.assert_called_once_with("+100+50")

    def test_chart_press_starts_zoom_not_window_drag(self):
        panel = self._panel()
        panel._press(mock.Mock(x=20, y=150))
        self.assertEqual(panel._drag_mode, "zoom")
        self.assertEqual(panel._zoom_sel, (20, 20))
        panel.win.geometry.assert_not_called()

    def test_press_outside_chart_is_ignored(self):
        panel = self._panel()
        panel._press(mock.Mock(x=200, y=150))
        self.assertIsNone(panel._drag_mode)
        self.assertIsNone(panel._zoom_sel)

    def test_zoom_selection_and_release(self):
        panel = self._panel()
        panel._press(mock.Mock(x=10, y=150))
        panel._drag(mock.Mock(x=90, y=150))
        self.assertEqual(panel._zoom_sel, (10, 90))
        self.assertTrue(any(item["tags"] == ("zoomsel",)
                            for item in panel.canvas.items))
        panel._release(mock.Mock(x=90, y=150))
        self.assertIn("1A", panel.zoom)
        self.assertAlmostEqual(panel.zoom["1A"][0], 0.0)
        self.assertAlmostEqual(panel.zoom["1A"][1], 0.89)
        panel.render.assert_called_once()

    def test_tiny_zoom_selection_is_ignored(self):
        panel = self._panel()
        panel._press(mock.Mock(x=10, y=150))
        panel._drag(mock.Mock(x=14, y=150))
        panel._release(mock.Mock(x=14, y=150))
        self.assertEqual(panel.zoom, {})
        panel.render.assert_not_called()

    def test_double_click_resets_only_inside_chart(self):
        panel = self._panel()
        with mock.patch.object(panel, "_reset_zoom") as reset:
            self.assertEqual(panel._on_double_click(mock.Mock(x=200, y=150)),
                             None)
            reset.assert_not_called()
            self.assertEqual(panel._on_double_click(mock.Mock(x=50, y=150)),
                             "break")
            reset.assert_called_once()

    def test_chart_y_log_and_linear(self):
        panel = self._panel()
        panel._plot = {"log": True, "lo": math.log10(10),
                       "rng": math.log10(1000) - math.log10(10),
                       "y1": 0, "y2": 100,
                       "raw_lo": 10, "raw_hi": 1000}
        self.assertAlmostEqual(panel._chart_y(10), 100.0)
        self.assertAlmostEqual(panel._chart_y(1000), 0.0)
        self.assertAlmostEqual(panel._chart_y(100), 50.0)
        panel._plot = {"log": False, "rng": 10.0, "y1": 0, "y2": 100,
                       "raw_lo": 10, "raw_hi": 20}
        self.assertAlmostEqual(panel._chart_y(15), 50.0)

    def test_benchmark_is_scaled_percent(self):
        panel = self._panel()
        panel._plot = {"y1": 0, "y2": 100}
        panel.bench = {"SPY:1A": {"closes": [100.0, 110.0, 105.0]}}
        panel._benchmark_symbol = lambda: "SPY"
        panel._draw_benchmark(0, 100, 0, 100)
        lines = [item for item in panel.canvas.items if item["kind"] == "line"]
        texts = [item for item in panel.canvas.items if item["kind"] == "text"]
        self.assertTrue(lines)
        self.assertEqual(lines[0]["opts"]["fill"], sw.AMBER)
        self.assertEqual(texts[0]["opts"]["text"], "SPY +5.00%")



class StockWidgetInteractionTest(unittest.TestCase):
    """Sürükleme bırakma ve Ctrl+F akışının kalıcı regresyon testleri."""

    def _app(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.PAD = 10
        app.W = 300
        app.HEADER_H = 34
        app.ROW_H = 40
        app._view_symbols = ["A", "B", "C"]
        app._drag_state = None
        app._row_drag = None
        app._moved = False
        app.canvas = _FakeCanvas()
        app.s = lambda value: int(round(value))
        app._row_y = lambda index: app.HEADER_H + index * app.ROW_H
        app._end_row_ghost = mock.Mock()
        app.build_ui = mock.Mock()
        app._restore_position = mock.Mock()
        app._slide_row = mock.Mock()
        app.open_detail = mock.Mock()
        app.cfg = {"symbols": ["A", "B", "C"], "sort_mode": "manual"}
        app.last = {"A": {"name": "Alpha"}, "B": {"name": "Beta"}}
        app._search_query = ""
        app._search_var = mock.Mock()
        app._search_entry = None
        app._update_status = mock.Mock()
        app.sort_var = mock.Mock()
        return app

    def test_drop_index_clamps_to_view(self):
        app = self._app()
        self.assertEqual(app._drop_index(app.HEADER_H), 0)
        self.assertEqual(app._drop_index(app.HEADER_H + 40), 1)
        self.assertEqual(app._drop_index(app.HEADER_H + 3 * 40), 3)
        self.assertEqual(app._drop_index(-500), 0)
        self.assertEqual(app._drop_index(10_000), 3)

    def test_release_reorders_using_release_position(self):
        app = self._app()
        app._move_symbol_to_view = mock.Mock(return_value=True)
        app._drag_state = {"symbol": "A", "index": 0, "last_y": 34,
                           "drop": 0, "ghost": True, "offset": 0.0}
        app._moved = True
        app._release(mock.Mock(y=app.HEADER_H + 3 * app.ROW_H))
        app._move_symbol_to_view.assert_called_once_with("A", None)
        app.build_ui.assert_called_once()
        app._restore_position.assert_called_once()
        app._slide_row.assert_called_once_with("A", 34)
        self.assertIsNone(app._drag_state)

    def test_release_before_row_uses_that_row(self):
        app = self._app()
        app._move_symbol_to_view = mock.Mock(return_value=True)
        app._drag_state = {"symbol": "A", "index": 0, "last_y": 34,
                           "drop": 0, "ghost": True, "offset": 0.0}
        app._moved = True
        app._release(mock.Mock(y=app.HEADER_H + app.ROW_H))
        app._move_symbol_to_view.assert_called_once_with("A", "B")
        app._slide_row.assert_called_once_with("A", 34)

    def test_click_without_move_opens_detail(self):
        app = self._app()
        app._move_symbol_to_view = mock.Mock(return_value=True)
        app._drag_state = {"symbol": "A", "index": 0, "last_y": 34,
                           "drop": 0, "ghost": False, "offset": 0.0}
        app._moved = False
        app._row_index_at = lambda y: 1
        app._release(mock.Mock(y=app.HEADER_H + app.ROW_H))
        app.open_detail.assert_called_once_with("B")
        app._move_symbol_to_view.assert_not_called()
        self.assertIsNone(app._drag_state)

    def test_drag_threshold_starts_once(self):
        app = self._app()
        app._drag_state = {"symbol": "A", "index": 0, "last_y": 34,
                           "drop": 0, "ghost": False, "offset": 0.0}
        app._px = 100
        app._py = 100
        app._ensure_row_ghost = mock.Mock()
        app._move_row_ghost = mock.Mock()
        app._update_drop_line = mock.Mock()
        app._drag(mock.Mock(x_root=101, y_root=101))
        app._ensure_row_ghost.assert_not_called()
        app._drag(mock.Mock(x_root=110, y_root=100))
        app._ensure_row_ghost.assert_called_once()
        app._move_row_ghost.assert_called_once()
        app._update_drop_line.assert_called_once()

    def test_search_filters_and_skips_duplicate_rebuilds(self):
        app = self._app()
        app._search_var.get.return_value = "  bet  "
        app._on_search_key()
        self.assertEqual(app._search_query, "bet")
        app.build_ui.assert_called_once()
        app._restore_position.assert_called_once()
        app._update_status.assert_called_once()
        app._on_search_key()
        app.build_ui.assert_called_once()

    def test_search_enter_opens_first_match(self):
        app = self._app()
        app._view_symbols = ["B"]
        app._close_search = mock.Mock()
        result = app._on_search_enter()
        self.assertEqual(result, "break")
        app._close_search.assert_called_once()
        app.open_detail.assert_called_once_with("B")

    def test_close_search_clears_query_and_rebuilds(self):
        app = self._app()
        entry = mock.Mock()
        app._search_entry = entry
        app._search_query = "bet"
        app._close_search()
        entry.destroy.assert_called_once()
        self.assertIsNone(app._search_entry)
        app._search_var.set.assert_called_once_with("")
        self.assertEqual(app._search_query, "")
        app.build_ui.assert_called_once()
        app._restore_position.assert_called_once()
        app._update_status.assert_called_once()

    def test_escape_closes_search_before_detail(self):
        app = self._app()
        app._search_entry = mock.Mock()
        app._close_search = mock.Mock()
        self.assertEqual(app._on_escape(), "break")
        app._close_search.assert_called_once()
        app._search_entry = None
        self.assertIsNone(app._on_escape())

    def test_move_to_view_switches_sort_to_manual(self):
        app = self._app()
        app.cfg["sort_mode"] = "change"
        with mock.patch.object(sw, "save_config") as save:
            changed = app._move_symbol_to_view("A", None)
        self.assertTrue(changed)
        self.assertEqual(app.cfg["symbols"], ["B", "C", "A"])
        self.assertEqual(app.cfg["sort_mode"], "manual")
        app.sort_var.set.assert_called_once_with("manual")
        save.assert_called_once()

    def test_move_to_view_noop_does_not_save(self):
        app = self._app()
        with mock.patch.object(sw, "save_config") as save:
            changed = app._move_symbol_to_view("C", None)
        self.assertFalse(changed)
        self.assertEqual(app.cfg["symbols"], ["A", "B", "C"])
        save.assert_not_called()



class NewsPanelTest(unittest.TestCase):
    """Haber rayı çizimi, konumu, tıklama ve tazeleme davranışı."""

    def _panel(self, side="right", enabled=True):
        panel = sw.DetailPanel.__new__(sw.DetailPanel)
        panel.s = lambda value: int(round(value))
        panel.canvas = _FakeCanvas()
        panel.symbol = "AAPL"
        panel.has_news = enabled
        panel.news_side = side
        panel.news_company_only = False
        panel.news_density = "comfortable"
        panel.news_collapsed = False
        panel.WIDTH = 640 if enabled else 300
        panel.HEIGHT = 420 if enabled else 398
        panel.news_items = []
        panel.news_source = ""
        panel.news_ts = 0.0
        panel.news_loading = False
        panel.news_error = False
        panel._closed = False
        panel.app = mock.Mock()
        panel.app.cfg = {"news_enabled": enabled, "news_side": side,
                         "language": "tr"}
        panel.app.last = {"AAPL": {"name": "Apple Inc."}}
        panel.reposition = mock.Mock()
        panel.render = mock.Mock()
        panel._news_on_open = mock.Mock()
        return panel

    def _items(self, n=5):
        return [{"title": "Apple headline %d" % i,
                 "url": "https://example.test/%d" % i,
                 "source": "Example", "ts": time.time() - i * 60}
                for i in range(n)]

    def test_right_and_left_news_bounds(self):
        right = self._panel("right")
        self.assertEqual(right._news_bounds(), (340, 624))
        left = self._panel("left")
        self.assertEqual(left._news_bounds(), (16, 300))
        self.assertEqual(self._panel("right", enabled=False)._news_bounds(),
                         (0, 0))

    def test_news_rail_renders_at_most_five_titles(self):
        panel = self._panel("right")
        panel.news_items = self._items(6)
        panel.news_source = "Google News"
        panel._draw_news(340, 624, 420)
        texts = [it for it in panel.canvas.items
                 if "newsitem" in it["tags"]]
        self.assertEqual(len(texts), 5)
        self.assertTrue(any("newsheader" in it["tags"]
                            for it in panel.canvas.items))
        self.assertTrue(any("newsrefresh" in it["tags"]
                            for it in panel.canvas.items))
        self.assertTrue(any("newscount" in it["tags"]
                            for it in panel.canvas.items))
        self.assertTrue(any("newsfooter" in it["tags"]
                            for it in panel.canvas.items))
        self.assertTrue(any("newscollapse" in it["tags"]
                            for it in panel.canvas.items))

    def test_news_loading_and_retry_states(self):
        panel = self._panel()
        panel.news_loading = True
        panel._draw_news(340, 624, 420)
        self.assertTrue(any("newsstatus" in it["tags"]
                            for it in panel.canvas.items))
        panel = self._panel()
        panel.news_error = True
        panel._draw_news(340, 624, 420)
        self.assertTrue(any("newsretry" in it["tags"]
                            for it in panel.canvas.items))

    def test_news_title_click_opens_stored_url(self):
        panel = self._panel()
        panel.news_items = self._items(1)
        panel._draw_news(340, 624, 420)
        callback = panel.canvas.bindings[("newsi0", "<Button-1>")]
        with mock.patch.object(panel, "_open_news") as open_news:
            callback(mock.Mock())
        open_news.assert_called_once_with("https://example.test/0")

    def test_manual_refresh_respects_cooldown(self):
        panel = self._panel()
        panel.news_ts = time.time()
        with mock.patch.object(sw.threading, "Thread") as thread:
            panel._refresh_news(manual=True)
        thread.assert_not_called()
        panel.news_ts = time.time() - sw.NEWS_REFRESH_COOLDOWN - 1
        with mock.patch.object(sw.threading, "Thread") as thread:
            panel._refresh_news(manual=True)
        thread.assert_called_once()

    def test_apply_news_prefs_resizes_panel(self):
        panel = self._panel("right")
        panel.app.cfg.update({"news_enabled": False, "news_side": "left"})
        panel.apply_news_prefs()
        self.assertFalse(panel.has_news)
        self.assertEqual((panel.WIDTH, panel.HEIGHT), (300, 424))
        self.assertEqual(panel.news_side, "left")
        panel.app.cfg.update({"news_enabled": True, "news_side": "left"})
        panel.apply_news_prefs()
        self.assertTrue(panel.has_news)
        self.assertEqual((panel.WIDTH, panel.HEIGHT), (640, 446))

    def test_apply_news_prefs_refreshes_stale_items(self):
        panel = self._panel("right")
        panel.news_items = self._items(2)
        panel.news_ts = time.time() - sw.NEWS_TTL - 1
        panel.apply_news_prefs()
        panel._news_on_open.assert_called_once()
        panel._news_on_open.reset_mock()
        panel.news_ts = time.time()
        panel.apply_news_prefs()
        panel._news_on_open.assert_not_called()

    def test_news_prefs_apply_company_and_density(self):
        panel = self._panel("right")
        panel.app.cfg.update({"news_company_only": True,
                              "news_density": "compact"})
        panel.apply_news_prefs()
        self.assertTrue(panel.news_company_only)
        self.assertEqual(panel.news_density, "compact")

    def test_news_collapse_and_reopen(self):
        panel = self._panel("right")
        panel.news_items = self._items(1)
        panel._toggle_news_collapsed()
        self.assertTrue(panel.news_collapsed)
        self.assertEqual((panel.WIDTH, panel.HEIGHT), (300, 424))
        self.assertEqual(panel._news_bounds(), (0, 0))
        panel._toggle_news_collapsed()
        self.assertFalse(panel.news_collapsed)
        self.assertEqual((panel.WIDTH, panel.HEIGHT), (640, 446))

    def test_poll_results_populates_news_and_cache(self):
        panel = self._panel()
        panel._res = queue.Queue()
        panel._news_profile = mock.Mock(return_value="us")
        panel.app.root.after = mock.Mock()
        payload = {"items": self._items(2), "source": "Google News"}
        panel._res.put(("news", payload))
        panel.news_loading = True
        panel._poll_results()
        self.assertEqual(len(panel.news_items), 2)
        self.assertEqual(panel.news_source, "Google News")
        self.assertFalse(panel.news_loading)
        cached = sw.news_cache_get("AAPL", "tr", "us")
        self.assertIsNotNone(cached)
        self.assertEqual(len(cached["items"]), 2)
        panel.app.root.after.assert_called_once()



class NewsFetchTest(unittest.TestCase):
    def test_fetch_news_falls_back_to_yahoo(self):
        google = mock.Mock(status_code=500)
        yahoo = mock.Mock(
            status_code=200,
            text=("<rss version=\"2.0\"><channel>"
                  "<item><title>AAPL rises on demand</title>"
                  "<link>https://example.test/1</link></item>"
                  "<item><title>Apple Inc. expands</title>"
                  "<link>https://example.test/2</link></item>"
                  "</channel></rss>"))
        with mock.patch.object(sw, "_http_get",
                               side_effect=[google, yahoo]) as get:
            result = sw.fetch_news("AAPL", "Apple Inc.", "us", "en")
        self.assertIsNotNone(result)
        self.assertEqual(result["source"], "Yahoo Finance")
        self.assertEqual(len(result["items"]), 2)
        self.assertEqual(get.call_count, 2)



class FeatureUiRegressionTest(unittest.TestCase):
    """Yeni widget özelliklerinin UI/config sözleşmeleri."""

    def _row_widget(self):
        w = sw.StockWidget.__new__(sw.StockWidget)
        w.canvas = _FakeCanvas()
        w.items = {"AAA": {"tag": "row_AAA", "y": 0, "price": None}}
        w.cfg = {"extended_hours": True, "symbols": ["AAA"],
                 "symbol_groups": {}, "symbol_colors": {}}
        w.W = 300
        w.PAD = 10
        w.offline = False
        w.S = 1.0
        w._row_photos = {}
        w.font_pct = _StubFont()
        w.font_name = _StubFont()
        w.f_pct = ("Segoe UI", 8, "bold")
        w.f_name = ("Segoe UI", 7)
        w.ro = lambda v: int(round(v))
        w.s = lambda v: int(round(v))
        w._ellipsize = lambda text, font, px: text
        return w

    def _row_info(self):
        return {"change_pct": 1.0, "change_abs": 0.1, "price": 10.0,
                "currency": "USD", "name": "Test", "spark": [],
                "ext_session": None}

    def test_custom_symbol_color_overrides_group_color(self):
        w = self._row_widget()
        w.cfg["symbol_colors"] = {"AAA": "#123456"}
        w._render_row("AAA", self._row_info())
        rects = [it for it in w.canvas.items
                 if it["kind"] == "rect" and it["opts"].get("fill") == "#123456"]
        self.assertTrue(rects)

    def test_heatmap_height_and_cells(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"symbols": ["S%02d" % i for i in range(11)],
                   "heatmap_mode": True, "positions": {}}
        app._view_symbols = list(app.cfg["symbols"])
        app.HEADER_H = 34
        app.ROW_H = 40
        app.W = 300
        app.PAD = 10
        app.s = lambda v: int(round(v))
        app.ro = lambda v: int(round(v))
        app.canvas = _FakeCanvas()
        app.last = {sym: {"change_pct": 1.0} for sym in app._view_symbols}
        self.assertEqual(app._heatmap_row_count(), 2)
        base = app.HEADER_H + 11 * app.ROW_H + 30
        self.assertGreaterEqual(app._row_height(), base + 40)
        app._draw_heatmap_strip(100)
        cells = [it for it in app.canvas.items
                 if "heatmap_cell" in it["tags"] or
                 any(str(t).startswith("heatcell_") for t in it["tags"])]
        self.assertGreaterEqual(len(cells), 11)
        self.assertIn(("heatcell_0", "<Button-1>"), app.canvas.bindings)

    def test_heatmap_off_does_not_add_height(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"symbols": ["AAA"], "heatmap_mode": False, "positions": {}}
        app._view_symbols = ["AAA"]
        app.HEADER_H = 34
        app.ROW_H = 40
        app.s = lambda v: int(round(v))
        self.assertEqual(app._heatmap_extra_height(), 0)
        self.assertEqual(app._row_height(), 34 + 40 + 30)

    def test_release_snaps_to_screen_edge_when_enabled(self):
        class Root:
            def __init__(self):
                self.x = 12
                self.y = 500
                self.h = 400
                self.calls = []

            def winfo_x(self):
                return self.x

            def winfo_y(self):
                return self.y

            def winfo_height(self):
                return self.h

            def geometry(self, spec):
                self.calls.append(spec)
                left, top = spec.lstrip("+").split("+")
                self.x, self.y = int(left), int(top)

        app = sw.StockWidget.__new__(sw.StockWidget)
        app.root = Root()
        app.W = 300
        app.cfg = {"symbols": ["AAA"], "dock_snap": True}
        app._drag_state = None
        app._moved = True
        app._row_index_at = lambda y: None
        app.s = lambda v: int(round(v))
        with mock.patch.object(sw, "monitor_work_area",
                               return_value=(0, 0, 1920, 1080)), \
             mock.patch.object(sw, "save_config"):
            app._release(mock.Mock(y=0))
        self.assertEqual((app.cfg["x"], app.cfg["y"]), (0, 500))
        self.assertIn("+0+500", app.root.calls)

    def test_release_snaps_even_when_drag_overshoots_edge(self):
        class Root:
            def __init__(self):
                self.x = -160
                self.y = 500
                self.h = 400
                self.calls = []

            def winfo_x(self):
                return self.x

            def winfo_y(self):
                return self.y

            def winfo_height(self):
                return self.h

            def geometry(self, spec):
                self.calls.append(spec)
                left, top = spec.lstrip("+").split("+")
                self.x, self.y = int(left), int(top)

        app = sw.StockWidget.__new__(sw.StockWidget)
        app.root = Root()
        app.W = 300
        app.cfg = {"symbols": ["AAA"], "dock_snap": True}
        app._drag_state = None
        app._moved = True
        app._row_index_at = lambda y: None
        app.s = lambda v: int(round(v))
        with mock.patch.object(sw, "monitor_work_area",
                               return_value=(0, 0, 1920, 1080)),              mock.patch.object(sw, "save_config"):
            app._release(mock.Mock(y=0))
        self.assertEqual((app.cfg["x"], app.cfg["y"]), (0, 500))
        self.assertIn("+0+500", app.root.calls)

    def test_market_tooltip_includes_countdowns(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.canvas = _FakeCanvas()
        app.dot_id = app.canvas.create_oval(0, 0, 1, 1)
        app.phase_id = app.canvas.create_text(0, 0, text="")
        app.time_id = app.canvas.create_text(0, 0, text="")
        app.upd_id = app.canvas.create_text(0, 0, text="")
        app.src_id = None
        app.cfg = {"symbols": [], "extended_hours": True}
        app._view_symbols = []
        app.last = {}
        app.offline = False
        app.stale = False
        app._data_ts = time.time()
        app._rel_time = lambda: "az önce"
        app._search_query = ""
        app._alarm_until = 0
        app._alarm_msg = ""
        with mock.patch.object(widget_features, "market_countdowns",
                               return_value=["ABD kapanış 2s 00dk"]):
            app._update_status()
        self.assertIn("ABD kapanış 2s 00dk", app._market_detail)

    def test_plain_click_never_docks_or_moves_window(self):
        class Root:
            def winfo_x(self):
                return 12

            def winfo_y(self):
                return 500

            def winfo_height(self):
                return 400

            def geometry(self, spec):
                raise AssertionError("tıklama dock/geometry tetiklememeli")

        app = sw.StockWidget.__new__(sw.StockWidget)
        app.root = Root()
        app.W = 300
        app.cfg = {"symbols": ["AAA"], "dock_snap": True}
        app._drag_state = None
        app._moved = False
        app._row_index_at = lambda y: None
        app.s = lambda v: int(round(v))
        with mock.patch.object(sw, "save_config") as save:
            app._release(mock.Mock(y=0))
        save.assert_not_called()
        self.assertNotIn("x", app.cfg)
        self.assertNotIn("y", app.cfg)

    def test_release_does_not_snap_when_disabled(self):
        class Root:
            def winfo_x(self):
                return 12

            def winfo_y(self):
                return 500

            def winfo_height(self):
                return 400

            def geometry(self, spec):
                raise AssertionError("dock kapalıyken geometry çağrılmamalı")

        app = sw.StockWidget.__new__(sw.StockWidget)
        app.root = Root()
        app.W = 300
        app.cfg = {"symbols": ["AAA"], "dock_snap": False}
        app._drag_state = None
        app._moved = True
        app._row_index_at = lambda y: None
        app.s = lambda v: int(round(v))
        with mock.patch.object(sw, "monitor_work_area",
                               return_value=(0, 0, 1920, 1080)), \
             mock.patch.object(sw, "save_config"):
            app._release(mock.Mock(y=0))
        self.assertEqual((app.cfg["x"], app.cfg["y"]), (12, 500))



class TickerModeTest(unittest.TestCase):
    """Tek satır kayan yazı modu sözleşmeleri."""

    def _ticker_widget(self, symbols=("AAA", "BBB")):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"symbols": list(symbols), "ticker_mode": True,
                   "extended_hours": True}
        app._view_symbols = list(symbols)
        app.canvas = _FakeCanvas()
        app.last = {}
        app.offline = False
        app.W = 560
        app.density = "normal"
        app.s = lambda v: int(round(v))
        app._ticker_clip = (14, 514)
        app._ticker_gap = 26
        app._ticker_mid = 15.0
        return app

    def test_config_validation(self):
        cfg = sw.normalize_config({}, valid_themes=set(sw.PALETTES))
        self.assertFalse(cfg["ticker_mode"])
        cfg = sw.normalize_config({"ticker_mode": "evet"},
                                  valid_themes=set(sw.PALETTES))
        self.assertTrue(cfg["ticker_mode"])
        cfg = sw.normalize_config({"ticker_mode": "bozuk"},
                                  valid_themes=set(sw.PALETTES))
        self.assertFalse(cfg["ticker_mode"])

    def test_ticker_text_formats_price(self):
        app = self._ticker_widget()
        app.last = {"AAA": {"price": 190.5, "change_pct": 1.234,
                            "currency": "USD"}}
        text, col = app._ticker_text_for("AAA")
        self.assertIn("AAA", text)
        self.assertIn("+1.23%", text)
        self.assertIn("▲", text)
        self.assertEqual(col, sw.GREEN)
        app.last["AAA"]["change_pct"] = -2.5
        text, col = app._ticker_text_for("AAA")
        self.assertIn("▼", text)
        self.assertEqual(col, sw.RED)

    def test_ticker_text_missing_data_and_nasdaq(self):
        app = self._ticker_widget()
        text, col = app._ticker_text_for("AAA")
        self.assertEqual(text, "AAA —")
        app.last = {"AAA": {"price": 10.0, "change_pct": 0.5,
                            "currency": "USD", "source": "nasdaq"}}
        text, _col = app._ticker_text_for("AAA")
        self.assertTrue(text.startswith("NQ "))

    def test_ticker_text_extended_hours_preferred(self):
        app = self._ticker_widget()
        app.last = {"AAA": {"price": 100.0, "change_pct": 1.0,
                            "currency": "USD", "ext_session": "post",
                            "ext_price": 105.0, "ext_change_pct": 6.0}}
        text, _col = app._ticker_text_for("AAA")
        self.assertIn("+6.00%", text)
        app.cfg["extended_hours"] = False
        text, _col = app._ticker_text_for("AAA")
        self.assertIn("+1.00%", text)

    def test_chain_repeats_to_fill_viewport(self):
        app = self._ticker_widget()
        app._build_ticker_items()
        # 2 sembol x 100 px + bosluk: tek tur ~252 px, 500 px alan icin tekrar.
        self.assertGreaterEqual(len(app._ticker_items), 4)
        total = len(app.cfg["symbols"])
        self.assertEqual(len(app._ticker_items) % total, 0)

    def test_advance_moves_items_left(self):
        app = self._ticker_widget()
        app._build_ticker_items()
        before = [it["x"] for it in app._ticker_items]
        app._ticker_advance(dx=10)
        after = [it["x"] for it in app._ticker_items]
        for b, a in zip(before, after):
            self.assertAlmostEqual(a, b - 10)

    def test_advance_wraps_item_to_right_end(self):
        app = self._ticker_widget()
        app._build_ticker_items()
        first = app._ticker_items[0]
        app._ticker_advance(dx=200)
        others = [it for it in app._ticker_items if it is not first]
        right_end = max(it["x"] + it["w"] for it in others)
        self.assertEqual(first["x"], right_end + app._ticker_gap)
        # Sarma sonrası zincirde çakışma olmamalı.
        xs = sorted((it["x"], it["w"]) for it in app._ticker_items)
        for (x1, w1), (x2, _w2) in zip(xs, xs[1:]):
            self.assertGreaterEqual(x2, x1 + w1)

    def test_symbol_hit_test(self):
        app = self._ticker_widget()
        app._build_ticker_items()
        item = app._ticker_items[0]
        self.assertEqual(app._ticker_symbol_at(item["x"] + 1), item["sym"])
        self.assertIsNone(app._ticker_symbol_at(-1000))

    def test_geometry_compact(self):
        app = self._ticker_widget(symbols=("AAA", "BBB", "CCC", "DDD", "EEE"))
        self.assertEqual(app._win_width(), 560)
        app.cfg["ticker_mode"] = False
        self.assertEqual(app._win_width(), 300)
        app.cfg["ticker_mode"] = True
        h_ticker = app._row_height()
        self.assertEqual(h_ticker, 30)
        app.cfg["ticker_mode"] = False
        app.HEADER_H = 34
        app.ROW_H = 40
        app.cfg["positions"] = {}
        app.cfg["heatmap_mode"] = False
        self.assertGreater(app._row_height(), h_ticker)

    def test_release_click_opens_detail(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"symbols": ["AAA"], "ticker_mode": True}
        app._drag_state = None
        app._moved = False
        app._ticker_symbol_at = lambda x: "AAA"
        opened = []
        app.open_detail = lambda sym: opened.append(sym)
        app._release(mock.Mock(x=50, y=10))
        self.assertEqual(opened, ["AAA"])

    def test_release_drag_does_not_open_detail(self):
        app = sw.StockWidget.__new__(sw.StockWidget)

        class Root:
            def winfo_x(self):
                return 500

            def winfo_y(self):
                return 300

            def winfo_height(self):
                return 30

            def geometry(self, spec):
                pass

        app.root = Root()
        app.W = 560
        app.cfg = {"symbols": ["AAA"], "ticker_mode": True,
                   "dock_snap": False}
        app._drag_state = None
        app._moved = True
        app.s = lambda v: int(round(v))
        opened = []
        app.open_detail = lambda sym: opened.append(sym)
        with mock.patch.object(sw, "save_config"):
            app._release(mock.Mock(x=50, y=10))
        self.assertEqual(opened, [])



if __name__ == "__main__":
    unittest.main()
