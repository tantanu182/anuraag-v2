"""Cross-cutting services (Milestone 9-10).

* ``moderation`` — room policy (lock/mute) consulted by the dispatcher.
* ``notifications`` — turns playback events into chat announcements.
* ``ai`` — LLM/transcription extension points (Milestone 10).

Event-driven; wired by the container, never imported by other feature modules
directly (the dispatcher receives the moderation policy via injection).
"""

from app.services.moderation import ModerationPolicy
from app.services.notifications import NotificationService

__all__ = ["ModerationPolicy", "NotificationService"]
