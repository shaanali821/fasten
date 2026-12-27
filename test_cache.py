import unittest
from caching import ReadCache
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock


class CacheTests(unittest.TestCase):
    def test_coalesced(self):
        cache = ReadCache()
        loader = Mock(return_value="payload")
        with ThreadPoolExecutor(4) as group:
            rows = list(group.map(lambda _: cache.get("url", loader), range(8)))
        self.assertEqual(rows, ["payload"] * 8)
        loader.assert_called_once()

    def test_expiry(self):
        cache = ReadCache(ttl=0)
        self.assertEqual(cache.get("url", lambda: 1), 1)
        self.assertEqual(cache.get("url", lambda: 2), 2)
