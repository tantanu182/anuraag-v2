"""Handler contract and the context passed to every handler.

Handlers are the leaves of the command pipeline. A handler is an async function
that receives a :class:`HandlerContext` and returns the reply text (or ``None``
for no reply). Handlers are deliberately **UI-free and bus-free**: they compute a
response and return it. The dispatcher turns that into a send request. This is
what enforces "handlers never manipulate the UI directly."

The context is kept intentionally lean (contrast V1's 9-collaborator god object):
it carries only what a command needs to decide its reply. Later milestones extend
it with the queue/player *behind narrow interfaces* as those subsystems arrive.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Awaitable, Callable

from app.commands.parser import ParsedCommand
from app.core.config import AppConfig

if TYPE_CHECKING:  # avoid circular imports (registry imports base; music/services)
    from app.commands.permissions import PermissionChecker
    from app.commands.registry import CommandRegistry, PermissionTier
    from app.core.state import BotState
    from app.music.controller import MusicController
    from app.services.ai.interfaces import LLMClient


@dataclass(frozen=True, slots=True)
class HandlerContext:
    """Everything a handler needs to produce its reply.

    Attributes
    ----------
    command:
        The parsed command (name, arg_string, args).
    sender:
        Display name of the user who issued the command.
    tier:
        The permission tier resolved for ``sender`` (so a handler can tailor its
        reply, e.g. ``/help`` listing only permitted commands).
    config:
        Application configuration (read-only).
    registry:
        The command registry, for handlers like ``/help`` that enumerate
        commands.
    music:
        The music facade for music commands (``None`` if music is unavailable).
    state:
        Live runtime state (lock/mute/pause/volume) for admin commands.
    llm:
        The AI/LLM client for ``/ask`` (``None`` if not configured).
    """

    command: ParsedCommand
    sender: str
    tier: "PermissionTier"
    config: AppConfig
    registry: "CommandRegistry"
    music: "MusicController | None" = None
    state: "BotState | None" = None
    llm: "LLMClient | None" = None
    permissions: "PermissionChecker | None" = None


#: A command handler: async (context) -> a reply, several replies, or nothing.
#: Returning a ``list[str]`` sends each item as a separate chat message (used by
#: ``/help`` to stay under Wakie's message-length limit).
HandlerFn = Callable[[HandlerContext], Awaitable["str | list[str] | None"]]
