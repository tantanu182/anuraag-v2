"""Permission tiers — a shared domain concept used across layers.

Lives in ``core`` (not ``commands``) so both the command layer and services like
moderation can reference it without importing each other.
"""

from __future__ import annotations

from enum import IntEnum


class PermissionTier(IntEnum):
    """Who may run a command. Higher value = more privilege required."""

    PUBLIC = 0
    DELEGATED = 1
    OWNER = 2
