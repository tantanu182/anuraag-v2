"""End-to-end reader tests with scripted hierarchy snapshots (no device)."""

from __future__ import annotations

import pytest

from app.core.config import load_config
from app.events.event_bus import EventBus
from app.events.message import MessageReceived
from app.wakie.reader import MessageReader, _bounds_key, _looks_corrupted


def test_looks_corrupted_detects_dot_runs():
    assert _looks_corrupted("Penguinnn..") is True
    assert _looks_corrupted("................") is True
    assert _looks_corrupted("Ila Katha Mafiliya....") is True
    assert _looks_corrupted("Akhil") is False
    assert _looks_corrupted("卂乃卄工…◕‿◕") is False


def test_bounds_key_formats_accessibility_bounds():
    assert _bounds_key({"left": 1, "top": 2, "right": 3, "bottom": 4}) == "[1,2][3,4]"
    assert _bounds_key({}) == ""
    assert _bounds_key(None) == ""

PKG = "com.wakie.android"


def _bubble(sender, text, cls="android.widget.RelativeLayout", time="12:00 PM", quote=None,
            name_bounds="[0,0][0,0]"):
    q = ""
    if quote:
        q = (
            f'<node resource-id="{PKG}:id/quote_name" text="{quote[0]}"/>'
            f'<node resource-id="{PKG}:id/quote_text" text="{quote[1]}"/>'
        )
    return (
        f'<node class="{cls}" resource-id="{PKG}:id/bubble">'
        f'<node resource-id="{PKG}:id/name" text="{sender}" bounds="{name_bounds}"/>'
        f'<node resource-id="{PKG}:id/message_time" text="{time}"/>'
        f"{q}"
        f'<node resource-id="{PKG}:id/text" text="{text}"/>'
        f"</node>"
    )


def _screen(*bubbles):
    return "<hierarchy>" + "".join(bubbles) + "</hierarchy>"


def _make_reader(environ=None, text_resolver=None):
    config = load_config(None, environ=environ or {})
    bus = EventBus()
    received: list[MessageReceived] = []
    bus.subscribe(MessageReceived, received.append)
    holder = {"xml": _screen()}
    reader = MessageReader(
        config, bus, session=None, hierarchy_source=lambda: holder["xml"],
        text_resolver=text_resolver,
    )
    return reader, holder, received


@pytest.mark.asyncio
async def test_first_poll_does_not_replay_backlog():
    reader, holder, received = _make_reader()
    holder["xml"] = _screen(_bubble("alice", "existing msg"))
    events = await reader.poll_once()
    assert events == []
    assert received == []


@pytest.mark.asyncio
async def test_new_message_is_published_once():
    reader, holder, received = _make_reader()
    holder["xml"] = _screen(_bubble("alice", "hi"))
    await reader.poll_once()  # prime

    holder["xml"] = _screen(_bubble("alice", "hi"), _bubble("bob", "/play song"))
    events = await reader.poll_once()

    assert len(events) == 1
    assert events[0].sender == "bob"
    assert events[0].text == "/play song"
    assert len(received) == 1

    # Re-reading the same screen yields nothing (no duplicate processing).
    assert await reader.poll_once() == []
    assert len(received) == 1


@pytest.mark.asyncio
async def test_own_message_filtered_by_layout_class():
    reader, holder, received = _make_reader()  # default own_bubble_class=FrameLayout
    holder["xml"] = _screen(_bubble("alice", "hi"))
    await reader.poll_once()  # prime

    holder["xml"] = _screen(
        _bubble("alice", "hi"),
        _bubble("Anuraag", "bot reply", cls="android.widget.FrameLayout"),
    )
    events = await reader.poll_once()
    assert events == []  # the bot's own message is suppressed


@pytest.mark.asyncio
async def test_own_message_filtered_by_username():
    reader, holder, received = _make_reader(
        environ={"WAKIE_IDENTITY__BOT_USERNAME": "Anuraag", "WAKIE_IDENTITY__OWN_BUBBLE_CLASS": ""}
    )
    holder["xml"] = _screen(_bubble("alice", "hi"))
    await reader.poll_once()  # prime

    holder["xml"] = _screen(
        _bubble("alice", "hi"),
        _bubble("Anuraag", "bot reply"),  # RelativeLayout, matched by name
    )
    assert await reader.poll_once() == []


@pytest.mark.asyncio
async def test_repeated_identical_user_message_emitted_twice():
    reader, holder, received = _make_reader()
    holder["xml"] = _screen(_bubble("alice", "hi"))
    await reader.poll_once()  # prime

    holder["xml"] = _screen(_bubble("alice", "hi"), _bubble("bob", "/skip"))
    assert len(await reader.poll_once()) == 1

    holder["xml"] = _screen(
        _bubble("alice", "hi"), _bubble("bob", "/skip"), _bubble("bob", "/skip")
    )
    assert len(await reader.poll_once()) == 1  # the second /skip is new
    assert len(received) == 2


@pytest.mark.asyncio
async def test_reply_body_not_quote_is_reported():
    reader, holder, received = _make_reader()
    holder["xml"] = _screen(_bubble("alice", "hi"))
    await reader.poll_once()  # prime

    holder["xml"] = _screen(
        _bubble("alice", "hi"),
        _bubble("bob", "great pick", quote=("Anuraag", "Now playing: X")),
    )
    events = await reader.poll_once()
    assert len(events) == 1
    assert events[0].text == "great pick"
    assert events[0].quote_text == "Now playing: X"


@pytest.mark.asyncio
async def test_bad_dump_is_not_fatal():
    reader, holder, received = _make_reader()
    holder["xml"] = "<broken"
    assert await reader.poll_once() == []


@pytest.mark.asyncio
async def test_recovers_emoji_name_corrupted_by_xml_dump():
    # The XML dump mangles the penguin emoji to dots; the resolver (accessibility
    # API) returns the true name, matched by bounds.
    name_bounds = "[118,761][217,786]"
    resolver = lambda rid: {name_bounds: "Penguinnn🐧"}  # noqa: E731
    reader, holder, received = _make_reader(text_resolver=resolver)
    holder["xml"] = _screen(_bubble("alice", "hi"))
    await reader.poll_once()  # prime

    holder["xml"] = _screen(
        _bubble("alice", "hi"),
        _bubble("Penguinnn..", "gm", name_bounds=name_bounds),
    )
    events = await reader.poll_once()
    assert len(events) == 1
    assert events[0].sender == "Penguinnn🐧"  # emoji recovered


@pytest.mark.asyncio
async def test_flapping_emoji_recovery_does_not_re_emit_command():
    # Regression: a sender whose emoji-recovery succeeds on some polls and fails
    # on others must NOT change the message's dedup identity, or the same command
    # gets re-processed (the "Already playing" x2 bug). Identity comes from the
    # raw dump; recovery is display-only.
    name_bounds = "[1,2][3,4]"
    calls = {"n": 0}

    def flapping_resolver(rid):
        calls["n"] += 1
        return {} if calls["n"] == 1 else {name_bounds: "Siya🌷"}  # fail once, then succeed

    reader, holder, received = _make_reader(text_resolver=flapping_resolver)
    holder["xml"] = _screen(_bubble("bob", "hi"))
    await reader.poll_once()  # prime baseline

    holder["xml"] = _screen(_bubble("bob", "hi"), _bubble("Siya..", "/add song", name_bounds=name_bounds))
    first = await reader.poll_once()   # recovery fails -> sender "Siya.."
    second = await reader.poll_once()  # recovery succeeds -> display "Siya🌷"
    third = await reader.poll_once()

    assert len(first) == 1               # emitted exactly once
    assert second == [] and third == []  # never re-emitted despite recovery flapping
    assert len(received) == 1


@pytest.mark.asyncio
async def test_recovery_skipped_when_no_corruption():
    calls: list[str] = []

    def resolver(rid):
        calls.append(rid)
        return {}

    reader, holder, _ = _make_reader(text_resolver=resolver)
    holder["xml"] = _screen(_bubble("alice", "hi"))
    await reader.poll_once()  # prime
    holder["xml"] = _screen(_bubble("alice", "hi"), _bubble("bob", "yo"))
    await reader.poll_once()
    assert calls == []  # plain names -> no accessibility-API calls


@pytest.mark.asyncio
async def test_recovered_name_matches_owner_permission():
    # A corrupted owner name must still resolve so permissions work.
    name_bounds = "[1,2][3,4]"
    resolver = lambda rid: {name_bounds: "Siya👑"}  # noqa: E731
    reader, holder, received = _make_reader(
        environ={"WAKIE_IDENTITY__BOT_USERNAME": "Anuraag", "WAKIE_IDENTITY__OWN_BUBBLE_CLASS": ""},
        text_resolver=resolver,
    )
    holder["xml"] = _screen(_bubble("alice", "hi"))
    await reader.poll_once()  # prime
    holder["xml"] = _screen(
        _bubble("alice", "hi"),
        _bubble("Siya..", "hello", name_bounds=name_bounds),
    )
    events = await reader.poll_once()
    assert events[0].sender == "Siya👑"
