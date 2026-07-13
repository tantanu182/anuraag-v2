"""Moderation policy (Milestone 9).

A tiny, pure policy object the dispatcher consults. Keeping the rule here (rather
than inline in the dispatcher) makes it a single, testable place to grow room
policy — bans, per-user rate limits, quiet hours — without touching dispatch.
"""

from __future__ import annotations

from app.core.permissions import PermissionTier
from app.core.state import BotState


class ModerationPolicy:
    """Decides whether a command may run given current state and caller tier."""

    def __init__(self, state: BotState) -> None:
        self._state = state

    def allows(self, user_tier: PermissionTier, command_tier: PermissionTier) -> bool:
        """V1 lock semantics: when locked, non-mods can't run *public* commands.

        Delegated users and the owner are unaffected; and non-public commands are
        already tier-gated elsewhere.
        """
        if (
            self._state.locked
            and command_tier == PermissionTier.PUBLIC
            and user_tier < PermissionTier.DELEGATED
        ):
            return False
        return True
