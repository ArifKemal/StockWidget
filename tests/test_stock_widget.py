"""StockWidget için hızlı birim testleri (stdlib unittest)."""
import calendar
import datetime
import email.utils
import json
import logging
import math
import os
import queue
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

import chart_math
import data_parse
import data_sources
import stock_widget as sw
import symbol_list


class _StubFont:
    """tkfont.Font yerine ölçüm yapan basit sahte font."""

    def measure(self, text):
        return len(text) * 10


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



class _FakeCanvas:
    """Tk tuvali yerine çizilen öğelerin etiketlerini kaydeder."""

    def __init__(self):
        self.items = []
        self._id = 0
        self.bindings = {}

    def _add(self, kind, tags, opts=None):
        self._id += 1
        self.items.append({"id": self._id, "kind": kind,
                           "tags": tuple(tags or ()), "opts": dict(opts or {})})
        return self._id

    def delete(self, tag):
        self.items = [it for it in self.items
                      if it["id"] != tag and tag not in it["tags"]]

    def itemconfig(self, item, **kwargs):
        for it in self.items:
            if it["id"] == item:
                it["opts"].update(kwargs)
                return

    def tag_bind(self, tag, event, callback):
        self.bindings[(tag, event)] = callback

    def bbox(self, item):
        for it in self.items:
            if it["id"] == item:
                text = str(it["opts"].get("text") or "")
                lines = max(1, len(text) // 38 + 1)
                return (0, 0, 100, lines * 14)
        return None

    def create_text(self, *args, **kwargs):
        return self._add("text", kwargs.get("tags"), kwargs)

    def create_rectangle(self, *args, **kwargs):
        return self._add("rect", kwargs.get("tags"), kwargs)

    def create_arc(self, *args, **kwargs):
        return self._add("arc", kwargs.get("tags"), kwargs)

    def create_line(self, *args, **kwargs):
        return self._add("line", kwargs.get("tags"), kwargs)

    def create_oval(self, *args, **kwargs):
        return self._add("oval", kwargs.get("tags"), kwargs)

    def create_image(self, *args, **kwargs):
        return self._add("image", kwargs.get("tags"), kwargs)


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


class ConfigTest(unittest.TestCase):
    def _load_with(self, payload):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                         encoding="utf-8") as f:
            json.dump(payload, f)
            path = f.name
        old = sw.CONFIG_FILE
        try:
            sw.CONFIG_FILE = path
            return sw.load_config()
        finally:
            sw.CONFIG_FILE = old
            os.unlink(path)

    def test_defaults(self):
        cfg = self._load_with({})
        self.assertEqual(cfg["theme"], "gece")
        self.assertEqual(cfg["density"], "normal")
        self.assertAlmostEqual(cfg["opacity"], 0.97)
        self.assertTrue(cfg["symbols"])

    def test_invalid_values(self):
        cfg = self._load_with({"theme": "yok", "opacity": 5,
                               "density": "x"})
        self.assertEqual(cfg["theme"], "gece")
        self.assertEqual(cfg["opacity"], 1.0)
        self.assertEqual(cfg["density"], "normal")

    def test_settings_defaults(self):
        cfg = self._load_with({})
        self.assertTrue(cfg["always_on_top"])
        self.assertTrue(cfg["close_to_tray"])
        self.assertFalse(cfg["pause_when_closed"])
        self.assertTrue(cfg["extended_hours"])
        self.assertEqual(cfg["refresh_open"], 15)
        self.assertEqual(cfg["refresh_closed"], 60)
        self.assertTrue(cfg["news_enabled"])
        self.assertEqual(cfg["news_side"], "right")

    def test_settings_invalid(self):
        cfg = self._load_with({
            "always_on_top": "belki",
            "close_to_tray": "hayır",
            "pause_when_closed": "evet",
            "refresh_open": "x",
            "refresh_closed": 9999,
            "news_enabled": "belki",
            "news_side": "üst",
        })
        self.assertTrue(cfg["always_on_top"])
        self.assertFalse(cfg["close_to_tray"])
        self.assertTrue(cfg["pause_when_closed"])
        self.assertEqual(cfg["refresh_open"], 15)
        self.assertEqual(cfg["refresh_closed"], 1440)
        self.assertTrue(cfg["news_enabled"])
        self.assertEqual(cfg["news_side"], "right")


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
        self.assertEqual(sw.clean_symbols([]), sw.DEFAULT_SYMBOLS)
        many = ["S%d" % i for i in range(40)]
        self.assertEqual(len(sw.clean_symbols(many)), sw.MAX_SYMBOLS)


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


class ConfigRobustnessTest(unittest.TestCase):
    """Bozuk config uygulamayı kilitlememeli; yazma atomik olmalı."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="swcfg-")
        self.old = sw.CONFIG_FILE
        sw.CONFIG_FILE = os.path.join(self.dir, "config.json")
        sw._CONFIG_FROM_BACKUP = False
        self._log_level = sw.log.level
        sw.log.setLevel(logging.CRITICAL)

    def tearDown(self):
        sw.log.setLevel(self._log_level)
        sw.CONFIG_FILE = self.old
        sw._CONFIG_FROM_BACKUP = False
        for name in os.listdir(self.dir):
            os.unlink(os.path.join(self.dir, name))
        os.rmdir(self.dir)

    def _write(self, payload, path=None, raw=None):
        path = path or sw.CONFIG_FILE
        with open(path, "w", encoding="utf-8") as f:
            if raw is not None:
                f.write(raw)
            else:
                json.dump(payload, f)

    def test_payload_fuzz_never_raises(self):
        payloads = [
            [], None, 5, "metin", {"theme": []}, {"theme": {}},
            {"x": "abc", "y": "abc"}, {"x": [], "y": {}},
            {"symbols": [1, None, "aapl", "", "AAPL"]},
            {"positions": {"A": {"qty": "5"}}},
            {"positions": {"A": [1]}}, {"positions": []},
            {"opacity": []}, {"density": []}, {"refresh_open": []},
            {"extended_hours": []},
        ]
        for payload in payloads:
            self._write(payload)
            cfg = sw.load_config()
            self.assertIsInstance(cfg, dict)
            self.assertIsInstance(cfg["symbols"], list)
            self.assertTrue(all(isinstance(x, str) for x in cfg["symbols"]))
            self.assertIsInstance(cfg["positions"], dict)
            self.assertIn(cfg["theme"], sw.PALETTES)
            self.assertIsNone(cfg["x"])

    def test_bom_and_truncated_file(self):
        self._write(None, raw="\ufeff" + json.dumps({"theme": "slate"}))
        self.assertEqual(sw.load_config()["theme"], "slate")
        self._write(None, raw='{"theme": "sl')
        self.assertEqual(sw.load_config()["theme"], "gece")

    def test_backup_recovery(self):
        self._write({"theme": "slate", "symbols": ["ONS"]},
                    path=sw.CONFIG_FILE + ".bak")
        self._write(None, raw="{ bozuk")
        cfg = sw.load_config()
        self.assertEqual(cfg["theme"], "slate")
        self.assertEqual(cfg["symbols"], ["ONS"])
        self.assertTrue(sw._CONFIG_FROM_BACKUP)

    def test_save_is_atomic_and_keeps_backup(self):
        self.assertTrue(sw.save_config({"theme": "gece"}))
        self.assertTrue(sw.save_config({"theme": "slate"}))
        with open(sw.CONFIG_FILE, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["theme"], "slate")
        with open(sw.CONFIG_FILE + ".bak", encoding="utf-8") as f:
            self.assertEqual(json.load(f)["theme"], "gece")

    def test_save_failure_keeps_old_file(self):
        self.assertTrue(sw.save_config({"theme": "gece"}))
        with mock.patch.object(sw.os, "replace", side_effect=OSError("disk")):
            self.assertFalse(sw.save_config({"theme": "slate"}))
        with open(sw.CONFIG_FILE, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["theme"], "gece")

    def test_save_does_not_clobber_backup_after_recovery(self):
        self._write({"theme": "slate"}, path=sw.CONFIG_FILE + ".bak")
        self._write(None, raw="{ bozuk")
        cfg = sw.load_config()
        self.assertTrue(sw._CONFIG_FROM_BACKUP)
        sw.save_config(cfg)
        with open(sw.CONFIG_FILE + ".bak", encoding="utf-8") as f:
            self.assertEqual(json.load(f)["theme"], "slate")


class _Resp:
    def __init__(self, payload=None, status=200, headers=None):
        self._payload = payload
        self.status_code = status
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise sw.requests.exceptions.HTTPError(
                "HTTP %s" % self.status_code, response=self)

    def json(self):
        return self._payload


def _chart_payload(closes, stamps, price=1.0, prev=1.0):
    return {"chart": {"result": [{
        "meta": {"regularMarketPrice": price, "chartPreviousClose": prev,
                 "currency": "USD", "shortName": "Test"},
        "timestamp": stamps,
        "indicators": {"quote": [{
            "close": closes, "open": list(closes),
            "high": list(closes), "low": list(closes),
            "volume": [1] * len(closes),
        }]},
    }]}}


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
        root = os.path.dirname(os.path.abspath(sw.__file__))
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


class SnapshotTest(unittest.TestCase):
    """Açılışta son fiyatlar gösterilebilmeli; bozuk dosya sorun çıkarmamalı."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="swsnap-")
        self.path = os.path.join(self.dir, "snapshot.json")
        self._patch = mock.patch.object(sw, "SNAPSHOT_FILE", self.path)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    @staticmethod
    def _quote(**over):
        info = {"price": "10.5", "prev_close": "10.0",
                "change_pct": "5.0", "change_abs": "0.5",
                "spark": [1, 2], "spark_times": [0, 60],
                "spark_volumes": [], "spark_ohlc": [], "name": "Test"}
        info.update(over)
        return info

    def test_roundtrip_filters_and_coerces(self):
        sw.save_snapshot({"AAPL": self._quote(), "MSFT": self._quote(),
                          "BAD": self._quote(price=None)})
        quotes, ts = sw.load_snapshot(["AAPL", "EXIT"])
        self.assertEqual(sorted(quotes), ["AAPL"])
        self.assertEqual(quotes["AAPL"]["price"], 10.5)
        self.assertEqual(quotes["AAPL"]["change_pct"], 5.0)
        self.assertEqual(quotes["AAPL"]["spark"], [1, 2])
        self.assertIsInstance(ts, float)
        self.assertGreater(ts, 0)

    def test_empty_snapshot_is_not_written(self):
        sw.save_snapshot({})
        self.assertFalse(os.path.exists(self.path))
        self.assertEqual(sw.load_snapshot(["AAPL"]), ({}, None))

    def test_corrupt_snapshot_is_ignored(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{ bozuk")
        self.assertEqual(sw.load_snapshot(["AAPL"]), ({}, None))
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"quotes": []}, f)
        self.assertEqual(sw.load_snapshot(["AAPL"]), ({}, None))

    def test_corrupt_fields_are_sanitized(self):
        sw.save_snapshot({"AAPL": {
            "price": 10, "prev_close": 9, "change_pct": 1,
            "spark": ["x", None, "11", 12],
            "spark_times": [1, "a"],
            "spark_ohlc": [[1, 2, 3, 4], [1, 2], "x",
                           [1, 2, None, 4], [9, 8, 7, 6]],
            "name": 5, "currency": None, "ext_session": "after"}})
        q = sw.load_snapshot(["AAPL"])[0]["AAPL"]
        self.assertEqual(q["spark"], [11.0, 12.0])
        self.assertEqual(q["spark_times"], [1.0])
        self.assertEqual(q["spark_ohlc"],
                         [(1.0, 2.0, 3.0, 4.0), (9.0, 8.0, 7.0, 6.0)])
        self.assertEqual(q["name"], "AAPL")
        self.assertEqual(q["currency"], "")
        self.assertIsNone(q["ext_session"])

    def test_event_lists_roundtrip(self):
        sw.save_snapshot({"AAPL": self._quote(
            dividends=[[1700000000, 0.25]], splits=[[1700000001, 4, 1]])})
        q = sw.load_snapshot(["AAPL"])[0]["AAPL"]
        self.assertEqual(q["dividends"], [(1700000000.0, 0.25)])
        self.assertEqual(q["splits"], [(1700000001.0, 4.0, 1.0)])

    def test_bar_timestamp_roundtrip(self):
        sw.save_snapshot({"AAPL": self._quote(bar_ts=1795208400)})
        q = sw.load_snapshot(["AAPL"])[0]["AAPL"]
        self.assertEqual(q["bar_ts"], 1795208400.0)

    def test_source_badge_roundtrip(self):
        sw.save_snapshot({"AAPL": self._quote(
            source="nasdaq", source_label="Nasdaq", delayed=True)})
        q = sw.load_snapshot(["AAPL"])[0]["AAPL"]
        self.assertEqual(q["source"], "nasdaq")
        self.assertEqual(q["source_label"], "Nasdaq")
        self.assertTrue(q["delayed"])

    def test_legacy_snapshot_defaults_to_yahoo(self):
        sw.save_snapshot({"AAPL": self._quote()})
        q = sw.load_snapshot(["AAPL"])[0]["AAPL"]
        self.assertEqual(q["source"], "yahoo")
        self.assertFalse(q["delayed"])

    def test_zero_prev_close_rejected(self):
        # Sıfıra bölme değişim yüzdesinde çökme demek
        sw.save_snapshot({"AAPL": self._quote(prev_close=0)})
        self.assertEqual(sw.load_snapshot(["AAPL"])[0], {})

    def test_missing_spark_lists_default_empty(self):
        sw.save_snapshot({"AAPL": {"price": 1, "prev_close": 1,
                                   "change_pct": 0,
                                   "spark": "bozuk"}})
        quotes, _ = sw.load_snapshot(["AAPL"])
        self.assertEqual(quotes["AAPL"]["spark"], [])
        self.assertEqual(quotes["AAPL"]["spark_times"], [])
        self.assertEqual(quotes["AAPL"]["change_abs"], 0.0)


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


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="swhist-")
        self.path = os.path.join(self.dir, "history.json")
        self._patch = mock.patch.object(sw, "HISTORY_FILE", self.path)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_record_and_series(self):
        entries = sw.record_history([], {"USD": {"value": 100, "cost": 80,
                                                 "day": 2}},
                                    datetime.date(2026, 11, 1))
        entries = sw.record_history(entries, {"USD": {"value": 110,
                                                       "cost": 80, "day": -1}},
                                    datetime.date(2026, 11, 2))
        entries = sw.record_history(entries, {"EUR": {"value": 50}},
                                    datetime.date(2026, 11, 3))
        self.assertEqual(len(entries), 3)
        series = sw.history_series(entries, "USD", 30)
        self.assertEqual([v for _d, v in series], [100.0, 110.0])
        self.assertAlmostEqual(sw.history_change(series), 10.0)
        self.assertIsNone(sw.history_change([("2026-11-01", 100)]))

    def test_same_day_same_totals_is_noop(self):
        first = sw.record_history([], {"USD": {"value": 100}},
                                  datetime.date(2026, 11, 1))
        second = sw.record_history(first, {"USD": {"value": 100}},
                                   datetime.date(2026, 11, 1))
        self.assertEqual(first, second)
        self.assertEqual(first[0]["ts"], second[0]["ts"])

    def test_clean_history_rejects_garbage(self):
        value = [{"date": "bozuk", "totals": {"USD": {"value": 1}}},
                 {"date": "2026-11-01", "totals": []},
                 {"date": "2026-11-02", "totals": {"USD": {"value": "x"}}},
                 {"date": "2026-11-03",
                  "totals": {"USD": {"value": "12.5", "cost": "1"}}}]
        out = sw.clean_history(value)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["totals"]["USD"]["value"], 12.5)
        self.assertEqual(sw.clean_history("nope"), [])

    def test_save_and_load(self):
        entries = sw.record_history([], {"USD": {"value": 100}},
                                    datetime.date(2026, 11, 1))
        self.assertTrue(sw.save_history(entries))
        self.assertEqual(sw.load_history(), entries)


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


class ConfigExtraTest(unittest.TestCase):
    def test_new_settings_are_sanitized(self):
        with tempfile.TemporaryDirectory(prefix="swcfg2-") as d:
            old = sw.CONFIG_FILE
            sw.CONFIG_FILE = os.path.join(d, "config.json")
            sw._CONFIG_FROM_BACKUP = False
            try:
                with open(sw.CONFIG_FILE, "w", encoding="utf-8") as f:
                    json.dump({
                        "symbols": ["AAPL", "GARAN.IS"],
                        "quiet_enabled": "evet",
                        "quiet_start": 99,
                        "quiet_end": -3,
                        "focus_mode": "belki",
                        "focus_symbol": "yok",
                        "symbol_groups": {"AAPL": "  Teknoloji ",
                                          "BAD": "x", "GARAN.IS": 5},
                        "group_filter": 7,
                        "language": "de",
                        "hide_portfolio_amount": "evet",
                    }, f)
                cfg = sw.load_config()
                self.assertTrue(cfg["quiet_enabled"])
                self.assertEqual(cfg["quiet_start"], 23)
                self.assertEqual(cfg["quiet_end"], 0)
                self.assertFalse(cfg["focus_mode"])
                self.assertEqual(cfg["focus_symbol"], "")
                self.assertEqual(cfg["symbol_groups"],
                                 {"AAPL": "Teknoloji"})
                self.assertEqual(cfg["group_filter"], "")
                self.assertEqual(cfg["language"], "tr")
                self.assertTrue(cfg["hide_portfolio_amount"])
            finally:
                sw.CONFIG_FILE = old
                sw._CONFIG_FROM_BACKUP = False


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
        panel.bench = {"1A": {"closes": [100.0, 110.0, 105.0]}}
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
        self.assertEqual((panel.WIDTH, panel.HEIGHT), (300, 398))
        self.assertEqual(panel.news_side, "left")
        panel.app.cfg.update({"news_enabled": True, "news_side": "left"})
        panel.apply_news_prefs()
        self.assertTrue(panel.has_news)
        self.assertEqual((panel.WIDTH, panel.HEIGHT), (640, 420))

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


if __name__ == "__main__":
    unittest.main()
