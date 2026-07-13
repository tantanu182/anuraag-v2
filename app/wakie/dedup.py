"""Viewport-diff deduplication.

The reader sees a sliding **window** of an append-only chat. Between polls the
window scrolls: old messages leave the top, new ones arrive at the bottom. This
component decides which messages in the current snapshot are genuinely new by
aligning it against the previous snapshot.

Algorithm
---------
Let ``prev`` and ``curr`` be the ordered content keys of two consecutive
snapshots. Find the largest ``L`` such that the last ``L`` keys of ``prev`` equal
the first ``L`` keys of ``curr`` (the overlap of the two windows). Everything in
``curr`` after that overlap is new.

This naturally handles every case that broke V1:
* **Re-reading the same screen** → full overlap → nothing new (no duplicates).
* **Scrolling** → partial overlap → only the appended tail is new (no loss
  within the window).
* **A legitimately repeated identical message** → it appears *after* the overlap
  → correctly reported as new (unlike content-hash dedup, which would drop it).

Limitation: if more messages arrive between polls than the window holds, the
windows do not overlap (``L == 0``); the gap is unrecoverable from the viewport.
That case is logged so missed messages are visible rather than silent (V1 #9).
The reader's adaptive polling keeps this rare.
"""

from __future__ import annotations

from app.core.logging_setup import get_logger

logger = get_logger(__name__)


class ViewportDiffer:
    """Stateful diff over successive ordered snapshots of content keys."""

    def __init__(self) -> None:
        self._prev: list[str] = []
        self._primed = False

    def diff(self, current_keys: list[str]) -> list[int]:
        """Return indices in ``current_keys`` that are newly discovered.

        The **first** call only primes the baseline and returns no indices, so
        messages already on screen at startup are treated as history and not
        replayed as new (V1 processed its backlog on start).
        """
        if not self._primed:
            self._prev = list(current_keys)
            self._primed = True
            if current_keys:
                logger.debug("primed viewport with %d existing messages", len(current_keys))
            return []

        overlap = self._overlap(self._prev, current_keys)
        if overlap == 0 and self._prev and current_keys:
            logger.warning(
                "no viewport overlap between polls (prev=%d curr=%d); "
                "messages may have been missed between polls",
                len(self._prev),
                len(current_keys),
            )

        new_indices = list(range(overlap, len(current_keys)))
        self._prev = list(current_keys)
        return new_indices

    @staticmethod
    def _overlap(prev: list[str], curr: list[str]) -> int:
        """Largest L where prev[-L:] == curr[:L]."""
        max_possible = min(len(prev), len(curr))
        for length in range(max_possible, 0, -1):
            if prev[-length:] == curr[:length]:
                return length
        return 0

    def reset(self) -> None:
        """Forget history (e.g. after reconnecting to a different chat)."""
        self._prev = []
        self._primed = False
