"""Wakie Android I/O layer (Milestones 2-3).

Milestone 2 provides:
* ``device_session`` — the single owner of the LDPlayer/ADB (uiautomator2)
  connection, plus diagnostics.
* ``ui_mapper`` — the resource-ID selector map, carried verbatim from V1.

Milestone 3 adds the message reader. This module is the *only* place that
touches uiautomator2 and communicates with the rest of the system exclusively
through the Event Bus — never by importing ``commands``, ``music``, or
``services``.
"""

from app.wakie.device_session import (
    DeviceConnectionError,
    DeviceError,
    DeviceInfo,
    DeviceNotConnected,
    DeviceSession,
)
from app.wakie.extractor import ChatExtractor
from app.wakie.message_model import ChatMessage
from app.wakie.reader import MessageReader
from app.wakie.self_filter import SelfMessageFilter
from app.wakie.sender import MessageSender, SendError
from app.wakie.ui_mapper import UiSelectors

__all__ = [
    "DeviceSession",
    "DeviceInfo",
    "DeviceError",
    "DeviceConnectionError",
    "DeviceNotConnected",
    "UiSelectors",
    "ChatExtractor",
    "ChatMessage",
    "SelfMessageFilter",
    "MessageReader",
    "MessageSender",
    "SendError",
]
