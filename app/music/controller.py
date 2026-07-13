"""Music controller — the narrow facade command handlers use (M5-8).

Handlers never touch the queue/player/YouTube directly; they call this facade,
which owns the coordination and publishes domain events. Reply wording is kept
consistent with V1 so regulars see the responses they're used to.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace

from app.core.config import AppConfig
from app.core.logging_setup import get_logger
from app.core.state import BotState
from app.events.event_bus import EventBus
from app.events.music import SongQueued
from app.music.player import Player, PlaybackStatus
from app.music.queue import MusicQueue, QueueFull, RemoveOutcome, _same_user
from app.music.youtube import ResolveError, TrackResolver

logger = get_logger(__name__)

_OWN_ONLY = "You can only skip or remove songs you added."
_BUSY = {PlaybackStatus.PLAYING, PlaybackStatus.BUFFERING, PlaybackStatus.PAUSED}
_STATE_LABEL = {
    PlaybackStatus.PLAYING: "playing",
    PlaybackStatus.PAUSED: "paused",
    PlaybackStatus.BUFFERING: "loading",
    PlaybackStatus.ENDED: "idle",
    PlaybackStatus.ERROR: "error",
    PlaybackStatus.IDLE: "idle",
}


def _truncate(text: str, limit: int = 60) -> str:
    text = text or ""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _fmt_duration(seconds: int) -> str:
    """Format seconds as M:SS or H:MM:SS."""
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class MusicController:
    """High-level music operations for command handlers."""

    def __init__(
        self,
        config: AppConfig,
        bus: EventBus,
        queue: MusicQueue,
        player: Player,
        resolver: TrackResolver,
        state: BotState,
    ) -> None:
        self._config = config
        self._bus = bus
        self._queue = queue
        self._player = player
        self._resolver = resolver
        self._state = state

    # -- adding -----------------------------------------------------------

    async def play(self, query: str, requested_by: str, *, dedicated_to: str = "") -> str:
        """Resolve ``query`` (name or URL) and add it to the user queue."""
        if not query.strip():
            return "Usage: /add <song name or YouTube URL>"
        try:
            track = await asyncio.to_thread(self._resolver.resolve, query, requested_by)
        except ResolveError as exc:
            logger.info("resolve failed for %r: %s", query, exc)
            return f"Could not find: {query}"
        if dedicated_to:
            track = replace(track, dedicated_to=dedicated_to)

        # Reject over-length tracks. Duration 0 means "unknown" — allow it.
        max_sec = self._config.music.max_track_seconds
        if max_sec > 0 and track.duration and track.duration > max_sec:
            return (
                f"“{_truncate(track.title)}” is too long "
                f"({_fmt_duration(track.duration)}). Max is {_fmt_duration(max_sec)}."
            )

        existing, is_current = await self._queue.find_duplicate(track)
        if existing is not None:
            if is_current:
                return f"Already playing: {_truncate(existing.title)}"
            return f"Already in queue: {_truncate(existing.title)}"

        try:
            position = await self._queue.add_user(track)
        except QueueFull as exc:
            return str(exc)

        busy = await self._is_busy()
        await self._bus.publish(
            SongQueued(
                title=track.title,
                requested_by=requested_by,
                position=position,
                source="controller",
            )
        )
        return self._add_reply(track, position, busy)

    def _add_reply(self, track, position: int, busy: bool) -> str:
        title = _truncate(track.title)
        credits = self._credits(track)
        if position == 1 and not busy:
            head = f"Added: {title}"
            if credits:
                head += f" — {credits}"
            return f"{head}\nLoading in a minute"
        head = f"Added: {title} (#1 — plays next)" if position == 1 else f"Added: {title} (#{position})"
        if credits:
            head += f" — {credits}"
        return head

    def _credits(self, track) -> str:
        parts: list[str] = []
        if track.is_autoplay:
            parts.append("autoplay")
        elif track.requested_by:
            parts.append(f"added by {_truncate(track.requested_by, 28)}")
        if track.dedicated_to:
            parts.append(f"for {_truncate(track.dedicated_to, 28)}")
        return ", ".join(parts)

    async def _is_busy(self) -> bool:
        snap = await self._queue.snapshot()
        if snap.current is not None:
            return True
        status = await asyncio.to_thread(self._player.status)
        return status in _BUSY

    # -- controls ---------------------------------------------------------

    async def skip(self, requester: str = "", *, privileged: bool = False) -> str:
        snap = await self._queue.snapshot()
        current = snap.current
        if current is None:
            return "Nothing playing to skip."
        if not privileged and not _same_user(current.requested_by, requester):
            return _OWN_ONLY
        await asyncio.to_thread(self._player.stop)
        return f"Skipped: {_truncate(current.title)}"

    async def remove(self, index: int, requester: str = "", *, privileged: bool = False) -> str:
        outcome, track = await self._queue.remove_at(
            index, requester=requester, privileged=privileged
        )
        if outcome is RemoveOutcome.NOT_FOUND:
            return "Invalid queue number."
        if outcome is RemoveOutcome.NOT_OWNER:
            return _OWN_ONLY
        return f"Removed: {_truncate(track.title)}"

    async def clear(self, requester: str = "", *, privileged: bool = False) -> str:
        count = await self._queue.clear_for_user(requester, privileged=privileged)
        return f"Cleared {count} request(s)."

    async def move(self, src: int, dst: int) -> str:
        if await self._queue.move(src, dst):
            return f"Moved #{src} → #{dst}"
        return "Could not move — check positions."

    async def play_next(self, index: int) -> str:
        """Bump the queued track at ``index`` to the front so it plays next."""
        track = await self._queue.move_to_front(index)
        if track is None:
            return "Invalid queue number."
        return f"⏭ Playing next: {_truncate(track.title)}"

    async def pause(self) -> str:
        if self._state.paused:
            return "Already paused."
        snap = await self._queue.snapshot()
        status = await asyncio.to_thread(self._player.status)
        if snap.current is None and status not in _BUSY:
            return "Nothing playing to pause."
        self._state.paused = True
        await asyncio.to_thread(self._player.pause)
        return "Paused."

    async def resume(self) -> str:
        if not self._state.paused:
            return "Playback is not paused."
        self._state.paused = False
        await asyncio.to_thread(self._player.resume)
        return "Resumed."

    async def stop(self) -> str:
        self._state.paused = True
        await asyncio.to_thread(self._player.stop)
        return "Playback stopped."

    async def set_volume(self, level: int) -> str:
        level = max(0, min(self._config.audio.max_volume, level))
        self._state.volume = level
        await asyncio.to_thread(self._player.set_volume, level)
        return f"Volume: {level}%"

    async def volume_show(self) -> str:
        return f"Volume: {self._state.volume}%"

    # -- queries ----------------------------------------------------------

    async def summary(self) -> str:
        """One-line live music state for the AI persona context (not chat display)."""
        snap = await self._queue.snapshot()
        if snap.current is None and not snap.upcoming:
            return "Nothing is playing and the queue is empty."
        parts: list[str] = []
        if snap.current is not None:
            credits = self._credits(snap.current)
            cur = f"Now playing: {_truncate(snap.current.title)}"
            if credits:
                cur += f" ({credits})"
            parts.append(cur)
        else:
            parts.append("Nothing is playing")
        if snap.upcoming:
            nxt = snap.upcoming[0]
            parts.append(f"{len(snap.upcoming)} queued; up next: {_truncate(nxt.title)}")
        return ". ".join(parts) + "."

    async def now_playing(self) -> str:
        snap = await self._queue.snapshot()
        if snap.current is None:
            return "Nothing playing."
        return self._format_now_playing(snap.current)

    async def up_next(self) -> str:
        nxt = await self._queue.peek_next()
        if nxt is None:
            return "Nothing queued next."
        return f"Up next: {_truncate(nxt.title)}"

    async def queue_text(self, max_items: int = 10) -> str:
        snap = await self._queue.snapshot()
        lines: list[str] = []
        if snap.current is not None:
            lines.append(self._format_now_playing(snap.current, label="▶ Now"))
        items = snap.upcoming
        if items:
            if lines:
                lines.append("")
            lines.append(f"Up next ({len(items)}):")
            for idx, track in enumerate(items[:max_items], start=1):
                tag = " [autoplay]" if track.is_autoplay else ""
                line = f"{idx}. {_truncate(track.title, 48)}{tag}"
                credits = self._credits(track)
                if credits:
                    line += f" — {credits}"
                lines.append(line)
            if len(items) > max_items:
                lines.append(f"… and {len(items) - max_items} more")
        if not lines:
            return "Queue is empty."
        return "\n".join(lines)

    async def status(self) -> str:
        snap = await self._queue.snapshot()
        status = await asyncio.to_thread(self._player.status)
        label = _STATE_LABEL.get(status, "idle")
        title = _truncate(snap.current.title) if snap.current else "none"
        flags = []
        if self._state.muted:
            flags.append("muted")
        if self._state.locked:
            flags.append("locked")
        extra = f" ({', '.join(flags)})" if flags else ""
        return f"{label} | now: {title} | waiting: {len(snap.upcoming)}{extra}"

    def _format_now_playing(self, track, *, label: str = "Now playing") -> str:
        tag = " [autoplay]" if track.is_autoplay else ""
        credits = self._credits(track)
        msg = f"{label}: {track.title}{tag}"
        if credits:
            msg += f" — {credits}"
        return msg
