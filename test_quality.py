import unittest
from search import Candidate, rank


class SourceTests(unittest.TestCase):
    def test_measurements(self):
        a = Candidate("https://example.org/a", "Sponsored queue review", "affiliate")
        b = Candidate("https://example.org/b", "Queue benchmark", "Measured throughput")
        self.assertEqual(rank([a,b], "queue test")[0]["url"], b.url)
