"""Music command handlers (Milestones 5-8).

Each handler delegates to the :class:`~app.music.controller.MusicController` on
the context — no handler touches the queue, player, or YouTube directly. Command
names, tiers, aliases, and reply wording mirror V1.
"""

from __future__ import annotations

from app.commands.base import HandlerContext
from app.commands.registry import CommandRegistry, CommandSpec, PermissionTier

_NO_MUSIC = "Music is not available right now."
_DEDICATE_SEPARATORS = (" | ", " to ")


def _privileged(ctx: HandlerContext) -> bool:
    """Delegated users and the owner may skip/remove/clear any song."""
    return ctx.tier >= PermissionTier.DELEGATED


def _parse_dedicate(arg_text: str) -> tuple[str, str] | None:
    """Parse '/dedicate <user> <song>' — 'user | song', 'song to user'-ish, or 'user song'."""
    text = (arg_text or "").strip()
    if not text:
        return None
    for sep in _DEDICATE_SEPARATORS:
        if sep in text:
            user, song = text.split(sep, 1)
            if user.strip() and song.strip():
                return user.strip(), song.strip()
    parts = text.split(None, 1)
    if len(parts) < 2:
        return None
    return parts[0].strip(), parts[1].strip()


async def cmd_add(ctx: HandlerContext) -> str:
    if ctx.music is None:
        return _NO_MUSIC
    if not ctx.command.arg_string:
        return "Usage: /add <song name or YouTube URL>"
    return await ctx.music.play(ctx.command.arg_string, ctx.sender)


async def cmd_dedicate(ctx: HandlerContext) -> str:
    if ctx.music is None:
        return _NO_MUSIC
    parsed = _parse_dedicate(ctx.command.arg_string)
    if parsed is None:
        return "Usage: /dedicate <user> <song|url>\nExample: /dedicate Siya faded"
    dedicate_to, query = parsed
    return await ctx.music.play(query, ctx.sender, dedicated_to=dedicate_to)


async def cmd_skip(ctx: HandlerContext) -> str:
    if ctx.music is None:
        return _NO_MUSIC
    return await ctx.music.skip(ctx.sender, privileged=_privileged(ctx))


async def cmd_now_playing(ctx: HandlerContext) -> str:
    if ctx.music is None:
        return _NO_MUSIC
    return await ctx.music.now_playing()


async def cmd_upnext(ctx: HandlerContext) -> str:
    if ctx.music is None:
        return _NO_MUSIC
    return await ctx.music.up_next()


async def cmd_queue(ctx: HandlerContext) -> str:
    if ctx.music is None:
        return _NO_MUSIC
    return await ctx.music.queue_text()


async def cmd_remove(ctx: HandlerContext) -> str:
    if ctx.music is None:
        return _NO_MUSIC
    args = ctx.command.args
    if not args:
        return "Usage: /remove <number>"
    if not args[0].isdigit() or int(args[0]) < 1:
        return "Invalid queue number."
    return await ctx.music.remove(int(args[0]), ctx.sender, privileged=_privileged(ctx))


async def cmd_clear(ctx: HandlerContext) -> str:
    if ctx.music is None:
        return _NO_MUSIC
    return await ctx.music.clear(ctx.sender, privileged=_privileged(ctx))


async def cmd_status(ctx: HandlerContext) -> str:
    if ctx.music is None:
        return _NO_MUSIC
    return await ctx.music.status()


async def cmd_volume_show(ctx: HandlerContext) -> str:
    if ctx.music is None:
        return _NO_MUSIC
    return await ctx.music.volume_show()


async def cmd_pause(ctx: HandlerContext) -> str:
    if ctx.music is None:
        return _NO_MUSIC
    return await ctx.music.pause()


async def cmd_resume(ctx: HandlerContext) -> str:
    if ctx.music is None:
        return _NO_MUSIC
    return await ctx.music.resume()


async def cmd_stop(ctx: HandlerContext) -> str:
    if ctx.music is None:
        return _NO_MUSIC
    return await ctx.music.stop()


async def cmd_vol(ctx: HandlerContext) -> str:
    if ctx.music is None:
        return _NO_MUSIC
    args = ctx.command.args
    if not args or not args[0].lstrip("-").isdigit():
        return "Usage: /vol <0-200>"
    level = int(args[0])
    max_vol = ctx.config.audio.max_volume
    if not (0 <= level <= max_vol):
        return f"Volume must be 0–{max_vol}."
    return await ctx.music.set_volume(level)


async def cmd_move(ctx: HandlerContext) -> str:
    if ctx.music is None:
        return _NO_MUSIC
    args = ctx.command.args
    if len(args) < 2 or not args[0].isdigit() or not args[1].isdigit():
        return "Usage: /move <from> <to>"
    return await ctx.music.move(int(args[0]), int(args[1]))


async def cmd_playnext(ctx: HandlerContext) -> str:
    if ctx.music is None:
        return _NO_MUSIC
    args = ctx.command.args
    if not args or not args[0].isdigit() or int(args[0]) < 1:
        return "Usage: /playnext <position>"
    return await ctx.music.play_next(int(args[0]))


def register(registry: CommandRegistry) -> None:
    P, D, O = PermissionTier.PUBLIC, PermissionTier.DELEGATED, PermissionTier.OWNER
    registry.register(CommandSpec("add", cmd_add, P, "Add song to queue.", ("a", "enqueue", "play", "p"), "/add <song|url>"))
    registry.register(CommandSpec("dedicate", cmd_dedicate, P, "Add song dedicated to someone.", ("dedic",), "/dedicate <user> <song|url>"))
    registry.register(CommandSpec("queue", cmd_queue, P, "Show queue.", ("q", "list"), "/queue"))
    registry.register(CommandSpec("upnext", cmd_upnext, P, "Next song.", (), "/upnext"))
    registry.register(CommandSpec("np", cmd_now_playing, P, "Now playing.", ("nowplaying", "now"), "/np"))
    registry.register(CommandSpec("remove", cmd_remove, P, "Remove by number.", ("rm", "del"), "/remove <n>"))
    registry.register(CommandSpec("skip", cmd_skip, P, "Skip current song.", ("sk", "next", "s"), "/skip"))
    registry.register(CommandSpec("clear", cmd_clear, P, "Clear your requests.", ("clr",), "/clear"))
    registry.register(CommandSpec("volume", cmd_volume_show, P, "Show volume.", (), "/volume"))
    registry.register(CommandSpec("status", cmd_status, P, "Bot status.", ("info",), "/status"))
    registry.register(CommandSpec("pause", cmd_pause, D, "Pause playback.", (), "/pause"))
    registry.register(CommandSpec("resume", cmd_resume, D, "Resume playback.", ("unpause",), "/resume"))
    registry.register(CommandSpec("stop", cmd_stop, D, "Stop playback.", (), "/stop"))
    registry.register(CommandSpec("vol", cmd_vol, D, "Set volume 0–200.", (), "/vol <n>"))
    registry.register(CommandSpec("move", cmd_move, O, "Reorder queue.", (), "/move <from> <to>"))
    registry.register(CommandSpec("playnext", cmd_playnext, D, "Play a queued song next.", ("bump",), "/playnext <position>"))
