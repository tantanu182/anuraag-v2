"""Permission resolution — tiers, blocklist, and access checks."""

from __future__ import annotations

from app.core.config import IdentityConfig
from app.core.permissions import PermissionTier


def _norm(name: str) -> str:
    return (name or "").strip().lower()


class PermissionChecker:
    """Maps a sender's display name to a tier, and tracks blocked users."""

    def __init__(self, identity: IdentityConfig) -> None:
        self._owner_display = (identity.owner_username or "").strip()
        self._delegated_display = [u.strip() for u in identity.delegated_users if u.strip()]
        self._owner = _norm(self._owner_display)
        self._delegated = {_norm(u) for u in self._delegated_display}
        self._blocked: set[str] = set()

    def tier_of(self, sender: str) -> PermissionTier:
        """Return the highest tier ``sender`` holds."""
        name = _norm(sender)
        if name and name == self._owner:
            return PermissionTier.OWNER
        if name in self._delegated:
            return PermissionTier.DELEGATED
        return PermissionTier.PUBLIC

    def can_run(self, required: PermissionTier, sender: str) -> bool:
        """True if ``sender`` meets or exceeds the ``required`` tier."""
        return self.tier_of(sender) >= required

    def is_moderator(self, sender: str) -> bool:
        """True for delegated users and the owner (V1 'moderator')."""
        return self.tier_of(sender) >= PermissionTier.DELEGATED

    # -- blocklist --------------------------------------------------------

    def block(self, username: str) -> None:
        self._blocked.add(_norm(username))

    def unblock(self, username: str) -> None:
        self._blocked.discard(_norm(username))

    def is_blocked(self, sender: str) -> bool:
        return _norm(sender) in self._blocked

    # -- display ----------------------------------------------------------

    def format_admin_list(self) -> str:
        """Owner + delegated mods, for /show-admins."""
        lines = ["Admins:"]
        if self._owner_display:
            lines.append(f"  Owner: {self._owner_display}")
        mods = [u for u in self._delegated_display if _norm(u) != self._owner]
        if mods:
            lines.append(f"  Mods: {', '.join(mods)}")
        if not self._owner_display and not mods:
            lines.append("  (none configured)")
        return "\n".join(lines)
