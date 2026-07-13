"""Device lifecycle events (Milestone 2).

Published by :class:`app.wakie.device_session.DeviceSession` and consumed by any
component that cares whether the Android device/LDPlayer connection is up. Living
in the ``events`` layer keeps them a shared contract: a subscriber never has to
import the ``wakie`` package to react to a device event.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.events.event_types import BaseEvent


@dataclass(frozen=True, slots=True)
class DeviceConnected(BaseEvent):
    """A uiautomator2 connection to the device was established."""

    serial: str = ""
    model: str = ""
    sdk: int = 0
    width: int = 0
    height: int = 0


@dataclass(frozen=True, slots=True)
class DeviceConnectionFailed(BaseEvent):
    """Connecting to the device failed. ``error`` is the ``repr`` of the cause."""

    serial: str = ""
    error: str = ""


@dataclass(frozen=True, slots=True)
class DeviceLost(BaseEvent):
    """The device connection was closed or detected as gone.

    ``reason`` distinguishes a deliberate ``"requested"`` disconnect from a
    health-check failure.
    """

    serial: str = ""
    reason: str = ""
