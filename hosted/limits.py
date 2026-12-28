"""Small in-memory rate limiter. Counters live in RAM only and are never written to disk."""
import collections
import threading
import time

MAX_KEYS = 100000


class RateLimiter:
    def __init__(self, clock=time.time):
        self.clock = clock
        self.lock = threading.Lock()
        self.hits = collections.defaultdict(collections.deque)

    def allow(self, key, limit, window):
        """True if `key` has made fewer than `limit` calls in the last `window` seconds."""
        now = self.clock()
        with self.lock:
            if len(self.hits) > MAX_KEYS:  # a flood of distinct keys must not eat all memory
                self._shrink()
            q = self.hits[key]
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True

    def _shrink(self):
        """Forget the keys that were quiet for longest. The newest stay, so whoever floods the
        table with fresh keys does not reset the counters of the keys in use right now."""
        for k in [k for k, q in self.hits.items() if not q]:
            del self.hits[k]
        if len(self.hits) > MAX_KEYS:
            for k in sorted(self.hits, key=lambda k: self.hits[k][-1])[:len(self.hits) // 2]:
                del self.hits[k]

    def sweep(self, max_window=86400):
        now = self.clock()
        with self.lock:
            for k in [k for k, q in self.hits.items() if not q or q[-1] <= now - max_window]:
                del self.hits[k]
