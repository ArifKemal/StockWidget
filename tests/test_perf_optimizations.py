"""Performans optimizasyonları için eşdeğerlik, önbellek ve sıfır-churn hover testleri."""

import datetime
import gc
import math
import os
import shutil
import tempfile
import unittest
from unittest import mock

_PERF_IMPORT_DIR = tempfile.mkdtemp(prefix="sw-perf-init-")
os.environ.setdefault("SW_DATA_DIR", _PERF_IMPORT_DIR)
os.environ.setdefault("SW_DISABLE_TRAY", "1")
os.environ.setdefault("SW_INSTANCE_SUFFIX", "testperf")

import rendering  # noqa: E402
import stock_widget as sw  # noqa: E402
import widget_features as wf  # noqa: E402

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


def tearDownModule() -> None:
    shutil.rmtree(_PERF_IMPORT_DIR, ignore_errors=True)


def _naive_correlation_matrix(series: dict[str, object]) -> dict[str, dict[str, float | None]]:
    return {
        a: {b: wf.correlation(series.get(a), series.get(b)) for b in series}
        for a in series
    }


def _naive_top_correlations(
    series: dict[str, object], symbol: str, limit: int = 2
) -> list[tuple[str, float]]:
    row = _naive_correlation_matrix(series).get(symbol, {})
    vals = [(sym, val) for sym, val in row.items() if sym != symbol and val is not None]
    vals.sort(key=lambda item: abs(item[1] or 0), reverse=True)
    return vals[:limit]


class CorrelationOptimizationTest(unittest.TestCase):
    """O(N) top_correlations ve simetrik correlation_matrix eşdeğerlik testleri."""

    def _sample_series(self) -> dict[str, object]:
        series: dict[str, object] = {}
        for i in range(16):
            base = 50.0 + i * 7.0
            series[f"SYM{i:02d}"] = [
                base + math.sin((t + i * 0.7) * 0.6) * (2.0 + i * 0.1) + t * (0.15 if i % 2 == 0 else -0.1)
                for t in range(30)
            ]
        # Kenar durumları: kısa seri, sabit seri, None/metin karışık, farklı uzunluk
        series["SHORT"] = [10.0, 11.0]
        series["FLAT"] = [42.0] * 12
        series["MIXED"] = [100.0, None, "102.5", 101.0, 105.0, 108.0, 107.0]
        series["SHORT_VALID"] = [20.0, 21.0, 20.5, 22.0, 23.0]
        return series

    def test_correlation_matrix_matches_naive_exactly(self) -> None:
        series = self._sample_series()
        expected = _naive_correlation_matrix(series)
        actual = wf.correlation_matrix(series)
        self.assertEqual(list(actual.keys()), list(expected.keys()))
        for a in expected:
            self.assertEqual(list(actual[a].keys()), list(expected[a].keys()))
            for b in expected[a]:
                ev, av = expected[a][b], actual[a][b]
                if ev is None:
                    self.assertIsNone(av)
                else:
                    self.assertIsNotNone(av)
                    assert av is not None
                    self.assertAlmostEqual(av, ev, places=12)

    def test_top_correlations_matches_naive_order_and_values(self) -> None:
        series = self._sample_series()
        for sym in ("SYM00", "SYM07", "MIXED", "FLAT", "SHORT", "UNKNOWN"):
            for limit in (0, 1, 2, 5):
                expected = _naive_top_correlations(series, sym, limit=limit)
                actual = wf.top_correlations(series, sym, limit=limit)
                self.assertEqual(
                    [k for k, _ in actual],
                    [k for k, _ in expected],
                    f"sıralama farkı: sym={sym} limit={limit}",
                )
                for (_, av), (_, ev) in zip(actual, expected):
                    self.assertAlmostEqual(av, ev, places=12)

    def test_returns_computed_linearly_not_quadratically(self) -> None:
        series = self._sample_series()
        n = len(series)
        with mock.patch.object(wf, "returns", wraps=wf.returns) as spy_ret:
            wf.top_correlations(series, "SYM00", limit=3)
            self.assertEqual(spy_ret.call_count, n)
        with mock.patch.object(wf, "returns", wraps=wf.returns) as spy_ret:
            wf.correlation_matrix(series)
            self.assertEqual(spy_ret.call_count, n)


class RenderSparkVectorizedTest(unittest.TestCase):
    """Vektörleştirilmiş render_spark alfa gradyanı ve boyut testleri."""

    def test_dimensions_mode_and_alpha_sanity(self) -> None:
        vals = [100.0 + (i % 7) * 1.5 + i * 0.2 for i in range(40)]
        vols = [100 + i * 10 for i in range(40)]
        img = rendering.render_spark(
            vals, 180, 56, "#3ddc84", fill="#3ddc84",
            ref=102.0, grid="#222936", grid_lines=2, volumes=vols,
        )
        self.assertEqual(img.size, (180, 56))
        self.assertEqual(img.mode, "RGBA")
        # Üst ve alt kısımlarda hem şeffaf hem dolu pikseller olmalı
        alphas = img.getchannel("A").tobytes()
        self.assertTrue(any(a > 200 for a in alphas))
        self.assertTrue(any(0 < a < 140 for a in alphas))
        self.assertTrue(any(a == 0 for a in alphas))

        # Boş / tek nokta güvenli şeffaf çıktı
        empty = rendering.render_spark([], 60, 20, "#3ddc84", fill="#3ddc84")
        self.assertEqual(empty.size, (60, 20))
        self.assertEqual(empty.mode, "RGBA")
        self.assertTrue(all(a == 0 for a in empty.getchannel("A").tobytes()))

    def test_gradient_matches_legacy_line_loop_exactly(self) -> None:
        from PIL import Image, ImageChops, ImageDraw

        vals = [10.0, 12.0, 11.5, 14.0, 13.0, 15.0]
        w, h, ss = 64, 24, 4
        W, H = w * ss, h * ss
        # Eski satır-satır gradyan ile doğrudan piksel karşılaştırması
        actual = rendering.render_spark(vals, w, h, "#3ddc84", fill="#3ddc84", ss=ss, dot=False)

        lo, hi = min(vals), max(vals)
        rng = (hi - lo) or 1.0
        n = len(vals)
        pts = [(i / float(n - 1) * (W - 1), (H - 1) - (v - lo) / rng * (H - 1)) for i, v in enumerate(vals)]
        poly = pts + [(W - 1, H - 1), (0, H - 1)]
        mask = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask).polygon(poly, fill=255)
        grad = Image.new("L", (W, H))
        gd = ImageDraw.Draw(grad)
        for y in range(H):
            gd.line([(0, y), (W, y)], fill=int(115 * (1.0 - y / float(H))))
        alpha = ImageChops.multiply(mask, grad)
        rgb = rendering._hex_rgb("#3ddc84")
        layer = Image.new("RGBA", (W, H), rgb + (0,))
        layer.putalpha(alpha)
        ref_img = Image.alpha_composite(Image.new("RGBA", (W, H), (0, 0, 0, 0)), layer)
        ImageDraw.Draw(ref_img).line(pts, fill=rgb + (255,), width=max(1, int(round(1.6 * ss))), joint="curve")
        expected = ref_img.resize((w, h), rendering.RESAMPLE_LANCZOS)

        self.assertEqual(actual.tobytes(), expected.tobytes())


class DetailPanelPerfTest(unittest.TestCase):
    """Canlı Tk DetailPanel: grafik önbellek, birleşik katman ve sıfır-churn hover."""

    def setUp(self) -> None:
        self._tmp_dir = tempfile.mkdtemp(prefix="sw-perf-tk-")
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
        app.cfg["news_enabled"] = False
        app.cfg["symbols"] = ["AAPL", "MSFT"]
        closes = [150.0 + (i % 8) * 0.6 + i * 0.08 for i in range(40)]
        # JSON'dan geldiği gibi list satırlı OHLC (hashlenebilirlik doğrulaması)
        ohlc = [[c - 0.3, c + 0.5, c - 0.5, c] for c in closes]
        base_ts = datetime.datetime(2026, 12, 15, 10, 0).timestamp()
        times = [base_ts + i * 300 for i in range(40)]
        vols = [1000 + i * 25 for i in range(40)]
        app.last = {
            "AAPL": {
                "price": closes[-1],
                "prev_close": 149.5,
                "change_pct": 1.4,
                "currency": "USD",
                "name": "Apple Inc.",
                "spark": closes,
                "spark_ohlc": ohlc,
                "spark_times": times,
                "spark_volumes": vols,
                "ext_session": None,
            },
            "MSFT": {
                "price": 310.0,
                "prev_close": 308.0,
                "change_pct": 0.65,
                "currency": "USD",
                "name": "Microsoft Corp.",
                "spark": [305.0 + i * 0.12 for i in range(40)],
                "spark_times": times,
                "spark_volumes": vols,
                "ext_session": None,
            },
        }
        self.app = app
        self.app.build_ui()
        self.pump()

    def tearDown(self) -> None:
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
        gc.collect()
        shutil.rmtree(self._tmp_dir, ignore_errors=True)

    def pump(self, rounds: int = 3) -> None:
        for _ in range(rounds):
            self.app.root.update()

    def test_repeat_render_hits_chart_cache_and_clears_on_close(self) -> None:
        with mock.patch.object(sw, "render_spark", wraps=sw.render_spark) as spy_spark, \
             mock.patch.object(sw, "render_candles", wraps=sw.render_candles) as spy_candles:
            self.app.open_detail("AAPL")
            panel = self.app._detail
            self.assertIsNotNone(panel)
            assert panel is not None
            self.pump()
            self.assertEqual(spy_spark.call_count, 1)

            # Tekrarlı render (haber/alarm/katman/yeniden çizim) önbellekten dönmeli
            panel.render()
            panel.render()
            panel.render()
            self.pump()
            self.assertEqual(spy_spark.call_count, 1)

            # Mum moduna geç: bir kez render_candles, tekrarlı render'da önbellek isabeti
            panel.mode = "candle"
            panel.render()
            panel.render()
            self.pump()
            self.assertEqual(spy_candles.call_count, 1)

            # Çizgi moduna geri dön: önceki bitmap hâlâ önbellekte
            panel.mode = "line"
            panel.render()
            self.assertEqual(spy_spark.call_count, 1)

            # LRU kapasite sınırı (max 16)
            for idx in range(25):
                panel._chart_cache_put(("k", idx), object())
            self.assertLessEqual(len(panel._chart_cache), 16)
            self.assertNotIn(("k", 0), panel._chart_cache)
            self.assertIn(("k", 24), panel._chart_cache)

            # Kapanışta önbellek temizlenir
            panel.close(animate=False)
            self.assertEqual(len(panel._chart_cache), 0)
            self.assertIsNone(panel._chart_photo)

    def test_batched_overlays_single_pil_pass(self) -> None:
        self.app.open_detail("AAPL")
        panel = self.app._detail
        self.assertIsNotNone(panel)
        assert panel is not None
        panel.sma_var.set(True)
        panel.vwap_var.set(True)
        panel.compare_sym_var.set("MSFT")
        panel.compare_var.set(True)

        with mock.patch.object(
            rendering, "render_polyline_layer", wraps=rendering.render_polyline_layer
        ) as spy_poly:
            panel.render()
            self.pump()
            # SMA20 + VWAP + Benchmark tek render_polyline_layer çağrısında birleşir
            self.assertEqual(spy_poly.call_count, 1)
            passed_series = spy_poly.call_args.args[2]
            self.assertEqual(len(passed_series), 3)

        self.assertTrue(panel.canvas.find_withtag("smaline"))
        self.assertTrue(panel.canvas.find_withtag("vwapline"))
        self.assertTrue(panel.canvas.find_withtag("benchline"))

    def test_hover_scrub_reuses_canvas_items_zero_churn(self) -> None:
        self.app.open_detail("AAPL")
        panel = self.app._detail
        self.assertIsNotNone(panel)
        assert panel is not None
        self.pump()

        # İlk hover: öğeler oluşturulur
        panel._draw_hover(0)
        chov_ids = panel.canvas.find_withtag("chov")
        date_ids = panel.canvas.find_withtag("chov_date")
        pct_ids = panel.canvas.find_withtag("chov_pct")
        self.assertTrue(chov_ids)
        self.assertTrue(date_ids)
        self.assertTrue(pct_ids)

        # Sonraki barlarda sürükleme: sıfır silme ve sıfır yeni öğe
        with mock.patch.object(panel.canvas, "delete", wraps=panel.canvas.delete) as spy_del, \
             mock.patch.object(panel.canvas, "create_polygon", wraps=panel.canvas.create_polygon) as spy_poly, \
             mock.patch.object(panel.canvas, "create_text", wraps=panel.canvas.create_text) as spy_txt, \
             mock.patch.object(panel.canvas, "create_rectangle", wraps=panel.canvas.create_rectangle) as spy_rect:
            for idx in range(1, 12):
                panel._draw_hover(idx)
            self.assertEqual(spy_del.call_count, 0)
            self.assertEqual(spy_poly.call_count, 0)
            self.assertEqual(spy_txt.call_count, 0)
            self.assertEqual(spy_rect.call_count, 0)

        self.assertEqual(panel.canvas.find_withtag("chov"), chov_ids)
        self.assertEqual(panel.canvas.find_withtag("chov_date"), date_ids)
        self.assertEqual(panel.canvas.find_withtag("chov_pct"), pct_ids)

        # Osilatör modunda da sıfır-churn doğrulaması
        panel.osc_rsi_var.set(True)
        panel._toggle_osc()
        self.pump()
        panel._draw_hover(2)
        osc_ids = panel.canvas.find_withtag("chov")
        with mock.patch.object(panel.canvas, "delete", wraps=panel.canvas.delete) as spy_del:
            for idx in range(3, 10):
                panel._draw_hover(idx)
            self.assertEqual(spy_del.call_count, 0)
        self.assertEqual(panel.canvas.find_withtag("chov"), osc_ids)

        # Ayrılma ve yeniden hover hatasız çalışır
        panel._clear_hover()
        self.assertEqual(panel.canvas.find_withtag("chov"), ())
        panel._draw_hover(5)
        self.assertTrue(panel.canvas.find_withtag("chov"))


if __name__ == "__main__":
    unittest.main()
