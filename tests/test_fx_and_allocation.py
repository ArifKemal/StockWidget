"""Canlı FX çevirisi, birleşik portföy matematiği ve dağılım/editör UI testleri."""

from __future__ import annotations

import gc
import math
import os
import shutil
import tempfile
import types
import unittest
from unittest import mock

_INIT_DATA_DIR = tempfile.mkdtemp(prefix="sw-fx-test-init-")
os.environ.setdefault("SW_DATA_DIR", _INIT_DATA_DIR)
os.environ.setdefault("SW_DISABLE_TRAY", "1")
os.environ.setdefault("SW_INSTANCE_SUFFIX", "testfxalloc")

import dialogs_allocation  # noqa: E402
import dialogs_portfolio  # noqa: E402
import fx_rates  # noqa: E402
import portfolio_logic  # noqa: E402
import stock_widget as sw  # noqa: E402
from tests._helpers import _Resp  # noqa: E402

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
    shutil.rmtree(_INIT_DATA_DIR, ignore_errors=True)


def _fx_chart_resp(rate: float, status: int = 200) -> _Resp:
    payload = {
        "chart": {
            "result": [
                {
                    "meta": {
                        "regularMarketPrice": rate,
                        "previousClose": rate,
                    },
                    "indicators": {"quote": [{"close": [rate]}]},
                }
            ]
        }
    }
    return _Resp(payload=payload, status=status)


class FxRatesPureTest(unittest.TestCase):
    """Saf FX kur çevirisi, eksik çift tespiti, disk önbelleği ve 429 koruması."""

    def test_constants_and_clean_base_currency(self) -> None:
        self.assertEqual(fx_rates.SUPPORTED_BASE_CURRENCIES, ("", "USD", "TRY", "EUR"))
        self.assertEqual(fx_rates.FX_PAIR_MAP[("USD", "TRY")], "USDTRY=X")
        self.assertEqual(fx_rates.FX_PAIR_MAP[("EUR", "USD")], "EURUSD=X")
        self.assertEqual(fx_rates.FX_PAIR_MAP[("GBP", "USD")], "GBPUSD=X")
        self.assertEqual(fx_rates.clean_base_currency(" try "), "TRY")
        self.assertEqual(fx_rates.clean_base_currency("JPY"), "")
        self.assertEqual(fx_rates.clean_base_currency(None), "")

    def test_convert_direct_inverse_and_usd_pivot(self) -> None:
        rates = {"USDTRY": 40.0, "EURUSD": 1.25, "GBPUSD=X": 1.30}
        # Aynı para birimi
        self.assertAlmostEqual(fx_rates.convert_amount(100, "USD", "USD", {}) or 0.0, 100.0)
        self.assertAlmostEqual(fx_rates.convert_amount(-25, "TRY", "TRY", {}) or 0.0, -25.0)
        self.assertAlmostEqual(fx_rates.convert_amount(0, "USD", "TRY", rates) or 0.0, 0.0)
        # Doğrudan (USD -> TRY)
        self.assertAlmostEqual(fx_rates.convert_amount(10, "USD", "TRY", rates) or 0.0, 400.0)
        # Ters (TRY -> USD)
        self.assertAlmostEqual(fx_rates.convert_amount(400, "TRY", "USD", rates) or 0.0, 10.0)
        # USD pivot: TRY -> EUR = TRY -> USD (/40) -> EUR (/1.25) = /50
        self.assertAlmostEqual(fx_rates.convert_amount(500, "TRY", "EUR", rates) or 0.0, 10.0)
        # USD pivot: EUR -> TRY = EUR -> USD (*1.25) -> TRY (*40) = *50
        self.assertAlmostEqual(fx_rates.convert_amount(10, "EUR", "TRY", rates) or 0.0, 500.0)
        # =X sonekli anahtar normalizasyonu + negatif P/L çevirisi
        self.assertAlmostEqual(fx_rates.convert_amount(-10, "GBP", "TRY", rates) or 0.0, -520.0)

    def test_convert_handles_invalid_amounts_and_bad_rates(self) -> None:
        rates = {"USDTRY": 40.0}
        self.assertIsNone(fx_rates.convert_amount(None, "USD", "TRY", rates))
        self.assertIsNone(fx_rates.convert_amount(float("nan"), "USD", "TRY", rates))
        self.assertIsNone(fx_rates.convert_amount(float("inf"), "USD", "TRY", rates))
        self.assertIsNone(fx_rates.convert_amount(True, "USD", "TRY", rates))
        self.assertIsNone(fx_rates.convert_amount("abc", "USD", "TRY", rates))
        # Bozuk / <= 0 / NaN kurlar reddedilir
        bad_rates = {
            "USDTRY": 0.0,
            "EURUSD": -1.1,
            "GBPUSD": float("nan"),
            "USDJPY": float("inf"),
        }
        self.assertIsNone(fx_rates.convert_amount(100, "USD", "TRY", bad_rates))
        self.assertIsNone(fx_rates.convert_amount(100, "EUR", "USD", bad_rates))
        self.assertIsNone(fx_rates.convert_amount(100, "GBP", "USD", bad_rates))
        self.assertIsNone(fx_rates.convert_amount(100, "USD", "JPY", bad_rates))
        # Eksik kur
        self.assertIsNone(fx_rates.convert_amount(100, "TRY", "EUR", {"USDTRY": 40.0}))

    def test_needed_fx_pairs_returns_only_missing(self) -> None:
        self.assertEqual(fx_rates.needed_fx_pairs(["USD", "TRY"], ""), [])
        self.assertEqual(fx_rates.needed_fx_pairs(["USD"], "USD"), [])
        self.assertEqual(fx_rates.needed_fx_pairs(["USD", "TRY"], "TRY"), ["USDTRY=X"])
        self.assertEqual(
            fx_rates.needed_fx_pairs(["TRY", "GBP"], "EUR"),
            ["USDTRY=X", "EURUSD=X", "GBPUSD=X"],
        )
        # Mevcut kurlar tekrar istenmez
        self.assertEqual(
            fx_rates.needed_fx_pairs(["TRY", "GBP"], "EUR", {"USDTRY": 38.4, "EURUSD": 1.08}),
            ["GBPUSD=X"],
        )
        self.assertEqual(
            fx_rates.needed_fx_pairs(["USD", "TRY"], "TRY", {"USDTRY": 38.4}),
            [],
        )

    def test_cache_roundtrip_and_ttl(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sw-fx-cache-") as tmp:
            path = os.path.join(tmp, "fx-cache.json")
            self.assertEqual(fx_rates.load_fx_cache(path), ({}, None))
            ok = fx_rates.save_fx_cache(path, {"USDTRY=X": 38.42, "BAD": -1.0}, ts=10_000.0)
            self.assertTrue(ok)
            # TTL içinde (29 dk sonra)
            loaded, ts = fx_rates.load_fx_cache(path, ttl=1800.0, now=11_740.0)
            self.assertEqual(loaded, {"USDTRY": 38.42})
            self.assertEqual(ts, 10_000.0)
            # TTL aşılınca (30 dk sonra)
            self.assertEqual(fx_rates.load_fx_cache(path, ttl=1800.0, now=11_800.0), ({}, None))

    def test_fetch_fx_rates_respects_ttl_and_stops_on_429(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sw-fx-fetch-") as tmp:
            path = os.path.join(tmp, "fx-cache.json")
            calls: list[str] = []

            def fake_get(url: str, timeout: int = 8) -> _Resp:
                calls.append(url)
                if "USDTRY=X" in url:
                    return _fx_chart_resp(38.5)
                if "EURUSD=X" in url:
                    return _fx_chart_resp(1.10)
                return _Resp(status=404)

            rates = fx_rates.fetch_fx_rates(
                ["TRY", "EUR"],
                "USD",
                cache_path=path,
                http_get=fake_get,
                now=50_000.0,
            )
            self.assertEqual(rates, {"USDTRY": 38.5, "EURUSD": 1.10})
            self.assertEqual(len(calls), 2)

            # 10 dakika sonra tekrar çağrı: disk önbelleğinden gelir, 0 HTTP isteği
            rates2 = fx_rates.fetch_fx_rates(
                ["TRY", "EUR"],
                "USD",
                cache_path=path,
                http_get=fake_get,
                now=50_600.0,
            )
            self.assertEqual(rates2, {"USDTRY": 38.5, "EURUSD": 1.10})
            self.assertEqual(len(calls), 2)

            # HTTP 429 geldiğinde ilk çiftte anında durur, kalanları istemez
            calls_429: list[str] = []

            def get_429(url: str, timeout: int = 8) -> _Resp:
                calls_429.append(url)
                return _Resp(status=429)

            res_429 = fx_rates.fetch_fx_rates(
                ["TRY", "GBP"],
                "EUR",
                existing_rates={},
                cache_path=os.path.join(tmp, "fx-429.json"),
                http_get=get_429,
                now=60_000.0,
            )
            self.assertEqual(res_429, {})
            self.assertEqual(len(calls_429), 1)

    def test_seed_rates_and_badge(self) -> None:
        seeded = fx_rates.seed_rates_from_quotes(
            {"AAPL": {"price": 200.0}, "EURUSD=X": {"price": 1.09}},
            {"USDTRY=X": {"price": 38.42}},
        )
        self.assertEqual(seeded, {"USDTRY": 38.42, "EURUSD": 1.09})
        self.assertEqual(fx_rates.fx_rate_badge(["USD", "TRY"], "TRY", seeded), "Kur USD/TRY 38.42")
        self.assertEqual(fx_rates.fx_rate_badge(["USD", "TRY"], "TRY", {}), "kur yok")
        self.assertEqual(fx_rates.fx_rate_badge(["TRY"], "TRY", {}), "TRY")


class UnifiedPortfolioLogicTest(unittest.TestCase):
    """`portfolio_allocation` ve `unified_portfolio_totals` birleşik kur hesapları."""

    def setUp(self) -> None:
        self.positions = {
            "AAPL": {"qty": 2, "avg": 100.0},
            "THYAO.IS": {"qty": 10, "avg": 280.0},
            "SAP": {"qty": 1, "avg": 200.0},
        }
        self.quotes = {
            "AAPL": {"price": 150.0, "prev_close": 140.0, "currency": "USD"},
            "THYAO.IS": {"price": 300.0, "prev_close": 290.0, "currency": "TRY"},
            "SAP": {"price": 220.0, "prev_close": 210.0, "currency": "EUR"},
        }
        self.groups = {"AAPL": "ABD", "THYAO.IS": "BIST", "SAP": "AB"}
        self.fx = {"USDTRY": 40.0, "EURUSD": 1.25}  # 1 EUR = 50 TRY

    def test_allocation_default_remains_separate(self) -> None:
        out = portfolio_logic.portfolio_allocation(self.positions, self.quotes, self.groups)
        self.assertEqual(sorted(out["by_currency"]), ["EUR", "TRY", "USD"])
        self.assertAlmostEqual(out["by_currency"]["USD"], 300.0)
        self.assertAlmostEqual(out["by_currency"]["TRY"], 3000.0)
        self.assertAlmostEqual(out["by_currency"]["EUR"], 220.0)

    def test_allocation_unified_merges_symbols_and_groups(self) -> None:
        out = portfolio_logic.portfolio_allocation(
            self.positions,
            self.quotes,
            self.groups,
            base_currency="TRY",
            fx_rates=self.fx,
        )
        # AAPL: 300 USD * 40 = 12,000 TRY
        # SAP: 220 EUR * 50 = 11,000 TRY
        # THYAO.IS: 3,000 TRY
        # Toplam: 26,000 TRY
        self.assertEqual(list(out["by_currency"].keys()), ["TRY"])
        self.assertAlmostEqual(out["by_currency"]["TRY"], 26_000.0)
        syms = [s for s, _v, _p in out["symbols"]["TRY"]]
        self.assertEqual(syms, ["AAPL", "SAP", "THYAO.IS"])
        self.assertAlmostEqual(sum(p for _s, _v, p in out["symbols"]["TRY"]), 100.0)
        grps = {g: v for g, v, _p in out["groups"]["TRY"]}
        self.assertAlmostEqual(grps["ABD"], 12_000.0)
        self.assertAlmostEqual(grps["AB"], 11_000.0)
        self.assertAlmostEqual(grps["BIST"], 3_000.0)

    def test_allocation_falls_back_when_fx_missing(self) -> None:
        out = portfolio_logic.portfolio_allocation(
            self.positions,
            self.quotes,
            self.groups,
            base_currency="TRY",
            fx_rates={"USDTRY": 40.0},  # EURUSD eksik -> SAP EUR'da kalır
        )
        self.assertEqual(sorted(out["by_currency"]), ["EUR", "TRY"])
        self.assertAlmostEqual(out["by_currency"]["TRY"], 15_000.0)
        self.assertAlmostEqual(out["by_currency"]["EUR"], 220.0)

    def test_unified_portfolio_totals_and_fallback(self) -> None:
        totals = portfolio_logic.unified_portfolio_totals(
            self.positions, self.quotes, "TRY", self.fx, extended=True
        )
        self.assertIsNotNone(totals)
        assert totals is not None
        # Value: 12,000 + 3,000 + 11,000 = 26,000
        # Cost: 200*40 (8,000) + 2,800 + 200*50 (10,000) = 20,800
        # PnL: +5,200 (+25.0%)
        # Day: 2*10*40 (800) + 10*10 (100) + 1*10*50 (500) = 1,400
        self.assertEqual(totals["currency"], "TRY")
        self.assertAlmostEqual(totals["value"], 26_000.0)
        self.assertAlmostEqual(totals["cost"], 20_800.0)
        self.assertAlmostEqual(totals["pnl"], 5_200.0)
        self.assertAlmostEqual(totals["pnl_pct"], 25.0)
        self.assertAlmostEqual(totals["day"], 1_400.0)
        self.assertAlmostEqual(totals["day_pct"], 1_400.0 / 24_600.0 * 100.0)
        # Boş baz veya eksik kur -> None (güvenli geri dönüş)
        self.assertIsNone(
            portfolio_logic.unified_portfolio_totals(self.positions, self.quotes, "", self.fx)
        )
        self.assertIsNone(
            portfolio_logic.unified_portfolio_totals(
                self.positions, self.quotes, "TRY", {"USDTRY": 40.0}
            )
        )


def _make_app() -> sw.StockWidget:
    app = sw.StockWidget.__new__(sw.StockWidget)
    app.fetch_loop = lambda: None  # type: ignore[method-assign]
    sw.StockWidget.__init__(app)
    app.cfg["symbols"] = ["AAPL", "THYAO.IS"]
    app.cfg["positions"] = {
        "AAPL": {"qty": 2.0, "avg": 200.0},  # Maliyet 200, fiyat 150 -> K/Z -25%, günlük +2.5%
        "THYAO.IS": {"qty": 10.0, "avg": 250.0},  # Maliyet 250, fiyat 300 -> K/Z +20%, günlük -1.5%
    }
    app.cfg["symbol_groups"] = {"AAPL": "ABD", "THYAO.IS": "BIST"}
    app.last = {
        "AAPL": {
            "price": 150.0,
            "prev_close": 146.34,
            "change_pct": 2.5,
            "currency": "USD",
            "spark": [147, 148, 149, 150],
            "spark_times": [1, 2, 3, 4],
            "spark_volumes": [100, 100, 100, 100],
            "ext_session": None,
        },
        "THYAO.IS": {
            "price": 300.0,
            "prev_close": 304.57,
            "change_pct": -1.5,
            "currency": "TRY",
            "spark": [305, 303, 301, 300],
            "spark_times": [1, 2, 3, 4],
            "spark_volumes": [100, 100, 100, 100],
            "ext_session": None,
        },
    }
    return app


class FxAndAllocationTkTest(unittest.TestCase):
    """Canlı Tk testleri: Treemap tık/renk, Donut hover önbelleği, Portföy baz seçici."""

    def setUp(self) -> None:
        self._tmp_dir = tempfile.mkdtemp(prefix="sw-fx-tk-")
        self._patches = [mock.patch.object(sw, "DATA_DIR", self._tmp_dir)]
        for attr, fname in _PATH_FILES:
            self._patches.append(
                mock.patch.object(sw, attr, os.path.join(self._tmp_dir, fname))
            )
        for p in self._patches:
            p.start()
        self.app = _make_app()

    def tearDown(self) -> None:
        try:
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

    def pump(self, rounds: int = 4) -> None:
        for _ in range(rounds):
            self.app.root.update()

    def test_allocation_treemap_click_color_toggle_and_unified_base(self) -> None:
        self.app.cfg["alloc_chart"] = "treemap"
        self.app.cfg["treemap_color_mode"] = "daily"
        self.app.cfg["portfolio_base_currency"] = "TRY"
        self.app._fx_rates = {"USDTRY": 40.0}
        self.app.open_detail = mock.Mock()  # type: ignore[method-assign]

        dlg = self.app.open_portfolio_allocation()
        self.pump()

        # USD (300*40=12000) + TRY (3000) tek TRY kovasında birleşir
        alloc_data = dlg._alloc_data  # type: ignore[attr-defined]
        self.assertEqual(list(alloc_data["by_currency"].keys()), ["TRY"])
        self.assertAlmostEqual(alloc_data["by_currency"]["TRY"], 15_000.0)

        # Treemap kutusuna tıklama -> open_detail(sym) çağrılır
        hits = dlg._alloc_row_hits  # type: ignore[attr-defined]
        self.assertEqual(len(hits), 2)
        first = hits[0]
        cx = (first["x1"] + first["x2"]) / 2.0
        cy = (first["y1"] + first["y2"]) / 2.0
        dlg._alloc_on_click(types.SimpleNamespace(x=cx, y=cy))  # type: ignore[attr-defined]
        expected_sym = alloc_data["symbols"][first["cur"]][first["idx"]][0]
        self.app.open_detail.assert_called_once_with(expected_sym)

        # Günlük % / K/Z % geçişi yapılandırmayı kaydeder ve etiket/rengi günceller
        self.assertEqual(dlg._alloc_tm_btn.cget("text"), "Günlük %")  # type: ignore[attr-defined]
        canvas = dlg._alloc_canvas  # type: ignore[attr-defined]
        texts_daily = [
            canvas.itemcget(i, "text")
            for i in canvas.find_all()
            if canvas.type(i) == "text"
        ]
        self.assertTrue(any("+2.5%" in t for t in texts_daily), texts_daily)

        dlg._alloc_toggle_tm_color()  # type: ignore[attr-defined]
        self.pump()
        self.assertEqual(self.app.cfg["treemap_color_mode"], "pl")
        self.assertEqual(dlg._alloc_tm_btn.cget("text"), "K/Z %")  # type: ignore[attr-defined]
        texts_pl = [
            canvas.itemcget(i, "text")
            for i in canvas.find_all()
            if canvas.type(i) == "text"
        ]
        # AAPL maliyeti 200, fiyatı 150 -> -25.0% K/Z
        self.assertTrue(any("-25.0%" in t for t in texts_pl), texts_pl)

        # Çubuk modunda da satıra tıklama open_detail(sym) tetikler
        self.app.open_detail.reset_mock()
        dlg._alloc_pick("bar")  # type: ignore[attr-defined]
        self.pump()
        bar_hit = dlg._alloc_row_hits[0]  # type: ignore[attr-defined]
        bx = (bar_hit["x1"] + bar_hit["x2"]) / 2.0
        by = (bar_hit["y1"] + bar_hit["y2"]) / 2.0
        dlg._alloc_on_click(types.SimpleNamespace(x=bx, y=by))  # type: ignore[attr-defined]
        self.app.open_detail.assert_called_once_with(
            alloc_data["symbols"][bar_hit["cur"]][bar_hit["idx"]][0]
        )

        dlg.destroy()

    def test_donut_hover_cache_avoids_redundant_renders_and_clears_on_destroy(self) -> None:
        self.app.cfg["alloc_chart"] = "pie"
        self.app.cfg["portfolio_base_currency"] = "TRY"
        self.app._fx_rates = {"USDTRY": 40.0}
        self.app.open_detail = mock.Mock()  # type: ignore[method-assign]

        with mock.patch.object(
            dialogs_allocation,
            "_render_donut_photo",
            wraps=dialogs_allocation._render_donut_photo,
        ) as render_spy:
            dlg = self.app.open_portfolio_allocation()
            self.pump()
            # İlk çizim: active_idx=None için 1 kez render
            self.assertEqual(render_spy.call_count, 1)

            row_hits = dlg._alloc_row_hits  # type: ignore[attr-defined]
            self.assertEqual(len(row_hits), 2)
            p0 = (
                (row_hits[0]["x1"] + row_hits[0]["x2"]) / 2.0,
                (row_hits[0]["y1"] + row_hits[0]["y2"]) / 2.0,
            )
            p1 = (
                (row_hits[1]["x1"] + row_hits[1]["x2"]) / 2.0,
                (row_hits[1]["y1"] + row_hits[1]["y2"]) / 2.0,
            )
            on_motion = dlg._alloc_on_motion  # type: ignore[attr-defined]
            on_leave = dlg._alloc_on_leave  # type: ignore[attr-defined]

            # Dilim/lejantlar arasında tekrarlı hover: her benzersiz durum en fazla 1 kez
            for _ in range(4):
                on_motion(types.SimpleNamespace(x=p0[0], y=p0[1]))
                on_motion(types.SimpleNamespace(x=p1[0], y=p1[1]))
                on_leave(types.SimpleNamespace())

            # Benzersiz durumlar: (TRY, None), (TRY, 0), (TRY, 1) -> en fazla 3 çağrı
            self.assertLessEqual(render_spy.call_count, 3)
            donut_cache = dlg._alloc_donut_cache  # type: ignore[attr-defined]
            self.assertEqual(len(donut_cache), 3)

            # Donut dilimine tıklama -> open_detail(sym)
            ph = dlg._alloc_pie_hits[0]  # type: ignore[attr-defined]
            r_mid = (ph["r_in"] + ph["r_out"]) / 2.0
            # Saat 12'den 10° sağda -> ilk dilim (AAPL %80)
            rad = math.radians(10.0 - 90.0)
            sx = ph["cx"] + math.cos(rad) * r_mid
            sy = ph["cy"] + math.sin(rad) * r_mid
            dlg._alloc_on_click(types.SimpleNamespace(x=sx, y=sy))  # type: ignore[attr-defined]
            self.app.open_detail.assert_called_once_with("AAPL")

            dlg.destroy()
            self.pump()
            self.assertEqual(len(donut_cache), 0)

    def test_portfolio_editor_base_currency_switcher(self) -> None:
        self.app.cfg["portfolio_base_currency"] = ""
        self.app._fx_rates = {"USDTRY": 40.0}

        dlg = self.app.open_portfolio_editor()
        self.pump()

        # Başlangıçta ayrı mod (""): karışık portföy görünümü
        stats = dlg._pf_stats  # type: ignore[attr-defined]
        cur_lbl = dlg._pf_cur_lbl  # type: ignore[attr-defined]
        self.assertEqual(stats["value"][0].cget("text"), "karışık")
        self.assertEqual(cur_lbl.cget("text"), "KARIŞIK")

        # TRY baz para birimine geç: birleşik ₺15,000.00 KPI + FX rozeti
        dlg._pf_set_base("TRY")  # type: ignore[attr-defined]
        self.pump()
        self.assertEqual(self.app.cfg["portfolio_base_currency"], "TRY")
        self.assertEqual(stats["value"][0].cget("text"), "₺15,000.00")
        self.assertEqual(stats["cost"][0].cget("text"), "₺18,500.00")
        self.assertIn("Kur USD/TRY 40.00", cur_lbl.cget("text"))

        # Tekrar "Ayrı" ("") moduna dön
        dlg._pf_set_base("")  # type: ignore[attr-defined]
        self.pump()
        self.assertEqual(self.app.cfg["portfolio_base_currency"], "")
        self.assertEqual(stats["value"][0].cget("text"), "karışık")

        # Çevrimdışı fallback: kurlar boş + ağ boş döndürürse "kur yok"
        self.app._fx_rates = {}
        with mock.patch.object(dialogs_portfolio, "fetch_fx_rates", return_value={}):
            dlg._pf_set_base("TRY")  # type: ignore[attr-defined]
            self.pump(8)
        self.assertIn(cur_lbl.cget("text"), ("kur yok", "yükleniyor…"))
        self.assertEqual(stats["value"][0].cget("text"), "karışık")

        dlg.destroy()


if __name__ == "__main__":
    unittest.main()
