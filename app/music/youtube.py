"""YouTube search + stream resolution via yt-dlp, behind a small interface.

``yt_dlp`` is imported lazily and all calls are synchronous (the controller runs
them in a worker thread). The :class:`TrackResolver` protocol lets tests inject a
fake resolver with no network.
"""

from __future__ import annotations

from typing import Protocol

from app.core.config import AppConfig
from app.core.logging_setup import get_logger
from app.music.models import Track, TrackSource

logger = get_logger(__name__)


class ResolveError(Exception):
    """Raised when a query cannot be resolved to a playable track."""


def _is_url(text: str) -> bool:
    t = (text or "").strip().lower()
    return t.startswith(("http://", "https://")) or "youtube.com" in t or "youtu.be" in t


def _as_target(text: str) -> str:
    """A URL is used as-is; a plain name becomes a YouTube search (never a URL)."""
    return text if _is_url(text) else f"ytsearch1:{text}"


def _first_entry(info: dict) -> dict:
    """Return the top search/playlist entry, or ``info`` itself if flat.

    A result that has an ``entries`` key but no usable entries yields ``{}`` so
    callers treat it as "no results".
    """
    if not isinstance(info, dict):
        return {}
    if "entries" in info:
        entries = [e for e in (info.get("entries") or []) if e]
        return entries[0] if entries else {}
    return info


class TrackResolver(Protocol):
    """Resolve a search query to a track, and a track to a stream URL."""

    def resolve(self, query: str, requested_by: str) -> Track: ...
    def stream_url(self, track: Track) -> str: ...


class YouTubeService:
    """yt-dlp-backed resolver."""

    def __init__(self, config: AppConfig) -> None:
        self._config = config

    def _ydl(self, opts: dict):
        import yt_dlp  # noqa: PLC0415 - lazy

        base = {"quiet": True, "no_warnings": True, "skip_download": True}
        base.update(opts)
        return yt_dlp.YoutubeDL(base)

    def resolve(self, query: str, requested_by: str, *, dedicated_to: str = "") -> Track:
        """Resolve ``query`` (a search term or a URL) to a Track."""
        # A plain song name is turned into a YouTube search — never passed as a
        # URL (which is what broke name-based /add).
        target = _as_target(query)
        try:
            with self._ydl({"extract_flat": True}) as ydl:
                info = ydl.extract_info(target, download=False)
        except Exception as exc:  # noqa: BLE001
            raise ResolveError(f"search failed for {query!r}: {exc}") from exc

        entry = _first_entry(info)
        if not entry:
            raise ResolveError(f"no results for {query!r}")
        video_id = entry.get("id") or None
        title = entry.get("title") or query
        duration = int(entry.get("duration") or 0)
        return Track(
            title=title,
            source=TrackSource.YOUTUBE,
            requested_by=requested_by,
            dedicated_to=dedicated_to,
            query=query,
            video_id=video_id,
            duration=duration,
        )

    def stream_url(self, track: Track) -> str:
        """Extract a direct audio stream URL for ``track`` (fresh, for playback)."""
        if track.video_id:
            target = f"https://www.youtube.com/watch?v={track.video_id}"
        elif track.query:
            target = _as_target(track.query)  # search a name, don't treat it as a URL
        else:
            raise ResolveError("track has no video_id or query to resolve")
        try:
            with self._ydl({"format": "bestaudio/best"}) as ydl:
                info = ydl.extract_info(target, download=False)
        except Exception as exc:  # noqa: BLE001
            raise ResolveError(f"stream extraction failed for {track.title!r}: {exc}") from exc

        entry = _first_entry(info)
        stream = entry.get("url")
        if not stream and entry.get("formats"):
            audio = [f for f in entry["formats"] if f.get("acodec") not in (None, "none")]
            if audio:
                stream = audio[-1].get("url")
        if not stream:
            raise ResolveError(f"no stream URL for {track.title!r}")
        return stream
