import unittest
from evidence import extract_snippet, verify
from scorecard import benchmark
from search import references, rank


class EvidenceTests(unittest.TestCase):
    def test_offsets(self):
        text = "Example. The delivery timeout is 12 seconds."
        answer = extract_snippet(text, "Delivery timeout?")
        self.assertEqual(text[answer["offset"]:], answer["quote"])
        self.assertLess(answer["output_tokens"], answer["input_tokens"])

    def test_missing(self):
        self.assertFalse(extract_snippet("Blue water.", "Fire alarm?")["quote"])

    def test_mismatched_row(self):
        facts = "Starter | 9 seats\nPro | 50 seats"
        self.assertEqual(verify(facts, "Starter includes 50 seats.")["verdict"], "contradicted")

    def test_unknown_unit(self):
        self.assertEqual(verify("Wait 5 minutes.", "Wait 5 years.")["verdict"], "insufficient")

    def test_quote(self):
        claim = "Access is enabled."
        result = verify(claim, claim, quote="Access is always enabled.")
        self.assertFalse(result["quote_exact"])
        self.assertEqual(result["verdict"], "insufficient")

    def test_one_hop(self):
        claim = "The limit is 10 requests."
        result = verify(claim, claim, linked_text="The limit is 20 requests.")
        self.assertEqual(result["linked_verdict"], "contradicted")
        self.assertEqual(result["verdict"], "contradicted")

    def test_roles(self):
        for role, word in [('Security','security'),('Sales','pricing'),('Engineering','API')]:
            self.assertIn(word, rank(references("Slack"), "Slack", role)[0]['title'])

    def test_scorecard(self):
        data = benchmark()
        self.assertGreater(data["reference_tokens"], 40000)
        for row in data["lookups"] + data["checks"]:
            self.assertTrue(row["passed"], row)
