"""Music-domain events (Milestones 5-8).

Emitted by the music subsystem so any component (moderation, autoplay, a future
UI, audit) can react without importing the music package.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.events.event_types import BaseEvent


@dataclass(frozen=True, slots=True)
class SongQueued(BaseEvent):
    """A track was added to the user queue."""

    title: str = ""
    requested_by: str = ""
    position: int = 0


@dataclass(frozen=True, slots=True)
class PlaybackStarted(BaseEvent):
    """A track began playing."""

    title: str = ""
    requested_by: str = ""
    is_autoplay: bool = False


@dataclass(frozen=True, slots=True)
class PlaybackFinished(BaseEvent):
    """A track stopped playing.

    ``reason`` is one of ``"completed"``, ``"skipped"``, or ``"error"``.
    """

    title: str = ""
    reason: str = "completed"


@dataclass(frozen=True, slots=True)
class QueueEmpty(BaseEvent):
    """The user and autoplay queues are both empty and nothing is playing."""
