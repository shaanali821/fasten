import unittest
from search import rank, references


class RoleTests(unittest.TestCase):
    def test_roles(self):
        for product in ["Slack", "AWS Lambda", "Google Cloud Run", "Cloudflare Workers"]:
            with self.subTest(product=product):
                results = [rank(references(product), product, role)[0] for role in ("finance", "engineering", "security")]
                self.assertEqual(len(set(item["url"] for item in results)), 3)
