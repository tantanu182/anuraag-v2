"""Event layer — the pure vocabulary and the bus that carries it.

This package depends on nothing app-specific. Import it freely from any layer;
never let it import upward into ``core``, ``wakie``, ``commands``, etc.
"""

from app.events.command import CommandParsed, MessageSent, SendMessageRequested
from app.events.device import (
    DeviceConnected,
    DeviceConnectionFailed,
    DeviceLost,
)
from app.events.event_bus import EventBus
from app.events.event_types import (
    AppStarted,
    AppStopping,
    BaseEvent,
    ErrorOccurred,
    Heartbeat,
)
from app.events.message import MessageReceived

__all__ = [
    "EventBus",
    "BaseEvent",
    "AppStarted",
    "AppStopping",
    "Heartbeat",
    "ErrorOccurred",
    "DeviceConnected",
    "DeviceConnectionFailed",
    "DeviceLost",
    "MessageReceived",
    "CommandParsed",
    "SendMessageRequested",
    "MessageSent",
]
