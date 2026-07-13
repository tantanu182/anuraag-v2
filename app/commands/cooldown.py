"""Per-user command cooldown, to blunt spam without dropping distinct intent.

Uses a monotonic clock (injectable for tests). State is a bounded dict keyed by
user; entries are refreshed on use, and the map is trimmed so it cannot grow
without bound (V1 kept an unbounded seen-set).
"""

from __future__ import annotations

import time
from typing import Callable

Clock = Callable[[], float]

_MAX_TRACKED_USERS = 1000


class CooldownManager:
    """Rate-limits commands per user to at most one per ``cooldown`` seconds."""

    def __init__(self, cooldown_seconds: float, *, clock: Clock | None = None) -> None:
        self._cooldown = max(0.0, cooldown_seconds)
        self._clock = clock or time.monotonic
        self._last: dict[str, float] = {}

    def allow(self, user: str) -> bool:
        """Return True if ``user`` may run a command now; records the attempt.

        A cooldown of 0 always allows.
        """
        if self._cooldown <= 0:
            return True
        now = self._clock()
        key = (user or "").strip().lower()
        last = self._last.get(key)
        if last is not None and (now - last) < self._cooldown:
            return False
        self._last[key] = now
        self._trim(now)
        return True

    def remaining(self, user: str) -> float:
        """Seconds until ``user`` may run another command (0 if allowed now)."""
        if self._cooldown <= 0:
            return 0.0
        last = self._last.get((user or "").strip().lower())
        if last is None:
            return 0.0
        return max(0.0, self._cooldown - (self._clock() - last))

    def _trim(self, now: float) -> None:
        """Drop stale entries when the map grows large."""
        if len(self._last) <= _MAX_TRACKED_USERS:
            return
        cutoff = now - self._cooldown
        self._last = {k: v for k, v in self._last.items() if v >= cutoff}
