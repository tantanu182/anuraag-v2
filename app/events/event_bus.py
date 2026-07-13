"""The Event Bus — the single communication spine of the bot.

Everything in the system talks through this bus. A component *publishes* an
event; zero or more *subscribers* react. No component holds a direct reference
to another feature module, which is what keeps the architecture decoupled and
prevents the tangled call-graph that made V1 unstable.

Concurrency model (Milestone 1 decision: async / asyncio)
---------------------------------------------------------
* Handlers run as coroutines on a **single event loop**. Keeping all state
  changes on one loop removes a whole class of races by construction.
* Blocking work (device UI, VLC, yt-dlp — later milestones) will run in worker
  threads and feed results back onto the loop via :meth:`publish_threadsafe`,
  which hops onto the loop with ``call_soon_threadsafe``. Handlers therefore
  never run on a foreign thread.

Reliability policy (fixes V1's "difficult debugging")
-----------------------------------------------------
* Handlers are dispatched concurrently and **isolated**: if one raises, the
  others still run to completion.
* A raised handler is logged *with a full traceback* and re-published as an
  :class:`~app.events.event_types.ErrorOccurred` event — never silently
  swallowed. Recursion is guarded so a failing ErrorOccurred handler cannot
  loop forever.
* The bus holds no unbounded state; only the subscription registry.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Awaitable, Callable

from app.events.event_types import BaseEvent, ErrorOccurred

logger = logging.getLogger(__name__)

Handler = Callable[[BaseEvent], "Awaitable[None] | None"]
Clock = Callable[[], datetime]
IdFactory = Callable[[], str]


def _default_clock() -> datetime:
    return datetime.now(timezone.utc)


def _default_id_factory() -> str:
    return uuid.uuid4().hex


class EventBus:
    """Async publish/subscribe hub with subclass-aware dispatch.

    Parameters
    ----------
    clock:
        Returns the timestamp stamped onto published events. Injectable so
        tests can make timestamps deterministic. Defaults to UTC ``now``.
    id_factory:
        Returns the ``event_id`` stamped onto published events. Injectable for
        deterministic tests. Defaults to a random uuid4 hex.

    Notes
    -----
    The bus does not own an event loop. It is created synchronously (e.g. in the
    DI container) and used from within ``asyncio.run(...)``. :meth:`publish` must
    be awaited from the loop; :meth:`publish_threadsafe` may be called from any
    thread.
    """

    def __init__(
        self,
        *,
        clock: Clock | None = None,
        id_factory: IdFactory | None = None,
    ) -> None:
        # Map of subscribed type -> list of handlers. Dispatch matches an event
        # against every registered type that is the event's class OR a
        # superclass of it, so subscribing to BaseEvent receives everything.
        self._subscribers: dict[type[BaseEvent], list[Handler]] = defaultdict(list)
        self._clock: Clock = clock or _default_clock
        self._id_factory: IdFactory = id_factory or _default_id_factory
        # Guards against an ErrorOccurred handler that itself raises causing an
        # infinite publish loop.
        self._in_error_dispatch = False

    # -- subscription ------------------------------------------------------

    def subscribe(
        self, event_type: type[BaseEvent], handler: Handler
    ) -> Callable[[], None]:
        """Register ``handler`` for ``event_type`` (and its subclasses).

        Returns a zero-arg ``unsubscribe`` callable so callers can tear down a
        subscription without needing to hold onto the exact handler reference.
        """
        if not (isinstance(event_type, type) and issubclass(event_type, BaseEvent)):
            raise TypeError(
                f"event_type must be a BaseEvent subclass, got {event_type!r}"
            )
        self._subscribers[event_type].append(handler)
        logger.debug(
            "subscribed handler=%s to event=%s",
            getattr(handler, "__qualname__", repr(handler)),
            event_type.__name__,
        )

        def _unsubscribe() -> None:
            self.unsubscribe(event_type, handler)

        return _unsubscribe

    def unsubscribe(self, event_type: type[BaseEvent], handler: Handler) -> None:
        """Remove a previously-registered handler. Idempotent."""
        handlers = self._subscribers.get(event_type)
        if not handlers:
            return
        try:
            handlers.remove(handler)
        except ValueError:
            return
        if not handlers:
            del self._subscribers[event_type]

    # -- publishing --------------------------------------------------------

    def _stamp(self, event: BaseEvent) -> BaseEvent:
        """Return ``event`` with ``event_id``/``timestamp`` filled in.

        Events are frozen, so we build a copy with the missing identity fields
        populated. Fields already set by the caller are preserved.
        """
        from dataclasses import replace

        updates: dict[str, object] = {}
        if not event.event_id:
            updates["event_id"] = self._id_factory()
        # A caller-provided timestamp is kept; otherwise stamp with the clock.
        # (The dataclass default_factory already set one at construction; we
        # override only to honour an injected clock for determinism.)
        updates["timestamp"] = event.timestamp or self._clock()
        return replace(event, **updates)

    def _matching_handlers(self, event: BaseEvent) -> list[Handler]:
        """All handlers whose subscribed type is the event's class or a base."""
        matched: list[Handler] = []
        for event_type, handlers in self._subscribers.items():
            if isinstance(event, event_type):
                matched.extend(handlers)
        return matched

    async def publish(self, event: BaseEvent) -> BaseEvent:
        """Dispatch ``event`` to all matching handlers concurrently.

        Handlers are isolated: one raising does not prevent the others from
        running. Returns the stamped event (with ``event_id``/``timestamp``) so
        callers can log or correlate it.
        """
        stamped = self._stamp(event)
        handlers = self._matching_handlers(stamped)
        if not handlers:
            logger.debug("no subscribers for event=%s", stamped.name)
            return stamped

        results = await asyncio.gather(
            *(self._invoke(handler, stamped) for handler in handlers),
            return_exceptions=True,
        )
        await self._report_failures(handlers, stamped, results)
        return stamped

    async def _invoke(self, handler: Handler, event: BaseEvent) -> None:
        """Call a handler, awaiting it if it is a coroutine function."""
        result = handler(event)
        if inspect.isawaitable(result):
            await result

    async def _report_failures(
        self,
        handlers: list[Handler],
        event: BaseEvent,
        results: list[object],
    ) -> None:
        """Log each handler exception and surface it as ErrorOccurred."""
        for handler, result in zip(handlers, results):
            if not isinstance(result, BaseException):
                continue
            where = getattr(handler, "__qualname__", repr(handler))
            logger.error(
                "handler %s failed for event=%s (%s)",
                where,
                event.name,
                event.event_id,
                exc_info=result,
            )
            # Surface the failure as an event — but never let an ErrorOccurred
            # handler that itself fails trigger an infinite loop.
            if isinstance(event, ErrorOccurred) or self._in_error_dispatch:
                continue
            self._in_error_dispatch = True
            try:
                await self.publish(
                    ErrorOccurred(
                        error=repr(result),
                        where=where,
                        correlation_id=event.correlation_id,
                        source="event_bus",
                    )
                )
            finally:
                self._in_error_dispatch = False

    def publish_nowait(self, event: BaseEvent) -> None:
        """Fire-and-forget publish from *within* the running loop.

        Schedules :meth:`publish` as a task. Use when a synchronous callback on
        the loop needs to publish without awaiting.
        """
        loop = asyncio.get_running_loop()
        loop.create_task(self.publish(event))

    def publish_threadsafe(
        self, event: BaseEvent, loop: asyncio.AbstractEventLoop
    ) -> None:
        """Publish from a **worker thread** onto the bus's event loop.

        Later milestones run blocking device/VLC/yt-dlp work in threads; this is
        how those threads hand results back to the single-loop world without
        touching shared state directly. ``loop`` is the loop the bus runs on
        (captured by the caller via ``asyncio.get_running_loop()``).
        """
        loop.call_soon_threadsafe(self.publish_nowait, event)

    # -- introspection (useful for diagnostics/tests) ----------------------

    def subscriber_count(self, event_type: type[BaseEvent] | None = None) -> int:
        """Number of registered handlers, total or for one exact type."""
        if event_type is None:
            return sum(len(h) for h in self._subscribers.values())
        return len(self._subscribers.get(event_type, []))
