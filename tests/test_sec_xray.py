"""SEC EDGAR '5 Saniyelik Röntgen' motoru (src/sec_xray.py) birim testleri (ağa çıkmaz)."""

from __future__ import annotations

import datetime
import unittest
from unittest import mock

import sec_xray


class _FakeResp:
    def __init__(self, payload, status_code: int = 200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise sec_xray.requests.exceptions.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


class SecXrayTest(unittest.TestCase):
    def setUp(self):
        sec_xray._TICKER_MAP.clear()
        sec_xray._TICKER_TS = 0.0
        sec_xray._XRAY_CACHE.clear()
        sec_xray._XRAY_FAIL_CACHE.clear()

    def test_symbol_eligibility(self):
        self.assertTrue(sec_xray.is_sec_eligible_symbol("ONDS"))
        self.assertTrue(sec_xray.is_sec_eligible_symbol("BRK.B"))
        self.assertFalse(sec_xray.is_sec_eligible_symbol("THYAO.IS"))
        self.assertFalse(sec_xray.is_sec_eligible_symbol("BTC-USD"))
        self.assertFalse(sec_xray.is_sec_eligible_symbol("^VIX"))
        self.assertFalse(sec_xray.is_sec_eligible_symbol("USDTRY=X"))

    def test_parse_company_facts_burn_runway_and_dilution(self):
        facts = {
            "facts": {
                "us-gaap": {
                    "CashAndCashEquivalentsAtCarryingValue": {
                        "units": {"USD": [{"end": "2026-09-30", "filed": "2026-11-12", "val": 200_000_000}]}
                    },
                    "ShortTermInvestments": {
                        "units": {"USD": [{"end": "2026-09-30", "filed": "2026-11-12", "val": 100_000_000}]}
                    },
                    "LongTermDebtNoncurrent": {
                        "units": {"USD": [{"end": "2026-09-30", "filed": "2026-11-12", "val": 50_000_000}]}
                    },
                    # 9 aylık YTD (-90M => -10M/ay => 300M / 10M = ~30 ay runway)
                    "NetCashProvidedByUsedInOperatingActivities": {
                        "units": {
                            "USD": [
                                {
                                    "start": "2026-01-01",
                                    "end": "2026-09-30",
                                    "filed": "2026-11-12",
                                    "val": -90_000_000,
                                }
                            ]
                        }
                    },
                    "CommonStockSharesOutstanding": {
                        "units": {
                            "shares": [
                                {"end": "2025-09-30", "filed": "2025-11-10", "val": 100_000_000},
                                {"end": "2026-09-30", "filed": "2026-11-12", "val": 125_000_000},
                            ]
                        }
                    },
                }
            }
        }
        out = sec_xray.parse_company_facts(facts)
        self.assertEqual(out["cash"], 300_000_000.0)
        self.assertEqual(out["debt"], 50_000_000.0)
        self.assertFalse(out["cash_positive"])
        self.assertAlmostEqual(out["runway_months"], 29.8, delta=0.6)
        self.assertAlmostEqual(out["dilution_1y_pct"], 25.0, places=2)

    def test_parse_submissions_flags_and_counts(self):
        subs = {
            "name": "Example Corp.",
            "filings": {
                "recent": {
                    "form": ["424B5", "8-K", "4", "4", "144", "10-Q"],
                    "filingDate": [
                        "2026-12-10",
                        "2026-12-05",
                        "2026-11-20",
                        "2026-11-19",
                        "2026-11-18",
                        "2026-11-12",
                    ],
                    "accessionNumber": [
                        "0001-26-000001",
                        "0001-26-000002",
                        "0001-26-000003",
                        "0001-26-000004",
                        "0001-26-000005",
                        "0001-26-000006",
                    ],
                    "primaryDocument": ["a.htm", "b.htm", "c.xml", "d.xml", "e.xml", "f.htm"],
                }
            },
        }
        out = sec_xray.parse_submissions(subs, "0001646188", today=datetime.date(2026, 12, 19))
        self.assertEqual(out["dilution_count_180d"], 1)
        self.assertEqual(out["form4_90d"], 2)
        self.assertEqual(out["rule144_90d"], 1)
        self.assertTrue(out["recent_filings"][0]["url"].startswith("https://www.sec.gov/Archives/edgar/data/1646188/"))

    def test_fetch_sec_xray_unsupported_and_cached(self):
        res_tr = sec_xray.fetch_sec_xray("THYAO.IS")
        self.assertEqual(res_tr["status"], "unsupported")

        fake_session = mock.Mock()
        fake_session.get.side_effect = [
            _FakeResp({"0": {"cik_str": 1646188, "ticker": "ONDS", "title": "Ondas Inc."}}),
            _FakeResp({"facts": {"us-gaap": {}}}),
            _FakeResp({"name": "Ondas Inc.", "filings": {"recent": {"form": [], "filingDate": []}}}),
        ]
        res1 = sec_xray.fetch_sec_xray("ONDS", session=fake_session)
        self.assertEqual(res1["status"], "ok")
        self.assertEqual(res1["company_name"], "Ondas Inc.")
        # İkinci çağrı önbellekten gelir (ek HTTP isteği yok)
        res2 = sec_xray.fetch_sec_xray("ONDS", session=fake_session)
        self.assertEqual(res2["status"], "ok")
        self.assertEqual(fake_session.get.call_count, 3)


if __name__ == "__main__":
    unittest.main()
