"""Extracted-message value object and stable content identity.

A :class:`ChatMessage` is one parsed bubble. Its :attr:`content_key` is the
identity used for deduplication. Two things make it stable across polls:

* It **excludes the time label** (Wakie can mutate it), which was V1's
  duplicate-processing bug (#3).
* It is based on the message **text** (and quote), **not the sender** — because
  an emoji sender name (e.g. ``✨Siya🌷``) is corrupted by the XML dump to a run
  of dots whose exact rendering can vary between polls. Keying on the sender made
  the same command's identity flip → the viewport diff re-emitted it → the bot
  answered twice. Commands are plain text, so text is a stable anchor.
* Any residual dot-runs (from emoji the dump mangled) are collapsed, so a
  varying number of dots can't change the key either.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

_DOT_RUN = re.compile(r"\.{2,}")


def normalize_text(value: str | None) -> str:
    """Collapse whitespace and strip, for stable comparison/keys."""
    if not value:
        return ""
    return " ".join(value.split()).strip()


def _stable(value: str | None) -> str:
    """Normalize and collapse dot-runs so emoji-corruption can't shift the key."""
    return _DOT_RUN.sub(".", normalize_text(value))


@dataclass(frozen=True, slots=True)
class ChatMessage:
    """One chat bubble extracted from the Wakie UI.

    Attributes
    ----------
    sender:
        Raw displayed name (may be masked, e.g. ``"................"``).
    text:
        The bubble's own body text (``id/text``), never the quoted text.
    time_label:
        Raw time string (metadata only, excluded from identity).
    quote_sender / quote_text:
        Present when the message is a reply.
    bubble_class:
        The Android layout class of the bubble container — used as a hard
        self-message signal (own bubbles use a different class).
    """

    sender: str
    text: str
    time_label: str | None = None
    quote_sender: str | None = None
    quote_text: str | None = None
    bubble_class: str = ""
    # UI bounds of the name/text nodes ("[l,t][r,b]"), used to recover true text
    # for fields the XML dump corrupts (emoji → dots) via the accessibility API.
    sender_bounds: str = ""
    text_bounds: str = ""

    @property
    def content_key(self) -> str:
        """Stable identity hash of (text, quote) — no sender, no time label."""
        basis = "\x1f".join((_stable(self.text), _stable(self.quote_text)))
        return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]
