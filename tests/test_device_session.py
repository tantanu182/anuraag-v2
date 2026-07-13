"""Tests for DeviceSession using a fake uiautomator2 device (no hardware)."""

from __future__ import annotations

import pytest

from app.core.config import load_config
from app.events.device import DeviceConnected, DeviceConnectionFailed, DeviceLost
from app.events.event_bus import EventBus
from app.wakie.device_session import (
    DeviceConnectionError,
    DeviceInfo,
    DeviceNotConnected,
    DeviceSession,
)

PKG = "com.wakie.android"


class FakeDevice:
    """Minimal stand-in for a uiautomator2 device handle."""

    def __init__(
        self,
        *,
        serial="emulator-5554",
        current_package=PKG,
        installed=(PKG,),
    ):
        self.serial = serial
        self.info = {
            "sdkInt": 29,
            "displayWidth": 900,
            "displayHeight": 1600,
            "currentPackageName": current_package,
            "productName": "LDPlayer",
        }
        self.device_info = {"model": "LDPlayer-Model"}
        self._installed = set(installed)

    def app_info(self, package):
        if package not in self._installed:
            raise RuntimeError(f"{package} not installed")
        return {"packageName": package, "versionName": "1.0"}

    def app_list(self):
        return list(self._installed)


def _make(connector, environ=None):
    config = load_config(None, environ=environ or {})
    bus = EventBus()
    events: list = []
    bus.subscribe(DeviceConnected, events.append)
    bus.subscribe(DeviceConnectionFailed, events.append)
    bus.subscribe(DeviceLost, events.append)
    session = DeviceSession(config, bus, connector=connector)
    return session, events


@pytest.mark.asyncio
async def test_connect_returns_info_and_publishes_event():
    session, events = _make(lambda serial: FakeDevice(serial=serial))
    info = await session.connect()

    assert isinstance(info, DeviceInfo)
    assert info.serial == "emulator-5554"
    assert info.model == "LDPlayer-Model"
    assert info.sdk == 29
    assert (info.width, info.height) == (900, 1600)
    assert info.wakie_installed is True
    assert info.wakie_running is True
    assert session.is_connected

    connected = [e for e in events if isinstance(e, DeviceConnected)]
    assert len(connected) == 1
    assert connected[0].width == 900 and connected[0].height == 1600


@pytest.mark.asyncio
async def test_connect_failure_publishes_and_raises():
    def boom(serial):
        raise RuntimeError("adb offline")

    session, events = _make(boom)
    with pytest.raises(DeviceConnectionError):
        await session.connect()

    assert not session.is_connected
    failed = [e for e in events if isinstance(e, DeviceConnectionFailed)]
    assert len(failed) == 1
    assert "adb offline" in failed[0].error


@pytest.mark.asyncio
async def test_wakie_not_installed_is_not_a_failure():
    session, _ = _make(
        lambda serial: FakeDevice(current_package="com.android.launcher", installed=())
    )
    info = await session.connect()
    assert info.wakie_installed is False
    assert info.wakie_running is False
    assert session.is_connected  # connecting still succeeded


@pytest.mark.asyncio
async def test_diagnostics_requires_connection():
    session, _ = _make(lambda serial: FakeDevice())
    with pytest.raises(DeviceNotConnected):
        await session.diagnostics()

    await session.connect()
    info = await session.diagnostics()
    assert info.sdk == 29


@pytest.mark.asyncio
async def test_device_property_raises_before_connect():
    session, _ = _make(lambda serial: FakeDevice())
    with pytest.raises(DeviceNotConnected):
        _ = session.device


@pytest.mark.asyncio
async def test_disconnect_publishes_lost_and_is_idempotent():
    session, events = _make(lambda serial: FakeDevice())
    await session.connect()
    await session.disconnect(reason="test")
    assert not session.is_connected

    lost = [e for e in events if isinstance(e, DeviceLost)]
    assert len(lost) == 1
    assert lost[0].reason == "test"

    # Second disconnect is a no-op (no extra event).
    await session.disconnect()
    assert len([e for e in events if isinstance(e, DeviceLost)]) == 1


@pytest.mark.asyncio
async def test_gather_info_tolerates_missing_fields():
    class SparseDevice:
        serial = "x"
        info = {}  # missing everything

        def app_info(self, package):
            raise RuntimeError("no")

        def app_list(self):
            raise RuntimeError("no")

    session, _ = _make(lambda serial: SparseDevice())
    info = await session.connect()
    assert info.sdk == 0
    assert info.width == 0 and info.height == 0
    assert info.model == "unknown"
    assert info.wakie_installed is False
