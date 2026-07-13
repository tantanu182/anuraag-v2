"""Tests for the Wakie UI selector map."""

from __future__ import annotations

from app.wakie.ui_mapper import UiSelectors

PKG = "com.wakie.android"


def test_app_ids_are_package_prefixed():
    sel = UiSelectors.for_package(PKG)
    assert sel.bubble == "com.wakie.android:id/bubble"
    assert sel.username == "com.wakie.android:id/name"
    assert sel.quote_name == "com.wakie.android:id/quote_name"
    assert sel.message_text == "com.wakie.android:id/text"
    assert sel.message_time == "com.wakie.android:id/message_time"
    assert sel.chat_input == "com.wakie.android:id/text_input"
    assert sel.send_button == "com.wakie.android:id/send"


def test_framework_id_is_literal():
    sel = UiSelectors.for_package(PKG)
    assert sel.chat_list == "android:id/list"  # not package-prefixed


def test_send_fallbacks_present_and_prefixed():
    sel = UiSelectors.for_package(PKG)
    assert sel.send_button in sel.send_button_fallbacks
    assert all(f.startswith(f"{PKG}:id/") for f in sel.send_button_fallbacks)


def test_selectors_follow_configured_package():
    sel = UiSelectors.for_package("com.example.other")
    assert sel.bubble == "com.example.other:id/bubble"


def test_bubble_xpath():
    sel = UiSelectors.for_package(PKG)
    assert sel.bubble_xpath == '//*[@resource-id="com.wakie.android:id/bubble"]'
    assert sel.by_id("x:y") == '//*[@resource-id="x:y"]'
