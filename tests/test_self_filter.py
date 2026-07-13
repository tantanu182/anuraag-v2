"""Tests for self-message detection."""

from __future__ import annotations

from app.core.config import IdentityConfig
from app.wakie.message_model import ChatMessage
from app.wakie.self_filter import SelfMessageFilter


def _msg(sender="user", cls="android.widget.RelativeLayout"):
    return ChatMessage(sender=sender, text="hello", bubble_class=cls)


def test_own_by_layout_class():
    f = SelfMessageFilter(IdentityConfig(own_bubble_class="android.widget.FrameLayout"))
    assert f.is_own(_msg(cls="android.widget.FrameLayout")) is True
    assert f.is_own(_msg(cls="android.widget.RelativeLayout")) is False


def test_own_by_bot_username_case_insensitive():
    f = SelfMessageFilter(IdentityConfig(bot_username="Anuraag", own_bubble_class=""))
    assert f.is_own(_msg(sender="anuraag")) is True
    assert f.is_own(_msg(sender="ANURAAG")) is True
    assert f.is_own(_msg(sender="someone")) is False


def test_either_signal_triggers():
    f = SelfMessageFilter(
        IdentityConfig(bot_username="Anuraag", own_bubble_class="android.widget.FrameLayout")
    )
    # username matches even though layout is a normal user's
    assert f.is_own(_msg(sender="Anuraag")) is True
    # layout matches even though the name is masked
    assert f.is_own(_msg(sender="....", cls="android.widget.FrameLayout")) is True
    # neither matches
    assert f.is_own(_msg(sender="bob")) is False


def test_no_signals_configured_never_flags_own():
    f = SelfMessageFilter(IdentityConfig(bot_username="", own_bubble_class=""))
    assert f.is_own(_msg(sender="anyone", cls="android.widget.FrameLayout")) is False
