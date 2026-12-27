import unittest
from primary import PUBLIC_DOCUMENT, documents
from passages import parse_page, order_passages
from search import references


class PrimaryTests(unittest.TestCase):
    def test_sources(self):
        for query in ("Intel FY2021 10-K", "RFC 7234", "PEP 8", "409 U.S. 123"):
            sources = list(documents(query))
            self.assertTrue(sources)
            self.assertTrue(all(PUBLIC_DOCUMENT.fullmatch(url) for _, url, _ in sources))
        self.assertFalse(PUBLIC_DOCUMENT.fullmatch("https://www.sec.gov/Archives/other"))
        self.assertFalse(list(documents("apple pie")))

    def test_balances(self):
        source = references("Intel 2022 balance sheet")[0]
        page = b"<div>Consolidated Balance Sheets</div><table><tr><td>2022</td><td>2021</td></tr><tr><td>Cash</td><td>12</td><td>18</td></tr></table>"
        _, p = parse_page("text/html", page, source.url)
        self.assertIn("2022 | 2021", p[0].content)
        self.assertIn("Cash | 12 | 18", p[0].content)
        self.assertIn("Balance Sheets", p[0].title)

    def test_heading(self):
        _, p = parse_page(
            "text/html",
            b"<h2>Introduction</h2><p>Protocol status</p><h2>Section 2</h2><p>Protocol status for clients</p>",
            references("RFC 999")[0].url,
        )
        self.assertEqual(order_passages(p, "protocol status clients")[0].title, "Section 2")
