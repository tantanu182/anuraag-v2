"""Tests for the Event Bus — the reliability-critical spine of the system."""

from __future__ import annotations

import asyncio
import threading
from datetime import datetime, timezone

import pytest

from app.events.event_bus import EventBus
from app.events.event_types import AppStarted, BaseEvent, ErrorOccurred, Heartbeat


@pytest.mark.asyncio
async def test_subscribe_and_publish_delivers():
    bus = EventBus()
    received: list[BaseEvent] = []
    bus.subscribe(AppStarted, lambda e: received.append(e))

    await bus.publish(AppStarted())

    assert len(received) == 1
    assert isinstance(received[0], AppStarted)


@pytest.mark.asyncio
async def test_multiple_handlers_all_fire():
    bus = EventBus()
    calls: list[str] = []
    bus.subscribe(Heartbeat, lambda e: calls.append("a"))
    bus.subscribe(Heartbeat, lambda e: calls.append("b"))

    await bus.publish(Heartbeat())

    assert sorted(calls) == ["a", "b"]


@pytest.mark.asyncio
async def test_async_and_sync_handlers_both_supported():
    bus = EventBus()
    seen: list[str] = []

    async def async_handler(_e):
        seen.append("async")

    bus.subscribe(AppStarted, async_handler)
    bus.subscribe(AppStarted, lambda e: seen.append("sync"))

    await bus.publish(AppStarted())

    assert sorted(seen) == ["async", "sync"]


@pytest.mark.asyncio
async def test_subclass_matching_baseevent_receives_everything():
    bus = EventBus()
    seen: list[str] = []
    bus.subscribe(BaseEvent, lambda e: seen.append(e.name))

    await bus.publish(AppStarted())
    await bus.publish(Heartbeat())

    assert seen == ["AppStarted", "Heartbeat"]


@pytest.mark.asyncio
async def test_exact_subscription_does_not_receive_siblings():
    bus = EventBus()
    seen: list[str] = []
    bus.subscribe(AppStarted, lambda e: seen.append(e.name))

    await bus.publish(Heartbeat())  # different concrete type

    assert seen == []


@pytest.mark.asyncio
async def test_handler_error_is_isolated_and_reported():
    bus = EventBus()
    good_ran = []
    errors: list[ErrorOccurred] = []

    def failing(_e):
        raise RuntimeError("boom")

    bus.subscribe(AppStarted, failing)
    bus.subscribe(AppStarted, lambda e: good_ran.append(True))
    bus.subscribe(ErrorOccurred, lambda e: errors.append(e))

    await bus.publish(AppStarted())

    # The sibling handler still ran despite the other raising.
    assert good_ran == [True]
    # The failure surfaced as an ErrorOccurred event.
    assert len(errors) == 1
    assert "boom" in errors[0].error
    assert "failing" in errors[0].where


@pytest.mark.asyncio
async def test_failing_error_handler_does_not_recurse_forever():
    bus = EventBus()

    def failing_error_handler(_e):
        raise RuntimeError("error handler itself failed")

    bus.subscribe(ErrorOccurred, failing_error_handler)
    bus.subscribe(AppStarted, lambda e: (_ for _ in ()).throw(ValueError("x")))

    # Must return, not hang / stack-overflow.
    await asyncio.wait_for(bus.publish(AppStarted()), timeout=2.0)


@pytest.mark.asyncio
async def test_unsubscribe_stops_delivery():
    bus = EventBus()
    seen: list[int] = []
    unsub = bus.subscribe(Heartbeat, lambda e: seen.append(1))

    await bus.publish(Heartbeat())
    unsub()
    await bus.publish(Heartbeat())

    assert seen == [1]


@pytest.mark.asyncio
async def test_publish_stamps_deterministic_id_and_timestamp():
    fixed = datetime(2026, 1, 1, tzinfo=timezone.utc)
    bus = EventBus(clock=lambda: fixed, id_factory=lambda: "fixed-id")
    captured: list[BaseEvent] = []
    bus.subscribe(AppStarted, lambda e: captured.append(e))

    # Construct with empty timestamp sentinel so the injected clock is used.
    stamped = await bus.publish(AppStarted(timestamp=None))  # type: ignore[arg-type]

    assert stamped.event_id == "fixed-id"
    assert captured[0].event_id == "fixed-id"
    assert captured[0].timestamp == fixed


@pytest.mark.asyncio
async def test_publish_threadsafe_from_worker_thread():
    bus = EventBus()
    loop = asyncio.get_running_loop()
    got = asyncio.Event()
    seen: list[BaseEvent] = []

    def handler(e):
        seen.append(e)
        loop.call_soon_threadsafe(got.set)

    bus.subscribe(Heartbeat, handler)

    def worker():
        bus.publish_threadsafe(Heartbeat(sequence=7), loop)

    threading.Thread(target=worker).start()
    await asyncio.wait_for(got.wait(), timeout=2.0)

    assert len(seen) == 1
    assert isinstance(seen[0], Heartbeat)


@pytest.mark.asyncio
async def test_subscriber_count():
    bus = EventBus()
    assert bus.subscriber_count() == 0
    bus.subscribe(AppStarted, lambda e: None)
    bus.subscribe(Heartbeat, lambda e: None)
    assert bus.subscriber_count() == 2
    assert bus.subscriber_count(AppStarted) == 1
