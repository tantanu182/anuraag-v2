"""Tests for AppRunner startup/shutdown announcements (fake container)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from app.core.config import load_config
from app.core.lifecycle import AppRunner
from app.events.command import SendMessageRequested
from app.events.event_bus import EventBus


class _FakeDevice:
    def __init__(self, *, connect_ok=True):
        self._connect_ok = connect_ok
        self.connected = False

    async def connect(self):
        if not self._connect_ok:
            from app.wakie.device_session import DeviceConnectionError

            raise DeviceConnectionError("no device")
        self.connected = True

    async def disconnect(self, reason="requested"):
        self.connected = False

    @property
    def is_connected(self):
        return self.connected


class _FakeLoop:
    """Stands in for reader/engine: runs until cancelled."""

    async def run(self, should_continue):
        while should_continue():
            await asyncio.sleep(0.005)


def _container(environ=None, connect_ok=True):
    config = load_config(None, environ=environ or {})
    bus = EventBus()
    sends: list[SendMessageRequested] = []
    bus.subscribe(SendMessageRequested, sends.append)
    container = SimpleNamespace(
        config=config,
        bus=bus,
        device=_FakeDevice(connect_ok=connect_ok),
        reader=_FakeLoop(),
        engine=_FakeLoop(),
        sender=SimpleNamespace(dry_run=True),
    )
    return container, sends


@pytest.mark.asyncio
async def test_startup_and_shutdown_messages_are_sent():
    container, sends = _container()
    runner = AppRunner(container, heartbeat_interval=100)
    task = asyncio.create_task(runner.run())
    await asyncio.sleep(0.05)

    # Startup announced once connected.
    assert any("online" in s.text for s in sends)

    runner.request_shutdown("test")
    await asyncio.wait_for(task, timeout=2)

    texts = [s.text for s in sends]
    assert any("online" in t for t in texts)
    assert any("offline" in t for t in texts)


@pytest.mark.asyncio
async def test_messages_disabled_when_empty():
    container, sends = _container(
        environ={"WAKIE_MESSAGES__STARTUP": "", "WAKIE_MESSAGES__SHUTDOWN": ""}
    )
    runner = AppRunner(container, heartbeat_interval=100)
    task = asyncio.create_task(runner.run())
    await asyncio.sleep(0.05)
    runner.request_shutdown("test")
    await asyncio.wait_for(task, timeout=2)
    assert sends == []


@pytest.mark.asyncio
async def test_no_shutdown_message_if_device_never_connected():
    container, sends = _container(connect_ok=False)
    runner = AppRunner(container, heartbeat_interval=100)
    await asyncio.wait_for(runner.run(), timeout=2)  # aborts on connect failure
    # Never connected -> no startup and no shutdown announcement.
    assert sends == []
