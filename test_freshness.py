import unittest
from freshness import recency


class VersionTests(unittest.TestCase):
    def test_as_of(self):
        query = 'as of 3 May 2023'
        self.assertGreater(recency(query, 'Policy', '2023-05-02'), recency(query, 'Policy', '2024-05-04'))
        self.assertLess(recency('current', 'Superseded', None), 0)
