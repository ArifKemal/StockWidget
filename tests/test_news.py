import time
import unittest

import news


GOOGLE_XML = """<?xml version="1.0"?>
<rss version="2.0"><channel>
<item><title>Apple (AAPL) rises on iPhone demand - Reuters</title>
<link>https://example.test/a</link>
<source url="https://reuters.com">Reuters</source>
<pubDate>Tue, 02 Dec 2026 20:00:00 GMT</pubDate></item>
<item><title>Markets wrap: tech mixed</title>
<link>https://example.test/markets</link>
<source>Example</source></item>
<item><title>Apple (AAPL) rises on iPhone demand - Reuters</title>
<link>https://example.test/dup</link></item>
<item><title>Apple supplier expands in India</title>
<link>https://example.test/b</link>
<pubDate>Tue, 02 Dec 2026 19:00:00 GMT</pubDate></item>
<item><title>Other company news</title><link>https://example.test/c</link></item>
<item><title>Apple annual meeting set</title><link>https://example.test/d</link></item>
</channel></rss>"""

YAHOO_XML = """<?xml version="1.0"?>
<rss version="2.0"><channel>
<item><title>What's going on with Apple stock?</title>
<link>https://example.test/y1</link></item>
<item><title>Tech roundup</title><link>https://example.test/y2</link></item>
</channel></rss>"""


class NewsUrlTest(unittest.TestCase):
    def test_us_google_is_primary_and_yahoo_is_fallback(self):
        urls = news.build_feed_urls("AAPL", "Apple Inc.", "us", "en")
        self.assertEqual([src for _url, src in urls],
                         ["Google News", "Yahoo Finance"])
        google = urls[0][0]
        self.assertIn("news.google.com", google)
        self.assertIn("AAPL", google)
        self.assertIn("hl=en-US", google)
        self.assertIn("s=AAPL", urls[1][0])

    def test_bist_uses_turkish_google_query(self):
        urls = news.build_feed_urls("THYAO.IS", "Türk Hava Yolları", "tr", "en")
        google = urls[0][0]
        self.assertIn("hisse", google)
        self.assertIn("hl=tr", google)
        self.assertIn("region=TR", urls[1][0])

    def test_empty_symbol_returns_no_urls(self):
        self.assertEqual(news.build_feed_urls("", "", "us", "tr"), [])


class NewsParseTest(unittest.TestCase):
    def test_google_items_are_cleaned_and_relevant_first(self):
        items = news.parse_rss(GOOGLE_XML, "AAPL", "Apple Inc.", limit=5)
        self.assertLessEqual(len(items), 5)
        self.assertEqual(items[0]["title"],
                         "Apple (AAPL) rises on iPhone demand")
        self.assertEqual(items[0]["source"], "Reuters")
        self.assertEqual(items[0]["url"], "https://example.test/a")
        self.assertTrue(items[0]["ts"] > 0)
        titles = [item["title"] for item in items]
        self.assertEqual(len(titles), len(set(titles)))

    def test_relevance_filter_keeps_two_when_available(self):
        items = news.parse_rss(GOOGLE_XML, "AAPL", "Apple Inc.", limit=5)
        self.assertNotIn("Markets wrap: tech mixed", [i["title"] for i in items])
        self.assertNotIn("Other company news", [i["title"] for i in items])

    def test_yahoo_fallback_keeps_items_when_none_relevant(self):
        items = news.parse_rss(YAHOO_XML, "AAPL", "Apple Inc.",
                               limit=5, default_source="Yahoo Finance")
        self.assertEqual([i["source"] for i in items],
                         ["Yahoo Finance", "Yahoo Finance"])
        self.assertEqual(items[0]["title"],
                         "What's going on with Apple stock?")

    def test_invalid_xml_is_quiet(self):
        self.assertEqual(news.parse_rss("<rss><item>", "AAPL"), [])

    def test_title_strips_markup_and_entities(self):
        self.assertEqual(
            news.clean_title("<b>Apple &amp; Co</b> - Reuters", "Reuters"),
            "Apple & Co")


class NewsFreshnessTest(unittest.TestCase):
    def test_freshness_and_manual_cooldown(self):
        now = time.time()
        self.assertTrue(news.feed_is_fresh(now - 60, now))
        self.assertFalse(news.feed_is_fresh(now - news.NEWS_TTL - 1, now))
        self.assertFalse(news.manual_refresh_allowed(now - 10, now))
        self.assertTrue(news.manual_refresh_allowed(
            now - news.NEWS_REFRESH_COOLDOWN - 1, now))

    def test_item_time_formats_today_and_older(self):
        self.assertRegex(news.format_item_time(time.time()), r"^\d\d:\d\d$")
        old = time.time() - 7 * 86400
        self.assertRegex(news.format_item_time(old), r"^\d\d\.\d\d$")
        self.assertEqual(news.format_item_time(0), "")


if __name__ == "__main__":
    unittest.main()
