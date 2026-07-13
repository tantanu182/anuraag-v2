"""Autoplay providers — supply a track when the user queue is empty (M8).

A provider is asked for a "next" track when nothing is queued. Two impls ship:
``LocalAutoplay`` (shuffle a folder of local audio files) and ``NullAutoplay``
(disabled). The :class:`AutoplayProvider` protocol keeps the engine agnostic.
"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Protocol

from app.core.logging_setup import get_logger
from app.music.models import Track, TrackSource

logger = get_logger(__name__)

_AUDIO_EXTS = {".mp3", ".m4a", ".opus", ".ogg", ".wav", ".flac", ".aac"}


class AutoplayProvider(Protocol):
    """Provides autoplay tracks when the user queue runs dry."""

    def next_track(self) -> Track | None: ...


class NullAutoplay:
    """Autoplay disabled — always returns None."""

    def next_track(self) -> Track | None:
        return None


class LocalAutoplay:
    """Shuffle-plays audio files found under a directory.

    ``rng`` is injectable so tests are deterministic (module-level randomness is
    avoided elsewhere by design).
    """

    def __init__(self, songs_dir: str | Path, *, rng: random.Random | None = None) -> None:
        self._dir = Path(songs_dir)
        self._rng = rng or random.Random()
        self._order: list[Path] = []
        self._warned_missing = False

    def _refill(self) -> None:
        if not self._dir.is_dir():
            if not self._warned_missing:  # warn once, not every tick (avoid log spam)
                logger.warning("autoplay dir does not exist: %s", self._dir)
                self._warned_missing = True
            self._order = []
            return
        self._warned_missing = False
        files = [p for p in self._dir.iterdir() if p.suffix.lower() in _AUDIO_EXTS]
        self._rng.shuffle(files)
        self._order = files

    def next_track(self) -> Track | None:
        if not self._order:
            self._refill()
        if not self._order:
            return None
        path = self._order.pop(0)
        return Track(
            title=path.stem,
            source=TrackSource.LOCAL,
            requested_by="",
            path=str(path),
            is_autoplay=True,
        )
