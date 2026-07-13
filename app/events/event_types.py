"""Event vocabulary for the Wakie Music Bot.

Every cross-component message in the system is one of these events. The Event
Bus (:mod:`app.events.event_bus`) is the *only* channel through which components
communicate — Reader never calls Queue, Queue never calls Reader; they publish
and subscribe to the events defined here.

Design rules
------------
* ``events`` depends on **nothing** app-specific. It is the pure vocabulary at
  the bottom of the dependency graph, so any layer may import it.
* Every event is an immutable (``frozen``) dataclass carrying an ``event_id``
  and a ``timestamp``. Immutability means an event handed to five subscribers
  cannot be mutated by one of them under the others.
* This module holds *system / lifecycle* events. Domain events are added, one
  cohesive module per subsystem, in the milestone that introduces them — e.g.
  device events in :mod:`app.events.device` (Milestone 2). They all live in the
  ``events`` layer on purpose: an event is a **shared contract** between
  modules, so keeping every event here lets a subscriber in one feature package
  react to another's events *without importing that package*. That is what
  upholds the rule "feature modules never import each other".
* Domain events named in the project spec (``MessageReceived``,
  ``CommandParsed``, ``SongQueued``, ``PlaybackStarted``, ``PlaybackFinished``,
  ``QueueEmpty``, ``RoomClosed``) are deliberately **not** defined until the
  milestone that emits them, because their fields depend on that design.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable


def _default_timestamp() -> datetime:
    """Timezone-aware UTC now. Overridable via the bus's injected clock."""
    return datetime.now(timezone.utc)


@dataclass(frozen=True, slots=True)
class BaseEvent:
    """Root of every event in the system.

    Subscribers may subscribe to :class:`BaseEvent` itself to receive *every*
    event (used by the audit/logging subscriber). Subscribing to a concrete
    subclass receives only that subclass.

    Attributes
    ----------
    event_id:
        Unique identifier for this event instance. Stamped by the Event Bus at
        publish time so it can be made deterministic in tests.
    timestamp:
        UTC time the event was created. Stamped by the bus for the same reason.
    correlation_id:
        Optional id tying together a chain of events that stem from a single
        origin (e.g. one chat message → one command → one queued song). Enables
        end-to-end tracing across loosely-coupled components.
    source:
        Optional human-readable name of the component that emitted the event.
    """

    event_id: str = ""
    timestamp: datetime = field(default_factory=_default_timestamp)
    correlation_id: str | None = None
    source: str | None = None

    @property
    def name(self) -> str:
        """Short event name (the class name) for logging/audit."""
        return type(self).__name__


# --- System / lifecycle events (Milestone 1) --------------------------------


@dataclass(frozen=True, slots=True)
class AppStarted(BaseEvent):
    """Published once, after the application has fully initialised."""


@dataclass(frozen=True, slots=True)
class AppStopping(BaseEvent):
    """Published once, when a graceful shutdown has begun.

    ``reason`` records why shutdown was triggered (e.g. ``"keyboard-interrupt"``
    or ``"signal"``) for the shutdown audit trail.
    """

    reason: str = "unspecified"


@dataclass(frozen=True, slots=True)
class Heartbeat(BaseEvent):
    """Periodic liveness signal proving the event loop is alive.

    ``sequence`` increments once per heartbeat so gaps are visible in the log.
    """

    sequence: int = 0


@dataclass(frozen=True, slots=True)
class ErrorOccurred(BaseEvent):
    """Emitted by the Event Bus when a subscriber handler raises.

    This is how failures become *visible* instead of being silently swallowed
    (the root cause of V1's "difficult debugging"). Any component may also
    publish it to surface a non-fatal error.

    Attributes
    ----------
    error:
        String form of the exception (``repr``).
    where:
        Where the error happened — e.g. the failing handler's qualified name.
    """

    error: str = ""
    where: str = ""


# A convenience alias for callers that want to type an event handler.
EventHandler = Callable[[BaseEvent], "object"]
"""Signature of an event handler: ``(event) -> None | Awaitable[None]``.

Both plain callables and coroutine functions are accepted by the bus.
"""
