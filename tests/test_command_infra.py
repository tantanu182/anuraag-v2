"""Tests for registry, permissions, and cooldown."""

from __future__ import annotations

import pytest

from app.commands.cooldown import CooldownManager
from app.commands.handlers import build_registry
from app.commands.permissions import PermissionChecker
from app.commands.registry import CommandRegistry, CommandSpec, PermissionTier
from app.core.config import IdentityConfig


# --- registry ---------------------------------------------------------------


async def _noop(ctx):
    return None


def test_registry_resolves_name_and_aliases():
    reg = CommandRegistry()
    reg.register(CommandSpec("help", _noop, aliases=("commands", "h")))
    assert reg.resolve("help").name == "help"
    assert reg.resolve("commands").name == "help"
    assert reg.resolve("H").name == "help"  # case-insensitive
    assert reg.resolve("nope") is None


def test_registry_rejects_duplicates():
    reg = CommandRegistry()
    reg.register(CommandSpec("ping", _noop))
    with pytest.raises(ValueError):
        reg.register(CommandSpec("ping", _noop))
    with pytest.raises(ValueError):
        reg.register(CommandSpec("p", _noop, aliases=("ping",)))


def test_visible_specs_deduplicated():
    reg = CommandRegistry()
    reg.register(CommandSpec("help", _noop, aliases=("commands",)))
    reg.register(CommandSpec("ping", _noop))
    specs = reg.visible_specs()
    assert [s.name for s in specs] == ["help", "ping"]


def test_help_messages_public_is_one_message():
    msgs = build_registry().help_messages(PermissionTier.PUBLIC)
    assert len(msgs) == 1
    assert "/ping" in msgs[0]           # a public command
    assert "/lock" not in msgs[0]       # owner commands hidden from public


def test_help_messages_owner_is_split_in_two():
    msgs = build_registry().help_messages(PermissionTier.OWNER)
    assert len(msgs) == 2
    assert "/add" in msgs[0]            # public commands in the first message
    assert "/lock" not in msgs[0]
    assert "/lock" in msgs[1]           # owner command in the second
    assert "/pause" in msgs[1]          # delegated command also in the second


# --- permissions ------------------------------------------------------------


def _perms():
    return PermissionChecker(
        IdentityConfig(owner_username="alice", delegated_users=("bob", "carol"))
    )


def test_tier_resolution():
    p = _perms()
    assert p.tier_of("alice") is PermissionTier.OWNER
    assert p.tier_of("BOB") is PermissionTier.DELEGATED
    assert p.tier_of("stranger") is PermissionTier.PUBLIC
    assert p.tier_of("") is PermissionTier.PUBLIC


def test_can_run_respects_hierarchy():
    p = _perms()
    assert p.can_run(PermissionTier.PUBLIC, "stranger") is True
    assert p.can_run(PermissionTier.OWNER, "stranger") is False
    assert p.can_run(PermissionTier.OWNER, "alice") is True
    assert p.can_run(PermissionTier.DELEGATED, "alice") is True  # owner >= delegated
    assert p.can_run(PermissionTier.DELEGATED, "bob") is True
    assert p.can_run(PermissionTier.OWNER, "bob") is False


# --- cooldown ---------------------------------------------------------------


def test_cooldown_blocks_within_window():
    now = [100.0]
    cd = CooldownManager(2.0, clock=lambda: now[0])
    assert cd.allow("u") is True
    assert cd.allow("u") is False  # immediately again
    now[0] = 101.0
    assert cd.allow("u") is False  # still within 2s
    now[0] = 102.5
    assert cd.allow("u") is True  # window passed


def test_cooldown_is_per_user():
    now = [0.0]
    cd = CooldownManager(5.0, clock=lambda: now[0])
    assert cd.allow("a") is True
    assert cd.allow("b") is True  # different user unaffected


def test_zero_cooldown_always_allows():
    cd = CooldownManager(0.0)
    assert cd.allow("u") is True
    assert cd.allow("u") is True
