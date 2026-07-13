"""Device session — the single owner of the uiautomator2 connection.

Everything that touches the Android device/LDPlayer goes through one shared
:class:`DeviceSession`. It connects, reports diagnostics, and disconnects,
publishing device lifecycle events on the bus. It does **not** read messages or
send anything — that arrives in later milestones (M3+). Keeping one owner of the
u2 handle is what lets us serialise device access on the event loop and avoid
V1's interleaved-reads/sends races.

Design notes
------------
* All blocking u2 calls run in a worker thread via ``asyncio.to_thread`` so the
  event loop never stalls.
* ``uiautomator2`` is imported lazily (only when actually connecting), so the
  rest of the app — and the whole test suite — imports without the dependency or
  a running device.
* The connector is injectable, so tests drive a fake device with no hardware.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Callable

from app.core.config import AppConfig
from app.core.logging_setup import get_logger
from app.events.device import DeviceConnected, DeviceConnectionFailed, DeviceLost
from app.events.event_bus import EventBus

logger = get_logger(__name__)

#: A connector takes a serial and returns a connected uiautomator2 device handle.
Connector = Callable[[str], Any]


class DeviceError(Exception):
    """Base class for device-session errors."""


class DeviceConnectionError(DeviceError):
    """Raised when a connection attempt fails."""


class DeviceNotConnected(DeviceError):
    """Raised when the raw device is accessed before connecting."""


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    """A snapshot of device diagnostics (a value object, not an event)."""

    serial: str
    model: str
    sdk: int
    width: int
    height: int
    current_package: str | None
    wakie_installed: bool
    wakie_running: bool


def _default_connector(serial: str) -> Any:
    """Connect to a device via uiautomator2 (imported lazily)."""
    import uiautomator2 as u2  # noqa: PLC0415 - deferred so import stays optional

    return u2.connect(serial)


class DeviceSession:
    """Owns the uiautomator2 connection and reports device diagnostics.

    Parameters
    ----------
    config:
        Application config; ``config.device`` supplies serial and package.
    bus:
        Event Bus for publishing device lifecycle events.
    connector:
        Callable that returns a connected device for a serial. Defaults to
        :func:`_default_connector`; inject a fake in tests.
    """

    def __init__(
        self,
        config: AppConfig,
        bus: EventBus,
        *,
        connector: Connector | None = None,
    ) -> None:
        self._config = config
        self._bus = bus
        self._connector = connector or _default_connector
        self._device: Any | None = None

    # -- state -------------------------------------------------------------

    @property
    def is_connected(self) -> bool:
        return self._device is not None

    @property
    def device(self) -> Any:
        """The raw uiautomator2 handle (for use by wakie-layer modules only)."""
        if self._device is None:
            raise DeviceNotConnected("device session is not connected")
        return self._device

    # -- lifecycle ---------------------------------------------------------

    async def connect(self) -> DeviceInfo:
        """Connect to the device and publish :class:`DeviceConnected`.

        Raises :class:`DeviceConnectionError` (after publishing
        :class:`DeviceConnectionFailed`) if the underlying connection fails.
        A device that is reachable but does not have Wakie installed is *not* a
        failure — it connects and reports ``wakie_installed=False``.
        """
        serial = self._config.device.serial
        logger.info("connecting to device serial=%s", serial)
        try:
            device = await asyncio.to_thread(self._connector, serial)
            info = await asyncio.to_thread(self._gather_info, device)
        except Exception as exc:  # noqa: BLE001 - surfaced as an event + raised
            logger.error("device connection failed serial=%s: %r", serial, exc)
            await self._bus.publish(
                DeviceConnectionFailed(
                    serial=serial, error=repr(exc), source="device_session"
                )
            )
            raise DeviceConnectionError(
                f"could not connect to device {serial!r}: {exc}"
            ) from exc

        self._device = device
        logger.info(
            "connected serial=%s model=%s sdk=%s %sx%s wakie_installed=%s",
            info.serial,
            info.model,
            info.sdk,
            info.width,
            info.height,
            info.wakie_installed,
        )
        await self._bus.publish(
            DeviceConnected(
                serial=info.serial,
                model=info.model,
                sdk=info.sdk,
                width=info.width,
                height=info.height,
                source="device_session",
            )
        )
        return info

    async def diagnostics(self) -> DeviceInfo:
        """Return a fresh :class:`DeviceInfo` snapshot (requires connection)."""
        device = self.device
        return await asyncio.to_thread(self._gather_info, device)

    async def disconnect(self, reason: str = "requested") -> None:
        """Drop the connection and publish :class:`DeviceLost`. Idempotent."""
        if self._device is None:
            return
        serial = self._config.device.serial
        logger.info("disconnecting device serial=%s reason=%s", serial, reason)
        self._device = None
        await self._bus.publish(
            DeviceLost(serial=serial, reason=reason, source="device_session")
        )

    # -- diagnostics gathering (runs in a worker thread) -------------------

    def _gather_info(self, device: Any) -> DeviceInfo:
        """Collect a DeviceInfo from a device handle, tolerating missing fields.

        Each attribute is read defensively: a device/u2 version that lacks one
        field yields a default rather than failing the whole diagnostic.
        """
        package = self._config.device.package
        info: dict[str, Any] = _safe(lambda: dict(device.info), {})

        serial = _safe(lambda: str(device.serial), None) or self._config.device.serial
        sdk = int(info.get("sdkInt", 0) or 0)
        width = int(info.get("displayWidth", 0) or 0)
        height = int(info.get("displayHeight", 0) or 0)
        current_package = info.get("currentPackageName")

        model = (
            _safe(lambda: str(device.device_info.get("model")), None)
            or info.get("productName")
            or "unknown"
        )

        wakie_installed = self._is_installed(device, package)
        wakie_running = current_package == package

        return DeviceInfo(
            serial=serial,
            model=str(model),
            sdk=sdk,
            width=width,
            height=height,
            current_package=current_package,
            wakie_installed=wakie_installed,
            wakie_running=wakie_running,
        )

    @staticmethod
    def _is_installed(device: Any, package: str) -> bool:
        """Best-effort check whether ``package`` is installed on the device."""
        # Prefer app_info (raises if absent); fall back to app_list membership.
        try:
            device.app_info(package)
            return True
        except Exception:  # noqa: BLE001 - not installed / unsupported
            pass
        apps = _safe(lambda: list(device.app_list()), None)
        if apps is not None:
            return package in apps
        return False


def _safe(fn: Callable[[], Any], default: Any) -> Any:
    """Run ``fn`` returning ``default`` on any exception (diagnostics only)."""
    try:
        return fn()
    except Exception:  # noqa: BLE001 - diagnostics must never crash
        return default
