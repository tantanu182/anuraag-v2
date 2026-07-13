"""Message reader — turns UI snapshots into MessageReceived events.

Pipeline per poll (mirrors the project spec):

    dump hierarchy  ->  extract bubbles  ->  drop self messages
        ->  viewport-diff (emit only new)  ->  publish MessageReceived

The reader owns no queue, parses no commands, and calls no other feature module;
it only reads the device (via :class:`~app.wakie.device_session.DeviceSession`)
and publishes on the bus. Blocking ``dump_hierarchy`` runs in a worker thread.

Adaptive polling: after a poll that finds new messages the loop waits only
``polling.active_interval`` before polling again (catch bursts); when idle it
waits ``polling.interval``. This shrinks the between-poll gap that lost messages
in V1 (#1/#2) without hammering the device while the room is quiet.
"""

from __future__ import annotations

import asyncio
import inspect
from dataclasses import replace
from typing import Callable

from app.core.config import AppConfig
from app.core.logging_setup import get_logger
from app.events.event_bus import EventBus
from app.events.message import MessageReceived
from app.wakie.dedup import ViewportDiffer
from app.wakie.device_session import DeviceSession
from app.wakie.extractor import ChatExtractor
from app.wakie.message_model import ChatMessage
from app.wakie.self_filter import SelfMessageFilter
from app.wakie.ui_mapper import UiSelectors

logger = get_logger(__name__)

#: Returns the current hierarchy XML. Injectable for tests.
HierarchySource = Callable[[], str]

#: Given a resource-id, returns {bounds_string: true_text} from the accessibility
#: API (bypassing the lossy XML dump). Injectable for tests.
TextResolver = Callable[[str], "dict[str, str]"]


def _looks_corrupted(text: str) -> bool:
    """True if ``text`` shows the XML dump's emoji corruption (runs of dots).

    ``dump_hierarchy()`` replaces astral/emoji codepoints with dots, so a run of
    two or more dots is the signature of a name/message whose true text must be
    recovered via the accessibility API.
    """
    return ".." in text


def _bounds_key(bounds: dict) -> str:
    """Convert an accessibility bounds dict to the XML "[l,t][r,b]" form."""
    try:
        return f"[{bounds['left']},{bounds['top']}][{bounds['right']},{bounds['bottom']}]"
    except (KeyError, TypeError):
        return ""


class MessageReader:
    """Reads Wakie chat and publishes new, non-self messages on the bus."""

    def __init__(
        self,
        config: AppConfig,
        bus: EventBus,
        session: DeviceSession,
        *,
        selectors: UiSelectors | None = None,
        hierarchy_source: HierarchySource | None = None,
        text_resolver: TextResolver | None = None,
    ) -> None:
        self._config = config
        self._bus = bus
        self._session = session
        self._selectors = selectors or UiSelectors.for_package(config.device.package)
        self._extractor = ChatExtractor(self._selectors)
        self._self_filter = SelfMessageFilter(config.identity)
        self._differ = ViewportDiffer()
        # A hierarchy source lets tests feed scripted screens; production reads
        # from the connected device.
        self._hierarchy_source = hierarchy_source
        # Recovers true text for emoji-corrupted fields; defaults to the device
        # accessibility API. Injectable for tests.
        self._text_resolver = text_resolver

    async def poll_once(self) -> list[MessageReceived]:
        """Read the screen once and publish any newly discovered messages.

        Returns the list of events published (empty if nothing new). Never
        raises for a bad/empty dump — that is logged and treated as "no new".
        """
        xml = await self._read_hierarchy()
        raw = self._extractor.extract(xml)

        # Identity keys come from the RAW dump, which is deterministic across
        # polls. Emoji-name recovery is a second device call that can flip a
        # sender between "Siya.." and "Siya🌷" if the view scrolls mid-poll — so
        # it must NOT feed dedup, or the same command gets re-processed. Recovery
        # is used only for display / self-detection / permissions.
        keys = [m.content_key for m in raw]
        recovered = await self._recover_names(raw)

        # Drop the bot's own messages BEFORE diffing, keeping each display message
        # paired with its stable identity key.
        incoming = [
            (keys[i], recovered[i])
            for i in range(len(recovered))
            if not self._self_filter.is_own(recovered[i])
        ]

        new_indices = self._differ.diff([key for key, _ in incoming])
        events: list[MessageReceived] = []
        for idx in new_indices:
            key, msg = incoming[idx]
            event = await self._publish(msg, content_key=key)
            events.append(event)
        if events:
            logger.info("published %d new message(s)", len(events))
        return events

    async def run(self, should_continue: Callable[[], bool]) -> None:
        """Adaptive poll loop until ``should_continue()`` is False."""
        logger.info("message reader started")
        try:
            while should_continue():
                new = await self.poll_once()
                delay = (
                    self._config.polling.active_interval
                    if new
                    else self._config.polling.interval
                )
                await asyncio.sleep(delay)
        except asyncio.CancelledError:
            logger.info("message reader cancelled")
            raise
        finally:
            logger.info("message reader stopped")

    async def _recover_names(self, messages: list[ChatMessage]) -> list[ChatMessage]:
        """Replace dot-corrupted senders with their true text (emoji intact).

        Only runs when at least one sender looks corrupted, so the common case
        (plain Latin names) costs nothing extra.
        """
        if not any(_looks_corrupted(m.sender) for m in messages):
            return messages
        try:
            true_by_bounds = await self._resolve_true_text(self._selectors.username)
        except Exception as exc:  # noqa: BLE001 - recovery is best-effort
            logger.warning("name recovery failed: %r", exc)
            return messages
        if not true_by_bounds:
            return messages

        recovered: list[ChatMessage] = []
        for msg in messages:
            true = true_by_bounds.get(msg.sender_bounds)
            if _looks_corrupted(msg.sender) and true and true != msg.sender:
                logger.debug("recovered name %r -> %r", msg.sender, true)
                msg = replace(msg, sender=true)
            recovered.append(msg)
        return recovered

    async def _resolve_true_text(self, resource_id: str) -> dict[str, str]:
        """Return {bounds: true_text} for a resource id via the accessibility API."""
        if self._text_resolver is not None:
            result = self._text_resolver(resource_id)
            if inspect.isawaitable(result):  # pragma: no cover - defensive
                return await result
            return result
        if self._session is None:
            return {}
        return await asyncio.to_thread(self._sweep_true_text, resource_id)

    def _sweep_true_text(self, resource_id: str) -> dict[str, str]:
        """Query each element of ``resource_id`` for its real text + bounds."""
        device = self._session.device
        selector = device(resourceId=resource_id)
        result: dict[str, str] = {}
        for i in range(selector.count):
            try:
                info = device(resourceId=resource_id, instance=i).info
            except Exception:  # noqa: BLE001 - a detached node; skip it
                continue
            bounds = info.get("bounds") or {}
            key = _bounds_key(bounds)
            if key:
                result[key] = info.get("text", "") or ""
        return result

    async def _publish(self, msg: ChatMessage, *, content_key: str) -> MessageReceived:
        event = MessageReceived(
            sender=msg.sender,
            text=msg.text,
            content_key=content_key,  # stable raw-dump identity, not the recovered one
            quote_sender=msg.quote_sender,
            quote_text=msg.quote_text,
            time_label=msg.time_label,
            source="reader",
        )
        return await self._bus.publish(event)

    async def _read_hierarchy(self) -> str:
        """Fetch the current hierarchy XML (in a worker thread if from device)."""
        if self._hierarchy_source is not None:
            result = self._hierarchy_source()
            if inspect.isawaitable(result):  # pragma: no cover - defensive
                return await result
            return result
        device = self._session.device
        try:
            return await asyncio.to_thread(device.dump_hierarchy)
        except Exception as exc:  # noqa: BLE001 - a bad dump must not kill the loop
            logger.warning("hierarchy dump failed: %r", exc)
            return ""
