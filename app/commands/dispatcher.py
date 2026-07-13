"""Command dispatcher — the bridge from messages to handlers to replies.

Subscribes to :class:`MessageReceived`, and for each message:

1. parse it (ignore non-commands);
2. publish :class:`CommandParsed` (audit/observability);
3. resolve the handler (ignore or gently reject unknown commands);
4. check permission, then cooldown;
5. run the handler and, if it returns text, publish
   :class:`SendMessageRequested`.

The dispatcher never touches the UI and never calls another feature module — it
publishes a send *request*; the sender fulfils it. All handler exceptions are
isolated and logged (a bad handler can't take down the pipeline).
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Protocol

from app.commands.base import HandlerContext
from app.commands.cooldown import CooldownManager
from app.commands.parser import CommandParser
from app.commands.permissions import PermissionChecker
from app.commands.registry import CommandRegistry, PermissionTier
from app.core.config import AppConfig
from app.core.logging_setup import get_logger
from app.events.command import CommandParsed, SendMessageRequested
from app.events.event_bus import EventBus
from app.events.message import MessageReceived

if TYPE_CHECKING:
    from app.core.state import BotState
    from app.music.controller import MusicController
    from app.services.ai.interfaces import LLMClient

logger = get_logger(__name__)


class _Moderation(Protocol):
    """Duck-typed moderation policy the dispatcher consults."""

    def allows(self, user_tier: PermissionTier, command_tier: PermissionTier) -> bool: ...


class CommandDispatcher:
    """Routes parsed commands to handlers and emits their replies."""

    def __init__(
        self,
        config: AppConfig,
        bus: EventBus,
        registry: CommandRegistry,
        *,
        parser: CommandParser | None = None,
        permissions: PermissionChecker | None = None,
        cooldown: CooldownManager | None = None,
        music: "MusicController | None" = None,
        state: "BotState | None" = None,
        llm: "LLMClient | None" = None,
        moderation: "_Moderation | None" = None,
    ) -> None:
        self._config = config
        self._bus = bus
        self._registry = registry
        self._parser = parser or CommandParser(config.commands.prefix)
        self._permissions = permissions or PermissionChecker(config.identity)
        self._cooldown = cooldown or CooldownManager(config.commands.cooldown_seconds)
        self._music = music
        self._state = state
        self._llm = llm
        # A duck-typed moderation policy, injected by the container. Typed loosely
        # so ``commands`` never imports ``services``.
        self._moderation = moderation
        # Per-(user, command) throttle for "unknown command" replies (anti-spam).
        self._unknown_last: dict[tuple[str, str], float] = {}
        # Subscribe once, at construction, so wiring is complete after DI.
        bus.subscribe(MessageReceived, self._on_message)

    async def _on_message(self, event: MessageReceived) -> None:
        parsed = self._parser.parse(event.text)
        if parsed is None:
            return  # not a command

        await self._bus.publish(
            CommandParsed(
                sender=event.sender,
                name=parsed.name,
                arg_string=parsed.arg_string,
                args=parsed.args,
                correlation_id=event.event_id,
                source="dispatcher",
            )
        )

        prefix = self._config.commands.prefix
        spec = self._registry.resolve(parsed.name)
        if spec is None:
            logger.info("unknown command from %s: /%s", event.sender, parsed.name)
            if self._config.commands.respond_to_unknown and not self._suppress_unknown(
                event.sender, parsed.name
            ):
                self._record_unknown(event.sender, parsed.name)
                await self._respond(
                    event, self._registry.unknown_command_message(parsed.name, prefix=prefix)
                )
            return

        tier = self._permissions.tier_of(event.sender)

        # Blocked users are ignored with a notice.
        if self._permissions.is_blocked(event.sender):
            await self._respond(event, "You are blocked.")
            return

        # Lock: when locked, non-mods can't run public commands (V1 semantics).
        if self._moderation is not None and not self._moderation.allows(tier, spec.tier):
            await self._respond(event, "Bot is locked.")
            return

        if tier < spec.tier:
            logger.info(
                "permission denied: %s (tier=%s) tried /%s (needs %s)",
                event.sender, tier.name, spec.name, spec.tier.name,
            )
            await self._respond(event, "No permission for that command.")
            return

        if not self._cooldown.allow(event.sender):
            remaining = self._cooldown.remaining(event.sender)
            await self._respond(
                event, f"Slow down — try {prefix}{spec.name} again in {remaining:.0f}s."
            )
            return

        ctx = HandlerContext(
            command=parsed,
            sender=event.sender,
            tier=tier,
            config=self._config,
            registry=self._registry,
            music=self._music,
            state=self._state,
            llm=self._llm,
            permissions=self._permissions,
        )
        try:
            reply = await spec.handler(ctx)
        except Exception:  # noqa: BLE001 - one bad handler must not break the loop
            logger.exception("handler for /%s raised", spec.name)
            return

        # A handler may return one message, or a list of messages (each sent
        # separately — e.g. /help splits into public + admin/owner).
        replies = reply if isinstance(reply, list) else [reply]
        for message in replies:
            if message:
                await self._respond(event, message)

    def _suppress_unknown(self, sender: str, name: str) -> bool:
        last = self._unknown_last.get((sender.strip().lower(), name.lower()))
        if last is None:
            return False
        return (time.monotonic() - last) < self._config.commands.unknown_cooldown

    def _record_unknown(self, sender: str, name: str) -> None:
        self._unknown_last[(sender.strip().lower(), name.lower())] = time.monotonic()

    async def _respond(self, event: MessageReceived, text: str) -> None:
        # When muted, the bot stays silent (matches V1 — mute hushes replies too).
        if self._state is not None and self._state.muted:
            return
        await self._bus.publish(
            SendMessageRequested(text=text, reply_to=event.event_id, source="dispatcher")
        )
