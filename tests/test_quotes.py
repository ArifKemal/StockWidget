"""Fiyat ayrıştırma, yedek kaynak, sembol çözümleme ve temel veri testleri."""
import calendar
import datetime
import email.utils
import os
import queue
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

import data_sources
import fundamentals_ui
import stock_widget as sw
from tests._helpers import _Resp, _chart_payload


class SymbolResolveTest(unittest.TestCase):
    """Sembol ekleme: küçük harf, borsa öneki ve BIST yedeği."""

    @staticmethod
    def _http_404():
        return sw.requests.exceptions.HTTPError(
            "404", response=_Resp({"chart": {"result": None}}, status=404))

    def test_lowercase_needs_no_fallback(self):
        calls = []

        def fetch(sym):
            calls.append(sym)
            return {"price": 1.0}

        sym, info, err = sw.resolve_symbol(" aapl ", fetch)
        self.assertEqual((sym, err), ("AAPL", None))
        self.assertEqual(calls, ["AAPL"])

    def test_bist_fallback_after_404(self):
        calls = []

        def fetch(sym):
            calls.append(sym)
            if sym == "ASELS":
                raise self._http_404()
            return {"price": 395.0, "exchange": "Istanbul"}

        sym, info, err = sw.resolve_symbol("asels", fetch)
        self.assertEqual((sym, err), ("ASELS.IS", None))
        self.assertEqual(info["price"], 395.0)
        self.assertEqual(calls, ["ASELS", "ASELS.IS"])

    def test_empty_payload_counts_as_not_found(self):
        def fetch(sym):
            raise ValueError("no data")

        self.assertEqual(sw.resolve_symbol("BIM", fetch),
                         (None, None, "notfound"))

    def test_network_error_stops_fallbacks(self):
        calls = []

        def fetch(sym):
            calls.append(sym)
            raise sw.requests.exceptions.ConnectionError("offline")

        self.assertEqual(sw.resolve_symbol("asels", fetch),
                         (None, None, "network"))
        self.assertEqual(calls, ["ASELS"])

    def test_invalid_format(self):
        self.assertEqual(sw.resolve_symbol("A B", lambda s: {}),
                         (None, None, "format"))

    def test_exchange_prefix_is_resolved(self):
        self.assertEqual(sw.symbol_candidates("BIST:ASELS"), ["ASELS.IS"])
        self.assertEqual(sw.symbol_candidates("NASDAQ:AAPL"),
                         ["AAPL", "AAPL.IS"])

    def test_clean_positions(self):
        out = sw.clean_positions({
            "aapl": {"qty": "10", "avg": "150"},
            "BAD SYM": {"qty": 1, "avg": 1},
            "NEG": {"qty": -1, "avg": 5},
            "ZERO": {"qty": 0, "avg": 5},
            "LIST": [1, 2],
        })
        self.assertEqual(out, {"AAPL": {"qty": 10.0, "avg": 150.0}})
        self.assertEqual(sw.clean_positions([]), {})

    def test_portfolio_stats_string_qty(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"positions": {"AAPL": {"qty": "10", "avg": "150"}}}
        self.assertTrue(app._has_portfolio())
        app.cfg = {"positions": {"AAPL": {"qty": -1, "avg": 1}}}
        self.assertFalse(app._has_portfolio())
        app.cfg = {"positions": {"AAPL": [1, 2]}}
        self.assertFalse(app._has_portfolio())

    def test_portfolio_stats_mixed_currency(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"positions": {"AAPL": {"qty": 2, "avg": 100},
                                 "SAP": {"qty": 1, "avg": 100}}}
        app.last = {"AAPL": {"price": 110.0, "prev_close": 100.0,
                             "currency": "USD"},
                    "SAP": {"price": 120.0, "prev_close": 100.0,
                            "currency": "EUR"}}
        ok, val, cost, day, cur, mixed = app._portfolio_stats()
        self.assertTrue(ok)
        self.assertTrue(mixed)
        self.assertEqual(cur, "USD")
        self.assertAlmostEqual(val, 340.0)
        self.assertAlmostEqual(day, 40.0)



class QuoteParsingTest(unittest.TestCase):
    def _fetch(self, payload, include_prepost=False, status=200):
        with mock.patch.object(sw._HTTP, "get",
                               return_value=_Resp(payload, status)):
            return sw.fetch_quote("TEST", include_prepost)

    def test_empty_result(self):
        with self.assertRaises(ValueError):
            self._fetch({"chart": {"result": []}})
        with self.assertRaises(ValueError):
            self._fetch({"chart": None})
        with self.assertRaises(ValueError):
            self._fetch({})

    def test_missing_meta_fields(self):
        payload = _chart_payload([1.0], [0])
        del payload["chart"]["result"][0]["meta"]["regularMarketPrice"]
        with self.assertRaises(ValueError):
            self._fetch(payload)

    def test_string_and_null_values_are_coerced(self):
        stamps = [calendar.timegm(datetime.datetime(2026, 11, 18, h).timetuple())
                  for h in (15, 16, 17)]
        payload = _chart_payload(["5", None, "6"], stamps, "6", "5")
        info = self._fetch(payload)
        self.assertEqual(info["price"], 6.0)
        self.assertEqual(info["prev_close"], 5.0)
        self.assertEqual(len(info["spark"]), 2)
        self.assertAlmostEqual(info["change_pct"], 20.0)

    def test_include_prepost_filters_session_bars(self):
        # UTC: pre 10:00, regular 15:00, post 22:00 (18 Kasım 2026, EST)
        stamps = [calendar.timegm(datetime.datetime(2026, 11, 18, h).timetuple())
                  for h in (10, 15, 22)]
        payload = _chart_payload([1.0, 2.0, 3.0], stamps, 3.0, 1.0)
        with_pre = self._fetch(payload, include_prepost=True)
        self.assertEqual(with_pre["ext_session"], "post")
        self.assertEqual(with_pre["ext_price"], 3.0)
        self.assertEqual(with_pre["ext_change_pct"], 0.0)
        self.assertEqual(with_pre["ext_change_abs"], 0.0)
        self.assertEqual(len(with_pre["spark"]), 3)
        without = self._fetch(payload, include_prepost=False)
        self.assertIsNone(without["ext_session"])
        self.assertEqual(len(without["spark"]), 1)
        self.assertEqual(without["spark"], [2.0])

    def test_retry_after(self):
        self.assertEqual(sw._retry_after(_Resp(headers={"Retry-After": "120"})),
                         120)
        self.assertEqual(sw._retry_after(_Resp(headers={"Retry-After": "1"})),
                         60)
        self.assertEqual(sw._retry_after(_Resp(headers={"Retry-After": "x"})),
                         sw.THROTTLE_429)
        self.assertEqual(sw._retry_after(None), sw.THROTTLE_429)

    def test_last_bar_timestamp_is_exposed(self):
        stamps = [calendar.timegm(datetime.datetime(2026, 11, 18, h).timetuple())
                  for h in (10, 15, 22)]
        payload = _chart_payload([1.0, 2.0, 3.0], stamps, 3.0, 1.0)
        with_pre = self._fetch(payload, include_prepost=True)
        self.assertEqual(with_pre["bar_ts"], float(stamps[-1]))
        regular = self._fetch(payload, include_prepost=False)
        self.assertEqual(regular["bar_ts"], float(stamps[1]))

    def test_extended_change_uses_last_regular_close(self):
        # Cuma kapanışı 3.76, önceki gün 4.23, pazartesi PÖ 4.05:
        # sitelerdeki gibi değişim +7.71% (4.05/3.76), -4.26% değil.
        pre_ts = calendar.timegm(
            datetime.datetime(2026, 11, 23, 10, 0).timetuple())
        payload = _chart_payload([4.05], [pre_ts], 3.76, 4.23)
        info = self._fetch(payload, include_prepost=True)
        self.assertEqual(info["ext_session"], "pre")
        self.assertAlmostEqual(info["ext_change_pct"], 7.7128, places=3)
        self.assertAlmostEqual(info["ext_change_abs"], 0.29, places=6)

    def test_extended_bar_on_early_close_is_post(self):
        # 27 Kasım 2026 erken kapanış: 14:45 ET = 19:45 UTC
        ts = calendar.timegm(
            datetime.datetime(2026, 11, 27, 19, 45).timetuple())
        payload = _chart_payload([2.0], [ts], 2.0, 1.9)
        info = self._fetch(payload, include_prepost=True)
        self.assertEqual(info["ext_session"], "post")
        self.assertEqual(info["ext_price"], 2.0)
        self.assertEqual(info["bar_ts"], float(ts))



class DisplayPriceTest(unittest.TestCase):
    """Portföy/K-Z kartla aynı (PÖ/PS dahil) fiyatı kullanmalı."""

    INFO = {"price": 3.76, "prev_close": 4.23, "ext_session": "pre",
            "ext_price": 4.05, "currency": "USD"}

    def test_extended_price_wins(self):
        self.assertEqual(sw.display_price(self.INFO), 4.05)
        self.assertEqual(sw.reference_close(self.INFO), 3.76)

    def test_regular_session_uses_prev_close(self):
        info = {"price": 3.90, "prev_close": 3.76}
        self.assertEqual(sw.display_price(info), 3.90)
        self.assertEqual(sw.reference_close(info), 3.76)

    def test_disabled_extended_uses_regular(self):
        self.assertEqual(sw.display_price(self.INFO, False), 3.76)
        self.assertEqual(sw.reference_close(self.INFO, False), 4.23)

    def test_post_session_reference_is_last_close(self):
        post = {"price": 3.76, "prev_close": 4.23,
                "ext_session": "post", "ext_price": 3.88}
        self.assertEqual(sw.reference_close(post), 3.76)
        # 'Önceki kapanış' etiketi PS'de gerçek önceki günü gösterir.
        self.assertEqual(sw.previous_close_value(post), 4.23)

    def test_previous_close_label_in_premarket(self):
        self.assertEqual(sw.previous_close_value(self.INFO), 3.76)

    def test_portfolio_stats_follow_displayed_price(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"extended_hours": True,
                   "positions": {"A": {"qty": 10, "avg": 5}}}
        app.last = {"A": dict(self.INFO)}
        ok, val, cost, day, cur, mixed = app._portfolio_stats()
        self.assertTrue(ok)
        self.assertAlmostEqual(val, 40.5)
        self.assertAlmostEqual(cost, 50.0)
        self.assertAlmostEqual(day, 2.9)      # 4.05 - 3.76
        self.assertEqual(cur, "USD")
        self.assertFalse(mixed)

    def test_csv_uses_extended_price(self):
        rows = sw.portfolio_csv_rows(
            {"A": {"qty": 10, "avg": 5}},
            {"A": dict(self.INFO)})
        row = rows[0]
        self.assertAlmostEqual(row[6], 4.05)  # Fiyat
        self.assertAlmostEqual(row[10], 2.9)  # Günlük değişim



class FallbackSourceTest(unittest.TestCase):
    """Yahoo dışı Nasdaq yedeği: kapsam, parse ve hata yolu."""

    @staticmethod
    def _payload(price="$351.14", prev="$351.19"):
        return {"data": {
            "symbol": "AAPL",
            "company": "Apple Inc. Common Stock",
            "lastSalePrice": price,
            "previousClose": prev,
            "chart": [
                {"x": 1796083200000,
                 "z": {"open": "350.00", "high": "352.00",
                       "low": "349.00", "close": "351.19",
                       "volume": "1,000"}},
                {"x": 1796169600000,
                 "z": {"open": "351.00", "high": "352.00",
                       "low": "350.00", "close": "351.14",
                       "volume": "2,000"}},
            ],
        }}

    @staticmethod
    def _info_payload(price="$351.54", net="+0.35", real_time=True):
        return {"data": {
            "companyName": "Apple Inc. Common Stock",
            "exchange": "NASDAQ",
            "marketStatus": "Open",
            "primaryData": {
                "lastSalePrice": price,
                "netChange": net,
                "percentageChange": "+0.10%",
                "lastTradeTimestamp": "Dec 2, 2026 1:53 PM ET",
                "isRealTime": real_time,
                "volume": "11,614,180",
            },
        }}

    def test_symbol_scope(self):
        for sym in ("AAPL", "ONDS", "gdxu", "SPY"):
            self.assertTrue(data_sources.is_nasdaq_symbol(sym), sym)
        for sym in ("THYAO.IS", "BTC-USD", "BRK.B", "", None):
            self.assertFalse(data_sources.is_nasdaq_symbol(sym), sym)

    def test_parse_nasdaq_chart(self):
        info = data_sources.parse_nasdaq_chart(self._payload(), "AAPL")
        self.assertEqual(info["price"], 351.14)
        self.assertEqual(info["prev_close"], 351.19)
        self.assertAlmostEqual(info["change_pct"], -0.0142, places=3)
        self.assertEqual(info["spark"], [351.19, 351.14])
        self.assertEqual(info["spark_ohlc"][-1], (351.0, 352.0, 350.0, 351.14))
        self.assertEqual(info["bar_ts"], 1796169600.0)
        self.assertEqual(info["source"], "nasdaq")
        self.assertTrue(info["delayed"])
        self.assertEqual(info["volume"], 2000.0)

    def test_parse_nasdaq_info_uses_trade_timestamp(self):
        info = data_sources.parse_nasdaq_info(
            self._info_payload(), "AAPL")
        self.assertEqual(info["price"], 351.54)
        self.assertEqual(info["prev_close"], 351.19)
        self.assertAlmostEqual(info["change_pct"], 0.0997, places=3)
        self.assertEqual(
            info["quote_ts"],
            datetime.datetime(2026, 12, 2, 18, 53,
                              tzinfo=datetime.timezone.utc).timestamp())
        self.assertFalse(info["delayed"])
        self.assertEqual(info["source"], "nasdaq")
        self.assertEqual(info["market_state"], "Open")

    def test_parse_nasdaq_info_marks_delayed_feed(self):
        info = data_sources.parse_nasdaq_info(
            self._info_payload(real_time=False), "AAPL")
        self.assertTrue(info["delayed"])

    def test_parse_nasdaq_info_pre_market_uses_regular_close(self):
        payload = {"data": {
            "companyName": "Apple Inc. Common Stock",
            "exchange": "NASDAQ",
            "marketStatus": "Pre-Market",
            "primaryData": {
                "lastSalePrice": "$348.1803",
                "netChange": "+1.3303",
                "percentageChange": "+0.38%",
                "lastTradeTimestamp": "Dec 4, 2026 4:46 AM ET",
                "isRealTime": True,
                "volume": "136,137",
            },
            "secondaryData": {
                "lastSalePrice": "$346.765",
                "netChange": "-4.185",
                "percentageChange": "-1.19%",
                "lastTradeTimestamp": "Closed at Dec 3, 2026 4:00 PM ET",
                "isRealTime": False,
            },
        }}
        info = data_sources.parse_nasdaq_info(payload, "AAPL")
        self.assertEqual(info["price"], 346.765)
        self.assertEqual(info["prev_close"], 350.95)
        self.assertAlmostEqual(info["change_pct"], -1.19, places=2)
        self.assertEqual(info["ext_session"], "pre")
        self.assertEqual(info["ext_price"], 348.1803)
        self.assertAlmostEqual(info["ext_change_abs"], 1.3303, places=4)
        self.assertAlmostEqual(info["ext_change_pct"], 0.38, places=2)
        self.assertEqual(info["market_state"], "Pre-Market")
        self.assertEqual(
            info["quote_ts"],
            datetime.datetime(2026, 12, 4, 9, 46,
                              tzinfo=datetime.timezone.utc).timestamp())

    def test_parse_nasdaq_info_after_hours(self):
        payload = {"data": {
            "companyName": "Apple Inc. Common Stock",
            "exchange": "NASDAQ",
            "marketStatus": "After-Hours",
            "primaryData": {
                "lastSalePrice": "$350.00",
                "netChange": "+3.00",
                "percentageChange": "+0.86%",
                "lastTradeTimestamp": "Dec 3, 2026 5:00 PM ET",
                "isRealTime": True,
            },
            "secondaryData": {
                "lastSalePrice": "$347.00",
                "netChange": "-1.00",
                "percentageChange": "-0.29%",
                "lastTradeTimestamp": "Closed at Dec 3, 2026 4:00 PM ET",
                "isRealTime": False,
            },
        }}
        info = data_sources.parse_nasdaq_info(payload, "AAPL")
        self.assertEqual(info["price"], 347.0)
        self.assertEqual(info["ext_session"], "post")
        self.assertEqual(info["ext_price"], 350.0)
        self.assertEqual(info["market_state"], "After-Hours")

    def test_parse_nasdaq_info_rejects_missing_quote(self):
        for payload in ({}, {"data": {}}, {"data": {"primaryData": {}}}):
            with self.assertRaises(ValueError):
                data_sources.parse_nasdaq_info(payload, "AAPL")

    def test_parse_rejects_empty_or_missing_data(self):
        for payload in ({}, {"data": {}}, {"data": {"chart": []}},
                        {"data": {"chart": [{"z": {}}]}}):
            with self.assertRaises(ValueError):
                data_sources.parse_nasdaq_chart(payload, "AAPL")

    def test_fetch_fallback_uses_info_then_chart(self):
        info_resp = _Resp(self._info_payload())
        chart_resp = _Resp(self._payload())
        with mock.patch.object(sw, "_http_get",
                               side_effect=[info_resp, chart_resp]) as get:
            info = sw.fetch_fallback_quote("AAPL")
        self.assertEqual(info["price"], 351.54)
        self.assertFalse(info["delayed"])
        self.assertEqual(info["spark"], [351.19, 351.14])
        self.assertEqual(get.call_count, 2)
        self.assertIn("/info?", get.call_args_list[0][0][0])
        self.assertIn("/chart?", get.call_args_list[1][0][0])

    def test_fetch_fallback_pre_market_respects_prepost_flag(self):
        pre = {"data": {
            "companyName": "Apple Inc. Common Stock",
            "exchange": "NASDAQ",
            "marketStatus": "Pre-Market",
            "primaryData": {
                "lastSalePrice": "$348.1803",
                "netChange": "+1.3303",
                "percentageChange": "+0.38%",
                "lastTradeTimestamp": "Dec 4, 2026 4:46 AM ET",
                "isRealTime": True,
            },
            "secondaryData": {
                "lastSalePrice": "$346.765",
                "netChange": "-4.185",
                "percentageChange": "-1.19%",
                "lastTradeTimestamp": "Closed at Dec 3, 2026 4:00 PM ET",
                "isRealTime": False,
            },
        }}
        with mock.patch.object(sw, "_http_get", side_effect=[
                _Resp(pre), _Resp(self._payload())]):
            with_ext = sw.fetch_fallback_quote("AAPL", True)
        with mock.patch.object(sw, "_http_get", side_effect=[
                _Resp(pre), _Resp(self._payload())]):
            without_ext = sw.fetch_fallback_quote("AAPL", False)
        self.assertEqual(with_ext["price"], 346.765)
        self.assertEqual(with_ext["ext_session"], "pre")
        self.assertEqual(with_ext["ext_price"], 348.1803)
        self.assertEqual(without_ext["price"], 346.765)
        self.assertIsNone(without_ext["ext_session"])
        self.assertIsNone(without_ext["ext_price"])
        self.assertIsNone(without_ext["ext_change_pct"])

    def test_fetch_fallback_tries_etf_after_empty_stocks(self):
        empty = _Resp({"data": {}})
        good = _Resp(self._info_payload())
        chart = _Resp(self._payload())
        with mock.patch.object(sw, "_http_get",
                               side_effect=[empty, good, chart]) as get:
            info = sw.fetch_fallback_quote("GDXU")
        self.assertEqual(info["source"], "nasdaq")
        self.assertEqual(get.call_count, 3)
        self.assertIn("assetclass=stocks", get.call_args_list[0][0][0])
        self.assertIn("assetclass=etf", get.call_args_list[1][0][0])
        self.assertIn("assetclass=etf", get.call_args_list[2][0][0])

    def test_fetch_symbols_uses_fallback_on_yahoo_error(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.stop_flag = threading.Event()
        app._fallback_enabled = True
        info = {"source": "nasdaq", "price": 1.0, "symbol": "AAPL"}

        def fake_yahoo(sym, extended=True):
            raise sw.requests.exceptions.ConnectionError(
                "NameResolutionError: getaddrinfo failed")

        with mock.patch.object(sw, "fetch_quote", side_effect=fake_yahoo), \
                mock.patch.object(sw, "fetch_fallback_quote",
                                  return_value=info):
            results, failures, attempted, backoff = app._fetch_symbols(
                ["AAPL"], True)
        self.assertEqual(results["AAPL"], info)
        self.assertEqual((failures, attempted, backoff), (0, 1, None))
        self.assertEqual(app._fetch_error_kinds, {})

    def test_fallback_failure_returns_to_normal_error_path(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.stop_flag = threading.Event()
        app._fallback_enabled = True

        with mock.patch.object(
                sw, "fetch_quote",
                side_effect=sw.requests.exceptions.Timeout("timed out")), \
                mock.patch.object(sw, "fetch_fallback_quote",
                                  return_value=None):
            results, failures, attempted, backoff = app._fetch_symbols(
                ["AAPL"], True)
        self.assertEqual(results, {})
        self.assertEqual((failures, attempted, backoff), (1, 1, None))
        self.assertEqual(app._fetch_error_kinds, {"timeout": 1})

    def test_fallback_is_not_requested_for_ineligible_symbol(self):
        self.assertIsNone(sw.fetch_fallback_quote("THYAO.IS"))



class DetailSeriesTest(unittest.TestCase):
    def test_staleness(self):
        panel = sw.DetailPanel.__new__(sw.DetailPanel)
        panel.series = {"1H": {}}
        panel.series_ts = {}
        self.assertTrue(panel._series_stale("1H"))
        panel.series_ts["1H"] = time.time()
        self.assertFalse(panel._series_stale("1H"))
        panel.series_ts["1H"] = time.time() - sw.TF_TTL["1H"] - 1
        self.assertTrue(panel._series_stale("1H"))



class RetryAfterDateTest(unittest.TestCase):
    def test_http_date(self):
        when = datetime.datetime.now(datetime.timezone.utc) + \
            datetime.timedelta(seconds=180)
        value = email.utils.format_datetime(when, usegmt=True)
        seconds = sw._retry_after(_Resp(headers={"Retry-After": value}))
        self.assertGreaterEqual(seconds, 170)
        self.assertLessEqual(seconds, 180)

    def test_invalid_date_falls_back(self):
        self.assertEqual(sw._retry_after(
            _Resp(headers={"Retry-After": "soon"})), sw.THROTTLE_429)



class EventParseTest(unittest.TestCase):
    def test_parse_dividends_and_splits(self):
        events = {
            "dividends": {"1700000000": {"amount": "0.25",
                                         "date": 1700000000}},
            "splits": {"1700000001": {"numerator": 4, "denominator": 1,
                                      "date": 1700000001}},
        }
        self.assertEqual(sw.parse_dividends(events), [(1700000000, 0.25)])
        self.assertEqual(sw.parse_splits(events), [(1700000001, 4.0, 1.0)])
        self.assertEqual(sw.parse_dividends(None), [])
        self.assertEqual(sw.parse_splits({}), [])

    def test_snapshot_sanitizes_events(self):
        good = sw._dividend_list([[100, "0.5"], ["x", 1], [101, None]])
        self.assertEqual(good, [(100.0, 0.5)])
        splits = sw._split_list([[100, 2, 1], [101, 0, 1], "x"])
        self.assertEqual(splits, [(100.0, 2.0, 1.0)])



class FundamentalsTest(unittest.TestCase):
    def test_parse_quote_response(self):
        payload = {"quoteResponse": {"result": [{
            "symbol": "AAPL", "longName": "Apple Inc.", "currency": "USD",
            "trailingPE": 25.5, "forwardPE": 22.1,
            "marketCap": 2500000000000, "dividendYield": 0.5,
            "beta": 1.2}]}}
        out = sw.parse_fundamentals(payload, "AAPL")
        self.assertEqual(out["pe"], 25.5)
        self.assertEqual(out["market_cap"], 2500000000000)
        self.assertEqual(out["dividend_yield"], 0.005)
        self.assertEqual(sw.compact_number(out["market_cap"], "USD"), "USD 2,5Tn")

    def test_parse_quote_response_dividend_yield_is_percent_points(self):
        payload = {"quoteResponse": {"result": [{
            "symbol": "AAPL", "marketCap": 1e9, "dividendYield": 0.31}]}}
        out = sw.parse_fundamentals(payload, "AAPL")
        self.assertAlmostEqual(out["dividend_yield"], 0.0031)

    def test_parse_quote_summary_raw_fields(self):
        payload = {"quoteSummary": {"result": [{
            "summaryDetail": {
                "trailingPE": {"raw": 20}, "forwardPE": {"raw": 18},
                "marketCap": {"raw": 2e9}, "dividendYield": {"raw": 0.02},
                "beta": {"raw": 0.8}},
            "price": {"currency": "USD", "longName": "Example"},
            "assetProfile": {"sector": "Technology", "industry": "Software"},
        }]}}
        out = sw.parse_fundamentals(payload, "XXX")
        self.assertEqual(out["pe"], 20.0)
        self.assertEqual(out["dividend_yield"], 0.02)
        self.assertEqual(out["sector"], "Technology")

    def test_parse_quote_summary_tolerates_malformed_price(self):
        payload = {"quoteSummary": {"result": [{
            "price": "broken",
            "summaryDetail": {"trailingPE": {"raw": 10}},
        }]}}
        out = sw.parse_fundamentals(payload, "AAPL")
        self.assertIsNotNone(out)
        self.assertEqual(out["currency"], "")
        self.assertEqual(out["pe"], 10.0)

    def test_fundamentals_worker_puts_result_on_panel_queue(self):
        panel = type("Panel", (), {})()
        panel.symbol = "AAPL"
        panel._res = queue.Queue()
        with mock.patch.object(sw, "fetch_fundamentals",
                               return_value={"pe": 10.0}):
            fundamentals_ui.fetch_fundamentals_worker(panel)
        kind, data = panel._res.get_nowait()
        self.assertEqual(kind, "fundamentals")
        self.assertEqual(data["pe"], 10.0)

    def test_fetch_fundamentals_uses_cache(self):
        class Resp:
            status_code = 200
            def raise_for_status(self):
                pass
            def json(self):
                return {"quoteSummary": {"result": [{
                    "price": {"symbol": "AAPL", "currency": "USD"},
                    "summaryDetail": {
                        "trailingPE": {"raw": 10},
                        "marketCap": {"raw": 1e9},
                        "dividendYield": {"raw": 0.0001},
                    },
                    "assetProfile": {"sector": "Technology", "industry": "Hardware"},
                }]}}
        sw._FUNDAMENTALS_CACHE.clear()
        sw._FUNDAMENTALS_FAIL_CACHE.clear()
        with (
            mock.patch.object(sw, "yahoo_crumb", return_value="crumb+"),
            mock.patch.object(sw, "_http_get", return_value=Resp()) as get,
        ):
            first = sw.fetch_fundamentals("AAPL")
            second = sw.fetch_fundamentals("AAPL")
        self.assertEqual(first, second)
        self.assertEqual(first["sector"], "Technology")
        self.assertEqual(first["dividend_yield"], 0.0001)
        self.assertEqual(get.call_count, 1)
        url = get.call_args.args[0]
        self.assertIn("/v10/finance/quoteSummary/AAPL?", url)
        self.assertIn("crumb=crumb%2B", url)
        self.assertIn("assetProfile", url)

    def test_fetch_fundamentals_negative_cache(self):
        sw._FUNDAMENTALS_CACHE.clear()
        sw._FUNDAMENTALS_FAIL_CACHE.clear()
        with (
            mock.patch.object(sw, "yahoo_crumb", side_effect=OSError("down")),
            mock.patch.object(sw, "_http_get") as get,
        ):
            self.assertRaises(OSError, sw.fetch_fundamentals, "FAIL")
            self.assertRaises(ValueError, sw.fetch_fundamentals, "FAIL")
        get.assert_not_called()



class SeriesDiskCacheTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="swseries-")
        self.path = os.path.join(self.dir, "series.json")
        self._patch = mock.patch.object(sw, "SERIES_CACHE_FILE", self.path)
        self._patch.start()
        sw._SERIES_CACHE.clear()
        sw._SERIES_DISK_LOADED = False

    def tearDown(self):
        self._patch.stop()
        sw._SERIES_CACHE.clear()
        sw._SERIES_DISK_LOADED = False
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_second_process_uses_disk(self):
        stamps = [1700000000, 1700000060]
        payload = _chart_payload([1.0, 2.0], stamps, 2.0, 1.0)
        with mock.patch.object(sw, "_http_get",
                               return_value=_Resp(payload)) as http:
            data = sw.fetch_series("TEST", "1A")
        self.assertEqual(http.call_count, 1)
        self.assertTrue(os.path.exists(self.path))
        self.assertEqual(data["closes"], [1.0, 2.0])
        sw._SERIES_CACHE.clear()
        sw._SERIES_DISK_LOADED = False
        with mock.patch.object(sw, "_http_get",
                               side_effect=AssertionError("ağa çıkmamalı")):
            again = sw.fetch_series("TEST", "1A")
        self.assertEqual(again["closes"], [1.0, 2.0])



if __name__ == "__main__":
    unittest.main()
