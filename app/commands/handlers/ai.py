"""AI command handlers (Milestone 10).

``/talk`` speaks *as* the music bot. To avoid the "two brains" confusion — where
people ask the chatbot about the bot and get made-up answers — every message is
sent with a system prompt built from the bot's **real, live** context: its own
command list, what's playing/queued, its creator/admins, and who's asking. The
LLM still can't act (queue/skip) from chat; when asked to, it tells the user the
command.
"""

from __future__ import annotations

from app.commands.base import HandlerContext
from app.commands.registry import CommandRegistry, CommandSpec, PermissionTier

_DEFAULT_PERSONA = (
    "You are {name}, a reserved, kind, caring, music-loving guy hanging out in "
    "this Wakie room — smart and a little charming. Your creator is Siya."
)

_SELF_FRAMING = (
    "You ARE this room's music bot — the same bot that plays the music. People "
    "request songs and control playback with the commands listed below, and you "
    "play them. You cannot queue, skip, or change playback from this chat yourself, "
    "so when someone asks you to do something, tell them the exact command to type."
)

_GUARDRAILS = (
    "Rules: reply in English no matter the language used, in 1-2 short casual "
    "sentences, in character. Only mention commands from the list above — never "
    "invent features or commands. Never say you are separate from the music bot. "
    "If you don't know something, say so briefly."
)


async def _build_system_prompt(ctx: HandlerContext) -> str:
    """Assemble the live, bot-aware system prompt for /talk."""
    name = ctx.config.identity.bot_username or "Anuraag"
    persona_template = ctx.config.ai.persona or _DEFAULT_PERSONA
    try:
        persona = persona_template.format(name=name)
    except (KeyError, IndexError, ValueError):
        persona = persona_template  # tolerate stray braces in a custom persona

    parts: list[str] = [persona, _SELF_FRAMING]

    commands = ctx.registry.help_text(ctx.tier, prefix=ctx.config.commands.prefix)
    parts.append("Commands you support (tell users these to control music):\n" + commands)

    if ctx.music is not None:
        parts.append("Current music status: " + await ctx.music.summary())

    parts.append(f"You are talking to {ctx.sender or 'someone'} (role: {ctx.tier.name.lower()}).")
    parts.append(_GUARDRAILS)
    return "\n\n".join(parts)


async def cmd_talk(ctx: HandlerContext) -> str:
    if ctx.llm is None or not ctx.llm.available:
        return "AI features are not configured."
    message = ctx.command.arg_string
    if not message:
        return "Usage: /talk <message>"
    system = await _build_system_prompt(ctx)
    return await ctx.llm.ask(message, system=system)


def register(registry: CommandRegistry) -> None:
    registry.register(
        CommandSpec(
            "talk", cmd_talk, PermissionTier.PUBLIC, "Talk to Anuraag.", ("ask",), "/talk <message>"
        )
    )
