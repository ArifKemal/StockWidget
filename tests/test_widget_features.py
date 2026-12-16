"""widget_features saf hesapları ve yeni özellik config doğrulaması."""
import datetime
import unittest

import config_store
import widget_features as wf


class TechnicalIndicatorTest(unittest.TestCase):
    def test_rsi_extremes_and_insufficient_data(self):
        self.assertIsNone(wf.rsi([1, 2, 3], period=14))
        self.assertEqual(wf.rsi(list(range(1, 16)), period=14), 100.0)
        self.assertEqual(wf.rsi(list(range(15, 0, -1)), period=14), 0.0)

    def test_macd_returns_histogram(self):
        vals = [100 + i * 0.2 + (i % 5) * 0.05 for i in range(60)]
        result = wf.macd(vals)
        self.assertIsNotNone(result)
        line, signal, hist = result
        self.assertAlmostEqual(hist, line - signal, places=8)

    def test_vwap_uses_typical_price_and_volume(self):
        rows = [(10, 12, 9, 11), (11, 13, 10, 12)]
        vols = [100, 300]
        expected = ((12 + 9 + 11) / 3 * 100 + (13 + 10 + 12) / 3 * 300) / 400
        self.assertAlmostEqual(wf.vwap(rows, vols), expected, places=8)
        self.assertIsNone(wf.vwap(rows, [0, 0]))

    def test_atr_uses_true_range(self):
        rows = [(10, 12, 9, 11), (11, 13, 10, 12),
                (12, 14, 11, 13)] * 6
        value = wf.atr(rows, period=14)
        self.assertIsNotNone(value)
        self.assertGreater(value, 0)

    def test_technical_summary_is_compact(self):
        closes = [100 + i * 0.15 for i in range(60)]
        rows = [(x, x + 1, x - 1, x + 0.5) for x in closes]
        text = wf.technical_summary({
            "spark": closes,
            "spark_ohlc": rows,
            "spark_volumes": [1000 + i for i in range(60)],
        })
        self.assertIn("RSI", text)
        self.assertIn("MACD", text)
        self.assertIn("VWAP", text)
        self.assertIn("ATR", text)


class IndicatorMathTest(unittest.TestCase):
    """RSI/MACD hesaplarinin endustri standardi referanslari."""

    STOCKCHARTS_SERIES = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10,
                          45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28,
                          46.28, 46.00, 46.03, 46.41, 46.22, 45.64]

    def test_rsi_is_wilder(self):
        # StockCharts klasik RSI(14) ornegi ~57.9; Cutler varyanti farkli verir
        val = wf.rsi(self.STOCKCHARTS_SERIES)
        self.assertAlmostEqual(val, 57.92, delta=0.5)

    def test_rsi_series_shape_and_edges(self):
        series = wf.rsi_series(self.STOCKCHARTS_SERIES)
        # ilk RSI period+1. kapanista olusur: 20 kapanis - 14 = 6 deger
        self.assertEqual(len(series), len(self.STOCKCHARTS_SERIES) - 14)
        self.assertTrue(all(0.0 <= v <= 100.0 for v in series))
        # yalniz yukselen seride 100, yalniz dususte 0, yatay seride 50
        self.assertEqual(wf.rsi([float(i) for i in range(20)]), 100.0)
        self.assertAlmostEqual(wf.rsi([float(20 - i) for i in range(20)]), 0.0, delta=0.01)
        self.assertEqual(wf.rsi([100.0] * 20), 50.0)
        self.assertIsNone(wf.rsi([1.0, 2.0]))
        self.assertEqual(wf.rsi_series([1.0, 2.0]), [])
        # sıfır/negatif periyot ZeroDivisionError değil boş seri verir
        self.assertEqual(wf.rsi_series(self.STOCKCHARTS_SERIES, period=0), [])
        self.assertEqual(wf.rsi_series(self.STOCKCHARTS_SERIES, period=-3), [])
        self.assertIsNone(wf.rsi(self.STOCKCHARTS_SERIES, period=0))

    def test_macd_series_matches_scalar(self):
        closes = [float(100 + (i % 7) - 3) * 1.01 for i in range(60)]
        hist = wf.macd_series(closes)
        scalar = wf.macd(closes)
        self.assertTrue(hist)
        self.assertIsNotNone(scalar)
        self.assertAlmostEqual(hist[-1], scalar[2], places=9)
        # kisa seri bos/None
        self.assertEqual(wf.macd_series([1.0] * 10), [])
        self.assertIsNone(wf.macd([1.0] * 10))

    def test_vwap_series_matches_scalar_and_handles_zero_vol(self):
        ohlc = [
            (10.0, 12.0, 9.0, 11.0),
            (11.0, 14.0, 10.0, 12.0),
            (12.0, 15.0, 11.0, 14.0),
        ]
        vols = [0, 100, 300]
        series = wf.vwap_series(ohlc, vols)
        self.assertEqual(len(series), 3)
        self.assertIsNone(series[0])
        self.assertAlmostEqual(series[1], 12.0, places=6)
        self.assertAlmostEqual(series[2], wf.vwap(ohlc, vols), places=9)
        self.assertEqual(wf.vwap_series([], []), [])

    def test_us_session_spans_pre_regular_post_and_early_close(self):
        # 2026-11-27 (Day after Thanksgiving) erken kapanış: 13:00 ET regular sonu, 17:00 ET post sonu
        from zoneinfo import ZoneInfo

        et = ZoneInfo("America/New_York")

        def ts(y, m, d, hh, mm):
            return datetime.datetime(y, m, d, hh, mm, tzinfo=et).timestamp()

        stamps = [
            ts(2026, 11, 27, 8, 0),   # pre (0)
            ts(2026, 11, 27, 9, 0),   # pre (1)
            ts(2026, 11, 27, 10, 0),  # regular (2)
            ts(2026, 11, 27, 12, 30), # regular (3)
            ts(2026, 11, 27, 13, 30), # post on early close (4)
            ts(2026, 11, 27, 16, 0),  # post (5)
        ]
        spans = wf.us_session_spans(stamps)
        self.assertEqual(spans, [("pre", 0, 1), ("post", 4, 5)])
        self.assertEqual(wf.us_session_spans([]), [])


class CorrelationTest(unittest.TestCase):
    def test_correlation_perfect_positive_and_negative(self):
        a = [1, 2, 3, 4, 5]
        b = [2, 4, 6, 8, 10]
        c = [100, 50, 40, 35, 33]
        self.assertAlmostEqual(wf.correlation(a, b), 1.0, places=8)
        self.assertLess(wf.correlation(a, c), -0.95)

    def test_correlation_matrix_and_top_matches(self):
        series = {
            "AAA": [1, 2, 3, 4, 5],
            "BBB": [2, 4, 6, 8, 10],
            "CCC": [100, 50, 40, 35, 33],
        }
        matrix = wf.correlation_matrix(series)
        self.assertEqual(set(matrix), {"AAA", "BBB", "CCC"})
        top = wf.top_correlations(series, "AAA", limit=1)
        self.assertEqual(top[0][0], "BBB")

    def test_correlation_rejects_short_or_flat_series(self):
        self.assertIsNone(wf.correlation([1, 2], [1, 2]))
        self.assertIsNone(wf.correlation([1, 1, 1, 1], [1, 2, 3, 4]))


class ColorAndCountdownTest(unittest.TestCase):
    def test_heat_color_is_hex_and_directional(self):
        up = wf.heat_color(5, "#101418", "#3ddc84", "#ff5c6c")
        down = wf.heat_color(-5, "#101418", "#3ddc84", "#ff5c6c")
        neutral = wf.heat_color(None, "#101418", "#3ddc84", "#ff5c6c")
        self.assertRegex(up, r"^#[0-9a-f]{6}$")
        self.assertRegex(down, r"^#[0-9a-f]{6}$")
        self.assertNotEqual(up, down)
        self.assertEqual(neutral, "#101418")

    def test_symbol_color_is_deterministic_and_grouped(self):
        self.assertEqual(wf.symbol_color("AAPL", "ABD"), wf.symbol_color("MSFT", "ABD"))
        self.assertIn(wf.symbol_color("AAPL"), wf.SYMBOL_COLOR_PALETTE)

    def test_duration_format(self):
        self.assertEqual(wf.fmt_duration(59), "0dk")
        self.assertEqual(wf.fmt_duration(3600 + 61), "1s 01dk")

    def test_us_countdown_open_close_and_holiday(self):
        wed = datetime.datetime(2026, 11, 18, 10, 0)
        self.assertTrue(wf.us_countdown(wed).startswith("ABD kapanış"))
        early = datetime.datetime(2026, 11, 18, 8, 0)
        self.assertTrue(wf.us_countdown(early).startswith("ABD açılış"))
        holiday = datetime.datetime(2026, 11, 26, 12, 0)
        self.assertTrue(wf.us_countdown(holiday).startswith("ABD açılış"))

    def test_tr_countdown_open_close_and_weekend(self):
        wed = datetime.datetime(2026, 11, 18, 10, 0)
        self.assertTrue(wf.tr_countdown(wed).startswith("BIST kapanış"))
        early = datetime.datetime(2026, 11, 18, 9, 0)
        self.assertTrue(wf.tr_countdown(early).startswith("BIST açılış"))
        weekend = datetime.datetime(2026, 11, 21, 12, 0)
        self.assertTrue(wf.tr_countdown(weekend).startswith("BIST açılış"))


class FeatureConfigTest(unittest.TestCase):
    def test_feature_defaults_are_present(self):
        cfg = config_store.normalize_config({}, {"gece"})
        self.assertFalse(cfg["heatmap_mode"])
        self.assertTrue(cfg["dock_snap"])
        self.assertFalse(cfg["accessibility_large"])
        self.assertEqual(cfg["symbol_colors"], {})

    def test_symbol_colors_are_validated_and_scoped(self):
        cfg = config_store.normalize_config({
            "symbols": ["AAPL"],
            "symbol_colors": {
                "AAPL": "#a1b2c3",
                "MSFT": "#ffffff",
                "bad symbol!": "#000000",
                "AAPL2": "red",
            },
        }, {"gece"})
        self.assertEqual(cfg["symbol_colors"], {"AAPL": "#A1B2C3"})

    def test_invalid_feature_values_fall_back(self):
        cfg = config_store.normalize_config({
            "heatmap_mode": "bozuk",
            "dock_snap": "bozuk",
            "accessibility_large": "bozuk",
        }, {"gece"})
        self.assertFalse(cfg["heatmap_mode"])
        self.assertTrue(cfg["dock_snap"])
        self.assertFalse(cfg["accessibility_large"])


if __name__ == "__main__":
    unittest.main()


class VolumeSpikeTest(unittest.TestCase):
    def test_spike_ratio(self):
        self.assertAlmostEqual(wf.volume_spike([1, 1, 1, 1, 10]), 10.0)

    def test_no_spike_when_flat(self):
        self.assertAlmostEqual(wf.volume_spike([2, 2, 2, 2]), 1.0)

    def test_none_when_insufficient_or_zero(self):
        self.assertIsNone(wf.volume_spike([]))
        self.assertIsNone(wf.volume_spike([1, 2]))
        self.assertIsNone(wf.volume_spike([0, 0, 5]))

    def test_window_limits_baseline(self):
        vols = [1] * 25 + [100, 3]
        ratio = wf.volume_spike(vols, window=5)
        # son 5 önceki bar: [1,1,1,1,100] ort=20.8 → 3/20.8 küçük
        self.assertLess(ratio, 1.0)
        ratio = wf.volume_spike([1] * 25 + [3], window=5)
        self.assertAlmostEqual(ratio, 3.0)
