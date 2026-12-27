from unittest import TestCase
from unittest.mock import patch
from research import research
from passages import Passage


class ResearchTests(TestCase):
    @patch("research.get_page")
    def test_citations(self, get):
        get.return_value = None, [Passage("one", "section", "Guide", "Access tokens expire after 15 minutes.")]
        result = research(["https://a.example/", "https://b.example/"], "access tokens")
        self.assertIn('[2]', result["summary"])
        self.assertIn("tokens", result["connections"][0]["shared"])
