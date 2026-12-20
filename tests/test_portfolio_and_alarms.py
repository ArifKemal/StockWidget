"""Portföy hesaplamaları ve alarm değerlendirme testleri."""
import datetime
import os
import tempfile
import threading
import unittest
from unittest import mock

import stock_widget as sw
from tests._helpers import _FakeCanvas, _StubFont


class AlarmTest(unittest.TestCase):
    def test_clean_alarms(self):
        out = sw.clean_alarms({
            "aapl": {"above": "200", "below": "150", "pct": "5"},
            "BAD SYM": {"above": 1},
            "ZERO": {"above": 0, "pct": -2},
            "LIST": [1, 2],
        })
        self.assertEqual(out, {"AAPL": {"above": 200.0, "below": 150.0,
                                        "pct": 5.0, "extended": False}})
        self.assertEqual(sw.clean_alarms([]), {})
        self.assertEqual(sw.clean_alarms({"A": {"extended": True}}), {})

    def _info(self, price=100.0, pct=1.0, ext=None, ext_price=None,
              ext_pct=None):
        return {"price": price, "change_pct": pct, "currency": "USD",
                "ext_session": ext, "ext_price": ext_price,
                "ext_change_pct": ext_pct}

    def test_above_latches_until_it_returns(self):
        state = {}
        rule = {"above": 100.0}
        self.assertEqual(sw.evaluate_alarm("A", self._info(99), rule, state), [])
        events = sw.evaluate_alarm("A", self._info(101), rule, state)
        self.assertEqual(len(events), 1)
        self.assertIn("üzerine", events[0])
        self.assertEqual(sw.evaluate_alarm("A", self._info(102), rule, state), [])
        sw.evaluate_alarm("A", self._info(99), rule, state)
        self.assertEqual(len(sw.evaluate_alarm("A", self._info(101), rule,
                                               state)), 1)

    def test_below_and_pct(self):
        state = {}
        rule = {"below": 90.0, "pct": 5.0}
        self.assertEqual(sw.evaluate_alarm("A", self._info(95, 1), rule, state),
                         [])
        events = sw.evaluate_alarm("A", self._info(89, -6), rule, state)
        self.assertEqual(len(events), 2)
        self.assertTrue(any("altına" in e for e in events))
        self.assertTrue(any("günlük değişim" in e for e in events))
        self.assertEqual(sw.evaluate_alarm("A", self._info(89, -6), rule,
                                           state), [])

    def test_extended_rule_uses_prepost_price(self):
        info = self._info(100, 1, ext="pre", ext_price=105, ext_pct=2)
        self.assertEqual(sw.evaluate_alarm("A", info, {"above": 102}, {},
                                           extended=False), [])
        state = {}
        self.assertEqual(len(sw.evaluate_alarm("A", info, {"above": 102},
                                               state, extended=True)), 1)

    def test_missing_price_does_not_crash_or_trigger(self):
        state = {}
        self.assertEqual(sw.evaluate_alarm(
            "A", {"price": None, "change_pct": None},
            {"above": 1, "pct": 1}, state), [])
        self.assertEqual(state, {})

    def test_alarm_quote_falls_back_to_regular(self):
        price, pct = sw.alarm_quote(
            self._info(100, 1, ext="post", ext_price=None), True)
        self.assertEqual((price, pct), (100.0, 1.0))



class PortfolioExtraTest(unittest.TestCase):
    def test_clean_positions_target_and_note(self):
        out = sw.clean_positions({"AAPL": {
            "qty": 2, "avg": 100, "target": "150", "note": "  uzun vade  "}})
        self.assertEqual(out["AAPL"]["target"], 150.0)
        self.assertEqual(out["AAPL"]["note"], "uzun vade")
        out = sw.clean_positions({"AAPL": {
            "qty": 2, "avg": 100, "target": 0, "note": 5}})
        self.assertNotIn("target", out["AAPL"])
        self.assertNotIn("note", out["AAPL"])

    def test_csv_rows_keep_currencies_separate(self):
        rows = sw.portfolio_csv_rows(
            {"AAPL": {"qty": 2, "avg": 100, "target": 150,
                      "note": "not"},
             "SAP": {"qty": 1, "avg": 100}},
            {"AAPL": {"price": 120, "prev_close": 110, "currency": "USD"},
             "SAP": {"price": 90, "prev_close": 95, "currency": "EUR"}})
        self.assertEqual(len(rows), 2)
        by_sym = {r[0]: r for r in rows}
        self.assertEqual(by_sym["AAPL"][5], "USD")
        self.assertEqual(by_sym["AAPL"][7], 240.0)
        self.assertEqual(by_sym["AAPL"][9], 40.0)
        self.assertEqual(by_sym["AAPL"][10], 20.0)
        self.assertEqual(by_sym["SAP"][5], "EUR")
        self.assertEqual(by_sym["SAP"][9], -10.0)

    def test_by_currency_totals(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"positions": {"AAPL": {"qty": 2, "avg": 100},
                                 "SAP": {"qty": 1, "avg": 100}},
                   "portfolio_show_cost": True}
        app.last = {"AAPL": {"price": 120, "prev_close": 110,
                             "currency": "USD"},
                    "SAP": {"price": 90, "prev_close": 95,
                            "currency": "EUR"}}
        totals = app._portfolio_by_currency()
        self.assertEqual(sorted(totals), ["EUR", "USD"])
        self.assertAlmostEqual(totals["USD"]["value"], 240.0)
        self.assertAlmostEqual(totals["USD"]["cost"], 200.0)
        self.assertAlmostEqual(totals["USD"]["day"], 20.0)
        self.assertAlmostEqual(totals["EUR"]["day"], -5.0)

    def test_csv_empty_portfolio(self):
        self.assertEqual(sw.portfolio_csv_rows({}, {}), [])

    def test_parse_portfolio_csv_text_roundtrip(self):
        text = (
            "Sembol;Adet;Ortalama;Hedef;Not;ParaBirimi;Fiyat;Deger\n"
            "AAPL;2;100;150;uzun vade;USD;120;240\n"
            "MSFT;1,5;200,25;;'=dikkat;USD;210;315\n"
            "\n"
            "TOPLAM;;;;;;;\n"
        )
        out = sw.parse_portfolio_csv_text(text)
        self.assertEqual(out["errors"], [])
        self.assertEqual(out["positions"]["AAPL"], {
            "qty": 2.0, "avg": 100.0, "target": 150.0,
            "note": "uzun vade", "currency": "USD"})
        self.assertEqual(out["positions"]["MSFT"], {
            "qty": 1.5, "avg": 200.25, "note": "=dikkat",
            "currency": "USD"})

    def test_parse_portfolio_csv_text_reports_bad_rows(self):
        text = (
            "Sembol;Adet;Ortalama;Hedef;Not\n"
            "AAPL;2;100;150;ok\n"
            "AAPL;3;101;;yinelenen\n"
            "###;1;10;;\n"
            "MSFT;0;10;;\n"
            "NVDA;1;-1;;\n"
            "GOOGL;1;10;-5;;\n"
        )
        out = sw.parse_portfolio_csv_text(text)
        self.assertEqual(list(out["positions"]), ["AAPL"])
        joined = "\n".join(out["errors"])
        self.assertIn("yineleniyor", joined)
        self.assertIn("geçersiz sembol", joined)
        self.assertIn("geçersiz adet", joined)
        self.assertIn("geçersiz ortalama", joined)
        self.assertIn("geçersiz hedef", joined)

    def test_parse_portfolio_csv_rejects_bad_currency_and_magnitude(self):
        text = (
            "Sembol;Adet;Ortalama;Hedef;Not;ParaBirimi\n"
            "AAPL;2;100;;ok;U$D\n"
            "MSFT;1e13;10;;ok;USD\n"
            "NVDA;1;1e13;;ok;USD\n"
            "GOOGL;1;10;1e13;ok;USD\n"
            "AMZN;1;10;;ok;USD\n"
        )
        out = sw.parse_portfolio_csv_text(text)
        self.assertEqual(list(out["positions"]), ["AMZN"])
        joined = "\n".join(out["errors"])
        self.assertIn("geçersiz para birimi", joined)
        self.assertIn("sayı sınırı aşıldı", joined)
        self.assertIn("geçersiz hedef", joined)

    def test_clean_positions_rejects_extreme_magnitude(self):
        out = sw.clean_positions({
            "AAPL": {"qty": 1e13, "avg": 10},
            "MSFT": {"qty": 1, "avg": 1e13},
            "NVDA": {"qty": 1, "avg": 10, "target": 1e13},
        })
        self.assertNotIn("AAPL", out)
        self.assertNotIn("MSFT", out)
        self.assertNotIn("target", out["NVDA"])

    def test_import_portfolio_csv_merges_and_adds_symbols(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {
            "symbols": ["AAPL"],
            "positions": {"AAPL": {"qty": 2, "avg": 100}},
        }
        app.root = object()
        app.build_ui = mock.Mock()
        app._restore_position = mock.Mock()
        app.open_portfolio_editor = mock.Mock()
        app.wake = threading.Event()
        app._force_refresh = False
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "portfoy.csv")
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                f.write(
                    "Sembol;Adet;Ortalama;Hedef;Not\n"
                    "AAPL;4;110;150;güncel\n"
                    "MSFT;1,5;200,25;;yeni\n"
                )
            with mock.patch.object(sw.filedialog, "askopenfilename",
                                   return_value=path), \
                    mock.patch.object(sw.messagebox, "askyesno",
                                      return_value=True), \
                    mock.patch.object(sw.messagebox, "showinfo"), \
                    mock.patch.object(sw, "save_config",
                                      return_value=True) as save_mock:
                app.import_portfolio_csv()
        positions = app.cfg["positions"]
        self.assertEqual(positions["AAPL"], {
            "qty": 4.0, "avg": 110.0, "target": 150.0,
            "note": "güncel"})
        self.assertEqual(positions["MSFT"], {"qty": 1.5, "avg": 200.25,
                                             "note": "yeni"})
        self.assertEqual(app.cfg["symbols"], ["AAPL", "MSFT"])
        save_mock.assert_called_once_with(app.cfg)
        app.build_ui.assert_called_once_with()
        app._restore_position.assert_called_once_with()
        self.assertTrue(app.wake.is_set())

    def test_import_portfolio_csv_cancel_leaves_config(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        before_positions = {"AAPL": {"qty": 2, "avg": 100}}
        app.cfg = {"symbols": ["AAPL"], "positions": dict(before_positions)}
        app.root = object()
        app.build_ui = mock.Mock()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "portfoy.csv")
            with open(path, "w", encoding="utf-8") as f:
                f.write("Sembol;Adet;Ortalama\nAAPL;4;110\n")
            with mock.patch.object(sw.filedialog, "askopenfilename",
                                   return_value=path), \
                    mock.patch.object(sw.messagebox, "askyesno",
                                      return_value=False), \
                    mock.patch.object(sw, "save_config") as save_mock:
                app.import_portfolio_csv()
        self.assertEqual(app.cfg["positions"], before_positions)
        save_mock.assert_not_called()
        app.build_ui.assert_not_called()

    def test_import_portfolio_csv_respects_symbol_limit(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        symbols = ["AAPL"] + ["S%02d" % n for n in range(19)]
        app.cfg = {"symbols": symbols,
                   "positions": {"AAPL": {"qty": 2, "avg": 100}}}
        app.root = object()
        app.build_ui = mock.Mock()
        app._restore_position = mock.Mock()
        app.wake = threading.Event()
        app._force_refresh = False
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "portfoy.csv")
            with open(path, "w", encoding="utf-8") as f:
                f.write("Sembol;Adet;Ortalama\nAAPL;4;110\nMSFT;1;200\n")
            with mock.patch.object(sw.filedialog, "askopenfilename",
                                   return_value=path), \
                    mock.patch.object(sw.messagebox, "askyesno",
                                      return_value=True), \
                    mock.patch.object(sw.messagebox, "showinfo"), \
                    mock.patch.object(sw, "save_config", return_value=True):
                app.import_portfolio_csv()
        self.assertEqual(app.cfg["positions"]["AAPL"],
                         {"qty": 4.0, "avg": 110.0})
        self.assertNotIn("MSFT", app.cfg["positions"])
        self.assertEqual(app.cfg["symbols"], symbols)

    def test_hidden_portfolio_amount_is_masked(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"positions": {"AAPL": {"qty": 2, "avg": 100}},
                   "portfolio_show_cost": True,
                   "hide_portfolio_amount": True}
        app.last = {"AAPL": {"price": 150, "prev_close": 140,
                             "currency": "USD"}}
        app.canvas = _FakeCanvas()
        app.W = 300
        app.PAD = 10
        app.s = lambda v: int(round(v))
        app.font_pct = _StubFont()
        app.mono = "Courier"
        app._round_rect = lambda *a, **k: None
        app._draw_portfolio(0)
        texts = [i["opts"].get("text", "") for i in app.canvas.items
                 if i["kind"] == "text"]
        self.assertTrue(any("••••" in text for text in texts), texts)
        self.assertFalse(any("$" in text for text in texts), texts)

    def test_privacy_toggle_persists(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"hide_portfolio_amount": False}
        app.privacy_var = mock.Mock()
        app._update_privacy_button = mock.Mock()
        app._update_portfolio = mock.Mock()
        with mock.patch.object(sw, "save_config", return_value=True):
            app.set_portfolio_privacy(True)
        self.assertTrue(app.cfg["hide_portfolio_amount"])
        app.privacy_var.set.assert_called_once_with(True)
        app._update_portfolio.assert_called_once()
        with mock.patch.object(sw, "save_config", return_value=True):
            app.toggle_portfolio_privacy()
        self.assertFalse(app.cfg["hide_portfolio_amount"])



class AlarmExtraTest(unittest.TestCase):
    def test_profit_and_loss_thresholds(self):
        rule = {"profit": 10, "loss": 5}
        state = {}
        info = {"price": 120, "prev_close": 100, "change_pct": 20,
                "currency": "USD"}
        pos = {"qty": 2, "avg": 100}
        events = sw.evaluate_alarm("A", info, rule, state, False, pos)
        self.assertEqual(len(events), 1)
        self.assertIn("kâr", events[0])
        self.assertEqual(sw.evaluate_alarm("A", info, rule, state, False, pos),
                         [])
        info = {"price": 90, "prev_close": 100, "change_pct": -10,
                "currency": "USD"}
        events = sw.evaluate_alarm("A", info, rule, state, False, pos)
        self.assertEqual(len(events), 1)
        self.assertIn("zarar", events[0])

    def test_profit_rule_needs_position(self):
        events = sw.evaluate_alarm(
            "A", {"price": 120, "change_pct": 1, "currency": "USD"},
            {"profit": 5}, {}, False, None)
        self.assertEqual(events, [])

    def test_quiet_time(self):
        self.assertTrue(sw.is_quiet_time(
            datetime.datetime(2026, 1, 1, 23, 30), 23, 8))
        self.assertTrue(sw.is_quiet_time(
            datetime.datetime(2026, 1, 1, 7, 59), 23, 8))
        self.assertFalse(sw.is_quiet_time(
            datetime.datetime(2026, 1, 1, 8, 0), 23, 8))
        self.assertTrue(sw.is_quiet_time(
            datetime.datetime(2026, 1, 1, 12, 0), 9, 17))
        self.assertFalse(sw.is_quiet_time(
            datetime.datetime(2026, 1, 1, 12, 0), 9, 9))

    def test_alarm_history(self):
        entries = sw.append_alarm_history([], ["A alarm", "B alarm"], ts=100)
        entries = sw.append_alarm_history(entries, ["C alarm"], ts=200)
        self.assertEqual([e["message"] for e in entries],
                         ["A alarm", "B alarm", "C alarm"])
        self.assertEqual(sw.clean_alarm_history([{"message": ""}]), [])
        self.assertEqual(sw.clean_alarm_history("x"), [])



class ChartAlarmTest(unittest.TestCase):
    def test_chart_price_mapping(self):
        self.assertAlmostEqual(sw.chart_price_at(0, 0, 100, 10, 20), 20.0)
        self.assertAlmostEqual(sw.chart_price_at(50, 0, 100, 10, 20), 15.0)
        self.assertAlmostEqual(sw.chart_price_at(100, 0, 100, 10, 20), 10.0)
        self.assertIsNone(sw.chart_price_at(-1, 0, 100, 10, 20))
        self.assertIsNone(sw.chart_price_at(101, 0, 100, 10, 20))
        self.assertIsNone(sw.chart_price_at(50, 0, 0, 10, 20))
        self.assertIsNone(sw.chart_price_at(50, 0, 100, 20, 10))

    def test_chart_price_rounding(self):
        self.assertEqual(sw.round_chart_price(123.456), 123.46)
        self.assertEqual(sw.round_chart_price(0.123456), 0.1235)
        self.assertIsNone(sw.round_chart_price(0))
        self.assertIsNone(sw.round_chart_price("x"))

    def test_set_and_clear_alarm_levels(self):
        alarms = {"AAPL": {"below": 100, "extended": True}}
        alarms = sw.set_alarm_level(alarms, "AAPL", "above", 200.126)
        self.assertEqual(alarms["AAPL"]["above"], 200.13)
        self.assertEqual(alarms["AAPL"]["below"], 100.0)
        self.assertTrue(alarms["AAPL"]["extended"])
        alarms = sw.clear_alarm_level(alarms, "AAPL", "above")
        self.assertNotIn("above", alarms["AAPL"])
        self.assertIn("below", alarms["AAPL"])
        self.assertEqual(sw.clear_alarm_level(alarms, "AAPL"), {})
        self.assertEqual(sw.set_alarm_level({}, "A", "bad", 1), {})

    def test_alarm_lines_are_drawn(self):
        half = sw.DetailPanel.__new__(sw.DetailPanel)
        half.canvas = _FakeCanvas()
        half.s = lambda v: int(round(v))
        half.symbol = "AAPL"
        half.app = mock.Mock()
        half.app.cfg = {"alarms": {"AAPL": {"above": 115, "below": 105}}}
        half._draw_alarm_lines({}, 100.0, 120.0, 20.0, 0, 200, 0, 100)
        lines = [i for i in half.canvas.items if i["kind"] == "line"]
        texts = [i for i in half.canvas.items if i["kind"] == "text"]
        self.assertEqual(len(lines), 2)
        self.assertEqual(len(texts), 2)
        self.assertTrue(all(i["opts"]["fill"] == sw.AMBER for i in lines))

    def test_off_range_alarm_arrows(self):
        half = sw.DetailPanel.__new__(sw.DetailPanel)
        half.canvas = _FakeCanvas()
        half.s = lambda v: int(round(v))
        half.symbol = "AAPL"
        half.app = mock.Mock()
        half.app.cfg = {"alarms": {"AAPL": {"above": 130, "below": 80}}}
        half._draw_alarm_lines({"currency": "USD"}, 100.0, 120.0, 20.0,
                               0, 200, 0, 100)
        texts = [i["opts"].get("text", "") for i in half.canvas.items
                 if i["kind"] == "text"]
        self.assertTrue(any(text.startswith("↑") for text in texts), texts)
        self.assertTrue(any(text.startswith("↓") for text in texts), texts)
        self.assertFalse(any(i["kind"] == "line" for i in half.canvas.items))

    def test_app_chart_alarm_persists(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"alarms": {}}
        app.last = {"AAPL": {"price": 150}}
        app._alarm_state = {}
        app._render_keys = {}
        app._render_row = mock.Mock()
        with mock.patch.object(sw, "save_config", return_value=True):
            app.set_chart_alarm("AAPL", "above", 160.126)
        self.assertEqual(app.cfg["alarms"]["AAPL"]["above"], 160.13)
        app._render_row.assert_called_once()
        with mock.patch.object(sw, "save_config", return_value=True):
            app.clear_chart_alarms("AAPL")
        self.assertEqual(app.cfg["alarms"], {})



class PortfolioDepthCoreTest(unittest.TestCase):
    def test_normalize_portfolio_extras(self):
        raw = dict(sw.SETTINGS_DEFAULTS)
        raw.update({
            "cash": {"usd": 100.5, "TRY": -20, "bad currency": 5},
            "dividends": [
                {"date": "2026-01-10", "symbol": "aapl", "amount": 2.5,
                 "currency": "usd", "note": "  üç aylık  "},
                {"date": "bad", "amount": 2, "currency": "USD"},
                {"date": "2026-01-11", "amount": -1, "currency": "USD"},
            ],
            "realized": [
                {"date": "2026-01-12", "symbol": "MSFT", "amount": -30,
                 "currency": "USD"},
            ],
        })
        cfg = sw.normalize_config(raw, sw.PALETTES)
        self.assertEqual(cfg["cash"], {"USD": 100.5, "TRY": -20.0})
        self.assertEqual(len(cfg["dividends"]), 1)
        self.assertEqual(cfg["dividends"][0]["symbol"], "AAPL")
        self.assertEqual(cfg["dividends"][0]["note"], "üç aylık")
        self.assertEqual(cfg["realized"][0]["amount"], -30.0)

    def test_position_currency_and_extras_totals(self):
        rec = {"qty": 1, "avg": 10, "currency": "EUR"}
        self.assertEqual(sw.position_currency(rec, {"currency": "USD"}), "EUR")
        self.assertEqual(sw.position_currency({"qty": 1}, {"currency": "TRY"}), "TRY")
        totals = sw.portfolio_extras_totals(
            {"USD": 100, "TRY": 50},
            [{"amount": 5, "currency": "USD", "date": "2026-01-01"}],
            [{"amount": -20, "currency": "USD", "date": "2026-01-02"}])
        self.assertEqual(totals["USD"]["cash"], 100)
        self.assertEqual(totals["USD"]["dividends"], 5)
        self.assertEqual(totals["USD"]["realized"], -20)
        self.assertEqual(totals["USD"]["total"], 85)
        self.assertEqual(totals["TRY"]["total"], 50)

    def test_portfolio_csv_import_preserves_currency_column(self):
        text = "Sembol;Adet;Ortalama;Hedef;Not;ParaBirimi\nAAPL;2;100;;x;EUR\n"
        parsed = sw.parse_portfolio_csv_text(text)
        self.assertEqual(parsed["positions"]["AAPL"]["currency"], "EUR")

    def test_portfolio_totals_use_explicit_currency(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = dict(sw.SETTINGS_DEFAULTS)
        app.cfg["positions"] = {
            "AAA": {"qty": 2, "avg": 10, "currency": "EUR"}}
        app.cfg["extended_hours"] = True
        app.last = {"AAA": {"price": 12.0, "prev_close": 10.0,
                            "currency": "USD"}}
        groups = app._portfolio_by_currency()
        self.assertIn("EUR", groups)
        self.assertNotIn("USD", groups)
        self.assertEqual(groups["EUR"]["value"], 24.0)



class AlarmIndicatorsTest(unittest.TestCase):
    """Hacim/RSI/SMA alarm türlerinin sözleşmeleri."""

    def _info(self, spark, volumes):
        return {"price": spark[-1], "change_pct": 1.0, "currency": "USD",
                "spark": list(spark), "spark_volumes": list(volumes)}

    def test_vol_spike_alarm_fires_once(self):
        info = self._info([10, 10, 10, 10], [1, 1, 1, 5])
        state = {}
        events = sw.evaluate_alarm("AAA", info, {"vol_spike": 2.0}, state)
        self.assertEqual(len(events), 1)
        self.assertIn("hacim", events[0])
        # koşul devam ederken tekrar etmez
        events = sw.evaluate_alarm("AAA", info, {"vol_spike": 2.0}, state)
        self.assertEqual(events, [])
        # koşul kalkınca yeniden kurulur
        calm = self._info([10, 10, 10, 10], [1, 1, 1, 1])
        sw.evaluate_alarm("AAA", calm, {"vol_spike": 2.0}, state)
        events = sw.evaluate_alarm("AAA", info, {"vol_spike": 2.0}, state)
        self.assertEqual(len(events), 1)

    def test_rsi_alarms(self):
        # sürekli yükselen seri RSI 100'e yaklaşır
        rising = [float(i) for i in range(1, 25)]
        info = self._info(rising, [1] * len(rising))
        state = {}
        events = sw.evaluate_alarm("AAA", info, {"rsi_above": 70.0}, state)
        self.assertTrue(any("RSI" in e for e in events))
        falling = [float(25 - i) for i in range(24)]
        info = self._info(falling, [1] * len(falling))
        events = sw.evaluate_alarm("AAA", info, {"rsi_below": 30.0}, {})
        self.assertTrue(any("RSI" in e for e in events))

    def test_sma_cross_alarm(self):
        # fiyat SMA20 altından üstüne geçer: uzun düşük seri + ani sıçrama
        base = [10.0] * 21
        below = self._info(base + [9.0], [1] * 22)
        state = {}
        sw.evaluate_alarm("AAA", below, {"sma_cross": True}, state)
        above = self._info(base + [12.5], [1] * 22)
        events = sw.evaluate_alarm("AAA", above, {"sma_cross": True}, state)
        self.assertTrue(any("SMA20" in e for e in events))
        # aynı işaret devam ederken tekrar yok
        events = sw.evaluate_alarm("AAA", above, {"sma_cross": True}, state)
        self.assertFalse(any("SMA20" in e for e in events))

    def test_new_alarm_keys_config_validation(self):
        alarms = sw.clean_alarms({"AAA": {"vol_spike": 2.0, "rsi_above": 70,
                                          "rsi_below": 30, "sma_cross": True,
                                          "rsi_low": 5}})
        rule = alarms["AAA"]
        self.assertEqual(rule["vol_spike"], 2.0)
        self.assertEqual(rule["rsi_above"], 70)
        self.assertEqual(rule["rsi_below"], 30)
        self.assertTrue(rule["sma_cross"])
        self.assertNotIn("rsi_low", rule)
        # geçersiz değerler atılır
        alarms = sw.clean_alarms({"AAA": {"vol_spike": 0.5,
                                          "rsi_above": 150}})
        self.assertNotIn("AAA", alarms)

    def test_alarm_sound_config(self):
        cfg = sw.normalize_config({"alarm_sound": "evet"},
                                  valid_themes=set(sw.PALETTES))
        self.assertTrue(cfg["alarm_sound"])



if __name__ == "__main__":
    unittest.main()
