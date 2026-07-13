"""Self-message detection — never let the bot react to its own messages.

V1's self-detection (#4) was pure string heuristics against a rolling buffer of
sent text, which failed whenever the bot's own bubble was read with a masked name
or when the text drifted (emoji/truncation). V2 uses two hard, redundant signals
established from the live UI:

1. **Layout class** — the logged-in account's own bubbles render with a distinct
   Android layout class (``android.widget.FrameLayout``) versus other users'
   (``android.widget.RelativeLayout``).
2. **Bot username** — the bot's own bubbles show its display name, matched
   case-insensitively against ``identity.bot_username``.

A message is treated as the bot's own if **either** signal matches (redundancy:
if the app changes the layout class, the name still catches it, and vice-versa).
Every suppression is logged so a mis-detection is visible, not silent.
"""

from __future__ import annotations

from app.core.config import IdentityConfig
from app.core.logging_setup import get_logger
from app.wakie.message_model import ChatMessage

logger = get_logger(__name__)


class SelfMessageFilter:
    """Decides whether a :class:`ChatMessage` was sent by the bot itself."""

    def __init__(self, identity: IdentityConfig) -> None:
        self._bot_username = (identity.bot_username or "").strip().lower()
        self._own_class = (identity.own_bubble_class or "").strip()
        if not self._bot_username and not self._own_class:
            logger.warning(
                "no self-message signal configured (bot_username and "
                "own_bubble_class both empty); the bot may react to its own messages"
            )

    def is_own(self, message: ChatMessage) -> bool:
        """True if ``message`` is the bot's own message."""
        if self._own_class and message.bubble_class == self._own_class:
            logger.debug("suppressing own message (layout=%s)", message.bubble_class)
            return True
        if self._bot_username and message.sender.strip().lower() == self._bot_username:
            logger.debug("suppressing own message (sender=%s)", message.sender)
            return True
        return False
