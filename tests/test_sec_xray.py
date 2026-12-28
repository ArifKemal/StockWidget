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

    def test_4q_cash_and_shares_history_with_sti_alignment(self):
        facts = {
            "facts": {
                "us-gaap": {
                    "CashAndCashEquivalentsAtCarryingValue": {
                        "units": {
                            "USD": [
                                {"end": "2025-12-31", "filed": "2026-03-01", "val": 10_000_000},
                                {"end": "2026-03-31", "filed": "2026-05-10", "val": 12_000_000},
                                {"end": "2026-06-30", "filed": "2026-08-10", "val": 15_000_000},
                                {"end": "2026-09-30", "filed": "2026-11-10", "val": 20_000_000},
                                {"end": "2026-12-31", "filed": "2027-02-20", "val": 25_000_000},
                            ]
                        }
                    },
                    "ShortTermInvestments": {
                        "units": {
                            "USD": [
                                {"end": "2026-09-30", "filed": "2026-11-10", "val": 5_000_000},
                                {"end": "2026-12-31", "filed": "2027-02-20", "val": 10_000_000},
                            ]
                        }
                    },
                    "CommonStockSharesOutstanding": {
                        "units": {
                            "shares": [
                                {"end": "2026-03-31", "filed": "2026-05-10", "val": 50_000_000},
                                {"end": "2026-04-05", "filed": "2026-05-10", "val": 50_500_000},
                                {"end": "2026-06-30", "filed": "2026-08-10", "val": 60_000_000},
                                {"end": "2026-09-30", "filed": "2026-11-10", "val": 75_000_000},
                                {"end": "2026-12-31", "filed": "2027-02-20", "val": 90_000_000},
                            ]
                        }
                    },
                }
            }
        }
        out = sec_xray.parse_company_facts(facts)
        self.assertEqual(len(out["cash_history"]), 4)
        self.assertEqual(
            [p["value"] for p in out["cash_history"]],
            [12_000_000.0, 15_000_000.0, 25_000_000.0, 35_000_000.0],
        )
        # 2026-03-31 ve 2026-04-05 arası <45 gün olduğu için tek dönem sayılır
        self.assertEqual(len(out["shares_history"]), 4)
        self.assertEqual(
            [p["value"] for p in out["shares_history"]],
            [50_500_000.0, 60_000_000.0, 75_000_000.0, 90_000_000.0],
        )

    def test_parse_submissions_8k_items_and_critical_detection(self):
        subs = {
            "name": "SmallCap Bio",
            "filings": {
                "recent": {
                    "form": ["8-K", "8-K", "10-Q"],
                    "filingDate": ["2026-12-10", "2026-11-25", "2026-11-10"],
                    "accessionNumber": ["0001-26-1", "0001-26-2", "0001-26-3"],
                    "primaryDocument": ["a.htm", "b.htm", "c.htm"],
                    "items": [["3.02", "9.01"], ["2.02", "9.01"], []],
                }
            },
        }
        out = sec_xray.parse_submissions(subs, "0001234567", today=datetime.date(2026, 12, 19))
        self.assertEqual(out["critical_8k_count_90d"], 1)
        self.assertIn("3.02 Özel hisse satışı", out["critical_8k_90d"][0]["items_label"])
        self.assertTrue(out["recent_filings"][0].get("critical"))
        self.assertIn("2.02 Bilanço/sonuç", out["recent_filings"][1]["items_label"])
        self.assertFalse(out["recent_filings"][1].get("critical"))

    def test_format_xray_summary_markdown(self):
        sample = {
            "status": "ok",
            "symbol": "ONDS",
            "company_name": "Ondas Holdings Inc.",
            "cash": 35_000_000.0,
            "debt": 10_000_000.0,
            "cash_date": "2026-09-30",
            "cash_positive": False,
            "runway_months": 14.5,
            "monthly_ocf": -2_400_000.0,
            "dilution_1y_pct": 22.4,
            "cash_history": [
                {"date": "2026-06-30", "value": 42_000_000.0},
                {"date": "2026-09-30", "value": 35_000_000.0},
            ],
            "shares_history": [
                {"date": "2026-06-30", "value": 80_000_000.0},
                {"date": "2026-09-30", "value": 95_000_000.0},
            ],
            "dilution_count_180d": 1,
            "dilution_filings": [{"form": "424B5", "date": "2026-10-01", "url": "https://www.sec.gov/x"}],
            "critical_8k_count_90d": 1,
            "critical_8k_90d": [
                {"form": "8-K", "date": "2026-11-01", "items_label": "3.02 Özel hisse satışı", "url": "https://www.sec.gov/y"}
            ],
            "form4_90d": 3,
            "rule144_90d": 1,
            "edgar_url": "https://www.sec.gov/edgar/browse/?CIK=0001646188",
        }
        txt = sec_xray.format_xray_summary(sample)
        self.assertIn("### SEC Röntgen · ONDS", txt)
        self.assertIn("$35.0M / $10.0M", txt)
        self.assertIn("14.5 ay", txt)
        self.assertIn("+22.4%", txt)
        self.assertIn("$42.0M → $35.0M", txt)
        self.assertIn("80.0M → 95.0M", txt)
        self.assertIn("3.02 Özel hisse satışı", txt)
        self.assertEqual(sec_xray.format_xray_summary({"status": "error"}), "")

    def test_parse_form4_xml_open_market_only(self):
        xml_sample = """<?xml version="1.0"?>
        <ownershipDocument>
          <nonDerivativeTable>
            <nonDerivativeTransaction>
              <transactionCoding><transactionCode>P</transactionCode></transactionCoding>
              <transactionAmounts>
                <transactionShares><value>10000</value></transactionShares>
                <transactionPricePerShare><value>5.50</value></transactionPricePerShare>
              </transactionAmounts>
            </nonDerivativeTransaction>
            <nonDerivativeTransaction>
              <transactionCoding><transactionCode>S</transactionCode></transactionCoding>
              <transactionAmounts>
                <transactionShares><value>2000</value></transactionShares>
                <transactionPricePerShare><value>6.00</value></transactionPricePerShare>
              </transactionAmounts>
            </nonDerivativeTransaction>
            <nonDerivativeTransaction>
              <transactionCoding><transactionCode>A</transactionCode></transactionCoding>
              <transactionAmounts>
                <transactionShares><value>50000</value></transactionShares>
                <transactionPricePerShare><value>5.00</value></transactionPricePerShare>
              </transactionAmounts>
            </nonDerivativeTransaction>
          </nonDerivativeTable>
        </ownershipDocument>"""
        buy_u, sell_u, buy_c, sell_c = sec_xray.parse_form4_xml(xml_sample)
        self.assertAlmostEqual(buy_u, 55_000.0)
        self.assertAlmostEqual(sell_u, 12_000.0)
        self.assertEqual((buy_c, sell_c), (1, 1))
        self.assertEqual(sec_xray.parse_form4_xml("<broken"), (0.0, 0.0, 0, 0))

    def test_detect_non_operating_warning_cases(self):
        ok_facts = {"cash": 100.0, "monthly_ocf": -5.0, "shares": 10_000.0}
        empty_facts = {"cash": None, "monthly_ocf": None, "shares": None}
        self.assertEqual(
            sec_xray.detect_non_operating_warning(ok_facts, {"sic": "3663", "tickers_count": 1}),
            "",
        )
        self.assertEqual(
            sec_xray.detect_non_operating_warning(ok_facts, {}, instrument_type="ETF"),
            "etf_etn",
        )
        self.assertEqual(
            sec_xray.detect_non_operating_warning(ok_facts, {"sic": "6029", "tickers_count": 20}),
            "etn_issuer",
        )
        self.assertEqual(
            sec_xray.detect_non_operating_warning(empty_facts, {"sic": "7372", "tickers_count": 1}),
            "no_xbrl",
        )

    def test_format_xray_summary_with_insider_net_and_warning(self):
        sample = {
            "status": "ok",
            "symbol": "ONDS",
            "company_name": "Ondas Inc.",
            "form4_90d": 4,
            "rule144_90d": 1,
            "insider_buy_usd_90d": 250_000.0,
            "insider_sell_usd_90d": 50_000.0,
            "non_operating_warning": "no_xbrl",
        }
        txt = sec_xray.format_xray_summary(sample)
        self.assertIn("+$250.0K alım / -$50.0K satım", txt)
        self.assertIn("ETF/ETN", txt)

    def test_default_sec_user_agent_avoids_noreply_block(self):
        self.assertIn("@", sec_xray.SEC_USER_AGENT)
        self.assertNotIn("noreply", sec_xray.SEC_USER_AGENT.lower())


if __name__ == "__main__":
    unittest.main()
