import unittest
from unittest.mock import patch
from access import read_page, cookie_for
from server import Account
from web import FetchError


class AccessTests(unittest.TestCase):
    def test_session_scope(self):
        account = Account(login_url="https://example.org/login", cookie="abc=1")
        self.assertEqual(cookie_for(account, "https://example.org/post"), "abc=1")
        with self.assertRaises(FetchError):
            cookie_for(account, "https://other.example.org/post")

    @patch('access.fetch')
    def test_lazy_replies(self, fetch):
        url = "https://example.org/thread"
        fetch.side_effect = [(url, "text/html", b'<main>Loading replies<script>fetch("/posts");fetch("https://other.org/data")</script></main>'),
                             (url, "application/json", b'{"posts":[{"text":"Fixed","token":"hidden"}]}')]
        _, body = read_page(url)
        self.assertIn(b'Fixed', body)
        self.assertNotIn(b'hidden', body)
        self.assertEqual(fetch.call_count, 2)
