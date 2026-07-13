"""Command registry — names, aliases, permission tiers, help text, handlers.

The registry is a plain data structure with no bus or device dependency. The
dispatcher consults it to resolve a parsed command name (or alias) to a handler
and its metadata.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.commands.base import HandlerFn
from app.core.permissions import PermissionTier  # re-exported for callers

__all__ = ["PermissionTier", "CommandSpec", "CommandRegistry"]


@dataclass(frozen=True, slots=True)
class CommandSpec:
    """A registered command and its metadata."""

    name: str
    handler: HandlerFn
    tier: PermissionTier = PermissionTier.PUBLIC
    help: str = ""
    aliases: tuple[str, ...] = ()
    usage: str = ""

    def usage_text(self, prefix: str = "/") -> str:
        """The usage string for help, defaulting to ``<prefix><name>``."""
        return self.usage or f"{prefix}{self.name}"


class CommandRegistry:
    """Holds command specs and resolves names/aliases to them."""

    def __init__(self) -> None:
        self._by_name: dict[str, CommandSpec] = {}

    def register(self, spec: CommandSpec) -> None:
        """Register ``spec`` under its name and every alias (lowercased).

        Raises ``ValueError`` on a duplicate name/alias so collisions fail loudly
        at startup rather than silently shadowing (V1 was first-registration-wins
        and silent).
        """
        for key in (spec.name, *spec.aliases):
            key = key.lower()
            if key in self._by_name:
                raise ValueError(f"command name/alias already registered: {key!r}")
            self._by_name[key] = spec

    def resolve(self, name: str) -> CommandSpec | None:
        """Return the spec for a name or alias, or ``None`` if unknown."""
        return self._by_name.get(name.lower())

    def visible_specs(self) -> list[CommandSpec]:
        """Unique specs (deduplicated across aliases), in registration order."""
        seen: set[int] = set()
        specs: list[CommandSpec] = []
        for spec in self._by_name.values():
            if id(spec) not in seen:
                seen.add(id(spec))
                specs.append(spec)
        return specs

    _SECTIONS = (
        (PermissionTier.PUBLIC, "Public (everyone)"),
        (PermissionTier.DELEGATED, "Admin (mods)"),
        (PermissionTier.OWNER, "Owner"),
    )

    def _render(
        self,
        tiers: "tuple[PermissionTier, ...]",
        max_tier: PermissionTier,
        prefix: str,
        title: str,
    ) -> str:
        """Render the given tier sections (that the caller can see) with a title.

        Returns "" if none of the requested sections have visible commands.
        """
        body: list[str] = []
        for tier, heading in self._SECTIONS:
            if tier not in tiers or tier > max_tier:
                continue
            specs = sorted(
                (s for s in self.visible_specs() if s.tier == tier),
                key=lambda s: s.name,
            )
            if not specs:
                continue
            body.append("")
            body.append(f"{heading}:")
            for spec in specs:
                desc = f" — {spec.help}" if spec.help else ""
                body.append(f"  {spec.usage_text(prefix)}{desc}")
        if not body:
            return ""
        return "\n".join([title, *body])

    def help_text(self, max_tier: PermissionTier, *, prefix: str = "/") -> str:
        """Full tier-filtered command list as one string (used for LLM context)."""
        return self._render(
            (PermissionTier.PUBLIC, PermissionTier.DELEGATED, PermissionTier.OWNER),
            max_tier,
            prefix,
            "Music bot — commands",
        )

    def help_messages(self, max_tier: PermissionTier, *, prefix: str = "/") -> list[str]:
        """Split help into chat-sized messages: public, then admin+owner.

        Wakie rejects overly long messages, so ``/help`` sends the public list as
        one message and the admin/owner list as a second (only for those who can
        see it). Returns 1 message for public users, 2 for admins/owner.
        """
        messages = [
            self._render((PermissionTier.PUBLIC,), max_tier, prefix, "Music bot — commands")
        ]
        elevated = self._render(
            (PermissionTier.DELEGATED, PermissionTier.OWNER),
            max_tier,
            prefix,
            "Admin & owner commands",
        )
        if elevated:
            messages.append(elevated)
        return [m for m in messages if m]

    def unknown_command_message(self, invoked_name: str, *, prefix: str = "/") -> str:
        return f"Unknown command: {prefix}{invoked_name}. Try {prefix}help"
