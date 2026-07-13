"""The music queue — single owner, one lock for reads *and* writes.

V1's queue bugs (#5/#6) came from reading queue state outside the lock and
maintaining ``current`` in several places with no invariant. This queue fixes
both:

* **Every** public method — including reads/snapshots — acquires the same
  ``asyncio.Lock``, so no check-then-act race is possible.
* There is exactly **one** ``_current`` field, mutated only by ``start_next`` and
  ``finish_current``. It is never left pointing at a removed entry.

Two logical lists are kept: a priority ``_user`` queue and a fallback
``_autoplay`` queue. ``start_next`` drains the user queue first.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from enum import Enum

from app.core.logging_setup import get_logger
from app.music.models import Track

logger = get_logger(__name__)


class QueueFull(Exception):
    """Raised when a user's queue addition would exceed the configured cap."""


class RemoveOutcome(Enum):
    """Result of an ownership-checked removal."""

    REMOVED = "removed"
    NOT_FOUND = "not_found"
    NOT_OWNER = "not_owner"


def _same_user(a: str, b: str) -> bool:
    return (a or "").strip().lower() == (b or "").strip().lower()


@dataclass(frozen=True, slots=True)
class QueueSnapshot:
    """An immutable view of the queue at one instant (safe to read freely)."""

    current: Track | None
    user: tuple[Track, ...]
    autoplay: tuple[Track, ...]

    @property
    def upcoming(self) -> tuple[Track, ...]:
        return self.user + self.autoplay

    @property
    def is_empty(self) -> bool:
        return self.current is None and not self.user and not self.autoplay


class MusicQueue:
    """Async-safe dual queue with a single current-track invariant."""

    def __init__(self, *, max_user_size: int = 15, max_per_user: int = 3) -> None:
        self._max_user = max(1, max_user_size)
        self._max_per_user = max(1, max_per_user)
        self._user: list[Track] = []
        self._autoplay: list[Track] = []
        self._current: Track | None = None
        self._lock = asyncio.Lock()

    async def add_user(self, track: Track) -> int:
        """Add a user-requested track; return its 1-based position.

        Enforces the global cap and the per-user cap under the lock. Raises
        :class:`QueueFull` with a user-facing message. Duplicate detection is a
        separate step (:meth:`find_duplicate`) so the caller can craft the exact
        "already queued" reply.
        """
        async with self._lock:
            if len(self._user) >= self._max_user:
                raise QueueFull(
                    f"Queue is full ({self._max_user} songs max). Wait for songs to play."
                )
            mine = sum(
                1 for t in self._user if _same_user(t.requested_by, track.requested_by)
            )
            if mine >= self._max_per_user:
                raise QueueFull(
                    f"You already have {self._max_per_user} songs queued — "
                    "wait for one to play before adding more."
                )
            self._user.append(track)
            return len(self._user)

    async def find_duplicate(self, track: Track) -> tuple[Track | None, bool]:
        """Return (existing_track, is_current) if ``track`` is already queued/playing."""
        async with self._lock:
            if self._current is not None and self._current.identity == track.identity:
                return self._current, True
            for existing in self._user:
                if existing.identity == track.identity:
                    return existing, False
            return None, False

    async def set_autoplay(self, tracks: list[Track]) -> None:
        """Replace the autoplay queue (used to refill from a provider)."""
        async with self._lock:
            self._autoplay = list(tracks)

    async def add_autoplay(self, track: Track) -> None:
        async with self._lock:
            self._autoplay.append(track)

    async def start_next(self) -> Track | None:
        """Pop the next track (user first), set it as current, and return it."""
        async with self._lock:
            if self._user:
                nxt = self._user.pop(0)
            elif self._autoplay:
                nxt = self._autoplay.pop(0)
            else:
                self._current = None
                return None
            self._current = nxt
            return nxt

    async def finish_current(self) -> Track | None:
        """Clear the current track and return what it was."""
        async with self._lock:
            done = self._current
            self._current = None
            return done

    async def snapshot(self) -> QueueSnapshot:
        """Return an immutable snapshot (acquires the lock like any other op)."""
        async with self._lock:
            return QueueSnapshot(
                current=self._current,
                user=tuple(self._user),
                autoplay=tuple(self._autoplay),
            )

    async def remove_at(
        self, index: int, *, requester: str | None = None, privileged: bool = False
    ) -> tuple[RemoveOutcome, Track | None]:
        """Remove the 1-based ``index`` over the combined upcoming queue.

        Positions match what ``/queue`` displays (user tracks then autoplay). The
        ownership check runs under the lock so the index can't shift between check
        and removal. A non-privileged caller may only remove their own tracks;
        autoplay filler (no owner) is removable only by privileged users.
        """
        async with self._lock:
            combined = self._user + self._autoplay
            if not (1 <= index <= len(combined)):
                return RemoveOutcome.NOT_FOUND, None
            track = combined[index - 1]
            if requester is not None and not privileged:
                if track.is_autoplay or not _same_user(track.requested_by, requester):
                    return RemoveOutcome.NOT_OWNER, track
            if index - 1 < len(self._user):
                self._user.pop(index - 1)
            else:
                self._autoplay.pop(index - 1 - len(self._user))
            return RemoveOutcome.REMOVED, track

    async def clear(self) -> None:
        """Clear both queues (does not stop the current track)."""
        async with self._lock:
            self._user.clear()
            self._autoplay.clear()

    async def clear_for_user(self, requester: str, *, privileged: bool = False) -> int:
        """Clear user requests; privileged clears all, others only their own.

        Returns the number of tracks removed. Autoplay is untouched.
        """
        async with self._lock:
            if privileged:
                count = len(self._user)
                self._user.clear()
                return count
            before = len(self._user)
            self._user = [
                t for t in self._user if not _same_user(t.requested_by, requester)
            ]
            return before - len(self._user)

    async def move(self, src: int, dst: int) -> bool:
        """Move a user-queue track from 1-based ``src`` to ``dst``. Returns success."""
        async with self._lock:
            n = len(self._user)
            if not (1 <= src <= n and 1 <= dst <= n):
                return False
            item = self._user.pop(src - 1)
            self._user.insert(dst - 1, item)
            return True

    async def move_to_front(self, index: int) -> Track | None:
        """Move the 1-based upcoming ``index`` to the front of the user queue.

        Positions match what ``/queue`` shows (user tracks then autoplay). The
        chosen track is pulled from wherever it is and placed first, so it plays
        immediately after the current song. Returns the track, or None if the
        index is out of range. (Used by the admin "play next" command.)
        """
        async with self._lock:
            combined = self._user + self._autoplay
            if not (1 <= index <= len(combined)):
                return None
            track = combined[index - 1]
            if index - 1 < len(self._user):
                self._user.pop(index - 1)
            else:
                self._autoplay.pop(index - 1 - len(self._user))
            self._user.insert(0, track)
            return track

    async def peek_next(self) -> Track | None:
        """The next track that would play (user first), without removing it."""
        async with self._lock:
            if self._user:
                return self._user[0]
            if self._autoplay:
                return self._autoplay[0]
            return None

    async def has_pending(self) -> bool:
        async with self._lock:
            return bool(self._user or self._autoplay)

    async def user_is_empty(self) -> bool:
        async with self._lock:
            return not self._user
