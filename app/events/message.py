"""Message events (Milestone 3).

:class:`MessageReceived` is the reader's sole output: one event per newly
discovered chat message that is not the bot's own. Command parsing/handling is a
later milestone; the reader only reports *what was said*, never interprets it.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.events.event_types import BaseEvent


@dataclass(frozen=True, slots=True)
class MessageReceived(BaseEvent):
    """A new chat message extracted from the Wakie UI.

    Attributes
    ----------
    sender:
        Displayed sender name as read from the UI. May be masked (e.g. a run of
        dots) when Wakie hides the name; kept raw here.
    text:
        The message body (the bubble's own ``id/text``). For a reply, this is the
        reply *itself*, never the quoted text.
    content_key:
        Stable content identity — hash of sender+text+quote, **excluding** the
        mutable time label. Two byte-identical messages share a ``content_key``;
        each emission still gets a unique :attr:`event_id`. Downstream must key
        "already handled" on ``event_id``/its own logic, **not** on
        ``content_key`` alone (that was V1's duplicate-processing bug).
    quote_sender / quote_text:
        The quoted author/body when this message is a reply; otherwise ``None``.
    time_label:
        The raw time string shown in the bubble (e.g. ``"11:23 PM"``). Metadata
        only — never part of identity.
    """

    sender: str = ""
    text: str = ""
    content_key: str = ""
    quote_sender: str | None = None
    quote_text: str | None = None
    time_label: str | None = None
