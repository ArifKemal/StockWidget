"""StockWidget çekirdek yardımcı, güncelleme ve modül sınırı testleri."""
import calendar
import datetime
import json
import math
import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

import chart_math
import config_store
import data_parse
import data_sources
import formatting
import fundamentals
import market_time
import net
import portfolio_logic
import quotes
import rendering
import stock_widget as sw
import symbol_list
import widget_features
import win32_screen
from tests._helpers import _Resp, _StubFont, _chart_payload


class HelpersTest(unittest.TestCase):
    def test_holidays_2026(self):
        days = sw.market_holidays(2026)
        for d in (datetime.date(2026, 1, 1),   # Yılbaşı
                  datetime.date(2026, 1, 19),  # MLK
                  datetime.date(2026, 2, 16),  # Presidents
                  datetime.date(2026, 4, 3),   # Good Friday
                  datetime.date(2026, 5, 25),  # Memorial
                  datetime.date(2026, 6, 19),  # Juneteenth
                  datetime.date(2026, 9, 7),   # Labor
                  datetime.date(2026, 11, 26),  # Thanksgiving
                  datetime.date(2026, 12, 25)):  # Noel
            self.assertIn(d, days)

    def test_easter(self):
        self.assertEqual(sw._easter(2024), datetime.date(2024, 3, 31))
        self.assertEqual(sw._easter(2026), datetime.date(2026, 4, 5))

    def test_observed_weekend(self):
        self.assertEqual(sw._observed(2022, 6, 19), datetime.date(2022, 6, 20))
        self.assertEqual(sw._observed(2021, 12, 25), datetime.date(2021, 12, 24))
        self.assertEqual(sw._observed(2026, 1, 1), datetime.date(2026, 1, 1))

    def test_nth_weekday(self):
        self.assertEqual(sw._nth_weekday(2026, 11, 3, 4),
                         datetime.date(2026, 11, 26))
        self.assertEqual(sw._last_weekday(2026, 5, 0),
                         datetime.date(2026, 5, 25))

    def test_fmt_money(self):
        self.assertEqual(sw.fmt_money(1234.5, "USD"), "$1,234.50")
        self.assertEqual(sw.fmt_money(None, "USD"), "—")
        self.assertEqual(sw.fmt_money(10, "JPY"), "10.00 JPY")
        self.assertEqual(sw.fmt_money(5, ""), "5.00")

    def test_fmt_volume(self):
        self.assertEqual(sw.fmt_volume(0), "—")
        self.assertEqual(sw.fmt_volume(1_500_000), "1.5M")
        self.assertEqual(sw.fmt_volume(3_000_000_000), "3.00B")

    def test_hex_rgb(self):
        self.assertEqual(sw._hex_rgb("#3ddc84"), (61, 220, 132))
        self.assertEqual(sw._hex_rgb("#fff"), (255, 255, 255))
        self.assertEqual(sw._hex_rgb("bozuk"), (128, 128, 128))

    def test_ease_out(self):
        self.assertEqual(sw.ease_out(0.0), 0.0)
        self.assertEqual(sw.ease_out(1.0), 1.0)
        self.assertAlmostEqual(sw.ease_out(0.5), 0.875)
        # aralık dışı değerler kırpılır, eğri tek yönlü artar
        self.assertEqual(sw.ease_out(-3), 0.0)
        self.assertEqual(sw.ease_out(9), 1.0)
        dizi = [sw.ease_out(i / 10.0) for i in range(11)]
        self.assertEqual(dizi, sorted(dizi))

    def test_blend_color(self):
        self.assertEqual(sw.blend_color("#000000", "#ffffff", 0.0),
                         "#000000")
        self.assertEqual(sw.blend_color("#000000", "#ffffff", 1.0),
                         "#ffffff")
        self.assertEqual(sw.blend_color("#000000", "#ffffff", 0.5),
                         "#808080")
        # kırpma
        self.assertEqual(sw.blend_color("#102030", "#102030", 5.0),
                         "#102030")

    def test_anim_constants(self):
        self.assertGreater(sw.ANIM_MS, 0)
        self.assertGreater(sw.ANIM_CLOSE_MS, 0)
        self.assertGreater(sw.ANIM_HOVER_MS, 0)
        self.assertLessEqual(sw.ANIM_MS, 250, "geçişler kısa kalmalı")
        self.assertIsInstance(sw.anim_enabled(), bool)

    def test_run_anim_disabled(self):
        saved = sw.anim_enabled
        sw.anim_enabled = lambda: False
        try:
            seen = []
            sw.run_anim(None, 120, seen.append,
                        done=lambda: seen.append("bitti"))
            # animasyon kapalı: tek karede son duruma atlar
            self.assertEqual(seen, [1.0, "bitti"])
        finally:
            sw.anim_enabled = saved

    def test_ellipsize(self):
        fn = _StubFont()
        self.assertEqual(sw.StockWidget._ellipsize(None, "abcdef", fn, 100),
                         "abcdef")
        self.assertEqual(sw.StockWidget._ellipsize(None, "abcdef", fn, 40),
                         "abc…")

    def test_palette_apply(self):
        original = sw.PALETTES["gece"]["card"]
        sw.apply_palette("slate")
        self.assertEqual(sw.CARD, sw.PALETTES["slate"]["card"])
        sw.apply_palette("gece")
        self.assertEqual(sw.CARD, original)

    @unittest.skipUnless(sw.PIL_AVAILABLE, "Pillow yok")
    def test_render_spark(self):
        img = sw.render_spark([1, 2, 3, 2, 4], 40, 16, "#3ddc84",
                              fill="#3ddc84")
        self.assertEqual(img.size, (40, 16))
        self.assertEqual(sw.render_spark([], 40, 16, "#fff").size, (40, 16))

    def test_downsample_ohlc(self):
        ohlc = [(float(i), float(i + 2), float(i - 1), float(i + 1))
                for i in range(100)]
        out = sw.downsample_ohlc(ohlc, 10)
        self.assertEqual(len(out), 10)
        self.assertEqual(out[0][0], 0.0)
        self.assertEqual(out[-1][3], 100.0)
        self.assertTrue(all(b[1] >= b[3] for b in out))

    def test_market_phase(self):
        def at(h, m=0, day=17):
            return datetime.datetime(2026, 11, day, h, m)

        self.assertEqual(sw.market_phase(at(3, 59)), None)
        self.assertEqual(sw.market_phase(at(4, 0)), "pre")
        self.assertEqual(sw.market_phase(at(9, 29)), "pre")
        self.assertEqual(sw.market_phase(at(9, 30)), "regular")
        self.assertEqual(sw.market_phase(at(15, 59)), "regular")
        self.assertEqual(sw.market_phase(at(16, 0)), "post")
        self.assertEqual(sw.market_phase(at(19, 59)), "post")
        self.assertEqual(sw.market_phase(at(20, 0)), None)
        # hafta sonu (21 Kasım 2026 Cumartesi)
        self.assertEqual(sw.market_phase(at(10, 0, day=21)), None)
        # tatil (26 Kasım 2026 Şükran Günü)
        self.assertEqual(sw.market_phase(at(10, 0, day=26)), None)

    def test_market_open_and_active(self):
        saved = sw.market_phase
        try:
            sw.market_phase = lambda et=None: "pre"
            self.assertFalse(sw.market_open())
            self.assertTrue(sw.market_active())
            sw.market_phase = lambda et=None: "regular"
            self.assertTrue(sw.market_open())
            self.assertTrue(sw.market_active())
            sw.market_phase = lambda et=None: None
            self.assertFalse(sw.market_open())
            self.assertFalse(sw.market_active())
        finally:
            sw.market_phase = saved

    def test_bar_session(self):
        import calendar

        def et_epoch(day, hour, minute=0):
            # Kasım: ET = UTC-5; bar_session epoch'u ET'ye çevirir
            utc = datetime.datetime(2026, 11, day, hour, minute)
            utc += datetime.timedelta(hours=5)
            return calendar.timegm(utc.timetuple())

        self.assertEqual(sw.bar_session(et_epoch(17, 4, 0)), "pre")
        self.assertEqual(sw.bar_session(et_epoch(17, 9, 25)), "pre")
        self.assertIsNone(sw.bar_session(et_epoch(17, 9, 30)))
        self.assertIsNone(sw.bar_session(et_epoch(17, 15, 55)))
        self.assertEqual(sw.bar_session(et_epoch(17, 16, 0)), "post")
        self.assertEqual(sw.bar_session(et_epoch(17, 19, 55)), "post")
        self.assertIsNone(sw.bar_session(et_epoch(18, 0, 5)))
        self.assertIsNone(sw.bar_session(et_epoch(17, 20, 10)))
        self.assertIsNone(sw.bar_session(None))
        # Hafta sonu: son bar Cuma 19:55 -> veri hâlâ seans sonrası
        self.assertEqual(sw.bar_session(et_epoch(21, 19, 55)), "post")

    def test_bar_session_early_close(self):
        import calendar

        def et_epoch(day, hour, minute=0):
            utc = datetime.datetime(2026, 11, day, hour, minute)
            utc += datetime.timedelta(hours=5)
            return calendar.timegm(utc.timetuple())

        # 27 Kasım 2026 Şükran sonrası erken kapanış: 13:00 ET
        self.assertIsNone(sw.bar_session(et_epoch(27, 12, 59)))
        self.assertEqual(sw.bar_session(et_epoch(27, 13, 0)), "post")
        self.assertEqual(sw.bar_session(et_epoch(27, 14, 45)), "post")
        self.assertEqual(sw.bar_session(et_epoch(27, 17, 0)), "post")
        self.assertIsNone(sw.bar_session(et_epoch(27, 17, 5)))

    def test_quote_url(self):
        url = sw.quote_url("AAPL")
        self.assertIn("includePrePost=true", url)
        self.assertIn("period1=", url)
        self.assertIn("events=div%2Csplits", url)
        self.assertIn("period2=", url)
        self.assertNotIn("includePrePost", sw.quote_url("AAPL", False))
        self.assertIn("/chart/AAPL?", url)

    def test_trading_day(self):
        def at(hour, day=17):
            return datetime.datetime(2026, 11, day, hour, 0)

        # 04:00 ET öncesi önceki işlem gününe düşer
        self.assertEqual(sw.trading_day(at(3, day=18)),
                         datetime.date(2026, 11, 17))
        self.assertEqual(sw.trading_day(at(4, day=18)),
                         datetime.date(2026, 11, 18))
        # hafta sonu -> Cuma
        self.assertEqual(sw.trading_day(at(12, day=21)),
                         datetime.date(2026, 11, 20))
        # tatil -> önceki işlem günü (26 Kasım 2026 Şükran Günü)
        self.assertEqual(sw.trading_day(at(12, day=26)),
                         datetime.date(2026, 11, 25))

    def test_session_epoch_range(self):
        start, end = sw.session_epoch_range(
            datetime.datetime(2026, 11, 17, 6, 0))
        self.assertEqual(end - start, 16 * 3600 + 5 * 60)
        # 04:00 ET = 09:00 UTC (EST)
        utc = datetime.datetime.fromtimestamp(start, datetime.timezone.utc)
        self.assertEqual((utc.hour, utc.minute), (9, 0))
        # yaz saati: 04:00 EDT = 08:00 UTC
        start_dst, _ = sw.session_epoch_range(
            datetime.datetime(2026, 7, 15, 6, 0))
        utc_dst = datetime.datetime.fromtimestamp(start_dst,
                                                 datetime.timezone.utc)
        self.assertEqual((utc_dst.hour, utc_dst.minute), (8, 0))

    def test_session_labels(self):
        self.assertEqual(sw.SESSION_LABEL["pre"], "PÖ")
        self.assertEqual(sw.SESSION_LABEL["post"], "PS")
        self.assertEqual(sw.MARKET_STATE_LABEL["PRE-MARKET"], "PÖ")
        self.assertEqual(sw.MARKET_STATE_LABEL["AFTER-HOURS"], "PS")

    def test_ext_from_last_bar(self):
        import calendar

        def et_epoch(day, hour, minute=0):
            utc = datetime.datetime(2026, 11, day, hour, minute)
            utc += datetime.timedelta(hours=5)
            return calendar.timegm(utc.timetuple())

        def payload(with_post):
            stamps = [et_epoch(17, 15, 55)]
            closes = [4.60]
            if with_post:
                stamps.append(et_epoch(17, 19, 55))
                closes.append(5.10)
            return {"chart": {"result": [{
                "meta": {"regularMarketPrice": 4.68, "previousClose": 4.76,
                         "chartPreviousClose": 4.76, "currency": "USD",
                         "shortName": "TEST"},
                "timestamp": stamps,
                "indicators": {"quote": [{
                    "close": closes, "open": closes, "high": closes,
                    "low": closes, "volume": [0] * len(closes)}]},
            }]}}

        class _Resp:
            def __init__(self, body):
                self.body = body

            def raise_for_status(self):
                pass

            def json(self):
                return self.body

        saved = sw._HTTP.get

        def fake_get(url, **kwargs):
            return _Resp(payload(fake_get.with_post))

        fake_get.with_post = True
        try:
            sw._HTTP.get = fake_get
            info = sw.fetch_quote("TEST", True)
            # Grafiğin son barı (=5.10) kart fiyatı olur, kapanış 4.68 değil
            self.assertEqual(info["spark"][-1], 5.10)
            self.assertEqual(info["ext_session"], "post")
            self.assertAlmostEqual(info["ext_price"], 5.10)
            # Seans dışı değişim son normal kapanışa (4.68) göre; 4.76
            # önceki günün kapanışıdır ve taban olamaz.
            self.assertAlmostEqual(info["ext_change_pct"],
                                   (5.10 / 4.68 - 1.0) * 100.0)

            fake_get.with_post = False
            info = sw.fetch_quote("TEST", True)
            self.assertEqual(info["spark"][-1], 4.60)
            self.assertIsNone(info["ext_session"])
            self.assertIsNone(info["ext_price"])
        finally:
            sw._HTTP.get = saved



class HelperValidationTest(unittest.TestCase):
    def test_clean_symbol(self):
        for raw, want in (("aapl", "AAPL"), (" brk-b ", "BRK-B"),
                          ("^gspc", "^GSPC"), ("es=f", "ES=F"),
                          ("BTC-USD", "BTC-USD"),
                          ("brk.b", "BRK-B"), ("THYAO.IS", "THYAO.IS"),
                          ("nasdaq:aapl", "AAPL"), ("BIST:asels", "ASELS.IS"),
                          ("bist:asels.is", "ASELS.IS")):
            self.assertEqual(sw.clean_symbol(raw), want, raw)
        for bad in ("", "   ", None, 1, ["A"], "A B", "TOOLONGSYMBOL",
                    "XYZ:AAPL", "BIST:"):
            self.assertIsNone(sw.clean_symbol(bad), bad)

    def test_symbol_candidates(self):
        self.assertEqual(sw.symbol_candidates("aapl"), ["AAPL", "AAPL.IS"])
        self.assertEqual(sw.symbol_candidates("ASELS.IS"), ["ASELS.IS"])
        self.assertEqual(sw.symbol_candidates("brk.b"), ["BRK-B"])
        self.assertEqual(sw.symbol_candidates("BTC-USD"), ["BTC-USD"])
        self.assertEqual(sw.symbol_candidates("^GSPC"), ["^GSPC"])
        self.assertEqual(sw.symbol_candidates("??"), [])

    def test_clean_symbols(self):
        self.assertEqual(sw.clean_symbols(["aapl", "AAPL", 1, None, ""]),
                         ["AAPL"])
        self.assertEqual(sw.clean_symbols("nope"), sw.DEFAULT_SYMBOLS)
        self.assertEqual(sw.clean_symbols([]), [])
        many = ["S%d" % i for i in range(40)]
        self.assertEqual(len(sw.clean_symbols(many)), sw.MAX_SYMBOLS)



class ResetConfirmTest(unittest.TestCase):
    """Sıfırla düğmesi alarm/grup silmeden önce onay istemeli."""

    def _app(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app._settings_dlg = None
        app.root = mock.Mock()
        app.reset_settings = mock.Mock()
        return app

    def test_cancel_keeps_settings(self):
        app = self._app()
        with mock.patch.object(sw.messagebox, "askyesno",
                               return_value=False) as ask:
            app._confirm_reset_settings()
        app.reset_settings.assert_not_called()
        title, message = ask.call_args.args
        self.assertIn("sıfırla", title.lower())
        self.assertIn("Alarmlar", message)
        self.assertIn("portföy", message)

    def test_confirm_resets(self):
        app = self._app()
        with mock.patch.object(sw.messagebox, "askyesno", return_value=True):
            app._confirm_reset_settings()
        app.reset_settings.assert_called_once()



class VersionSyncTest(unittest.TestCase):
    def test_version_files_match(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        packaging = os.path.join(root, "packaging")
        with open(os.path.join(packaging, "version_info.txt"),
                  encoding="utf-8") as f:
            text = f.read()
        self.assertIn("filevers=(%s)" % ", ".join(
            (sw.APP_VERSION.split(".") + ["0", "0", "0"])[:4]), text)
        with open(os.path.join(packaging, "installer.iss"),
                  encoding="utf-8") as f:
            iss = f.read()
        self.assertIn('#define MyAppVersion "%s"' % sw.APP_VERSION, iss)



class MeiCleanupTest(unittest.TestCase):
    """onefile çökmelerinden kalan eski _MEI klasörleri temizlenmeli."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="swmei-")
        self.cur = os.path.join(self.dir, "_MEIcur")
        self.old = os.path.join(self.dir, "_MEIold")
        self.fresh = os.path.join(self.dir, "_MEInew")
        self.other = os.path.join(self.dir, "baska")
        for p in (self.cur, self.old, self.fresh, self.other):
            os.makedirs(p)
        past = time.time() - 7200
        os.utime(self.old, (past, past))
        self._envi = mock.patch.dict(os.environ,
                                     {"TEMP": self.dir, "TMP": self.dir})
        self._envi.start()
        self._mei = mock.patch.object(sw.sys, "_MEIPASS", self.cur,
                                      create=True)
        self._mei.start()

    def tearDown(self):
        self._mei.stop()
        self._envi.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_removes_only_stale_mei_dirs(self):
        with mock.patch.object(sw, "FROZEN", True):
            sw.cleanup_stale_mei(max_age=3600)
        self.assertTrue(os.path.isdir(self.cur))
        self.assertTrue(os.path.isdir(self.fresh))
        self.assertTrue(os.path.isdir(self.other))
        self.assertFalse(os.path.exists(self.old))

    def test_noop_when_not_frozen(self):
        with mock.patch.object(sw, "FROZEN", False):
            sw.cleanup_stale_mei(max_age=0)
        self.assertTrue(os.path.isdir(self.old))



class UpdateCheckTest(unittest.TestCase):
    def test_parse_version(self):
        self.assertEqual(sw.parse_version("v1.2.3"), (1, 2, 3))
        self.assertEqual(sw.parse_version("StockWidget 1.2"), (1, 2, 0))
        self.assertEqual(sw.parse_version("1.10.9"), (1, 10, 9))
        for bad in ("", "sürüm", "v", None, 5, [1]):
            self.assertIsNone(sw.parse_version(bad), bad)

    def test_newer_release(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        major = sw.parse_version(sw.APP_VERSION)[0]
        self.assertTrue(app._newer_release({"version": "%d.0.0" % (major + 1)}))
        self.assertFalse(app._newer_release({"version": "0.0.1"}))
        self.assertFalse(app._newer_release({"version": sw.APP_VERSION}))
        self.assertFalse(app._newer_release({"version": "bozuk"}))
        self.assertFalse(app._newer_release({}))
        self.assertFalse(app._newer_release(None))

    def test_check_latest_release_parses_tag(self):
        with mock.patch.object(sw._HTTP, "get",
                               return_value=_Resp({"tag_name": "v1.2.0",
                                                   "html_url": "https://x"})):
            info = sw.check_latest_release()
        self.assertEqual(info["version"], "1.2.0")
        self.assertEqual(info["url"], "https://x")
        self.assertIsInstance(info["ts"], float)

    def test_check_latest_release_uses_name(self):
        with mock.patch.object(sw._HTTP, "get",
                               return_value=_Resp({"name": "StockWidget 1.3.1",
                                                   "html_url": "https://y"})):
            self.assertEqual(sw.check_latest_release()["version"], "1.3.1")

    def test_check_latest_release_bad_payloads(self):
        payloads = [None, [], {}, {"tag_name": "v1.0.0"},
                    {"tag_name": "bozuk", "html_url": "https://x"},
                    {"tag_name": "v1.0.0", "html_url": 5}]
        for payload in payloads:
            with mock.patch.object(sw._HTTP, "get",
                                   return_value=_Resp(payload)):
                self.assertIsNone(sw.check_latest_release(), payload)

    def test_check_latest_release_network_error(self):
        with mock.patch.object(sw._HTTP, "get",
                               side_effect=sw.requests.exceptions.ConnectionError):
            self.assertIsNone(sw.check_latest_release())
        with mock.patch.object(sw._HTTP, "get",
                               return_value=_Resp({}, status=500)):
            self.assertIsNone(sw.check_latest_release())

    def test_redirect_first_avoids_api(self):
        calls = []

        def fake_get(url, **kwargs):
            calls.append(url)
            if "api.github.com" in url:
                return _Resp({"message": "rate limit"}, status=403)
            return _Resp(status=302, headers={
                "Location": "https://github.com/ArifKemal/StockWidget/"
                            "releases/tag/v1.4.0"})

        with mock.patch.object(sw._HTTP, "get", side_effect=fake_get):
            info = sw.check_latest_release()
        self.assertEqual(info["version"], "1.4.0")
        self.assertIn("/tag/v1.4.0", info["url"])
        self.assertEqual(len(calls), 1)
        self.assertNotIn("api.github.com", calls[0])

    def test_redirect_without_version_is_ignored(self):
        def fake_get(url, **kwargs):
            if "api.github.com" in url:
                return _Resp({}, status=403)
            return _Resp(status=302, headers={
                "Location": "https://github.com/ArifKemal/StockWidget/"})

        with mock.patch.object(sw._HTTP, "get", side_effect=fake_get):
            self.assertIsNone(sw.check_latest_release())

    def test_manual_check_reports_when_no_data(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app._update_busy = True
        app.root = mock.Mock()
        with mock.patch.object(sw, "messagebox") as mb:
            app._update_done(None, False)
        mb.showwarning.assert_called_once()
        self.assertFalse(app._update_busy)

    def test_manual_check_says_up_to_date(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app._update_busy = True
        app.root = mock.Mock()
        with mock.patch.object(sw, "messagebox") as mb:
            app._update_done({"version": sw.APP_VERSION,
                              "url": "u", "ts": time.time()}, False)
        self.assertTrue(mb.showinfo.called)
        self.assertFalse(mb.askyesno.called)

    def test_silent_update_does_not_pop_dialog(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app._update_busy = True
        app.root = mock.Mock()
        app.tray_icon = None
        app.menu = mock.Mock()
        app._menu_update_index = 7
        with mock.patch.object(sw, "messagebox") as mb, \
                mock.patch.object(sw, "write_update_cache") as cache:
            app._update_done({"version": "9.9.9", "url": "u",
                              "ts": time.time()}, True)
        self.assertFalse(mb.askyesno.called)
        self.assertFalse(mb.showinfo.called)
        self.assertTrue(app.menu.entryconfig.called)
        self.assertFalse(cache.called)   # tepsi yoksa uyarı da yok

    def test_manual_check_ignores_fresh_cache(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.root = mock.Mock()
        app._update_busy = True
        fresh = {"version": "1.1.0", "url": "u", "ts": time.time()}
        newer = {"version": "9.9.9", "url": "u", "ts": time.time()}
        with mock.patch.object(sw, "read_update_cache", return_value=fresh), \
                mock.patch.object(sw, "check_latest_release",
                                 return_value=newer) as check, \
                mock.patch.object(sw, "write_update_cache") as cache:
            app._update_worker(False)
        check.assert_called_once()
        cache.assert_called_once_with(newer)
        self.assertEqual(app.root.after.call_args[0][0], 0)

    def test_silent_check_uses_fresh_cache(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.root = mock.Mock()
        app._update_busy = True
        fresh = {"version": "1.1.0", "url": "u", "ts": time.time()}
        with mock.patch.object(sw, "read_update_cache", return_value=fresh), \
                mock.patch.object(sw, "check_latest_release") as check, \
                mock.patch.object(sw, "write_update_cache") as cache:
            app._update_worker(True)
        check.assert_not_called()
        cache.assert_not_called()

    def test_periodic_update_check_reschedules(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.stop_flag = threading.Event()
        app.root = mock.Mock()
        app.check_updates = mock.Mock()
        app._periodic_update_check()
        app.check_updates.assert_called_once_with(silent=True)
        self.assertEqual(app.root.after.call_args[0][0], sw.UPDATE_TTL * 1000)

    def test_periodic_update_check_stops_when_closing(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.stop_flag = threading.Event()
        app.stop_flag.set()
        app.root = mock.Mock()
        app.check_updates = mock.Mock()
        app._periodic_update_check()
        app.check_updates.assert_not_called()
        app.root.after.assert_not_called()

    def test_manual_update_falls_back_to_releases_page(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.root = mock.Mock()
        app.menu = mock.Mock()
        app._menu_update_index = 0
        with mock.patch.object(sw, "messagebox") as mb, \
                mock.patch.object(sw, "webbrowser") as wb:
            mb.askyesno.return_value = True
            app._update_busy = True
            app._update_done({"version": "9.9.9"}, False)   # url yok
            wb.open.assert_called_once_with(sw.RELEASES_URL)
            wb.open.reset_mock()
            app._update_busy = True
            app._update_done({"version": "9.9.9",
                              "url": "https://github.com/x"}, False)
            wb.open.assert_called_once_with("https://github.com/x")

    def test_notify_only_once_per_version(self):
        app = sw.StockWidget.__new__(sw.StockWidget)
        app.tray_icon = mock.Mock()
        info = {"version": "9.9.9", "url": "u", "ts": time.time(),
                "notified": "9.9.9"}
        with mock.patch.object(sw, "write_update_cache") as cache:
            app._notify_update(info)
            self.assertFalse(app.tray_icon.notify.called)
            self.assertFalse(cache.called)
            info.pop("notified")
            app._notify_update(info)
            self.assertTrue(cache.called)
        self.assertTrue(app.tray_icon.notify.called)
        self.assertEqual(info["notified"], "9.9.9")



class UpdateCacheTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="swupd-")
        self.path = os.path.join(self.dir, "update.json")
        self._patch = mock.patch.object(sw, "UPDATE_FILE", self.path)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_roundtrip_and_validation(self):
        self.assertIsNone(sw.read_update_cache())
        info = {"version": "1.2.0", "url": "https://x", "ts": 1.0}
        sw.write_update_cache(info)
        self.assertEqual(sw.read_update_cache(), info)
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("[1, 2]")
        self.assertIsNone(sw.read_update_cache())
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{ bozuk")
        self.assertIsNone(sw.read_update_cache())

    def test_write_failure_is_silent(self):
        sw.UPDATE_FILE = self.dir          # dosya değil, klasör
        sw.write_update_cache({"version": "1.0.0"})



class DiagnosticsTest(unittest.TestCase):
    def test_redaction(self):
        cfg = {"symbols": ["AAPL"], "positions": {"AAPL": {"qty": 2}},
               "alarms": {"AAPL": {"above": 200}},
               "symbol_groups": {"AAPL": "Teknoloji"},
               "x": 10, "y": 20, "theme": "gece"}
        safe = sw.redact_config(cfg)
        for key in ("symbols", "positions", "alarms", "symbol_groups",
                    "x", "y"):
            self.assertNotIn(key, safe)
        self.assertEqual(safe["symbols_count"], 1)
        self.assertEqual(safe["positions_count"], 1)
        self.assertEqual(safe["alarms_count"], 1)
        self.assertEqual(safe["groups_count"], 1)
        self.assertEqual(safe["theme"], "gece")

    def test_diagnostics_info(self):
        cfg = {"symbols": ["AAPL"], "positions": {},
               "alarms": {}, "theme": "gece", "density": "normal"}
        text = sw.diagnostics_info(
            cfg, {"AAPL": {"quote_ts": 1000}}, [], now=1600)
        self.assertIn("StockWidget", text)
        self.assertIn("sembol: 1", text)
        self.assertIn("10 dk", text)
        self.assertIn("pozisyon adet/maliyet", text)



class FixtureRegressionTest(unittest.TestCase):
    """Dosyadaki gerçekçi fixture'lar normalize kontratını kilitler."""

    def _fixture(self, name):
        path = os.path.join(os.path.dirname(__file__), "fixtures", name)
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def test_yahoo_chart_fixture_contract(self):
        payload = self._fixture("yahoo_chart_regular.json")
        with mock.patch.object(sw._HTTP, "get",
                               return_value=_Resp(payload)) as get:
            info = sw.fetch_quote("FIX", True)
        self.assertEqual(get.call_count, 1)
        self.assertEqual(info["symbol"], "FIX")
        self.assertEqual(info["name"], "Fixture Corp")
        self.assertEqual(info["exchange"], "NasdaqGS")
        self.assertEqual(info["exchange_code"], "NMS")
        self.assertEqual(info["market_state"], "REGULAR")
        self.assertEqual(info["timezone"], "America/New_York")
        self.assertEqual(info["instrument_type"], "EQUITY")
        self.assertEqual(info["price"], 101.5)
        self.assertEqual(info["prev_close"], 100.0)
        self.assertAlmostEqual(info["change_pct"], 1.5)
        self.assertEqual(info["spark"], [100.2, 100.8, 101.5])
        self.assertEqual(info["spark_times"],
                         [1794942000, 1794943800, 1794945600])
        self.assertEqual(info["spark_volumes"], [1000, 1100, 1200])
        self.assertEqual(info["spark_ohlc"][-1],
                         (100.8, 102.0, 100.7, 101.5))
        self.assertEqual(info["dividends"], [(1794000000.0, 0.25)])
        self.assertEqual(info["splits"], [(1793000000.0, 2.0, 1.0)])
        self.assertEqual(info["bar_ts"], 1794945600.0)
        self.assertIsNone(info["ext_session"])
        self.assertEqual(info["source"], "yahoo")

    def test_nasdaq_prepost_fixture_contract(self):
        info_payload = self._fixture("nasdaq_info_pre.json")
        chart_payload = self._fixture("nasdaq_chart_aapl.json")
        with mock.patch.object(
                sw._HTTP, "get",
                side_effect=[_Resp(info_payload), _Resp(chart_payload)]) as get:
            info = sw.fetch_fallback_quote("AAPL", True)
        self.assertEqual(get.call_count, 2)
        self.assertEqual(info["price"], 346.765)
        self.assertAlmostEqual(info["prev_close"], 350.95, places=3)
        self.assertEqual(info["ext_session"], "pre")
        self.assertEqual(info["ext_price"], 348.1803)
        self.assertAlmostEqual(info["ext_change_pct"], 0.38, places=2)
        self.assertEqual(info["spark"], [351.19, 351.14])
        self.assertEqual(info["spark_ohlc"][-1],
                         (351.0, 352.0, 350.0, 351.14))
        self.assertEqual(info["source"], "nasdaq")



class ModuleBoundaryTest(unittest.TestCase):
    def test_moved_functions_live_in_pure_modules(self):
        self.assertIs(sw.chart_price_at, chart_math.chart_price_at)
        self.assertIs(sw.zoom_bounds, chart_math.zoom_bounds)
        self.assertIs(sw.sma, chart_math.sma)
        self.assertIs(sw.benchmark_symbol, chart_math.benchmark_symbol)
        self.assertIs(sw.downsample_ohlc, chart_math.downsample_ohlc)
        self.assertIs(sw.filter_symbols, symbol_list.filter_symbols)
        self.assertIs(sw.reorder_symbols, symbol_list.reorder_symbols)
        self.assertIs(sw._to_float, data_parse._to_float)
        self.assertIs(sw.parse_dividends, data_parse.parse_dividends)
        self.assertIs(sw.parse_splits, data_parse.parse_splits)
        self.assertIs(sw._series_data_clean, data_parse.series_data_clean)
        self.assertIs(sw.market_phase, market_time.market_phase)
        self.assertIs(sw.session_epoch_range, market_time.session_epoch_range)
        self.assertIs(sw.quote_url, quotes.quote_url)
        self.assertIs(sw.is_us_exchange, quotes.is_us_exchange)
        self.assertIs(sw._http_get, net._http_get)
        self.assertIs(sw._retry_after, net._retry_after)
        self.assertIs(sw.fetch_error_kind, net.fetch_error_kind)
        self.assertIs(sw.clean_positions, config_store.clean_positions)
        self.assertIs(sw.normalize_config, config_store.normalize_config)
        self.assertIs(sw.evaluate_alarm, portfolio_logic.evaluate_alarm)
        self.assertIs(sw.portfolio_csv_rows, portfolio_logic.portfolio_csv_rows)
        self.assertIs(sw.parse_portfolio_csv_text,
                      portfolio_logic.parse_portfolio_csv_text)
        self.assertIs(sw.fmt_money, formatting.fmt_money)
        self.assertIs(sw.parse_fundamentals, fundamentals.parse_fundamentals)
        self.assertIs(sw.compact_number, fundamentals.compact_number)
        self.assertIs(sw.render_spark, rendering.render_spark)
        self.assertIs(sw.render_candles, rendering.render_candles)

    def test_pure_modules_do_not_import_tkinter(self):
        modules = (chart_math, config_store, data_parse, data_sources,
                   formatting, fundamentals, market_time, net, portfolio_logic,
                   quotes, rendering, symbol_list, widget_features, win32_screen)
        for module in modules:
            with open(module.__file__, encoding="utf-8") as f:
                source = f.read().lower()
            self.assertNotIn("import tkinter", source, module.__name__)
            self.assertNotIn("from tkinter", source, module.__name__)

    def test_public_api_still_works_through_package_alias(self):
        self.assertEqual(sw._to_float("1.5"), 1.5)
        self.assertIsNone(sw._to_float("n/a"))
        self.assertEqual(sw.sma([1, 2, 3, 4], 2), [None, 1.5, 2.5, 3.5])
        self.assertEqual(sw.filter_symbols(
            ["AAPL", "MSFT"], {"AAPL": {"name": "Apple"}}, "app"),
            ["AAPL"])
        self.assertEqual(sw.downsample_ohlc([(i, i + 1, i - 1, i + 0.5)
                                             for i in range(10)], 5)[0],
                         (0, 2, -1, 1.5))

    def test_data_parse_snapshot_limits(self):
        self.assertEqual(data_parse.SNAPSHOT_MAX_POINTS, 500)
        self.assertEqual(data_parse._num_list([1, "2", None, "x", 4]),
                         [1.0, 2.0, 4.0])
        self.assertEqual(data_parse._ohlc_list([[1, 2, 0.5, 1.5],
                                                [1, None, 0, 1]]),
                         [(1.0, 2.0, 0.5, 1.5)])



class ExtractionRegressionTest(unittest.TestCase):
    """Parçalama sonrası bulunan hataların geri dönmemesi için sözleşmeler."""

    def test_short_or_invalid_yahoo_timestamps_do_not_crash(self):
        regular_ts = calendar.timegm(datetime.datetime(2026, 11, 18, 15).timetuple())
        payload = _chart_payload([10.0, 11.0], [regular_ts], 11.0, 10.0)
        with mock.patch.object(sw._HTTP, "get", return_value=_Resp(payload)):
            info = sw.fetch_quote("TEST", False)
        self.assertEqual(info["spark"], [10.0, 11.0])
        payload["chart"]["result"][0]["timestamp"] = "bozuk"
        with mock.patch.object(sw._HTTP, "get", return_value=_Resp(payload)):
            info = sw.fetch_quote("TEST", False)
        self.assertEqual(info["spark"], [10.0, 11.0])

    def test_prepost_filter_is_not_applied_to_bist_or_crypto(self):
        stamps = [calendar.timegm(datetime.datetime(2026, 11, 18, h).timetuple())
                  for h in (10, 15, 22)]
        payload = _chart_payload([1.0, 2.0, 3.0], stamps, 3.0, 1.0)
        payload["chart"]["result"][0]["meta"].update({
            "exchangeName": "XIST", "fullExchangeName": "Borsa Istanbul",
            "instrumentType": "EQUITY", "currency": "TRY"})
        with mock.patch.object(sw._HTTP, "get", return_value=_Resp(payload)):
            bist = sw.fetch_quote("ASELS.IS", False)
        self.assertEqual(bist["spark"], [1.0, 2.0, 3.0])

        payload = _chart_payload([1.0, 2.0, 3.0], stamps, 3.0, 1.0)
        payload["chart"]["result"][0]["meta"].update({
            "exchangeName": "CCC", "instrumentType": "CRYPTOCURRENCY"})
        with mock.patch.object(sw._HTTP, "get", return_value=_Resp(payload)):
            crypto = sw.fetch_quote("BTC-USD", False)
        self.assertEqual(crypto["spark"], [1.0, 2.0, 3.0])

    def test_nonpositive_prices_are_rejected(self):
        payload = _chart_payload([1.0], [1700000000], 0.0, 1.0)
        with mock.patch.object(sw._HTTP, "get", return_value=_Resp(payload)):
            with self.assertRaises(ValueError):
                sw.fetch_quote("TEST", False)
        payload = _chart_payload([1.0], [1700000000], -1.0, 1.0)
        with mock.patch.object(sw._HTTP, "get", return_value=_Resp(payload)):
            with self.assertRaises(ValueError):
                sw.fetch_quote("TEST", False)

    def test_nasdaq_429_stops_assetclass_fallback(self):
        with mock.patch.object(sw, "_http_get",
                               return_value=_Resp({}, 429)) as get:
            self.assertIsNone(sw.fetch_fallback_quote("AAPL"))
        self.assertEqual(get.call_count, 1)

    def test_config_rejects_infinite_numbers_and_preserves_empty_symbols(self):
        cfg = sw.normalize_config({"refresh_open": math.inf,
                                   "symbols": []}, sw.PALETTES)
        self.assertEqual(cfg["refresh_open"],
                         sw.SETTINGS_DEFAULTS["refresh_open"])
        self.assertEqual(cfg["symbols"], [])
        cfg = sw.normalize_config({"refresh_open": 1e999,
                                   "quiet_enabled": math.nan}, sw.PALETTES)
        self.assertEqual(cfg["refresh_open"],
                         sw.SETTINGS_DEFAULTS["refresh_open"])
        self.assertFalse(cfg["quiet_enabled"])

    def test_snapshot_rejects_future_timestamps_and_negative_prices(self):
        future = time.time() + 86400
        data = {"ts": time.time(), "quotes": {"AAPL": {
            "price": -1, "prev_close": 10, "change_pct": 1,
            "quote_ts": future, "bar_ts": future}}}
        quotes, _ = config_store.clean_snapshot_quotes(data, ["AAPL"])
        self.assertEqual(quotes, {})
        data["quotes"]["AAPL"]["price"] = 11
        quotes, _ = config_store.clean_snapshot_quotes(data, ["AAPL"])
        self.assertIsNone(quotes["AAPL"]["quote_ts"])
        self.assertIsNone(quotes["AAPL"]["bar_ts"])

    def test_csv_text_is_formula_safe(self):
        rows = sw.portfolio_csv_rows(
            {"AAPL": {"qty": 1, "avg": 2, "note": "=cmd|'/c calc'!A1"}},
            {"AAPL": {"price": 3, "currency": "USD"}})
        self.assertTrue(rows[0][4].startswith("'="))
        self.assertEqual(portfolio_logic.csv_safe_text("+1+1"), "'+1+1")
        self.assertEqual(portfolio_logic.csv_safe_text("normal"), "normal")

    def test_release_tk_variables_reaches_detail_style_children(self):
        root = sw.tk.Tk()
        root.withdraw()
        class Child:
            pass
        class Owner:
            pass
        owner = Owner()
        owner.child = Child()
        owner.child.var = sw.tk.StringVar(master=root, value="x")
        try:
            sw.release_tk_variables(owner)
            self.assertIsNone(owner.child.var)
        finally:
            sw.cancel_after_events(root)
            root.destroy()

    def test_cancel_after_events_drains_pending_timers(self):
        root = sw.tk.Tk()
        root.withdraw()
        try:
            root.after(10000, lambda: None)
            self.assertTrue(root.tk.call("after", "info"))
            sw.cancel_after_events(root)
            self.assertFalse(root.tk.call("after", "info"))
        finally:
            sw.cancel_after_events(root)
            root.destroy()

    def test_startup_constructs_widget_with_screen_helpers(self):
        cfg = dict(sw.SETTINGS_DEFAULTS)
        cfg.update({"symbols": [], "positions": {}, "alarms": {},
                    "symbol_groups": {}, "x": 20, "y": 20,
                    "language": "tr"})
        env = mock.patch.dict(os.environ, {"SW_DISABLE_TRAY": "1"})
        with env,                 mock.patch.object(sw, "load_config", return_value=cfg),                 mock.patch.object(sw, "load_snapshot", return_value=({}, None)),                 mock.patch.object(sw, "load_history", return_value=[]),                 mock.patch.object(sw, "load_alarm_history", return_value=[]),                 mock.patch.object(sw.StockWidget, "fetch_loop",
                                  lambda self: None),                 mock.patch.object(sw, "hotkey_loop",
                                  lambda hotkey_queue, stop_flag: None):
            app = sw.StockWidget()
            try:
                app.root.update_idletasks()
                self.assertGreater(app.W, 0)
                self.assertTrue(app.root.winfo_exists())
            finally:
                app.stop_flag.set()
                sw.cancel_after_events(app.root)
                sw.release_tk_variables(app)
                app.root.destroy()



if __name__ == "__main__":
    unittest.main()
