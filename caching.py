"""Bounded, per-key synchronized cache of successful public reads."""
from collections import OrderedDict
from threading import Lock
from time import monotonic


class ReadCache:
    def __init__(self, size=24, ttl=300):
        self.size, self.ttl = size, ttl
        self.entries = OrderedDict()
        self.lock = Lock()
        self.stripes = [Lock() for _ in range(64)]

    def get(self, key, loader):
        with self.stripes[hash(key) % len(self.stripes)]:
            with self.lock:
                entry = self.entries.get(key)
                if entry and entry[0] > monotonic():
                    self.entries.move_to_end(key)
                    return entry[1]
            value = loader()
            with self.lock:
                self.entries[key] = (monotonic() + self.ttl, value)
                self.entries.move_to_end(key)
                while len(self.entries) > self.size:
                    self.entries.popitem(last=False)
            return value
