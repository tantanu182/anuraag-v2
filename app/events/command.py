"""Command-pipeline events (Milestone 4).

Flow::

    MessageReceived --(dispatcher parses)--> CommandParsed
    handler returns text --(dispatcher)--> SendMessageRequested
    sender performs UI send --> MessageSent

Keeping these in the ``events`` layer lets the sender (in the ``wakie`` package)
react to :class:`SendMessageRequested` without the ``commands`` package ever
importing ``wakie`` — they meet only at the bus.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.events.event_types import BaseEvent


@dataclass(frozen=True, slots=True)
class CommandParsed(BaseEvent):
    """A valid command was recognised in a message (emitted for audit/observers).

    Attributes
    ----------
    sender:
        Display name of the user who issued the command.
    name:
        Canonical command name (alias already resolved), without the prefix.
    arg_string:
        The remainder of the message after the command name (raw).
    args:
        ``arg_string`` split on whitespace.
    """

    sender: str = ""
    name: str = ""
    arg_string: str = ""
    args: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class SendMessageRequested(BaseEvent):
    """A request to send a message into the chat.

    Handlers never touch the UI; they return text that the dispatcher turns into
    this event, which the sender fulfils. ``reply_to`` optionally carries the
    ``event_id`` of the message being answered (for correlation / threaded reply
    later).
    """

    text: str = ""
    reply_to: str | None = None


@dataclass(frozen=True, slots=True)
class MessageSent(BaseEvent):
    """Confirmation that a message was sent (or would have been, in dry-run)."""

    text: str = ""
    dry_run: bool = False
