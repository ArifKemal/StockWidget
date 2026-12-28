"""Yaklaşan bilanço / temettü (Ex-Div) katalizörleri birim ve canlı Tk testleri."""

from __future__ import annotations

import ast
import datetime
import gc
import os
import shutil
import tempfile
import threading
import unittest
from unittest import mock

import requests

_INIT_DIR = tempfile.mkdtemp(prefix="sw-catalysts-init-")
os.environ.setdefault("SW_DATA_DIR", _INIT_DIR)
os.environ.setdefault("SW_DISABLE_TRAY", "1")
os.environ.setdefault("SW_INSTANCE_SUFFIX", "testcatalysts")

import catalysts  # noqa: E402
import fundamentals  # noqa: E402
import i18n  # noqa: E402
import market_data  # noqa: E402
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


def _utc_ts(year: int, month: int, day: int) -> float:
    return datetime.datetime(
        year, month, day, tzinfo=datetime.timezone.utc
    ).timestamp()


def tearDownModule() -> None:
    shutil.rmtree(_INIT_DIR, ignore_errors=True)


class CatalystsPureTest(unittest.TestCase):
    def test_fundamentals_modules_includes_calendar_events(self) -> None:
        modules = [m.strip() for m in market_data.FUNDAMENTALS_MODULES.split(",")]
        self.assertIn("calendarEvents", modules)

    def test_parse_fundamentals_calendar_events_single_date(self) -> None:
        e_ts = _utc_ts(2027, 1, 28)
        ex_ts = _utc_ts(2027, 2, 10)
        payload = {
            "quoteSummary": {
                "result": [
                    {
                        "summaryDetail": {
                            "trailingPE": {"raw": 28.5},
                            "marketCap": {"raw": 3_000_000_000_000},
                        },
                        "price": {"currency": "USD", "longName": "Apple Inc."},
                        "calendarEvents": {
                            "earnings": {
                                "earningsDate": [{"raw": int(e_ts), "fmt": "2027-01-28"}],
                                "earningsAverage": {"raw": 2.35, "fmt": "2.35"},
                            },
                            "exDividendDate": {"raw": int(ex_ts), "fmt": "2027-02-10"},
                        },
                    }
                ]
            }
        }
        out = fundamentals.parse_fundamentals(payload, "AAPL")
        self.assertIsNotNone(out)
        assert out is not None
        self.assertEqual(out["pe"], 28.5)
        self.assertEqual(out["earnings_date"], e_ts)
        self.assertAlmostEqual(out["earnings_eps"], 2.35)
        self.assertEqual(out["ex_dividend_date"], ex_ts)

    def test_parse_fundamentals_calendar_events_range_picks_earliest(self) -> None:
        d1 = _utc_ts(2027, 1, 25)
        d2 = _utc_ts(2027, 1, 29)
        payload = {
            "quoteSummary": {
                "result": [
                    {
                        "calendarEvents": {
                            "earnings": {
                                "earningsDate": [
                                    {"raw": int(d2), "fmt": "2027-01-29"},
                                    {"raw": int(d1), "fmt": "2027-01-25"},
                                ],
                                "earningsAverage": {"raw": 1.42},
                            },
                            "exDividendDate": {"fmt": "2027-02-15"},
                        }
                    }
                ]
            }
        }
        out = fundamentals.parse_fundamentals(payload, "MSFT")
        self.assertIsNotNone(out)
        assert out is not None
        self.assertEqual(out["earnings_date"], d1)
        self.assertAlmostEqual(out["earnings_eps"], 1.42)
        self.assertEqual(out["ex_dividend_date"], _utc_ts(2027, 2, 15))

    def test_is_catalyst_eligible_filters_non_equities(self) -> None:
        for skip in ("BTC-USD", "ETH-TRY", "SOL-EUR", "^GSPC", "^VIX", "USDTRY=X", "ES=F", ""):
            self.assertFalse(catalysts.is_catalyst_eligible(skip), msg=skip)
        for keep in ("AAPL", "MSFT", "ASELS.IS", "BRK-B", "SAP.DE", "nvda"):
            self.assertTrue(catalysts.is_catalyst_eligible(keep), msg=keep)

    def test_extract_symbol_catalysts_filters_past_dates(self) -> None:
        now = _utc_ts(2027, 1, 10)
        past = _utc_ts(2027, 1, 8)        # -2 days -> filtered out
        yesterday = _utc_ts(2027, 1, 9)   # -1 day  -> kept
        upcoming = _utc_ts(2027, 1, 14)   # +4 days -> kept

        # Past earnings filtered, upcoming ex-div kept
        res = catalysts.extract_symbol_catalysts(
            "AAPL",
            {
                "earnings_date": past,
                "earnings_eps": 2.1,
                "ex_dividend_date": upcoming,
            },
            now_ts=now,
        )
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["kind"], "ex_div")
        self.assertEqual(res[0]["days_away"], 4)

        # Yesterday (-1d) is still kept
        res2 = catalysts.extract_symbol_catalysts(
            "MSFT",
            {"earnings_date": yesterday, "earnings_eps": 3.05},
            now_ts=now,
        )
        self.assertEqual(len(res2), 1)
        self.assertEqual(res2[0]["kind"], "earnings")
        self.assertEqual(res2[0]["days_away"], -1)
        self.assertAlmostEqual(res2[0]["eps_est"], 3.05)

    def test_group_catalysts_and_format_countdown(self) -> None:
        now = _utc_ts(2027, 1, 10)
        items = [
            *catalysts.extract_symbol_catalysts(
                "NVDA", {"earnings_date": _utc_ts(2027, 3, 1)}, now_ts=now
            ),
            *catalysts.extract_symbol_catalysts(
                "AAPL",
                {
                    "earnings_date": _utc_ts(2027, 1, 14),
                    "ex_dividend_date": _utc_ts(2027, 1, 28),
                },
                now_ts=now,
            ),
            *catalysts.extract_symbol_catalysts(
                "MSFT", {"earnings_date": _utc_ts(2027, 1, 10)}, now_ts=now
            ),
        ]
        grouped = catalysts.group_catalysts(items)
        self.assertEqual([x["symbol"] for x in grouped["week"]], ["MSFT", "AAPL"])
        self.assertEqual([x["symbol"] for x in grouped["month"]], ["AAPL"])
        self.assertEqual([x["symbol"] for x in grouped["later"]], ["NVDA"])

        self.assertEqual(catalysts.format_countdown(0, english=False), "Bugün")
        self.assertEqual(catalysts.format_countdown(0, english=True), "Today")
        self.assertEqual(catalysts.format_countdown(1, english=False), "Yarın")
        self.assertEqual(catalysts.format_countdown(1, english=True), "Tomorrow")
        self.assertEqual(catalysts.format_countdown(4, english=False), "4g")
        self.assertEqual(catalysts.format_countdown(4, english=True), "4d")

    def test_disk_cache_round_trip_and_ttl(self) -> None:
        tmp = tempfile.mkdtemp(prefix="sw-cat-cache-")
        try:
            cpath = os.path.join(tmp, "catalysts-cache.json")
            now = _utc_ts(2027, 1, 10)
            e_ts = _utc_ts(2027, 1, 15)
            saved = catalysts.save_catalysts_cache(
                {
                    "AAPL": (
                        now,
                        {"symbol": "AAPL", "earnings_date": e_ts, "earnings_eps": 2.4},
                    )
                },
                path=cpath,
            )
            self.assertTrue(saved)
            fresh = catalysts.load_catalysts_cache(path=cpath, ttl=12 * 3600, now=now + 60)
            self.assertIn("AAPL", fresh)
            self.assertEqual(fresh["AAPL"][1]["earnings_date"], e_ts)
            self.assertAlmostEqual(fresh["AAPL"][1]["earnings_eps"], 2.4)

            expired = catalysts.load_catalysts_cache(
                path=cpath, ttl=12 * 3600, now=now + 12 * 3600 + 1
            )
            self.assertEqual(expired, {})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_fetch_catalysts_reuses_cache_and_stops_on_429(self) -> None:
        tmp = tempfile.mkdtemp(prefix="sw-cat-429-")
        try:
            cpath = os.path.join(tmp, "catalysts-cache.json")
            now = _utc_ts(2027, 1, 10)
            # Pre-seed AAPL so it costs 0 HTTP calls
            catalysts.save_catalysts_cache(
                {"AAPL": (now, {"symbol": "AAPL", "earnings_date": _utc_ts(2027, 1, 12)})},
                path=cpath,
            )

            calls: list[str] = []

            def fake_fetch(sym: str) -> dict[str, object]:
                calls.append(sym)
                if sym == "MSFT":
                    return {"symbol": "MSFT", "earnings_date": _utc_ts(2027, 1, 20)}
                if sym == "NVDA":
                    resp = requests.Response()
                    resp.status_code = 429
                    raise requests.exceptions.HTTPError("429 Too Many Requests", response=resp)
                return {"symbol": sym, "earnings_date": _utc_ts(2027, 2, 1)}

            with mock.patch.object(market_data, "fetch_fundamentals", side_effect=fake_fetch):
                res = catalysts.fetch_catalysts_for_symbols(
                    ["AAPL", "BTC-USD", "^GSPC", "USDTRY=X", "MSFT", "NVDA", "GOOGL"],
                    cache_path=cpath,
                    pace=0.0,
                    now_ts=now,
                )

            # AAPL cached, BTC-USD/^GSPC/USDTRY=X ineligible, NVDA raised 429 -> GOOGL never called!
            self.assertEqual(calls, ["MSFT", "NVDA"])
            self.assertTrue(res["rate_limited"])
            self.assertEqual(res["cached"], 1)
            syms = {it["symbol"] for it in res["items"]}
            self.assertEqual(syms, {"AAPL", "MSFT"})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_i18n_translations_and_zero_duplicate_keys(self) -> None:
        # AST check for zero duplicate keys in src/i18n.py _DIRECT
        i18n_path = os.path.join(os.path.dirname(i18n.__file__), "i18n.py")
        with open(i18n_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=i18n_path)
        direct_keys: list[str] = []
        for node in tree.body:
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == "_DIRECT":
                assert isinstance(node.value, ast.Dict)
                for k in node.value.keys:
                    assert isinstance(k, ast.Constant) and isinstance(k.value, str)
                    direct_keys.append(k.value)
        self.assertEqual(
            len(direct_keys),
            len(set(direct_keys)),
            msg="Duplicate keys found in i18n._DIRECT",
        )

        prev = i18n.get_language()
        try:
            i18n.set_language("en")
            self.assertEqual(i18n.tr("Yaklaşan olaylar"), "Upcoming catalysts")
            self.assertEqual(i18n.tr("Yaklaşan olaylar…"), "Upcoming catalysts…")
            self.assertEqual(i18n.tr("BU HAFTA"), "THIS WEEK")
            self.assertEqual(i18n.tr("BU AY"), "THIS MONTH")
            self.assertEqual(i18n.tr("SONRASI"), "LATER")
            self.assertEqual(i18n.tr("Sonraki bilanço"), "Next earnings")
            self.assertEqual(i18n.tr("Ex-Div tarihi"), "Ex-Div date")
            self.assertEqual(i18n.tr("Bilanço"), "Earnings")
            self.assertEqual(i18n.tr("Temettü (Ex-Div)"), "Dividend (Ex-Div)")
            self.assertEqual(i18n.tr("Bugün"), "Today")
            self.assertEqual(i18n.tr("Yarın"), "Tomorrow")
            self.assertEqual(
                i18n.tr("Yaklaşan bilanço veya temettü olayı bulunamadı."),
                "No upcoming earnings or dividend events found.",
            )
            self.assertEqual(i18n.tr("Olaylar sorgulanıyor…"), "Fetching events…")
            # Levels keys + patterns
            self.assertEqual(i18n.tr("Fiyat seviyesi / not çiz…"), "Draw price level / note…")
            self.assertEqual(i18n.tr("Fiyat seviyesi"), "Price level")
            self.assertEqual(i18n.tr("Seviyeleri temizle"), "Clear levels")
            self.assertEqual(i18n.tr("Destek"), "Support")
            self.assertEqual(i18n.tr("Direnç"), "Resistance")
            self.assertEqual(i18n.tr("Giriş"), "Entry")
            self.assertEqual(i18n.tr("Not"), "Note")
            self.assertEqual(i18n.tr("Etiket"), "Label")
            self.assertEqual(i18n.tr("Renk"), "Color")
            self.assertEqual(i18n.tr("Sürükle (çizgi)"), "Drag (line)")
            self.assertEqual(
                i18n.tr("Alarm veya fiyat seviyesini dikey sürükle"),
                "Drag alarm or price level vertically",
            )
            self.assertEqual(i18n.tr("AAPL seviyeleri temizlendi"), "AAPL levels cleared")
            self.assertEqual(i18n.tr("Bilanço 4g"), "Earnings 4d")
        finally:
            i18n.set_language(prev)


class CatalystsTkTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp_dir = tempfile.mkdtemp(prefix="sw-catalysts-tk-")
        self._patches = [
            mock.patch.object(sw, "DATA_DIR", self._tmp_dir),
            mock.patch.dict(os.environ, {"SW_DATA_DIR": self._tmp_dir}),
            mock.patch.object(sw, "fetch_series", return_value=None),
            mock.patch.object(sw, "fetch_news", return_value=None),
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
        app.cfg["symbols"] = ["AAPL", "MSFT", "NVDA", "BTC-USD"]
        app.cfg["positions"] = {"AAPL": {"qty": 10, "avg": 150.0}}
        app.last = {
            "AAPL": {"price": 180.0, "change_pct": 1.1, "currency": "USD"},
            "MSFT": {"price": 390.0, "change_pct": 0.4, "currency": "USD"},
            "NVDA": {"price": 120.0, "change_pct": 2.0, "currency": "USD"},
            "BTC-USD": {"price": 90000.0, "change_pct": 1.5, "currency": "USD"},
        }
        self.app = app

    def tearDown(self) -> None:
        try:
            self.app.stop_flag.set()
            if getattr(self.app, "_detail", None) is not None:
                self.app._detail.close(animate=False)
            sw.cancel_after_events(self.app.root)
            sw.release_tk_variables(self.app)
            self.app.root.destroy()
        except Exception:
            pass
        gc.collect()
        for p in reversed(self._patches):
            p.stop()
        shutil.rmtree(self._tmp_dir, ignore_errors=True)

    def pump(self, rounds: int = 4) -> None:
        for _ in range(rounds):
            self.app.root.update()

    def test_open_catalysts_dialog_with_preseeded_cache_and_row_click(self) -> None:
        today = datetime.datetime.now(tz=datetime.timezone.utc).date()
        now_ts = datetime.datetime.now(tz=datetime.timezone.utc).timestamp()

        def _day_ts(offset_days: int) -> float:
            d = today + datetime.timedelta(days=offset_days)
            return datetime.datetime(
                d.year, d.month, d.day, tzinfo=datetime.timezone.utc
            ).timestamp()

        cache_path = os.path.join(self._tmp_dir, "catalysts-cache.json")
        catalysts.save_catalysts_cache(
            {
                "AAPL": (
                    now_ts,
                    {
                        "symbol": "AAPL",
                        "earnings_date": _day_ts(3),
                        "earnings_eps": 2.45,
                        "ex_dividend_date": _day_ts(16),
                    },
                ),
                "MSFT": (
                    now_ts,
                    {"symbol": "MSFT", "earnings_date": _day_ts(42), "earnings_eps": 3.1},
                ),
                "NVDA": (
                    now_ts,
                    {"symbol": "NVDA", "earnings_date": None, "ex_dividend_date": None},
                ),
            },
            path=cache_path,
        )

        with mock.patch.object(market_data, "fetch_fundamentals") as mock_fetch:
            dlg = self.app.open_catalysts_dialog()
            self.pump(6)
            # All eligible symbols pre-seeded -> 0 HTTP requests
            mock_fetch.assert_not_called()
            # Singleton reuse
            self.assertIs(self.app.open_catalysts_dialog(), dlg)

            rows = getattr(dlg, "_catalyst_rows", [])
            self.assertEqual(len(rows), 3)
            self.assertEqual(rows[0][0], "AAPL")

            # Collect all label texts inside dialog to verify grouped headers and portfolio dot
            texts: list[str] = []

            def _walk(widget: object) -> None:
                if hasattr(widget, "cget"):
                    try:
                        txt = widget.cget("text")  # type: ignore[union-attr]
                        if isinstance(txt, str) and txt:
                            texts.append(txt)
                    except Exception:
                        pass
                for child in widget.winfo_children():  # type: ignore[union-attr]
                    _walk(child)

            _walk(dlg)
            self.assertIn("BU HAFTA", texts)
            self.assertIn("BU AY", texts)
            self.assertIn("SONRASI", texts)
            self.assertIn("●", texts)

            # Clicking a row calls open_detail(sym)
            with mock.patch.object(self.app, "open_detail") as mock_open_detail:
                first_sym, first_frame, _item = rows[0]
                first_frame.event_generate("<Button-1>")
                self.pump(2)
                mock_open_detail.assert_called_once_with(first_sym)

            dlg.destroy()
            self.pump(2)
            self.assertIsNone(self.app._catalysts_dlg)

    def test_fundamentals_ui_displays_calendar_dates_when_present(self) -> None:
        sample = {
            "currency": "USD",
            "pe": 30.0,
            "forward_pe": 26.0,
            "market_cap": 3_100_000_000_000,
            "dividend_yield": 0.005,
            "beta": 1.15,
            "sector": "Technology",
            "industry": "Consumer Electronics",
            "earnings_date": _utc_ts(2027, 1, 28),
            "earnings_eps": 2.35,
            "ex_dividend_date": _utc_ts(2027, 2, 10),
        }
        self.app.build_ui()
        self.pump()
        self.app.open_detail("AAPL")
        panel = self.app._detail
        self.assertIsNotNone(panel)
        assert panel is not None
        import fundamentals_ui

        spawned: list[threading.Thread] = []
        orig_thread = threading.Thread

        def _track_thread(*args: object, **kwargs: object) -> threading.Thread:
            t = orig_thread(*args, **kwargs)  # type: ignore[arg-type]
            spawned.append(t)
            return t

        with (
            mock.patch.object(sw, "fetch_fundamentals", return_value=sample),
            mock.patch.object(fundamentals_ui.threading, "Thread", side_effect=_track_thread),
        ):
            panel._open_fundamentals()
            for t in spawned:
                t.join(timeout=2.0)
            while not panel._res.empty():
                panel._res.get_nowait()
            self.pump(4)
            panel._fill_fundamentals(sample)
            self.pump(2)
            self.assertEqual(panel._fund_rows["earnings_date"].cget("text"), "2027-01-28 · EPS 2.35")
            self.assertEqual(panel._fund_rows["ex_dividend_date"].cget("text"), "2027-02-10")
            panel._fill_fundamentals(None)
            self.pump(2)
            self.assertEqual(panel._fund_rows["earnings_date"].cget("text"), "—")
            if getattr(panel, "_fund_dialog", None) is not None:
                panel._fund_dialog.destroy()
                self.pump(2)
        panel.close(animate=False)


if __name__ == "__main__":
    unittest.main()
