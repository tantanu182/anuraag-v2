"""Owner/moderation command handlers (Milestone 9).

Mutate :class:`~app.core.state.BotState` and the permission blocklist. Gating
(locked → block non-owner public commands) is enforced in the dispatcher; these
just flip the flags. Wording matches V1.
"""

from __future__ import annotations

from app.commands.base import HandlerContext
from app.commands.registry import CommandRegistry, CommandSpec, PermissionTier

_NO_STATE = "State is unavailable."


async def cmd_lock(ctx: HandlerContext) -> str:
    if ctx.state is None:
        return _NO_STATE
    ctx.state.locked = True
    return "Public commands locked."


async def cmd_unlock(ctx: HandlerContext) -> str:
    if ctx.state is None:
        return _NO_STATE
    ctx.state.locked = False
    return "Public commands unlocked."


async def cmd_mute(ctx: HandlerContext) -> str:
    if ctx.state is None:
        return _NO_STATE
    ctx.state.muted = True
    return "Bot muted."


async def cmd_unmute(ctx: HandlerContext) -> str:
    if ctx.state is None:
        return _NO_STATE
    ctx.state.muted = False
    return "Bot unmuted."


async def cmd_block(ctx: HandlerContext) -> str:
    if ctx.permissions is None:
        return "Blocklist unavailable."
    if not ctx.command.args:
        return "Usage: /block <username>"
    target = ctx.command.arg_string
    ctx.permissions.block(target)
    return f"Blocked {target}."


async def cmd_unblock(ctx: HandlerContext) -> str:
    if ctx.permissions is None:
        return "Blocklist unavailable."
    if not ctx.command.args:
        return "Usage: /unblock <username>"
    target = ctx.command.arg_string
    ctx.permissions.unblock(target)
    return f"Unblocked {target}."


async def cmd_clearcache(ctx: HandlerContext) -> str:
    # V2 streams directly (no download cache), so there's nothing on disk to clear.
    return "No download cache to clear (streaming mode)."


def register(registry: CommandRegistry) -> None:
    O = PermissionTier.OWNER
    registry.register(CommandSpec("lock", cmd_lock, O, "Lock public commands.", (), "/lock"))
    registry.register(CommandSpec("unlock", cmd_unlock, O, "Unlock public commands.", (), "/unlock"))
    registry.register(CommandSpec("mute", cmd_mute, O, "Mute bot replies/announcements.", (), "/mute"))
    registry.register(CommandSpec("unmute", cmd_unmute, O, "Unmute bot.", (), "/unmute"))
    registry.register(CommandSpec("block", cmd_block, O, "Block a user.", (), "/block <user>"))
    registry.register(CommandSpec("unblock", cmd_unblock, O, "Unblock a user.", (), "/unblock <user>"))
    registry.register(CommandSpec("clearcache", cmd_clearcache, O, "Clear cache.", (), "/clearcache"))
