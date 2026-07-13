"""Application lifecycle runner.

:class:`AppRunner` owns the run loop. As of Milestone 4 it starts the full
runtime pipeline: connect the device, then run the reader's poll loop (the reader
publishes ``MessageReceived``; the dispatcher and sender are already subscribed
via the container). It announces startup/shutdown as lifecycle events and drains
cleanly.

If the device cannot be connected, startup aborts gracefully (publishing
``AppStopping``) rather than crashing.
"""

from __future__ import annotations

import asyncio

from app.core.container import Container
from app.core.logging_setup import get_logger
from app.events.command import SendMessageRequested
from app.events.event_types import AppStarted, AppStopping, Heartbeat
from app.wakie.device_session import DeviceConnectionError

logger = get_logger(__name__)


class AppRunner:
    """Drives startup, the runtime pipeline, and graceful shutdown."""

    def __init__(self, container: Container, *, heartbeat_interval: float = 30.0) -> None:
        self._container = container
        self._heartbeat_interval = heartbeat_interval
        self._shutdown = asyncio.Event()
        self._tasks: list[asyncio.Task[None]] = []
        self._reason = "requested"

    async def run(self) -> None:
        """Connect, run the pipeline until shutdown, then tear down."""
        bus = self._container.bus
        logger.info("application starting")
        await bus.publish(AppStarted(source="lifecycle"))

        try:
            await self._container.device.connect()
        except DeviceConnectionError as exc:
            logger.error("cannot start: %s", exc)
            self._reason = "device-connection-failed"
            await self._teardown(self._reason)
            return

        running = lambda: not self._shutdown.is_set()  # noqa: E731
        self._tasks.append(
            asyncio.create_task(self._heartbeat_loop(), name="heartbeat")
        )
        self._tasks.append(
            asyncio.create_task(self._container.reader.run(running), name="reader")
        )
        self._tasks.append(
            asyncio.create_task(self._container.engine.run(running), name="engine")
        )
        mode = "DRY-RUN (no messages will be sent)" if self._container.sender.dry_run else "LIVE"
        logger.info("pipeline running [%s]", mode)

        await self._announce(self._container.config.messages.startup)

        try:
            await self._shutdown.wait()
        except asyncio.CancelledError:
            self._reason = "cancelled"
            logger.info("run cancelled")
            raise
        finally:
            await self._teardown(self._reason)

    async def _heartbeat_loop(self) -> None:
        bus = self._container.bus
        sequence = 0
        try:
            while not self._shutdown.is_set():
                await bus.publish(Heartbeat(sequence=sequence, source="lifecycle"))
                sequence += 1
                await asyncio.sleep(self._heartbeat_interval)
        except asyncio.CancelledError:
            pass

    async def _announce(self, text: str) -> None:
        """Post a lifecycle message to chat (skipped if empty).

        Publishing awaits the sender, so a shutdown announcement finishes sending
        before the device is disconnected.
        """
        if not text:
            return
        try:
            await self._container.bus.publish(
                SendMessageRequested(text=text, source="lifecycle")
            )
        except Exception:  # noqa: BLE001 - an announcement must never block shutdown
            logger.warning("failed to post lifecycle message", exc_info=True)

    async def _teardown(self, reason: str) -> None:
        logger.info("application stopping (reason=%s)", reason)
        # Say goodbye while the device is still connected and the loop is alive.
        if self._container.device.is_connected:
            await self._announce(self._container.config.messages.shutdown)
        self._shutdown.set()
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._tasks.clear()
        await self._container.device.disconnect(reason=reason)
        await self._container.bus.publish(AppStopping(reason=reason, source="lifecycle"))
        logger.info("application stopped")

    def request_shutdown(self, reason: str = "requested") -> None:
        """Signal the run loop to begin a graceful shutdown."""
        logger.debug("shutdown requested (reason=%s)", reason)
        self._reason = reason
        self._shutdown.set()

    @property
    def reason(self) -> str:
        return self._reason
