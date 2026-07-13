"""Extractor tests against a real captured Wakie hierarchy fixture."""

from __future__ import annotations

from pathlib import Path

from app.wakie.extractor import ChatExtractor
from app.wakie.ui_mapper import UiSelectors

FIXTURE = Path(__file__).parent / "fixtures" / "wakie_chat_sample.xml"


def _extract():
    xml = FIXTURE.read_text(encoding="utf-8")
    return ChatExtractor(UiSelectors.for_package("com.wakie.android")).extract(xml)


def test_extracts_all_visible_bubbles_in_order():
    msgs = _extract()
    assert len(msgs) == 4
    # Document order == chronological order.
    assert msgs[0].sender == "Anuraag"
    assert msgs[1].text == "/add hoyna hoyna"
    assert msgs[3].text.startswith("Added:")


def test_bot_bubbles_are_frame_layout():
    msgs = _extract()
    assert msgs[0].bubble_class == "android.widget.FrameLayout"  # bot
    assert msgs[3].bubble_class == "android.widget.FrameLayout"  # bot
    assert msgs[1].bubble_class == "android.widget.RelativeLayout"  # user
    assert msgs[2].bubble_class == "android.widget.RelativeLayout"  # user


def test_masked_username_preserved_raw():
    msgs = _extract()
    assert msgs[1].sender == "................"


def test_reply_quote_captured_and_body_is_own_text():
    msgs = _extract()
    reply = msgs[2]
    assert reply.sender == "AMMU❤️"
    assert reply.quote_sender == "Anuraag"
    assert reply.quote_text.startswith("Now playing:")
    # The body is the reply itself, NOT the quoted text (V1 reply-preview bug).
    assert reply.text.startswith("Yevardi")
    assert "Now playing" not in reply.text


def test_time_label_captured_but_not_in_identity():
    msgs = _extract()
    assert msgs[1].time_label == "11:24 PM"
    # content_key must be independent of the time label.
    from dataclasses import replace

    same_but_later = replace(msgs[1], time_label="11:59 PM")
    assert same_but_later.content_key == msgs[1].content_key


def test_sender_bounds_captured_for_recovery():
    msgs = _extract()
    # Bounds of the name node are captured so corrupted names can be recovered
    # via the accessibility API (matched by bounds).
    assert msgs[1].sender_bounds == "[118,761][217,786]"
    assert all(m.sender_bounds for m in msgs)


def test_content_key_ignores_sender_and_dot_runs():
    # Identity must be stable when an emoji sender renders differently across
    # polls (varying dots) — otherwise the same command gets answered twice.
    from app.wakie.message_model import ChatMessage

    a = ChatMessage(sender="✨Siya..", text="/talk hello")
    b = ChatMessage(sender="✨Siya....", text="/talk hello")   # more dots
    c = ChatMessage(sender="totally different", text="/talk hello")
    assert a.content_key == b.content_key == c.content_key
    # Different text still yields a different identity.
    assert ChatMessage(sender="✨Siya..", text="/talk world").content_key != a.content_key


def test_malformed_xml_returns_empty():
    ext = ChatExtractor(UiSelectors.for_package("com.wakie.android"))
    assert ext.extract("<not-valid") == []
    assert ext.extract("") == []
