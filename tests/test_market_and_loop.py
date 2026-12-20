"""Piyasa takvimi, seans durumu, gece duraklatma ve veri döngüsü testleri."""
import calendar
import datetime
import logging
import queue
import threading
import unittest
from unittest import mock

import stock_widget as sw
from tests._helpers import _Resp, _chart_payload


class HolidayCalendarTest(unittest.TestCase):
    def test_independence_day(self):
        # 4 Temmuz 2026 Cumartesi -> 3 Temmuz Cuma gözlenir
        self.assertIn(datetime.date(2026, 7, 3), sw.market_holidays(2026))
        # 2027 Pazar -> Pazartesi
        self.assertIn(datetime.date(2027, 7, 5), sw.market_holidays(2027))
        self.assertIn(datetime.date(2025, 7, 4), sw.market_holidays(2025))

    def test_new_year_spills_to_previous_year(self):
        # 1 Ocak 2022 Cumartesi -> 31 Aralık 2021 kapalı
        self.assertIn(datetime.date(2021, 12, 31), sw.market_holidays(2022))
        self.assertTrue(sw.is_market_holiday(datetime.date(2021, 12, 31)))
        self.assertIsNone(sw.market_phase(datetime.datetime(2021, 12, 31, 11, 0)))

    def test_holiday_phase_closed(self):
        self.assertIsNone(sw.market_phase(datetime.datetime(2026, 7, 3, 10, 0)))
        self.assertIsNone(sw.market_phase(datetime.datetime(2026, 12, 25, 10, 0)))

    def test_early_close(self):
        closes = sw.early_closes(2026)
        self.assertIn(datetime.date(2026, 11, 27), closes)   # Şükran sonrası
        self.assertIn(datetime.date(2026, 12, 24), closes)   # Noel arifesi
        self.assertNotIn(datetime.date(2026, 7, 3), closes)  # tatil günü
        # 13:05'te normal seans bitmiş olmalı
        self.assertEqual(sw.market_phase(datetime.datetime(2026, 11, 27, 13, 5)),
                         "post")
        self.assertEqual(sw.market_phase(datetime.datetime(2026, 11, 27, 12, 59)),
                         "regular")
        # Erken kapanışta sonrası seans 17:00'de biter.
        self.assertEqual(sw.market_phase(datetime.datetime(2026, 11, 27, 16, 59)),
                         "post")
        self.assertIsNone(sw.market_phase(
            datetime.datetime(2026, 11, 27, 17, 0)))

    def test_early_close_session_epoch_range(self):
        # Erken kapanışta 1G isteği 17:05 ET'de bitmeli (20:05 değil).
        start, end = sw.session_epoch_range(
            datetime.datetime(2026, 11, 27, 14, 45))
        self.assertEqual(end - start, 13 * 3600 + 5 * 60)
        start, end = sw.session_epoch_range(
            datetime.datetime(2026, 12, 1, 14, 45))
        self.assertEqual(end - start, 16 * 3600 + 5 * 60)

    def test_holiday_properties(self):
        for year in range(2000, 2101):
            days = sw.market_holidays(year)
            self.assertEqual(len(days), len(set(days)), year)
            for d in days:
                self.assertLess(d.weekday(), 5, "%s %s" % (year, d))
            expected = 10 if year >= 2022 else 9
            self.assertEqual(len(days), expected, year)



class FreshnessTextTest(unittest.TestCase):
    """Durum satırı istek zamanını değil verinin yaşını göstermeli."""

    def test_fresh_data_counts_as_update(self):
        self.assertEqual(sw.data_age_text(30), "son güncelleme az önce")
        self.assertEqual(sw.data_age_text(300), "son güncelleme 5 dk önce")

    def test_old_data_shows_data_age(self):
        self.assertEqual(sw.data_age_text(3600), "son veri 1 sa önce")
        self.assertEqual(sw.data_age_text(2 * 86400), "son veri 2 gün önce")

    def test_no_trades_in_extended_session_is_explicit(self):
        self.assertEqual(sw.data_age_text(2 * 86400, "pre"),
                         "işlem yok · son veri 2 gün önce")
        self.assertEqual(sw.data_age_text(30, "pre"),
                         "son güncelleme az önce")

    def test_unknown_age(self):
        self.assertEqual(sw.data_age_text(None), "güncelleniyor…")

    def test_offline_status_text(self):
        now = 1_000_000
        self.assertEqual(sw.offline_status_text(None),
                         "çevrimdışı · deneniyor…")
        self.assertEqual(sw.offline_status_text(now - 30, now),
                         "çevrimdışı · son başarılı az önce")
        self.assertEqual(sw.offline_status_text(now - 300, now),
                         "çevrimdışı · son başarılı 5 dk önce")
        self.assertEqual(sw.offline_status_text(now - 7200, now),
                         "çevrimdışı · son başarılı 2 sa önce")

    def test_newest_quote_ts_prefers_latest_bar(self):
        quotes = {"A": {"bar_ts": 100, "quote_ts": 50},
                  "B": {"quote_ts": 200}, "C": {}}
        self.assertEqual(sw.newest_quote_ts(quotes, 1), 200)
        self.assertEqual(sw.newest_quote_ts({}, 42), 42)



class FetchLoopTest(unittest.TestCase):
    def _app(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.stop_flag = threading.Event()
        return app

    def test_429_skips_rest_and_backs_off(self):
        calls = []

        def fake(sym, extended=True):
            calls.append(sym)
            if sym == "A":
                raise sw.requests.exceptions.HTTPError(
                    "429", response=_Resp(status=429,
                                          headers={"Retry-After": "180"}))
            return {"symbol": sym}

        with mock.patch.object(sw, "fetch_quote", side_effect=fake):
            results, failures, attempted, backoff = self._app()._fetch_symbols(
                ["A", "B", "C"], True)
        self.assertEqual(calls, ["A"])
        self.assertEqual(results, {})
        self.assertEqual(failures, 1)
        self.assertEqual(attempted, 1)
        self.assertEqual(backoff, 180)

    def test_failures_do_not_stop_the_loop(self):
        def fake(sym, extended=True):
            if sym == "B":
                raise ValueError("bozuk")
            return {"symbol": sym}

        with mock.patch.object(sw, "fetch_quote", side_effect=fake):
            results, failures, attempted, backoff = self._app()._fetch_symbols(
                ["A", "B", "C"], True)
        self.assertEqual(sorted(results), ["A", "C"])
        self.assertEqual((failures, attempted, backoff), (1, 3, None))

    def test_fetch_error_kind_and_summary(self):
        self.assertEqual(sw.fetch_error_kind(
            sw.requests.exceptions.Timeout("timed out")), "timeout")
        self.assertEqual(sw.fetch_error_kind(
            sw.requests.exceptions.ConnectionError(
                "NameResolutionError: getaddrinfo failed")), "DNS")
        self.assertEqual(sw.fetch_error_kind(
            sw.requests.exceptions.HTTPError(
                "HTTP 404", response=_Resp(status=404))), "HTTP 404")
        self.assertEqual(sw.fetch_error_summary({}), "")
        self.assertEqual(sw.fetch_error_summary({"timeout": 1, "DNS": 2}),
                         "DNS 2, timeout 1")

    def test_fetch_symbols_records_error_kinds(self):
        app = self._app()

        def fake(sym, extended=True):
            if sym == "A":
                raise sw.requests.exceptions.ConnectionError(
                    "NameResolutionError: getaddrinfo failed")
            if sym == "B":
                raise sw.requests.exceptions.Timeout("timed out")
            return {"symbol": sym}

        with mock.patch.object(sw, "fetch_quote", side_effect=fake):
            results, failures, attempted, backoff = app._fetch_symbols(
                ["A", "B", "C"], True)
        self.assertEqual(sorted(results), ["C"])
        self.assertEqual((failures, attempted, backoff), (2, 3, None))
        self.assertEqual(app._fetch_error_kinds, {"DNS": 1, "timeout": 1})

    def test_retry_delay_grows_and_caps(self):
        self.assertEqual([sw.retry_delay(n) for n in (1, 2, 3, 8)],
                         [90, 180, 360, 900])

    def test_all_failed_cycles_back_off(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"symbols": ["A"], "night_pause": False,
                   "pause_when_closed": False, "extended_hours": True,
                   "refresh_open": 15, "refresh_closed": 60}
        app.queue = queue.Queue()
        app._force_refresh = False
        app._market_active = lambda: True
        app._fetch_fail_streak = 0
        app._fetch_error_kinds = {}
        app._fetch_symbols = lambda *a, **k: ({}, 1, 1, None)
        delays, offline_flags = [], []
        for _ in range(3):
            delays.append(app._fetch_cycle())
            _, offline = app.queue.get_nowait()
            offline_flags.append(offline)
        self.assertEqual(delays, [90, 180, 360])
        self.assertEqual(offline_flags, [True, True, True])

    def test_success_resets_failure_streak(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"symbols": ["A"], "night_pause": False,
                   "pause_when_closed": False, "extended_hours": True,
                   "refresh_open": 15, "refresh_closed": 60}
        app.queue = queue.Queue()
        app._force_refresh = False
        app._market_active = lambda: True
        app._fetch_fail_streak = 4
        app._fetch_error_kinds = {}
        app._last_success_at = 0
        app._fetch_symbols = lambda *a, **k: ({"A": {"price": 1.0}}, 0, 1, None)
        app._fetch_cycle()
        _, offline = app.queue.get_nowait()
        self.assertEqual(app._fetch_fail_streak, 0)
        self.assertGreater(app._last_success_at, 0)
        self.assertFalse(offline)



class QuietHoursTest(unittest.TestCase):
    """Gece penceresi: hafta sonu/tatil ve 20:05–04:00 ET."""

    @staticmethod
    def _et(*args):
        return datetime.datetime(*args)

    def test_night_window(self):
        self.assertTrue(sw.us_quiet_hours(self._et(2026, 11, 23, 3, 59)))
        self.assertFalse(sw.us_quiet_hours(self._et(2026, 11, 23, 4, 0)))
        self.assertFalse(sw.us_quiet_hours(self._et(2026, 11, 23, 15, 0)))
        self.assertFalse(sw.us_quiet_hours(self._et(2026, 11, 23, 20, 4)))
        self.assertTrue(sw.us_quiet_hours(self._et(2026, 11, 23, 20, 5)))

    def test_weekend_and_holiday_are_quiet(self):
        self.assertTrue(sw.us_quiet_hours(self._et(2026, 11, 21, 12, 0)))
        self.assertTrue(sw.us_quiet_hours(self._et(2026, 12, 25, 12, 0)))

    def test_early_close_quiet_hours_start_earlier(self):
        self.assertFalse(sw.us_quiet_hours(self._et(2026, 11, 27, 17, 4)))
        self.assertTrue(sw.us_quiet_hours(self._et(2026, 11, 27, 17, 5)))

    def test_initial_stale_is_off_during_night_pause(self):
        night = self._et(2026, 11, 23, 1, 0)
        day = self._et(2026, 11, 23, 15, 0)
        self.assertFalse(sw.initial_stale(True, {"night_pause": True}, night))
        self.assertTrue(sw.initial_stale(True, {"night_pause": False}, night))
        self.assertTrue(sw.initial_stale(True, {"night_pause": True}, day))
        self.assertFalse(sw.initial_stale(False, {"night_pause": True}, night))



class NightPauseTest(unittest.TestCase):
    """Gece duraklatma ağ isteği üretmemeli; elle yenileme bir kez aşmalı."""

    def _app(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"night_pause": True, "symbols": ["AAPL"]}
        app._force_refresh = False
        app.queue = queue.Queue()
        app._market_active = lambda: False
        return app

    def test_night_pause_skips_network(self):
        app = self._app()
        calls = []
        app._fetch_symbols = lambda *a, **k: calls.append(1) or ({}, 0, 0, None)
        with mock.patch.object(sw, "us_quiet_hours", return_value=True):
            self.assertEqual(app._fetch_cycle(), sw.PAUSE_POLL)
        self.assertEqual(calls, [])

    def test_manual_refresh_bypasses_night_pause(self):
        app = self._app()
        app._force_refresh = True
        app._fetch_symbols = lambda *a, **k: ({}, 0, 0, None)
        with mock.patch.object(sw, "us_quiet_hours", return_value=True):
            app._fetch_cycle()
        self.assertFalse(app._force_refresh)

    def test_disabled_night_pause_fetches(self):
        app = self._app()
        app.cfg["night_pause"] = False
        calls = []
        app._fetch_symbols = lambda *a, **k: calls.append(1) or ({}, 0, 0, None)
        with mock.patch.object(sw, "us_quiet_hours", return_value=True):
            app._fetch_cycle()
        self.assertEqual(calls, [1])



class ApplyDataRaceTest(unittest.TestCase):
    """Uçuştaki fetch, listeden çıkarılan sembolü geri getirse de çökmemeli."""

    def _app(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"symbols": ["BBB"], "sort_mode": "manual"}
        app.last = {"AAA": {"price": 1.0}, "BBB": {"price": 2.0}}
        app._view_symbols = ["BBB"]
        app._snapshot_blob = None
        app._data_ts = 0
        app._detail = None
        app._check_alarms = lambda: None
        app._update_status = lambda: None
        app._update_portfolio = lambda: None
        app._record_history = lambda: None
        app._render_row = lambda sym, info: None
        return app

    def test_removed_symbol_in_inflight_results_is_ignored(self):
        app = self._app()
        with mock.patch.object(sw, "save_snapshot"):
            app.apply_data({"AAA": {"price": 1.5}}, False)
        self.assertNotIn("AAA", app.last)
        self.assertEqual(app.last, {"BBB": {"price": 2.0}})

    def test_kept_symbols_still_render(self):
        app = self._app()
        rendered = []
        app._render_row = lambda sym, info: rendered.append(sym)
        with mock.patch.object(sw, "save_snapshot"):
            app.apply_data({"AAA": {"price": 1.5},
                            "BBB": {"price": 2.5}}, False)
        self.assertEqual(rendered, ["BBB"])
        self.assertEqual(app.last["BBB"]["price"], 2.5)



class UsExchangeTest(unittest.TestCase):
    def _payload(self, exchange, stamps):
        payload = _chart_payload([1.0, 2.0], stamps, 2.0, 1.0)
        payload["chart"]["result"][0]["meta"]["exchangeName"] = exchange
        return payload

    def test_non_us_exchange_has_no_prepost_badge(self):
        stamps = [calendar.timegm(datetime.datetime(2026, 11, 18, h).timetuple())
                  for h in (10, 15)]
        with mock.patch.object(sw._HTTP, "get",
                               return_value=_Resp(self._payload("IST", stamps))):
            info = sw.fetch_quote("THYAO.IS", True)
        self.assertIsNone(info["ext_session"])
        self.assertIsNone(info["ext_price"])

    def test_us_exchange_keeps_prepost(self):
        stamps = [calendar.timegm(datetime.datetime(2026, 11, 18, h).timetuple())
                  for h in (10, 11)]
        with mock.patch.object(sw._HTTP, "get",
                               return_value=_Resp(self._payload("NMS", stamps))):
            info = sw.fetch_quote("AAPL", True)
        self.assertEqual(info["ext_session"], "pre")

    def test_nasdaq_tiers_are_us(self):
        for code in ("NMS", "NGM", "NCM", "NAS", "NYQ", "NYE"):
            self.assertTrue(sw.is_us_exchange({"exchangeName": code}), code)
        self.assertTrue(sw.is_us_exchange(
            {"exchangeName": "XYZ",
             "exchangeTimezoneName": "America/New_York"}))
        self.assertFalse(sw.is_us_exchange({"exchangeName": "LSE"}))
        self.assertFalse(sw.is_us_exchange({"exchangeName": "IST"}))
        self.assertTrue(sw.is_us_exchange({}))   # meta yok: eski davranış

    def test_nasdaq_capital_prepost(self):
        # ONDS gibi NCM sembolleri de PÖ/PS alabilmeli
        stamps = [calendar.timegm(datetime.datetime(2026, 11, 18, h).timetuple())
                  for h in (11, 12)]
        with mock.patch.object(sw._HTTP, "get",
                               return_value=_Resp(self._payload("NCM", stamps))):
            info = sw.fetch_quote("ONDS", True)
        self.assertEqual(info["exchange_code"], "NCM")
        self.assertEqual(info["ext_session"], "pre")

    def test_metadata_fields(self):
        payload = _chart_payload([1.0], [0], 1.0, 1.0)
        meta = payload["chart"]["result"][0]["meta"]
        meta.update({"exchangeName": "NMS", "marketState": "REGULAR",
                     "exchangeTimezoneName": "America/New_York",
                     "regularMarketTime": 1700000000})
        with mock.patch.object(sw._HTTP, "get",
                               return_value=_Resp(payload)):
            info = sw.fetch_quote("AAPL", True)
        self.assertEqual(info["market_state"], "REGULAR")
        self.assertEqual(info["timezone"], "America/New_York")
        self.assertEqual(info["quote_ts"], 1700000000.0)



class MarketCalendarTest(unittest.TestCase):
    def test_profiles(self):
        self.assertEqual(sw.exchange_profile(
            {"exchange_code": "IST", "timezone": "Europe/Istanbul"},
            "THYAO.IS"), "tr")
        self.assertEqual(sw.exchange_profile({}, "GARAN.IS"), "tr")
        self.assertEqual(sw.exchange_profile({}, "BTC-USD"), "crypto")
        self.assertEqual(sw.exchange_profile(
            {"instrument_type": "CRYPTOCURRENCY"}), "crypto")
        self.assertEqual(sw.exchange_profile({"exchange_code": "NMS"},
                                             "AAPL"), "us")
        self.assertEqual(sw.exchange_profile({"exchange_code": "NGM"},
                                             "BRUN"), "us")
        self.assertEqual(sw.exchange_profile({"exchange_code": "NCM"},
                                             "ONDS"), "us")
        self.assertEqual(sw.exchange_profile(
            {"exchange_code": "XYZ",
             "exchangeTimezoneName": "America/New_York"}, "XYZ"), "us")
        self.assertEqual(sw.exchange_profile({"exchange_code": "LSE"},
                                             "VOD.L"), "generic")

    def test_tr_phases(self):
        # 23 Kasım 2026 Pazartesi, normal seans
        self.assertEqual(sw.tr_phase(datetime.datetime(2026, 11, 23, 9, 0)),
                         None)
        self.assertEqual(sw.tr_phase(datetime.datetime(2026, 11, 23, 11, 0)),
                         "regular")
        self.assertEqual(sw.tr_phase(datetime.datetime(2026, 11, 23, 18, 0)),
                         None)
        self.assertEqual(sw.tr_phase(datetime.datetime(2026, 11, 21, 11, 0)),
                         None)   # Cumartesi
        # Ramazan Bayramı 1. günü kapalı
        self.assertIsNone(sw.tr_phase(datetime.datetime(2026, 3, 20, 11, 0)))
        # Arife günü 13:00'ten sonra kapalı
        self.assertEqual(sw.tr_phase(datetime.datetime(2026, 3, 19, 12, 0)),
                         "regular")
        self.assertIsNone(sw.tr_phase(datetime.datetime(2026, 3, 19, 14, 0)))

    def test_tr_holiday_table(self):
        days = sw.tr_holidays(2026)
        self.assertIn(datetime.date(2026, 1, 1), days)
        self.assertIn(datetime.date(2026, 10, 29), days)
        self.assertEqual(len({d for d in days}), len(days))

    def test_phase_helpers(self):
        self.assertEqual(sw.market_state_phase("REGULAR"), "regular")
        self.assertIsNone(sw.market_state_phase("CLOSED"))
        self.assertEqual(sw.phase_label("regular", "crypto"), "24s")
        self.assertEqual(sw.phase_label("pre", "us"), "PÖ")
        self.assertEqual(sw.phase_label(None, "tr"), "kapalı")

    def test_try_money(self):
        self.assertEqual(sw.fmt_money(1234.5, "TRY"), "₺1,234.50")



class MarketAppTest(unittest.TestCase):
    def test_bist_symbol_is_active_without_data(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"symbols": ["GARAN.IS"], "extended_hours": True}
        app.last = {}
        with mock.patch.object(sw, "tr_phase", return_value="regular"):
            self.assertTrue(app._market_active())

    def test_summary_multiple_markets(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"symbols": ["AAPL", "GARAN.IS", "BTC-USD"],
                   "extended_hours": True}
        app.last = {
            "AAPL": {"exchange_code": "NMS"},
            "GARAN.IS": {"exchange_code": "IST"},
            "BTC-USD": {"instrument_type": "CRYPTOCURRENCY"},
        }
        app._view_symbols = app.cfg["symbols"]
        with mock.patch.object(sw, "market_phase", return_value="regular"), \
                mock.patch.object(sw, "tr_phase", return_value=None):
            phase, label, details = app._market_summary()
        self.assertEqual(phase, "regular")
        self.assertEqual(label, "çoklu")
        self.assertTrue(any(item.startswith("BIST:") for item in details))



class FetchLoopResilienceTest(unittest.TestCase):
    def test_unexpected_cycle_exception_is_queued_and_loop_exits(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.stop_flag = threading.Event()
        app.wake = threading.Event()
        app.queue = queue.Queue()
        app._fetch_fail_streak = 0

        def explode():
            app.stop_flag.set()
            app.wake.set()
            raise RuntimeError("boom")

        app._fetch_cycle = explode
        old_level = sw.log.level
        sw.log.setLevel(logging.CRITICAL)
        try:
            thread = threading.Thread(target=app.fetch_loop, daemon=True)
            thread.start()
            thread.join(3)
        finally:
            sw.log.setLevel(old_level)
        self.assertFalse(thread.is_alive())
        results, offline = app.queue.get_nowait()
        self.assertEqual(results, {})
        self.assertTrue(offline)
        self.assertEqual(app._fetch_fail_streak, 1)



class ApiStatsAndProfileTest(unittest.TestCase):
    """API kullanım sayaçları ve yenileme profili sözleşmeleri."""

    def test_merge_api_stats_accumulates_and_rolls_over(self):
        merged = sw.merge_api_stats(None, {"yahoo": 5})
        self.assertEqual(merged["counts"]["yahoo"], 5)
        merged = sw.merge_api_stats(merged, {"yahoo": 3, "nasdaq": 1})
        self.assertEqual(merged["counts"]["yahoo"], 8)
        self.assertEqual(merged["counts"]["nasdaq"], 1)
        # tarih değişince sıfırlanır
        old = {"date": "2020-01-01", "counts": {"yahoo": 99},
               "last_429": None}
        merged = sw.merge_api_stats(old, {"yahoo": 2})
        self.assertEqual(merged["counts"]["yahoo"], 2)

    def test_merge_api_stats_keeps_latest_429(self):
        merged = sw.merge_api_stats(None, {}, 1000.0)
        self.assertEqual(merged["last_429"], 1000.0)
        merged = sw.merge_api_stats(merged, {}, 500.0)
        self.assertEqual(merged["last_429"], 1000.0)
        merged = sw.merge_api_stats(merged, {}, 2000.0)
        self.assertEqual(merged["last_429"], 2000.0)

    def test_clean_api_stats_rejects_corrupt(self):
        self.assertIsNone(sw.clean_api_stats({"date": "bozuk"}))
        self.assertIsNone(sw.clean_api_stats("dize"))
        clean = sw.clean_api_stats({"date": "2026-12-05",
                                    "counts": {"yahoo": 3,
                                               "evil": 9,
                                               "nasdaq": -2},
                                    "last_429": 42.0})
        self.assertEqual(clean["counts"], {"yahoo": 3})
        self.assertEqual(clean["last_429"], 42.0)

    def test_host_key_classification(self):
        self.assertEqual(sw._host_key("https://query1.finance.yahoo.com/v8"),
                         "yahoo")
        self.assertEqual(sw._host_key("https://api.nasdaq.com/x"), "nasdaq")
        self.assertEqual(sw._host_key("https://api.github.com/x"), "github")
        self.assertEqual(sw._host_key("https://news.google.com/rss"), "news")
        self.assertEqual(sw._host_key("https://ornek.com"), "other")

    def test_record_http_tracks_429(self):
        import net
        before = dict(net.HTTP_STATS)
        net._record_http("https://api.nasdaq.com/x", 429)
        self.assertIsNotNone(net.HTTP_429_AT)
        net._record_http("https://api.nasdaq.com/x", 200)
        counts, seen = net.http_stats_snapshot()
        self.assertEqual(counts.get("nasdaq", 0),
                         before.get("nasdaq", 0) + 2)

    def test_refresh_profile_fixed_values(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.cfg = {"symbols": ["AAA"], "refresh_open": 15,
                   "refresh_closed": 60, "refresh_profile": "sakin"}
        self.assertEqual(app._refresh_minutes(True), 30)
        app.cfg["refresh_profile"] = "aktif"
        self.assertEqual(app._refresh_minutes(True), 5)
        app.cfg["refresh_profile"] = "normal"
        self.assertEqual(app._refresh_minutes(True), 15)
        # kapalı piyasa profilden etkilenmez
        app.cfg["refresh_profile"] = "aktif"
        self.assertEqual(app._refresh_minutes(False), 60)

    def test_refresh_profile_auto_scales_with_symbols(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        for count, expected in ((3, 15), (5, 15), (8, 20), (10, 20),
                                (12, 25), (15, 30), (20, 40)):
            app.cfg = {"symbols": ["S%02d" % i for i in range(count)],
                       "refresh_profile": "auto"}
            self.assertEqual(app._refresh_minutes(True), expected,
                             (count, expected))
        # otomatik hiçbir zaman 15 dk altına düşmez
        app.cfg = {"symbols": ["AAA"], "refresh_profile": "auto"}
        self.assertGreaterEqual(app._refresh_minutes(True), 15)

    def test_refresh_profile_config_validation(self):
        cfg = sw.normalize_config({"refresh_profile": "bozuk"},
                                  valid_themes=set(sw.PALETTES))
        self.assertEqual(cfg["refresh_profile"], "normal")
        cfg = sw.normalize_config({"refresh_profile": "auto"},
                                  valid_themes=set(sw.PALETTES))
        self.assertEqual(cfg["refresh_profile"], "auto")

    def test_api_usage_text(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app._api_stats = {"date": "2026-12-05",
                          "counts": {"yahoo": 10, "nasdaq": 2},
                          "last_429": None}
        app._api_stats_flushed = {}
        with mock.patch.object(sw, "http_stats_snapshot", return_value=({}, None)):
            text = app._api_usage_text()
        self.assertIn("bugün", text)
        self.assertIn("yahoo 10", text)



if __name__ == "__main__":
    unittest.main()
