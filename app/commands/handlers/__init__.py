"""Command handler modules (Milestone 4+), one per command group."""

from app.commands.handlers import admin, ai, general, music
from app.commands.registry import CommandRegistry


def build_registry() -> CommandRegistry:
    """Create a registry populated with all handler modules.

    The single place that assembles the command surface; each milestone's handler
    module registers here.
    """
    registry = CommandRegistry()
    general.register(registry)  # M4: ping/help/echo/whoami/say
    music.register(registry)    # M5-8: play/skip/queue/np/pause/resume/volume/clear
    admin.register(registry)    # M9: lock/unlock/mute/unmute
    ai.register(registry)       # M10: ask
    return registry


__all__ = ["build_registry"]
