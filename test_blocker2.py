import unittest
from unittest.mock import patch

from evidence import verify
from server import Citation, audit
from web import FetchError


class ProofTests(unittest.TestCase):
    def test_exact_offsets(self):
        text = "First line.\nThe fee is 22 dollars."
        result = verify(text, "The fee is 22 dollars.", "22 dollars")
        self.assertEqual(result["verdict"], "supported")
        self.assertEqual(result["evidence"], text[result["evidence_offset"]:])
        self.assertEqual(result["quote_offset"], text.index("22 dollars"))

    def test_unrelated_quote(self):
        result = verify("Sales doubled. Volume fell.", "Sales doubled.", "Volume fell.")
        self.assertTrue(result["quote_exact"])
        self.assertEqual(result["verdict"], "insufficient")

    def test_conflicting_facts(self):
        result = verify("The fee is 22 dollars. The fee is 30 dollars.", "The fee is 22 dollars.")
        self.assertEqual(result["verdict"], "insufficient")
        self.assertEqual(len(result["conflicts"]), 2)

    def test_unknown_drops_unrelated_quotes(self):
        result = verify("The fee is fixed.", "The fee is 20 dollars.")
        self.assertEqual(result["evidence"], "")

    def test_negation(self):
        result = verify("Export is not enabled.", "Export is enabled.")
        self.assertEqual(result["verdict"], "contradicted")

    def test_table_cells(self):
        text = "Plan | Seats | Storage\nFree | 3 | 5 GB\nPro | 15 | 20 GB"
        for seats, expected in [(3, "supported"), (15, "contradicted"), (5, "contradicted")]:
            with self.subTest(seats=seats):
                result = verify(text, f"Free includes {seats} seats.")
                self.assertEqual(result["verdict"], expected)
                self.assertEqual(result["evidence"], "Free | 3 | 5 GB")


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.url = "https://en.wikipedia.org/wiki/Example"
        self.link = "https://en.wikipedia.org/wiki/Reference"
        self.claim = "The limit is 30."
        self.body = Citation(source_url=self.url, text=self.claim, claim=self.claim, linked_url=self.link)
        self.page = (self.url, "text/html", b'<main><p>The limit is 30.</p><a href="/wiki/Reference">Report</a></main>')

    @patch("citation_sources.fetch")
    def test_single_hop(self, fetch):
        fetch.side_effect = [self.page, (self.link, "text/html", b'<p>The limit is 4.</p><a href="/other">More</a>')]
        result = audit(self.body)
        self.assertEqual(fetch.call_count, 2)
        self.assertTrue(result["hop_verified"])
        self.assertEqual(result["verdict"], "contradicted")
        self.assertEqual(result["linked_evidence"], "The limit is 4.")

    @patch("citation_sources.fetch")
    def test_forged_link_rejected_before_second_fetch(self, fetch):
        fetch.return_value = self.page
        self.body.linked_url += "Other"
        with self.assertRaises(FetchError):
            audit(self.body)
        self.assertEqual(fetch.call_count, 1)

    @patch("citation_sources.fetch")
    def test_changed_source(self, fetch):
        fetch.return_value = self.page
        self.body.text = "The limit is 40."
        with self.assertRaises(FetchError):
            audit(self.body)

    def test_manual_reference(self):
        proof = audit(Citation(text=self.claim, claim=self.claim, linked_text=self.claim))
        self.assertEqual(proof["verdict"], "supported")
        self.assertFalse(proof["hop_verified"])
