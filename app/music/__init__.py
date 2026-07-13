"""Music subsystem (Milestones 5-8).

* ``queue`` — single-owner dual queue (one lock for reads and writes).
* ``player`` — python-vlc playback behind a status-polling interface.
* ``youtube`` — yt-dlp search / stream resolution.
* ``autoplay`` — providers that supply tracks when the queue is dry.
* ``engine`` — the loop that advances playback.
* ``controller`` — the facade command handlers call.

Driven by events; no direct calls in or out of other feature modules except the
narrow controller facade that command handlers use.
"""

from app.music.autoplay import AutoplayProvider, LocalAutoplay, NullAutoplay
from app.music.controller import MusicController
from app.music.engine import PlaybackEngine
from app.music.models import Track, TrackSource
from app.music.player import PlaybackStatus, Player, VlcAudioPlayer
from app.music.queue import MusicQueue, QueueFull, QueueSnapshot
from app.music.youtube import ResolveError, TrackResolver, YouTubeService

__all__ = [
    "Track",
    "TrackSource",
    "MusicQueue",
    "QueueFull",
    "QueueSnapshot",
    "Player",
    "PlaybackStatus",
    "VlcAudioPlayer",
    "YouTubeService",
    "TrackResolver",
    "ResolveError",
    "AutoplayProvider",
    "LocalAutoplay",
    "NullAutoplay",
    "PlaybackEngine",
    "MusicController",
]
