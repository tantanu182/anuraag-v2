"""Direct tests for a few handler behaviors not fully covered via the dispatcher."""

from __future__ import annotations

import pytest

from app.commands.base import HandlerContext
from app.commands.handlers.general import cmd_echo, cmd_say, cmd_whoami
from app.commands.parser import ParsedCommand
from app.commands.registry import CommandRegistry, PermissionTier
from app.core.config import load_config


def _ctx(name, arg_string="", tier=PermissionTier.PUBLIC, sender="user"):
    args = tuple(arg_string.split()) if arg_string else ()
    return HandlerContext(
        command=ParsedCommand(name=name, arg_string=arg_string, args=args),
        sender=sender,
        tier=tier,
        config=load_config(None, environ={}),
        registry=CommandRegistry(),
    )


@pytest.mark.asyncio
async def test_whoami_reports_tier():
    out = await cmd_whoami(_ctx("whoami", sender="alice", tier=PermissionTier.OWNER))
    assert "alice" in out
    assert "owner" in out


@pytest.mark.asyncio
async def test_echo_usage_when_empty():
    assert (await cmd_echo(_ctx("echo"))).startswith("Usage:")


@pytest.mark.asyncio
async def test_say_usage_when_empty():
    assert (await cmd_say(_ctx("say"))).startswith("Usage:")
