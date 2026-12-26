import unittest
from datetime import date
from unittest.mock import patch

from passages import Passage, extract, order_passages
from search import Candidate, iso_date, rank, site_search
from web import FetchError, fetch


class RankingTests(unittest.TestCase):
    def setUp(self):
        self.first = Candidate("https://example.org/a", "Report", "coastal boats")
        self.second = Candidate("https://example.org/b", "Ferry schedule", "weekend boats")

    def test_title(self):
        self.assertEqual(rank([self.first, self.second], "ferry")[0]["url"], self.second.url)

    def test_duplicate(self):
        self.assertEqual(len(rank([self.first, self.first], "boats")), 1)

    def test_limit(self):
        pages = [Candidate(f"https://example.org/{n}", "Report") for n in range(30)]
        self.assertEqual(len(rank(pages, "Report")), 10)

    def test_empty(self):
        self.assertEqual(rank([], "ferry"), [])

    def test_date(self):
        self.assertEqual(iso_date("2024-02-29T00:00:00Z"), "2024-02-29")
        self.assertIsNone(iso_date("2025-02-29"))

    def test_freshness(self):
        self.first.date = "2001-01-01"
        self.second.date = date.today().isoformat()
        self.assertEqual(rank([self.first, self.second], "boats", max_age_days=5)[0]["url"], self.second.url)

    @patch("search.fetch")
    def test_site(self, get):
        get.return_value = ("https://example.org/search", "application/json",
                            b'{"results":[{"url":"/a","title":"Example"}]}')
        result = list(site_search("https://example.org/search?q={query}", "two words"))
        self.assertEqual(result[0].url, self.first.url)
        self.assertIn("q=two+words", get.call_args.args[0])


class ReadingTests(unittest.TestCase):
    def test_navigation(self):
        page = b'<main><div class="sidebar"><p>Other</p></div><p>Evidence</p></main>'
        self.assertEqual(extract(page, "text/html")[2][0][2], "Evidence")

    def test_table(self):
        page = b'<table><tr><th>Year</th><th>Value</th></tr><tr><td>2025</td><td>99</td></tr></table>'
        self.assertEqual(extract(page, "text/html")[2][0][2], "Year | Value\n2025 | 99")

    def test_tie(self):
        table = Passage("a", "table", "Moon", "Moon")
        text = Passage("b", "section", "Moon", "Moon exploration")
        self.assertEqual(order_passages([table, text], "Moon")[0], text)

    def test_plain(self):
        self.assertEqual(extract(b"Plain text", "text/plain")[2][0][2], "Plain text")

    def test_unsupported(self):
        with self.assertRaises(FetchError):
            extract(b"", "image/png")

    def test_private(self):
        for url in ["http://127.0.0.1/", "http://[::1]/", "file:///example", "https://example.org:8888/"]:
            with self.subTest(url=url), self.assertRaises(FetchError):
                fetch(url)
