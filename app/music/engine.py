"""Playback engine — the loop that advances the queue and drives the player (M6).

It polls the player status and, when nothing is playing, starts the next track
(user queue first, then an autoplay track if the queue is dry). It publishes
``PlaybackStarted`` / ``PlaybackFinished`` / ``QueueEmpty`` so the rest of the
system can react without touching the player.

A short *grace* window after starting a track prevents the transient IDLE state
VLC briefly reports right after ``play()`` from being mistaken for "finished"
(which would restart the track in a loop).
"""

from __future__ import annotations

import asyncio
import time
from typing import Callable

from app.core.config import AppConfig
from app.core.logging_setup import get_logger
from app.core.state import BotState
from app.events.event_bus import EventBus
from app.events.music import PlaybackFinished, PlaybackStarted, QueueEmpty
from app.music.autoplay import AutoplayProvider
from app.music.models import Track, TrackSource
from app.music.player import Player, PlaybackStatus
from app.music.queue import MusicQueue
from app.music.youtube import TrackResolver

logger = get_logger(__name__)

_ACTIVE = {PlaybackStatus.PLAYING, PlaybackStatus.BUFFERING, PlaybackStatus.PAUSED}


class PlaybackEngine:
    """Continuously advances playback based on the queue and player status."""

    def __init__(
        self,
        config: AppConfig,
        bus: EventBus,
        queue: MusicQueue,
        player: Player,
        resolver: TrackResolver,
        autoplay: AutoplayProvider,
        state: BotState,
        *,
        tick: float = 0.5,
        grace: float = 2.0,
        idle_threshold: int = 4,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._config = config
        self._bus = bus
        self._queue = queue
        self._player = player
        self._resolver = resolver
        self._autoplay = autoplay
        self._state = state
        self._tick = tick
        self._grace = grace
        # A track is only considered finished after this many *consecutive*
        # non-active polls, so a brief buffering/output blip mid-song is not
        # mistaken for the end of the track.
        self._idle_threshold = max(1, idle_threshold)
        self._clock = clock or time.monotonic
        self._grace_until = 0.0
        self._idle_polls = 0
        self._announced_empty = False

    async def run(self, should_continue: Callable[[], bool]) -> None:
        """Tick until ``should_continue()`` is False."""
        logger.info("playback engine started")
        try:
            while should_continue():
                try:
                    await self._step()
                except Exception:  # noqa: BLE001 - a step error must not kill the loop
                    logger.exception("playback step failed")
                await asyncio.sleep(self._tick)
        except asyncio.CancelledError:
            logger.info("playback engine cancelled")
            raise
        finally:
            logger.info("playback engine stopped")

    async def _step(self) -> None:
        if self._state.paused:
            return
        status = await asyncio.to_thread(self._player.status)
        if status in _ACTIVE:
            self._idle_polls = 0
            return
        # Ignore the transient post-start IDLE window.
        if self._clock() < self._grace_until:
            return

        snap = await self._queue.snapshot()
        if snap.current is not None:
            # A track is loaded but the player is non-active. Debounce: require
            # several consecutive non-active polls before calling it finished, so
            # a brief buffering/output blip mid-song doesn't cut it short. (ENDED
            # is terminal, so this only adds a small delay to normal advances.)
            self._idle_polls += 1
            if self._idle_polls < self._idle_threshold:
                logger.debug(
                    "player non-active (%s) with a track loaded, poll %d/%d — waiting",
                    status.value, self._idle_polls, self._idle_threshold,
                )
                return
            self._idle_polls = 0
            finished = await self._queue.finish_current()
            if finished is not None:
                reason = "error" if status == PlaybackStatus.ERROR else "completed"
                logger.info(
                    "track finished: %r (vlc_status=%s reason=%s)",
                    finished.title, status.value, reason,
                )
                await self._bus.publish(
                    PlaybackFinished(title=finished.title, reason=reason, source="engine")
                )

        # Nothing loaded (or we just finished one): start the next track.
        await self._play_next()

    async def _play_next(self) -> None:
        nxt = await self._queue.start_next()
        if nxt is None:
            ap = self._autoplay.next_track()
            if ap is not None:
                await self._queue.add_autoplay(ap)
                nxt = await self._queue.start_next()
        if nxt is None:
            if not self._announced_empty:
                self._announced_empty = True
                await self._bus.publish(QueueEmpty(source="engine"))
            return

        self._announced_empty = False
        try:
            source = await self._resolve_source(nxt)
            await asyncio.to_thread(self._player.play, source)
        except Exception as exc:  # noqa: BLE001
            logger.error("failed to play %r: %r", nxt.title, exc)
            await self._queue.finish_current()
            await self._bus.publish(PlaybackFinished(title=nxt.title, reason="error", source="engine"))
            return

        self._grace_until = self._clock() + self._grace
        self._idle_polls = 0
        await self._bus.publish(
            PlaybackStarted(
                title=nxt.title,
                requested_by=nxt.requested_by,
                is_autoplay=nxt.is_autoplay,
                source="engine",
            )
        )

    async def _resolve_source(self, track: Track) -> str:
        if track.source == TrackSource.LOCAL:
            if not track.path:
                raise ValueError("local track has no path")
            return track.path
        if track.stream_url:
            return track.stream_url
        return await asyncio.to_thread(self._resolver.stream_url, track)
