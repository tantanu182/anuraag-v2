"""Mutable runtime state (Milestone 9).

A single small object holding the bot's live toggles. It lives in the container
(not as a module global) and is only ever touched on the event loop, so plain
attributes are safe without locking.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class BotState:
    """Live, mutable runtime flags.

    Attributes
    ----------
    locked:
        When True, only the owner's commands are honoured (moderation).
    muted:
        When True, playback announcements are not posted to chat.
    paused:
        When True, the playback engine holds the current track.
    volume:
        Current playback volume (0..max_volume).
    """

    locked: bool = False
    muted: bool = False
    paused: bool = False
    volume: int = 80
