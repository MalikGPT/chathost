"""Unified processing: validation, de-duplication, ordering, rate limiting, fan-out."""
import asyncio, collections, time
from .models import Message, validate

class Pipeline:
    def __init__(self, history=200, dedupe_window=2000, per_platform_rate=50, queue_max=2000):
        self.history = collections.deque(maxlen=history)
        self._seen = collections.OrderedDict()
        self._dedupe_window = dedupe_window
        self._rate = per_platform_rate           # max real messages / second / platform
        self._buckets = {}
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=queue_max)
        self.subscribers: set = set()            # callables(msg)
        self.seq = 0
        self.counts = collections.Counter()      # real messages per platform
        self.dropped = collections.Counter()
        self.last_activity: dict = {}

    def _dup(self, m: Message) -> bool:
        key = (m.platform, m.platform_msg_id or f"{m.username}|{m.text}|{int(m.timestamp)}", m.simulated)
        if key in self._seen: return True
        self._seen[key] = 1
        while len(self._seen) > self._dedupe_window: self._seen.popitem(last=False)
        return False

    def _allow(self, platform: str) -> bool:
        now = time.monotonic()
        tokens, last = self._buckets.get(platform, (self._rate, now))
        tokens = min(self._rate, tokens + (now - last) * self._rate)
        if tokens < 1:
            self._buckets[platform] = (tokens, now); return False
        self._buckets[platform] = (tokens - 1, now); return True

    def submit(self, data) -> "Message | None":
        """Called by adapters on the event loop thread."""
        try: m = data if isinstance(data, Message) else validate(data)
        except (ValueError, TypeError): return None
        if self._dup(m): self.dropped["duplicate"] += 1; return None
        if not m.simulated and not self._allow(m.platform): self.dropped["rate_limited"] += 1; return None
        try: self.queue.put_nowait(m)
        except asyncio.QueueFull: self.dropped["queue_full"] += 1; return None
        return m

    async def run(self):
        """Single consumer assigns the global sequence number => strict ordering."""
        while True:
            m = await self.queue.get()
            self.seq += 1; m.seq = self.seq
            self.history.append(m)
            if not m.simulated:
                self.counts[m.platform] += 1; self.last_activity[m.platform] = time.time()
            for sub in list(self.subscribers):
                try: sub(m)
                except Exception: self.subscribers.discard(sub)
