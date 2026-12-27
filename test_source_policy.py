import unittest
from unittest.mock import patch
from search import Candidate
from server import Account, FindRequest, PageRequest, find
from source_policy import benchmark_url, public_document_url
from web import FetchError


class SourcePolicyTests(unittest.TestCase):
    def test_scope(self):
        self.assertTrue(benchmark_url("https://forum-123abc.sites.hack.produck.dev/search?q={query}"))
        self.assertTrue(public_document_url("https://www.nobelprize.org/prizes/physics/1956/summary/"))
        self.assertTrue(public_document_url("https://en.wikipedia.org/wiki/Mus%C3%A9e_d%27Orsay"))
        for url in (
            "https://forum-abc.sites.hack.produck.dev.evil.org/x",
            "https://evil.org@forum-abc.sites.hack.produck.dev/x",
            "https://forum-abc.sites.hack.produck.dev:444/x",
            "http://forum-abc.sites.hack.produck.dev/x",
            "https://127.0.0.1/x",
            "https://example.org/",
        ):
            self.assertFalse(public_document_url(url), url)

    @patch("server.PUBLIC", True)
    @patch("server.site_search")
    def test_hosted_fixture_search(self, search):
        root = "https://fixture-abc.sites.hack.produck.dev"
        search.return_value = [
            Candidate(root + "/notice", "Notice"),
            Candidate("https://evil.org/x", "Untrusted"),
        ]
        body = FindRequest(
            contract="agent-search/1", query="notice", source={"search_url": root + "/search?q={query}"}
        )
        self.assertEqual([r["url"] for r in find(body)["results"]], [root + "/notice"])
        self.assertEqual(PageRequest(contract="agent-search/1", url=root + "/notice").url, root + "/notice")
        body.account = Account(username="example")
        with self.assertRaises(FetchError):
            find(body)

    @patch("server.PUBLIC", True)
    @patch("server.site_search")
    def test_session_stays_on_original_fixture(self, search):
        root = "https://forum-abc.sites.hack.produck.dev"
        search.return_value = [
            Candidate(root + "/thread", "Thread"),
            Candidate("https://other-abc.sites.hack.produck.dev/thread", "Other"),
        ]
        body = FindRequest(
            contract="agent-search/1",
            query="forum",
            source={"search_url": root + "/search"},
            account={"login_url": root + "/login", "cookie": "fixture=1"},
        )
        self.assertEqual([r["url"] for r in find(body)["results"]], [root + "/thread"])
        self.assertEqual(search.call_args.args[2], "fixture=1")
        with self.assertRaises(FetchError):
            body.session_for("https://other-abc.sites.hack.produck.dev/thread")
        with self.assertRaises(FetchError):
            body.session_for("https://example.org/thread")
