"""Music value objects."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class TrackSource(str, Enum):
    """Where a track comes from."""

    YOUTUBE = "youtube"
    LOCAL = "local"


@dataclass(frozen=True, slots=True)
class Track:
    """A queued/playable track.

    Attributes
    ----------
    title:
        Human-readable title (shown in ``/queue``/``/np``).
    source:
        YouTube or local file.
    requested_by:
        Display name of the requester ("" for autoplay).
    query:
        Original search query (YouTube), for re-resolution if a stream expires.
    video_id:
        YouTube video id, if known.
    path:
        Local file path, for local tracks.
    stream_url:
        Resolved direct media URL (may be filled lazily just before playback).
    duration:
        Length in seconds, if known (0 = unknown).
    is_autoplay:
        True if this track came from an autoplay provider, not a user request.
    """

    title: str
    source: TrackSource
    requested_by: str = ""
    dedicated_to: str = ""
    query: str = ""
    video_id: str | None = None
    path: str | None = None
    stream_url: str | None = None
    duration: int = 0
    is_autoplay: bool = False

    @property
    def identity(self) -> str:
        """Stable identity for duplicate detection within the queue."""
        if self.video_id:
            return f"yt:{self.video_id}"
        if self.path:
            return f"file:{self.path}"
        return f"title:{self.title.lower()}"
