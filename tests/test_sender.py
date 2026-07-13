"""Tests for MessageSender: dry-run, real UI send, and failure handling."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.core.config import load_config
from app.events.command import MessageSent, SendMessageRequested
from app.events.event_bus import EventBus
from app.wakie.sender import MessageSender
from app.wakie.ui_mapper import UiSelectors

SEL = UiSelectors.for_package("com.wakie.android")


class FakeInput:
    def __init__(self, found=True):
        self._found = found
        self.text = ""

    def wait(self, timeout=0):
        return self._found

    def set_text(self, t):
        self.text = t

    def get_text(self):
        return self.text

    def clear(self):
        self.text = ""


class FakeButton:
    def __init__(self, found=True, on_click=None):
        self._found = found
        self._on_click = on_click
        self.clicked = False

    @property
    def exists(self):
        return self._found

    def wait(self, timeout=0):
        return self._found

    def click(self):
        self.clicked = True
        if self._on_click:
            self._on_click()


class FakeMissing:
    exists = False

    def wait(self, timeout=0):
        return False


class FakeDevice:
    def __init__(self, *, input_found=True, button_found=True, clears=True):
        self.input = FakeInput(found=input_found)
        self.button = FakeButton(
            found=button_found, on_click=(self.input.clear if clears else None)
        )

    def __call__(self, resourceId=None):
        if resourceId == SEL.chat_input:
            return self.input
        if resourceId == SEL.send_button:
            return self.button
        return FakeMissing()


def _wire(device, dry_run=False, environ=None):
    config = load_config(None, environ=environ or {})
    bus = EventBus()
    sent: list[MessageSent] = []
    bus.subscribe(MessageSent, sent.append)
    session = SimpleNamespace(device=device)
    sender = MessageSender(config, bus, session, dry_run=dry_run)
    return bus, sent, sender


@pytest.mark.asyncio
async def test_dry_run_does_not_touch_device():
    device = FakeDevice()
    bus, sent, _ = _wire(device, dry_run=True)
    await bus.publish(SendMessageRequested(text="hello"))
    assert len(sent) == 1
    assert sent[0].dry_run is True
    assert device.button.clicked is False
    assert device.input.text == ""


@pytest.mark.asyncio
async def test_real_send_types_and_clicks():
    device = FakeDevice()
    bus, sent, _ = _wire(device)
    await bus.publish(SendMessageRequested(text="pong 🏓"))
    assert device.button.clicked is True
    assert len(sent) == 1
    assert sent[0].dry_run is False
    assert sent[0].text == "pong 🏓"


@pytest.mark.asyncio
async def test_empty_text_is_ignored():
    device = FakeDevice()
    bus, sent, _ = _wire(device)
    await bus.publish(SendMessageRequested(text=""))
    assert sent == []
    assert device.button.clicked is False


@pytest.mark.asyncio
async def test_missing_input_field_fails_without_crashing():
    device = FakeDevice(input_found=False)
    bus, sent, _ = _wire(device)
    await bus.publish(SendMessageRequested(text="hi"))
    assert sent == []  # send failed, no MessageSent, no exception raised


@pytest.mark.asyncio
async def test_missing_send_button_fails_without_crashing():
    device = FakeDevice(button_found=False)
    bus, sent, _ = _wire(device)
    await bus.publish(SendMessageRequested(text="hi"))
    assert sent == []


@pytest.mark.asyncio
async def test_send_reported_even_if_input_not_cleared():
    # Button click doesn't clear the input; sender should still report sent
    # (warns) rather than retrying and risking a double-send.
    device = FakeDevice(clears=False)
    bus, sent, _ = _wire(device, environ={"WAKIE_SENDER__VERIFY_CLEARED_TIMEOUT": "0.2"})
    await bus.publish(SendMessageRequested(text="hi"))
    assert len(sent) == 1
    assert device.button.clicked is True
