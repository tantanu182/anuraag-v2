"""Tests for moderation, notifications, and the AI layer."""

from __future__ import annotations

import pytest

from app.commands.base import HandlerContext
from app.commands.handlers import build_registry
from app.commands.handlers.ai import _build_system_prompt, cmd_talk
from app.commands.parser import ParsedCommand
from app.commands.registry import CommandRegistry
from app.core.config import AiConfig, load_config
from app.core.permissions import PermissionTier
from app.core.state import BotState
from app.events.command import SendMessageRequested
from app.events.event_bus import EventBus
from app.events.music import PlaybackStarted, QueueEmpty
from app.services.ai import NullLLMClient, build_llm_client
from app.services.moderation import ModerationPolicy
from app.services.notifications import NotificationService


# --- moderation -------------------------------------------------------------


def test_moderation_allows_when_unlocked():
    pol = ModerationPolicy(BotState(locked=False))
    assert pol.allows(PermissionTier.PUBLIC, PermissionTier.PUBLIC) is True


def test_moderation_locked_blocks_public_for_non_mods():
    pol = ModerationPolicy(BotState(locked=True))
    # public command, public user -> blocked
    assert pol.allows(PermissionTier.PUBLIC, PermissionTier.PUBLIC) is False
    # delegated/owner unaffected
    assert pol.allows(PermissionTier.DELEGATED, PermissionTier.PUBLIC) is True
    assert pol.allows(PermissionTier.OWNER, PermissionTier.PUBLIC) is True
    # non-public commands are gated by tier elsewhere, not by the lock
    assert pol.allows(PermissionTier.PUBLIC, PermissionTier.OWNER) is True


# --- notifications ----------------------------------------------------------


@pytest.mark.asyncio
async def test_notifies_now_playing():
    bus = EventBus()
    sends: list[SendMessageRequested] = []
    bus.subscribe(SendMessageRequested, sends.append)
    NotificationService(bus, BotState())
    await bus.publish(PlaybackStarted(title="Song X", requested_by="alice"))
    assert len(sends) == 1
    assert "Song X" in sends[0].text


@pytest.mark.asyncio
async def test_muted_suppresses_notifications():
    bus = EventBus()
    sends: list[SendMessageRequested] = []
    bus.subscribe(SendMessageRequested, sends.append)
    NotificationService(bus, BotState(muted=True))
    await bus.publish(PlaybackStarted(title="Song X"))
    await bus.publish(QueueEmpty())
    assert sends == []


# --- AI ---------------------------------------------------------------------


def test_null_llm_unavailable():
    llm = NullLLMClient()
    assert llm.available is False


def test_provider_none_gives_null():
    assert isinstance(build_llm_client(AiConfig(provider="none")), NullLLMClient)


def test_groq_without_key_is_unavailable():
    client = build_llm_client(AiConfig(provider="groq", api_key=""))
    assert type(client).__name__ == "OpenAICompatLLMClient"
    assert client.available is False  # needs a key


def test_groq_with_key_is_available():
    client = build_llm_client(AiConfig(provider="groq", api_key="gsk_test"))
    assert type(client).__name__ == "OpenAICompatLLMClient"
    assert client.available is True


def test_ollama_available_without_key():
    client = build_llm_client(AiConfig(provider="ollama"))
    assert type(client).__name__ == "OpenAICompatLLMClient"
    assert client.available is True  # local, no key required


def test_claude_provider_selected_with_key():
    client = build_llm_client(AiConfig(provider="claude", api_key="sk-test"))
    assert type(client).__name__ == "ClaudeLLMClient"
    assert client.available is True


def test_openai_compat_requires_base_url():
    assert isinstance(build_llm_client(AiConfig(provider="openai-compat")), NullLLMClient)


def _ctx(arg_string, llm):
    return HandlerContext(
        command=ParsedCommand(name="talk", arg_string=arg_string, args=tuple(arg_string.split())),
        sender="u",
        tier=PermissionTier.PUBLIC,
        config=load_config(None, environ={}),
        registry=CommandRegistry(),
        llm=llm,
    )


@pytest.mark.asyncio
async def test_talk_without_llm_reports_unconfigured():
    assert "not configured" in await cmd_talk(_ctx("hello", NullLLMClient()))


@pytest.mark.asyncio
async def test_talk_empty_message_usage():
    class OkLLM:
        available = True

        async def ask(self, prompt, *, system=None):
            return "answer"

    assert (await cmd_talk(_ctx("", OkLLM()))).startswith("Usage:")


@pytest.mark.asyncio
async def test_talk_returns_llm_answer():
    class OkLLM:
        available = True

        async def ask(self, prompt, *, system=None):
            return f"echo:{prompt}"

    assert await cmd_talk(_ctx("why sky blue", OkLLM())) == "echo:why sky blue"


# --- /talk bot-awareness (system prompt) ------------------------------------


class _FakeMusic:
    async def summary(self):
        return "Now playing: Yellow (added by bob). 2 queued; up next: Clocks."


def _full_ctx(message, *, tier=PermissionTier.PUBLIC, llm=None, music=None):
    return HandlerContext(
        command=ParsedCommand(name="talk", arg_string=message, args=tuple(message.split())),
        sender="alice",
        tier=tier,
        config=load_config(None, environ={}),
        registry=build_registry(),  # real commands
        music=music,
        llm=llm,
    )


@pytest.mark.asyncio
async def test_system_prompt_has_commands_live_state_identity_and_asker():
    prompt = await _build_system_prompt(_full_ctx("hi", music=_FakeMusic()))
    assert "/add" in prompt and "/skip" in prompt          # real command list
    assert "Now playing: Yellow" in prompt                 # live music state
    assert "alice" in prompt and "public" in prompt        # who's asking + role
    assert "music bot" in prompt.lower()                   # self-framing (one brain)
    assert "Siya" in prompt                                # persona / creator


@pytest.mark.asyncio
async def test_system_prompt_without_music_omits_status():
    prompt = await _build_system_prompt(_full_ctx("hi", music=None))
    assert "Current music status" not in prompt
    assert "/add" in prompt  # commands still present


@pytest.mark.asyncio
async def test_cmd_talk_passes_built_system_prompt_to_llm():
    class EchoSystemLLM:
        available = True

        async def ask(self, prompt, *, system=None):
            return system  # echo the system prompt so we can inspect it

    out = await cmd_talk(_full_ctx("what can you do", llm=EchoSystemLLM(), music=_FakeMusic()))
    assert "/add" in out and "Now playing: Yellow" in out
