"""General, music-free command handlers (help, status-ish, greet, admins…)."""

from __future__ import annotations

from app.commands.base import HandlerContext
from app.commands.registry import CommandRegistry, CommandSpec, PermissionTier


async def cmd_ping(ctx: HandlerContext) -> str:
    """Liveness check."""
    return "pong 🏓"


async def cmd_echo(ctx: HandlerContext) -> str | None:
    """Echo the argument text back."""
    if not ctx.command.arg_string:
        return "Usage: /echo <text>"
    return ctx.command.arg_string


async def cmd_whoami(ctx: HandlerContext) -> str:
    """Report the caller's name and permission tier."""
    return f"You are {ctx.sender or 'unknown'} (tier: {ctx.tier.name.lower()})."


async def cmd_greet(ctx: HandlerContext) -> str:
    """Friendly greeting."""
    return f"Hey {ctx.sender or 'there'}!"


async def cmd_help(ctx: HandlerContext) -> list[str]:
    """List the commands the caller can run, split into chat-sized messages.

    Public users get one message; admins/owner get a second with their commands
    (Wakie rejects a single over-long message).
    """
    return ctx.registry.help_messages(ctx.tier, prefix=ctx.config.commands.prefix)


async def cmd_show_admins(ctx: HandlerContext) -> str:
    """List the bot owner and mods."""
    if ctx.permissions is None:
        return "Admin list unavailable."
    return ctx.permissions.format_admin_list()


async def cmd_say(ctx: HandlerContext) -> str | None:
    """Owner-only: make the bot say something."""
    if not ctx.command.arg_string:
        return "Usage: /say <text>"
    return ctx.command.arg_string


def register(registry: CommandRegistry) -> None:
    P, O = PermissionTier.PUBLIC, PermissionTier.OWNER
    registry.register(CommandSpec("help", cmd_help, P, "Command list.", ("h", "commands"), "/help"))
    registry.register(CommandSpec("greet", cmd_greet, P, "Greeting.", ("hi", "hello"), "/greet"))
    registry.register(CommandSpec("show-admins", cmd_show_admins, P, "List bot owner and admins.", ("admins", "mods"), "/show-admins"))
    registry.register(CommandSpec("ping", cmd_ping, P, "Check the bot is alive.", (), "/ping"))
    registry.register(CommandSpec("whoami", cmd_whoami, P, "Show your permission tier.", (), "/whoami"))
    registry.register(CommandSpec("echo", cmd_echo, P, "Echo your text.", (), "/echo <text>"))
    registry.register(CommandSpec("say", cmd_say, O, "Make the bot speak.", (), "/say <text>"))
