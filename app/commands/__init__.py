"""Command layer (Milestone 4).

* ``parser`` — text -> ParsedCommand (pure).
* ``registry`` — names, aliases, tiers, help, handlers.
* ``permissions`` / ``cooldown`` — access control and rate limiting.
* ``dispatcher`` — subscribes to ``MessageReceived``, routes to handlers, emits
  ``SendMessageRequested``.
* ``handlers/`` — one module per command group.

Handlers react to messages and return reply text; they NEVER manipulate the UI
or call another feature module directly. The dispatcher meets the sender only at
the Event Bus.
"""

from app.commands.cooldown import CooldownManager
from app.commands.dispatcher import CommandDispatcher
from app.commands.parser import CommandParser, ParsedCommand
from app.commands.permissions import PermissionChecker
from app.commands.registry import CommandRegistry, CommandSpec, PermissionTier

__all__ = [
    "CommandParser",
    "ParsedCommand",
    "CommandRegistry",
    "CommandSpec",
    "PermissionTier",
    "PermissionChecker",
    "CooldownManager",
    "CommandDispatcher",
]
