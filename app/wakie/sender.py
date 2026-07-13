"""Message sender — the single place that types into and sends via the Wakie UI.

Subscribes to :class:`SendMessageRequested` and performs the send on the device.
Unlike V1's chat sender (fixed ``sleep()`` guesses and a hardcoded pixel region
for the send button — bug #8), this uses **explicit waits** for the input field
and send button to exist, and verifies the input cleared after sending.

* Sends are serialised with an ``asyncio.Lock`` so two replies never interleave
  mid-type.
* Blocking u2 calls run in a worker thread.
* **Dry-run mode** logs the would-be send and emits ``MessageSent(dry_run=True)``
  without touching the UI — so the full pipeline can be exercised live without
  posting into a real room.
"""

from __future__ import annotations

import asyncio

from app.core.config import AppConfig
from app.core.logging_setup import get_logger
from app.events.command import MessageSent, SendMessageRequested
from app.events.event_bus import EventBus
from app.wakie.device_session import DeviceSession
from app.wakie.ui_mapper import UiSelectors

logger = get_logger(__name__)


class SendError(Exception):
    """Raised when a UI send cannot be completed."""


class MessageSender:
    """Fulfils send requests by driving the Wakie chat input + send button."""

    def __init__(
        self,
        config: AppConfig,
        bus: EventBus,
        session: DeviceSession,
        *,
        selectors: UiSelectors | None = None,
        dry_run: bool = False,
    ) -> None:
        self._config = config
        self._bus = bus
        self._session = session
        self._sel = selectors or UiSelectors.for_package(config.device.package)
        self._dry_run = dry_run
        self._lock = asyncio.Lock()
        bus.subscribe(SendMessageRequested, self._on_send_requested)

    @property
    def dry_run(self) -> bool:
        return self._dry_run

    async def _on_send_requested(self, event: SendMessageRequested) -> None:
        text = event.text
        if not text:
            return
        async with self._lock:  # never interleave two sends
            if self._dry_run:
                logger.info("[dry-run] WOULD SEND: %r", text)
                await self._bus.publish(
                    MessageSent(text=text, dry_run=True, source="sender")
                )
                return
            try:
                await asyncio.to_thread(self._send_blocking, text)
            except Exception as exc:  # noqa: BLE001 - report, don't crash the loop
                logger.error("send failed for %r: %r", text, exc)
                return
            logger.info("sent: %r", text)
            await self._bus.publish(MessageSent(text=text, source="sender"))

    def _send_blocking(self, text: str) -> None:
        """Type ``text`` into the input and press send. Runs in a worker thread."""
        device = self._session.device
        timeout = self._config.sender.wait_timeout

        field = device(resourceId=self._sel.chat_input)
        if not field.wait(timeout=timeout):
            raise SendError("chat input field not found")
        field.set_text(text)

        button = self._find_send_button(device, timeout)
        if button is None:
            raise SendError("send button not found")
        button.click()

        if not self._wait_input_cleared(device):
            # The click may still have sent; log rather than retry-typing (which
            # risks a double send). Visible, not silent (fixes V1 #8/#9).
            logger.warning("input did not clear after send; treating as sent: %r", text)

    def _find_send_button(self, device, timeout: float):
        """Return the first existing send-button candidate, or None."""
        deadline_ids = self._sel.send_button_fallbacks or (self._sel.send_button,)
        # Wait for the primary once, then try fallbacks without extra waiting.
        primary = device(resourceId=self._sel.send_button)
        if primary.wait(timeout=timeout):
            return primary
        for rid in deadline_ids:
            candidate = device(resourceId=rid)
            if candidate.exists:
                return candidate
        return None

    def _wait_input_cleared(self, device) -> bool:
        """Poll (bounded) until the input is empty, confirming the send landed."""
        import time as _time  # local: worker-thread timing only

        field = device(resourceId=self._sel.chat_input)
        deadline = _time.monotonic() + self._config.sender.verify_cleared_timeout
        while _time.monotonic() < deadline:
            try:
                current = field.get_text() or ""
            except Exception:  # noqa: BLE001 - field may briefly detach
                current = ""
            if current.strip() == "":
                return True
            _time.sleep(0.1)
        return False
