from unittest import TestCase
from unittest.mock import patch
from bs4 import BeautifulSoup
from search import Candidate, measured_results, rank
from passages import Passage, parse_page
from focus import select
from access import separate_replies, reply_quality
import laureates


class RetrievedEvidence(TestCase):
    def test_data(self):
        report = Candidate("https://research.example/review", "I tested three scanners")
        promo = Candidate("https://research.example/ads", "10 best scanners")
        body = b'<a href="https://elsewhere.example/list">CSV</a><a href="/data">Raw results (CSV)</a>'
        with patch("search.fetch", return_value=(report.url, "text/html", body)):
            docs = measured_results([promo, report], "https://research.example/search", "scanner test")
        self.assertEqual([r.url for r in docs], [report.url, "https://research.example/data"])
        _, data = parse_page("text/csv", b'Name,Time\n"Green, v2",12\nBlue,5')
        self.assertIn("Green, v2 | 12", data[0].content)

    def test_accepted_reply(self):
        page = BeautifulSoup(
            '<article>Help?</article><article>Still broken</article><article data-accepted="true">Solved now<script>tracking</script></article>',
            "lxml",
        )
        separate_replies(page)
        _, data = parse_page("text/html", page.encode())
        top = max(data, key=reply_quality)
        self.assertEqual(top.content, "Solved now")
        self.assertIn("Accepted", top.title)

    def test_subject_before_role(self):
        docs = [
            Candidate("https://r.example/a", "Passage 1", "disaster relief coordinator equipment"),
            Candidate("https://r.example/b", "Passage 2", "water trucks for crisis management teams"),
        ]
        self.assertEqual(rank(docs, "water truck", "disaster relief coordinator")[0]["title"], "Passage 2")

    def test_multi_award(self):
        with patch.dict(laureates.PROFILES, {"Lee": ["physics/1999/lee", "chemistry/2004/lee"]}):
            urls = list(laureates.profiles("Lee", "chemistry prize"))
            self.assertEqual(len(urls), 1)
            self.assertIn("chemistry/2004/lee", urls[0][1])
            self.assertTrue(next(laureates.profiles("Lee", "later prize"))[1].endswith("/2004/lee/facts/"))

    def test_notes(self):
        table = Passage(
            "t",
            "table",
            "Balance Sheets",
            "Year | Notes | 2020 | 2019\nInventory | C | 27 | 31\nCash | 14 | 19",
        )
        ans = select("https://www.sec.gov/Archives/sample", "inventory cash 2020 2019", [table], [table])
        self.assertEqual(ans.content, "Year | 2020 | 2019\nInventory | 27 | 31\nCash | 14 | 19")
