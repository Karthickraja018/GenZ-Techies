"""Per-lane pacing so requests stay under the per-minute limits before they are sent.

In-process only: correct for one API instance. Daily quotas are handled reactively (429 -> long cooldown).
"""
import time
from collections import deque

WINDOW_S = 60.0


class LaneLimiter:
    def __init__(self, rpm: int, tpm: int, headroom: float = 0.8, clock=time.monotonic):
        self.min_gap = WINDOW_S / max(rpm * headroom, 1)
        self.token_budget = max(int(tpm * headroom), 1)
        self.clock = clock
        self.cooldown_until = 0.0
        self._last = float("-inf")
        self._sent: deque[list] = deque()  # [time, tokens]

    def wait_time(self, tokens: int) -> float:
        """Seconds until a request of this size may be sent."""
        now = self.clock()
        while self._sent and now - self._sent[0][0] >= WINDOW_S:
            self._sent.popleft()
        wait = max(self.cooldown_until - now, self._last + self.min_gap - now, 0.0)
        used = sum(t for _, t in self._sent)
        need = min(tokens, self.token_budget)  # one oversized request may go alone in an empty window
        for sent_at, spent in self._sent:
            if used + need <= self.token_budget:
                break
            used -= spent
            wait = max(wait, sent_at + WINDOW_S - now)
        return wait

    def reserve(self, tokens: int) -> list:
        entry = [self.clock(), tokens]
        self._sent.append(entry)
        self._last = entry[0]
        return entry

    def cool(self, seconds: float):
        self.cooldown_until = max(self.cooldown_until, self.clock() + seconds)
