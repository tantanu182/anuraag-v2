"""End-to-end dispatcher tests: MessageReceived -> handler -> SendMessageRequested."""

from __future__ import annotations

import pytest

from app.commands.cooldown import CooldownManager
from app.commands.dispatcher import CommandDispatcher
from app.commands.handlers import build_registry
from app.commands.registry import CommandRegistry, CommandSpec, PermissionTier
from app.core.config import load_config
from app.events.command import CommandParsed, SendMessageRequested
from app.events.event_bus import EventBus
from app.events.message import MessageReceived


def _wire(environ=None, cooldown=None, registry=None):
    config = load_config(None, environ=environ or {})
    bus = EventBus()
    sends: list[SendMessageRequested] = []
    parsed: list[CommandParsed] = []
    bus.subscribe(SendMessageRequested, sends.append)
    bus.subscribe(CommandParsed, parsed.append)
    reg = registry or build_registry()
    dispatcher = CommandDispatcher(config, bus, reg, cooldown=cooldown)
    return bus, sends, parsed, dispatcher


async def _say(bus, text, sender="user"):
    await bus.publish(MessageReceived(sender=sender, text=text))


@pytest.mark.asyncio
async def test_ping_produces_reply():
    bus, sends, parsed, _ = _wire()
    await _say(bus, "/ping")
    assert len(sends) == 1
    assert sends[0].text == "pong 🏓"
    assert len(parsed) == 1 and parsed[0].name == "ping"


@pytest.mark.asyncio
async def test_non_command_ignored():
    bus, sends, parsed, _ = _wire()
    await _say(bus, "just chatting")
    assert sends == [] and parsed == []


@pytest.mark.asyncio
async def test_unknown_command_replies_and_emits_parsed():
    bus, sends, parsed, _ = _wire()
    await _say(bus, "/nonexistent")
    assert parsed and parsed[0].name == "nonexistent"
    assert len(sends) == 1
    assert "Unknown command" in sends[0].text and "help" in sends[0].text


@pytest.mark.asyncio
async def test_unknown_command_suppressed_when_disabled():
    bus, sends, _, _ = _wire(environ={"WAKIE_COMMANDS__RESPOND_TO_UNKNOWN": "false"})
    await _say(bus, "/nope")
    assert sends == []


@pytest.mark.asyncio
async def test_repeated_unknown_is_throttled():
    bus, sends, _, _ = _wire()
    await _say(bus, "/nope")
    await _say(bus, "/nope")  # same user+cmd within suppression window
    assert len(sends) == 1  # only one "unknown" reply


@pytest.mark.asyncio
async def test_echo_returns_args():
    bus, sends, _, _ = _wire()
    await _say(bus, "/echo hello world")
    assert sends[0].text == "hello world"


@pytest.mark.asyncio
async def test_owner_only_denied_for_public():
    bus, sends, _, _ = _wire(environ={"WAKIE_IDENTITY__OWNER_USERNAME": "alice"})
    await _say(bus, "/say hi", sender="bob")
    assert len(sends) == 1
    assert "permission" in sends[0].text.lower()


@pytest.mark.asyncio
async def test_owner_only_allowed_for_owner():
    bus, sends, _, _ = _wire(environ={"WAKIE_IDENTITY__OWNER_USERNAME": "alice"})
    await _say(bus, "/say hello room", sender="alice")
    assert sends[0].text == "hello room"


@pytest.mark.asyncio
async def test_cooldown_replies_slow_down():
    now = [0.0]
    cd = CooldownManager(5.0, clock=lambda: now[0])
    bus, sends, _, _ = _wire(cooldown=cd)
    await _say(bus, "/ping")
    await _say(bus, "/ping")  # within cooldown
    assert len(sends) == 2
    assert sends[0].text == "pong 🏓"
    assert "Slow down" in sends[1].text


@pytest.mark.asyncio
async def test_handler_exception_is_isolated():
    async def boom(ctx):
        raise RuntimeError("handler blew up")

    reg = CommandRegistry()
    reg.register(CommandSpec("boom", boom, PermissionTier.PUBLIC))
    bus, sends, parsed, _ = _wire(registry=reg)
    await _say(bus, "/boom")
    # No crash, no reply, but the command was parsed.
    assert parsed and parsed[0].name == "boom"
    assert sends == []


@pytest.mark.asyncio
async def test_playnext_denied_for_public():
    bus, sends, _, _ = _wire()  # music unavailable, default perms
    await _say(bus, "/playnext 1", sender="randomuser")
    assert len(sends) == 1
    assert "permission" in sends[0].text.lower()  # DELEGATED-only command


@pytest.mark.asyncio
async def test_locked_bot_blocks_non_owner_via_moderation():
    from app.core.state import BotState
    from app.services.moderation import ModerationPolicy

    config = load_config(None, environ={"WAKIE_IDENTITY__OWNER_USERNAME": "alice"})
    bus = EventBus()
    sends: list[SendMessageRequested] = []
    bus.subscribe(SendMessageRequested, sends.append)
    state = BotState(locked=True)
    CommandDispatcher(
        config, bus, build_registry(), moderation=ModerationPolicy(state), state=state
    )
    await bus.publish(MessageReceived(sender="bob", text="/ping"))
    assert len(sends) == 1 and sends[0].text == "Bot is locked."  # public blocked
    await bus.publish(MessageReceived(sender="alice", text="/ping"))
    assert sends[1].text == "pong 🏓"  # owner still allowed


@pytest.mark.asyncio
async def test_greet_replies_with_name():
    bus, sends, _, _ = _wire()
    await _say(bus, "/greet", sender="Ravi")
    assert sends[0].text == "Hey Ravi!"


@pytest.mark.asyncio
async def test_add_alias_resolves():
    # /a and /play are aliases of /add (music unavailable here -> its notice)
    bus, sends, _, _ = _wire()
    await _say(bus, "/a some song")
    await _say(bus, "/play some song", sender="other")
    assert len(sends) == 2  # both resolved to the add handler and replied


@pytest.mark.asyncio
async def test_show_admins_lists_owner():
    bus, sends, _, _ = _wire(
        environ={"WAKIE_IDENTITY__OWNER_USERNAME": "alice", "WAKIE_IDENTITY__DELEGATED_USERS": "bob"}
    )
    await _say(bus, "/show-admins")
    assert "Owner: alice" in sends[0].text and "bob" in sends[0].text


@pytest.mark.asyncio
async def test_block_flow():
    from app.commands.permissions import PermissionChecker

    config = load_config(None, environ={"WAKIE_IDENTITY__OWNER_USERNAME": "alice"})
    bus = EventBus()
    sends: list[SendMessageRequested] = []
    bus.subscribe(SendMessageRequested, sends.append)
    perms = PermissionChecker(config.identity)
    CommandDispatcher(
        config, bus, build_registry(), permissions=perms, cooldown=CooldownManager(0.0)
    )

    await bus.publish(MessageReceived(sender="alice", text="/block troll"))
    assert "Blocked troll" in sends[-1].text
    # blocked user is now refused
    await bus.publish(MessageReceived(sender="troll", text="/ping"))
    assert sends[-1].text == "You are blocked."
    # unblock restores
    await bus.publish(MessageReceived(sender="alice", text="/unblock troll"))
    await bus.publish(MessageReceived(sender="troll", text="/ping"))
    assert sends[-1].text == "pong 🏓"


@pytest.mark.asyncio
async def test_muted_suppresses_command_replies():
    from app.core.state import BotState

    config = load_config(None, environ={})
    bus = EventBus()
    sends: list[SendMessageRequested] = []
    bus.subscribe(SendMessageRequested, sends.append)
    CommandDispatcher(config, bus, build_registry(), state=BotState(muted=True))
    await bus.publish(MessageReceived(sender="u", text="/ping"))
    assert sends == []  # muted -> silent


@pytest.mark.asyncio
async def test_help_sends_two_messages_for_owner():
    bus, sends, _, _ = _wire(environ={"WAKIE_IDENTITY__OWNER_USERNAME": "alice"})
    await _say(bus, "/help", sender="alice")
    assert len(sends) == 2                       # split: public + admin/owner
    assert "/ping" in sends[0].text
    assert "/lock" in sends[1].text


@pytest.mark.asyncio
async def test_help_sends_one_message_for_public():
    bus, sends, _, _ = _wire()
    await _say(bus, "/help", sender="stranger")
    assert len(sends) == 1                        # public users get a single message


@pytest.mark.asyncio
async def test_help_lists_permitted_commands_only():
    bus, sends, _, _ = _wire(environ={"WAKIE_IDENTITY__OWNER_USERNAME": "alice"})
    await _say(bus, "/help", sender="stranger")
    text = sends[0].text
    assert "/ping" in text
    assert "/say" not in text  # owner-only hidden from public
