"""Playback → chat notifications (Milestone 6-9).

Subscribes to music domain events and turns the interesting ones into
``SendMessageRequested`` so the room sees "Now playing …". This keeps the
playback engine decoupled from chat: the engine publishes facts, this service
decides what (if anything) to announce — and stays silent when muted.
"""

from __future__ import annotations

from app.core.logging_setup import get_logger
from app.core.state import BotState
from app.events.command import SendMessageRequested
from app.events.event_bus import EventBus
from app.events.music import PlaybackStarted, QueueEmpty

logger = get_logger(__name__)


class NotificationService:
    """Announces playback events to chat unless the bot is muted."""

    def __init__(self, bus: EventBus, state: BotState) -> None:
        self._bus = bus
        self._state = state
        bus.subscribe(PlaybackStarted, self._on_started)
        bus.subscribe(QueueEmpty, self._on_empty)

    async def _on_started(self, event: PlaybackStarted) -> None:
        if self._state.muted:
            return
        tag = " (autoplay)" if event.is_autoplay else ""
        by = f" — requested by {event.requested_by}" if event.requested_by else ""
        await self._announce(f"▶ Now playing: {event.title}{tag}{by}")

    async def _on_empty(self, event: QueueEmpty) -> None:
        if self._state.muted:
            return
        await self._announce("Queue is empty. Add a song with /add <name>.")

    async def _announce(self, text: str) -> None:
        await self._bus.publish(SendMessageRequested(text=text, source="notifications"))
