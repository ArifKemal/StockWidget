"""HTTP oturum havuzu, Yahoo crumb/çerez eşitleme, seri önbelleği ve SEC Röntgen performans testleri.

Tüm testler sahte HTTP yanıtları kullanır (ağa çıkmaz) ve izole SW_DATA_DIR altında çalışır.
"""

from __future__ import annotations

import gc
import json
import os
import shutil
import tempfile
import threading
import time
import tkinter as tk
import unittest
from typing import Any
from unittest import mock

import market_data
import net
import requests
import sec_xray
import sec_xray_ui
import stock_widget as sw
import ui_kit
from tests._helpers import _Resp, _chart_payload


class _FakeTextResp:
    def __init__(
        self,
        *,
        status_code: int = 200,
        text: str = "",
        payload: Any = None,
        cookies: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.text = text
        self._payload = payload
        self.cookies = cookies or {}
        self.headers: dict[str, str] = {}

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"HTTP {self.status_code}", response=self)

    def json(self) -> Any:
        return self._payload


class NetSessionPoolTest(unittest.TestCase):
    def setUp(self) -> None:
        net.close_session_pool()

    def tearDown(self) -> None:
        net.close_session_pool()

    def test_main_thread_uses_module_http_session(self) -> None:
        with mock.patch.object(sw._HTTP, "get", return_value=_Resp({"ok": 1})) as m_get:
            resp = net._http_get("https://query1.finance.yahoo.com/test", timeout=5)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(m_get.call_count, 1)

    def test_eight_concurrent_non_main_threads_reuse_at_most_four_sessions(self) -> None:
        created: list[Any] = []
        used_ids: list[int] = []
        lock = threading.Lock()
        barrier = threading.Barrier(8)

        class _FakePooledSession:
            def __init__(self) -> None:
                self.headers: dict[str, str] = {}
                self.cookies = requests.cookies.RequestsCookieJar()
                self.closed = False

            def get(self, url: str, **_kw: Any) -> _FakeTextResp:
                with lock:
                    used_ids.append(id(self))
                time.sleep(0.03)
                return _FakeTextResp(status_code=200, payload={"url": url})

            def close(self) -> None:
                self.closed = True

        def _factory() -> _FakePooledSession:
            s = _FakePooledSession()
            with lock:
                created.append(s)
            return s

        errors: list[BaseException] = []

        def _worker(i: int) -> None:
            try:
                barrier.wait(timeout=5.0)
                resp = net._http_get(f"https://example.com/item/{i}", timeout=5)
                self.assertEqual(resp.status_code, 200)
            except BaseException as exc:
                with lock:
                    errors.append(exc)

        with mock.patch.object(net, "_make_session", side_effect=_factory):
            threads = [threading.Thread(target=_worker, args=(i,)) for i in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=10.0)

        self.assertEqual(errors, [])
        self.assertEqual(len(used_ids), 8)
        self.assertGreaterEqual(len(created), 1)
        self.assertLessEqual(len(created), 4)
        self.assertLessEqual(len(set(used_ids)), 4)

    def test_pool_returns_session_after_exception(self) -> None:
        class _FailSession:
            def __init__(self) -> None:
                self.headers: dict[str, str] = {}
                self.closed = False

            def get(self, _url: str, **_kw: Any) -> Any:
                raise requests.exceptions.Timeout("boom")

            def close(self) -> None:
                self.closed = True

        created = 0

        def _factory() -> _FailSession:
            nonlocal created
            created += 1
            return _FailSession()

        def _run_one() -> None:
            with self.assertRaises(requests.exceptions.Timeout):
                net._http_get("https://example.com/fail", timeout=1)

        with mock.patch.object(net, "_make_session", side_effect=_factory):
            for _ in range(6):
                th = threading.Thread(target=_run_one)
                th.start()
                th.join(timeout=5.0)

        # Her seferinde tek sıcak oturum iade edilip yeniden kullanılmalı
        self.assertEqual(created, 1)


class YahooCrumbAndSeriesPerfTest(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.mkdtemp(prefix="sw-net-perf-")
        self._series_path = os.path.join(self._dir, "series-cache.json")
        self._patch_series = mock.patch.object(sw, "SERIES_CACHE_FILE", self._series_path)
        self._patch_series.start()
        sw._SERIES_CACHE.clear()
        sw._SERIES_DISK_LOADED = False
        market_data._SERIES_DISK_LOADED = False
        market_data._SERIES_INFLIGHT.clear()
        sw._FUNDAMENTALS_CACHE.clear()
        sw._FUNDAMENTALS_FAIL_CACHE.clear()
        market_data._YAHOO_CRUMB.update(
            {"value": "", "ts": 0.0, "cookies": {}, "cookie_meta": {}}
        )
        net.close_session_pool()

    def tearDown(self) -> None:
        self._patch_series.stop()
        sw._SERIES_CACHE.clear()
        sw._SERIES_DISK_LOADED = False
        market_data._SERIES_DISK_LOADED = False
        market_data._SERIES_INFLIGHT.clear()
        sw._FUNDAMENTALS_CACHE.clear()
        sw._FUNDAMENTALS_FAIL_CACHE.clear()
        market_data._YAHOO_CRUMB.update(
            {"value": "", "ts": 0.0, "cookies": {}, "cookie_meta": {}}
        )
        net.close_session_pool()
        shutil.rmtree(self._dir, ignore_errors=True)

    def test_second_thread_fetch_fundamentals_reuses_crumb_and_cookies_on_attempt_zero(self) -> None:
        stats = {"fc": 0, "crumb": 0, "summary_AAPL": 0, "summary_MSFT": 0, "status_401": 0}
        stats_lock = threading.Lock()

        def _summary_payload(sym: str) -> dict[str, Any]:
            return {
                "quoteSummary": {
                    "result": [
                        {
                            "price": {"symbol": sym, "currency": "USD"},
                            "summaryDetail": {"trailingPE": {"raw": 22.5}, "marketCap": {"raw": 2e12}},
                            "assetProfile": {"sector": "Technology", "industry": "Software"},
                        }
                    ]
                }
            }

        class _YahooFakeSession:
            def __init__(self) -> None:
                self.headers: dict[str, str] = {}
                self.cookies = requests.cookies.RequestsCookieJar()

            def get(self, url: str, **_kw: Any) -> _FakeTextResp:
                if "fc.yahoo.com" in url:
                    with stats_lock:
                        stats["fc"] += 1
                    self.cookies.set("A3", "cookie-token-1", domain=".yahoo.com", path="/")
                    return _FakeTextResp(status_code=404, cookies={"A3": "cookie-token-1"})
                if "test/getcrumb" in url:
                    with stats_lock:
                        stats["crumb"] += 1
                    if self.cookies.get("A3") != "cookie-token-1":
                        return _FakeTextResp(status_code=401)
                    return _FakeTextResp(status_code=200, text="crumb-xyz")
                if "quoteSummary" in url:
                    sym = "AAPL" if "/AAPL?" in url else "MSFT"
                    with stats_lock:
                        stats[f"summary_{sym}"] += 1
                    if self.cookies.get("A3") != "cookie-token-1" or "crumb=crumb-xyz" not in url:
                        with stats_lock:
                            stats["status_401"] += 1
                        return _FakeTextResp(status_code=401)
                    return _FakeTextResp(status_code=200, payload=_summary_payload(sym))
                raise AssertionError(f"Unexpected URL: {url}")

            def close(self) -> None:
                pass

        results: dict[str, Any] = {}
        errors: list[BaseException] = []

        def _run(sym: str) -> None:
            try:
                results[sym] = sw.fetch_fundamentals(sym)
            except BaseException as exc:
                errors.append(exc)

        with mock.patch.object(net, "_make_session", side_effect=_YahooFakeSession):
            t1 = threading.Thread(target=_run, args=("AAPL",))
            t1.start()
            t1.join(timeout=5.0)

            # Havuzu boşaltarak 2. thread'in kesinlikle yepyeni boş bir Session almasını zorla
            net.close_session_pool()

            t2 = threading.Thread(target=_run, args=("MSFT",))
            t2.start()
            t2.join(timeout=5.0)

        self.assertEqual(errors, [])
        self.assertEqual(results["AAPL"]["sector"], "Technology")
        self.assertEqual(results["MSFT"]["sector"], "Technology")
        self.assertEqual(stats["fc"], 1)
        self.assertEqual(stats["crumb"], 1)
        self.assertEqual(stats["summary_AAPL"], 1)
        self.assertEqual(stats["summary_MSFT"], 1)
        self.assertEqual(stats["status_401"], 0)
        self.assertEqual(market_data._YAHOO_CRUMB["cookies"].get("A3"), "cookie-token-1")

    def test_concurrent_fetch_series_single_flight_and_lru(self) -> None:
        stamps = [1700000000, 1700000060, 1700000120]
        payload = _chart_payload([10.0, 11.0, 12.0], stamps, 12.0, 10.0)
        barrier = threading.Barrier(6)
        call_count = 0
        call_lock = threading.Lock()

        def _slow_get(_url: str, **_kw: Any) -> _Resp:
            nonlocal call_count
            with call_lock:
                call_count += 1
            time.sleep(0.04)
            return _Resp(payload)

        results: list[Any] = []
        errors: list[BaseException] = []

        def _worker() -> None:
            try:
                barrier.wait(timeout=5.0)
                data = sw.fetch_series("NVDA", "1Y")
                with call_lock:
                    results.append(data)
            except BaseException as exc:
                with call_lock:
                    errors.append(exc)

        with mock.patch.object(sw, "_http_get", side_effect=_slow_get):
            threads = [threading.Thread(target=_worker) for _ in range(6)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=10.0)

        self.assertEqual(errors, [])
        self.assertEqual(len(results), 6)
        self.assertEqual(call_count, 1)
        for item in results:
            self.assertEqual(item["closes"], [10.0, 11.0, 12.0])

        # LRU: sıcak anahtar SERIES_CACHE_MAX aşıldığında korunmalı, en soğuk çıkmalı
        sw._SERIES_CACHE.clear()
        with (
            mock.patch.object(market_data, "SERIES_CACHE_MAX", 3),
            mock.patch.object(sw, "_http_get", return_value=_Resp(payload)),
        ):
            sw.fetch_series("S0", "1A")
            sw.fetch_series("S1", "1A")
            sw.fetch_series("S2", "1A")
            # S0'a isabet -> S0 en sona taşınır, S1 en eski olur
            sw.fetch_series("S0", "1A")
            sw.fetch_series("S3", "1A")

        self.assertEqual(len(sw._SERIES_CACHE), 3)
        self.assertIn(("S0", "1A"), sw._SERIES_CACHE)
        self.assertNotIn(("S1", "1A"), sw._SERIES_CACHE)
        self.assertIn(("S2", "1A"), sw._SERIES_CACHE)
        self.assertIn(("S3", "1A"), sw._SERIES_CACHE)

    def test_fundamentals_cache_lru_retains_hot_key(self) -> None:
        def _resp_for(url: str, **_kw: Any) -> _FakeTextResp:
            sym = url.split("/quoteSummary/")[1].split("?")[0]
            return _FakeTextResp(
                status_code=200,
                payload={
                    "quoteSummary": {
                        "result": [
                            {
                                "price": {"symbol": sym, "currency": "USD"},
                                "summaryDetail": {"trailingPE": {"raw": 15.0}},
                            }
                        ]
                    }
                },
            )

        with (
            mock.patch.object(market_data, "FUNDAMENTALS_CACHE_MAX", 3),
            mock.patch.object(sw, "yahoo_crumb", return_value="c1"),
            mock.patch.object(sw, "_http_get", side_effect=_resp_for),
        ):
            sw.fetch_fundamentals("F0")
            sw.fetch_fundamentals("F1")
            sw.fetch_fundamentals("F2")
            # F0 sıcak kalmalı
            sw.fetch_fundamentals("F0")
            sw.fetch_fundamentals("F3")

        self.assertEqual(len(sw._FUNDAMENTALS_CACHE), 3)
        self.assertIn("F0", sw._FUNDAMENTALS_CACHE)
        self.assertNotIn("F1", sw._FUNDAMENTALS_CACHE)
        self.assertIn("F2", sw._FUNDAMENTALS_CACHE)
        self.assertIn("F3", sw._FUNDAMENTALS_CACHE)


class SecXrayPerfAndUiTest(unittest.TestCase):
    def setUp(self) -> None:
        self._old_data_dir = os.environ.get("SW_DATA_DIR")
        self._dir = tempfile.mkdtemp(prefix="sw-sec-perf-")
        os.environ["SW_DATA_DIR"] = self._dir
        self._reset_sec_ram()
        sec_xray.close_sec_session()

    def tearDown(self) -> None:
        self._reset_sec_ram()
        sec_xray.close_sec_session()
        if self._old_data_dir is None:
            os.environ.pop("SW_DATA_DIR", None)
        else:
            os.environ["SW_DATA_DIR"] = self._old_data_dir
        shutil.rmtree(self._dir, ignore_errors=True)

    @staticmethod
    def _reset_sec_ram() -> None:
        sec_xray._TICKER_MAP.clear()
        sec_xray._TICKER_TS = 0.0
        sec_xray._XRAY_CACHE.clear()
        sec_xray._XRAY_FAIL_CACHE.clear()
        sec_xray._XRAY_INFLIGHT.clear()
        sec_xray._XRAY_DISK_LOADED = False
        sec_xray._XRAY_DISK_DIR = None
        sec_xray._TICKERS_DISK_LOADED = False
        sec_xray._TICKERS_DISK_DIR = None

    @staticmethod
    def _fake_sec_responses(sym: str = "ONDS", name: str = "Ondas Inc.", cik: int = 1646188) -> list[_FakeTextResp]:
        return [
            _FakeTextResp(payload={"0": {"cik_str": cik, "ticker": sym, "title": name}}),
            _FakeTextResp(payload={"facts": {"us-gaap": {}}}),
            _FakeTextResp(payload={"name": name, "filings": {"recent": {"form": [], "filingDate": []}}}),
        ]

    def test_sec_xray_disk_roundtrip_and_zero_http_on_warm_restart(self) -> None:
        fake_session = mock.Mock()
        fake_session.get.side_effect = self._fake_sec_responses()
        res1 = sec_xray.fetch_sec_xray("ONDS", session=fake_session)
        self.assertEqual(res1["status"], "ok")
        self.assertEqual(res1["company_name"], "Ondas Inc.")
        self.assertEqual(fake_session.get.call_count, 3)

        xray_file = os.path.join(self._dir, sec_xray.XRAY_CACHE_FILENAME)
        tickers_file = os.path.join(self._dir, sec_xray.TICKERS_CACHE_FILENAME)
        self.assertTrue(os.path.exists(xray_file))
        self.assertTrue(os.path.exists(tickers_file))

        # Soğuk yeniden başlatma simülasyonu: RAM tamamen boşalır, disk sıcak
        self._reset_sec_ram()
        fail_session = mock.Mock()
        fail_session.get.side_effect = AssertionError("sıcak disk varken ağa çıkılmamalı")
        res2 = sec_xray.fetch_sec_xray("ONDS", session=fail_session)
        self.assertEqual(res2["status"], "ok")
        self.assertEqual(res2["company_name"], "Ondas Inc.")
        self.assertEqual(fail_session.get.call_count, 0)

        # Yalnızca xray cache silinirse tickers cache diskten gelir -> sadece 2 HTTP isteği
        os.remove(xray_file)
        self._reset_sec_ram()
        partial_session = mock.Mock()
        partial_session.get.side_effect = [
            _FakeTextResp(payload={"facts": {"us-gaap": {}}}),
            _FakeTextResp(payload={"name": "Ondas Inc.", "filings": {"recent": {"form": [], "filingDate": []}}}),
        ]
        res3 = sec_xray.fetch_sec_xray("ONDS", session=partial_session)
        self.assertEqual(res3["status"], "ok")
        self.assertEqual(partial_session.get.call_count, 2)

    def test_sec_xray_disk_ttl_expiry_reloads(self) -> None:
        expired_ts = time.time() - sec_xray.XRAY_TTL - 120.0
        with open(os.path.join(self._dir, sec_xray.XRAY_CACHE_FILENAME), "w", encoding="utf-8") as f:
            json.dump(
                {"entries": {"ONDS": {"ts": expired_ts, "data": {"status": "ok", "symbol": "ONDS", "company_name": "Old Corp"}}}},
                f,
            )
        with open(os.path.join(self._dir, sec_xray.TICKERS_CACHE_FILENAME), "w", encoding="utf-8") as f:
            json.dump({"ts": expired_ts, "map": {"ONDS": ["0001646188", "Old Corp"]}}, f)

        fake_session = mock.Mock()
        fake_session.get.side_effect = self._fake_sec_responses(name="Fresh Ondas Inc.")
        res = sec_xray.fetch_sec_xray("ONDS", session=fake_session)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["company_name"], "Fresh Ondas Inc.")
        self.assertEqual(fake_session.get.call_count, 3)

    def test_sec_xray_single_flight_dedup_and_lru(self) -> None:
        barrier = threading.Barrier(5)
        call_lock = threading.Lock()
        urls_called: list[str] = []

        class _SlowSecSession:
            def get(self, url: str, **_kw: Any) -> _FakeTextResp:
                with call_lock:
                    urls_called.append(url)
                time.sleep(0.03)
                if "company_tickers.json" in url:
                    return _FakeTextResp(
                        payload={
                            "0": {"cik_str": 1646188, "ticker": "ONDS", "title": "Ondas Inc."},
                            "1": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
                            "2": {"cik_str": 789019, "ticker": "MSFT", "title": "Microsoft Corp."},
                            "3": {"cik_str": 1045810, "ticker": "NVDA", "title": "NVIDIA Corp."},
                        }
                    )
                if "companyfacts" in url:
                    return _FakeTextResp(payload={"facts": {"us-gaap": {}}})
                return _FakeTextResp(payload={"name": "Co", "filings": {"recent": {"form": [], "filingDate": []}}})

        sess = _SlowSecSession()
        out_list: list[dict[str, Any]] = []
        errors: list[BaseException] = []

        def _worker() -> None:
            try:
                barrier.wait(timeout=5.0)
                res = sec_xray.fetch_sec_xray("ONDS", session=sess)
                with call_lock:
                    out_list.append(res)
            except BaseException as exc:
                with call_lock:
                    errors.append(exc)

        threads = [threading.Thread(target=_worker) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10.0)

        self.assertEqual(errors, [])
        self.assertEqual(len(out_list), 5)
        self.assertTrue(all(r["status"] == "ok" for r in out_list))
        # 5 eşzamanlı çağrı yalnızca 3 HTTP isteği üretmeli (tickers + facts + submissions)
        self.assertEqual(len(urls_called), 3)

        # LRU testi: XRAY_CACHE_MAX=3 iken sıcak ONDS korunur, en soğuk AAPL çıkar
        with mock.patch.object(sec_xray, "XRAY_CACHE_MAX", 3):
            sec_xray.fetch_sec_xray("AAPL", session=sess)
            sec_xray.fetch_sec_xray("MSFT", session=sess)
            # ONDS'a tekrar eriş -> sıcak olur, AAPL en eski kalır
            sec_xray.fetch_sec_xray("ONDS", session=sess)
            sec_xray.fetch_sec_xray("NVDA", session=sess)

        self.assertEqual(len(sec_xray._XRAY_CACHE), 3)
        self.assertIn("ONDS", sec_xray._XRAY_CACHE)
        self.assertNotIn("AAPL", sec_xray._XRAY_CACHE)
        self.assertIn("MSFT", sec_xray._XRAY_CACHE)
        self.assertIn("NVDA", sec_xray._XRAY_CACHE)

    def test_sec_xray_reuses_shared_session_when_session_is_none(self) -> None:
        created: list[Any] = []

        class _SharedMockSession:
            def __init__(self) -> None:
                self.closed = False
                self.calls = 0

            def get(self, url: str, **_kw: Any) -> _FakeTextResp:
                self.calls += 1
                if "company_tickers.json" in url:
                    return _FakeTextResp(
                        payload={
                            "0": {"cik_str": 1646188, "ticker": "ONDS", "title": "Ondas Inc."},
                            "1": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
                        }
                    )
                if "companyfacts" in url:
                    return _FakeTextResp(payload={"facts": {"us-gaap": {}}})
                return _FakeTextResp(payload={"name": "Co", "filings": {"recent": {"form": [], "filingDate": []}}})

            def close(self) -> None:
                self.closed = True

        def _make() -> _SharedMockSession:
            s = _SharedMockSession()
            created.append(s)
            return s

        with mock.patch.object(sec_xray.requests, "Session", side_effect=_make):
            r1 = sec_xray.fetch_sec_xray("ONDS")
            r2 = sec_xray.fetch_sec_xray("AAPL")

        self.assertEqual(r1["status"], "ok")
        self.assertEqual(r2["status"], "ok")
        self.assertEqual(len(created), 1)
        self.assertFalse(created[0].closed)
        self.assertEqual(created[0].calls, 5)  # 1 tickers + 2 ONDS + 2 AAPL

    def test_sec_xray_ui_req_gen_drops_stale_response_and_handles_destroy(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            class _StubApp:
                def __init__(self, r: tk.Tk) -> None:
                    self.root = r
                    self.mono = "Consolas"
                    self.f_foot = ("Segoe UI", 8)
                    self.last = {"ONDS": {"instrument_type": "EQUITY"}}
                    self._xray_dialog = None
                    self._xray_symbol = None

                @staticmethod
                def s(v: int) -> int:
                    return v

            app = _StubApp(root)
            ev1_started = threading.Event()
            ev1_release = threading.Event()
            ev2_done = threading.Event()
            ev3_release = threading.Event()
            call_num = 0
            call_lock = threading.Lock()

            stale_payload = {
                "status": "ok",
                "symbol": "ONDS",
                "company_name": "STALE OLD CORP",
                "cash": 10_000_000.0,
                "debt": 5_000_000.0,
                "cash_date": "2025-09-30",
                "runway_months": 3.0,
                "cash_positive": False,
                "dilution_1y_pct": 50.0,
                "edgar_url": "https://www.sec.gov/edgar/browse/?CIK=0001646188",
            }
            fresh_payload = {
                "status": "ok",
                "symbol": "ONDS",
                "company_name": "FRESH NEW CORP",
                "cash": 500_000_000.0,
                "debt": 1_000_000.0,
                "cash_date": "2026-09-30",
                "runway_months": 48.0,
                "cash_positive": False,
                "dilution_1y_pct": 1.5,
                "edgar_url": "https://www.sec.gov/edgar/browse/?CIK=0001646188",
            }

            def _fake_fetch(_sym: str, **_kw: Any) -> dict[str, Any]:
                nonlocal call_num
                with call_lock:
                    call_num += 1
                    idx = call_num
                if idx == 1:
                    ev1_started.set()
                    ev1_release.wait(timeout=5.0)
                    return stale_payload
                if idx == 2:
                    ev2_done.set()
                    return fresh_payload
                ev3_release.wait(timeout=5.0)
                return stale_payload

            with mock.patch("sec_xray.fetch_sec_xray", side_effect=_fake_fetch):
                dlg = sec_xray_ui.open_sec_xray_panel(app, "ONDS", parent=root)
                self.assertTrue(ev1_started.wait(timeout=3.0))
                self.assertEqual(dlg._xray_state["req_gen"], 1)  # type: ignore[attr-defined]

                # Hızlı yenileme tıklaması -> gen 2
                dlg._xray_start_fetch(force=True)  # type: ignore[attr-defined]
                self.assertEqual(dlg._xray_state["req_gen"], 2)  # type: ignore[attr-defined]
                self.assertTrue(ev2_done.wait(timeout=3.0))

                # Gen 2 kuyruktan işlenene kadar pompala
                deadline = time.monotonic() + 2.0
                while time.monotonic() < deadline:
                    root.update()
                    if "48.0 ay" in dlg._xray_rows["runway"].cget("text"):  # type: ignore[attr-defined]
                        break
                    time.sleep(0.01)

                self.assertIn("48.0 ay", dlg._xray_rows["runway"].cget("text"))  # type: ignore[attr-defined]
                self.assertIn("FRESH NEW CORP", dlg._xray_rows["status"].cget("text"))  # type: ignore[attr-defined]

                # Şimdi eski gen 1 yanıtı gecikmeli gelsin -> req_gen koruyucusu yok saymalı
                ev1_release.set()
                time.sleep(0.05)
                dlg._xray_poll()  # type: ignore[attr-defined]
                root.update()

                self.assertIn("48.0 ay", dlg._xray_rows["runway"].cget("text"))  # type: ignore[attr-defined]
                self.assertIn("FRESH NEW CORP", dlg._xray_rows["status"].cget("text"))  # type: ignore[attr-defined]

                # Kapanan pencereye gelen geç yanıt TclError üretmemeli
                dlg._xray_start_fetch(force=True)  # type: ignore[attr-defined]
                dlg.destroy()
                root.update()
                ev3_release.set()
                time.sleep(0.05)
                root.update()
        finally:
            ui_kit.cancel_after_events(root)
            ui_kit.release_tk_variables(root)
            try:
                root.destroy()
            except tk.TclError:
                pass
            gc.collect()


if __name__ == "__main__":
    unittest.main()
