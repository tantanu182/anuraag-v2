"""Parse a Wakie UI hierarchy dump into ordered chat messages.

The extractor treats the Android hierarchy XML as a **viewport**: it returns the
messages currently rendered, in top-to-bottom (document) order, which for an
append-only chat is chronological order. It is a pure function of the XML string,
so it is fully testable against captured fixtures with no device.

Bubble structure (confirmed empirically against the live app)::

    <node resource-id=".../bubble" class="android.widget.FrameLayout|RelativeLayout">
        <node resource-id=".../name"          text="Anuraag"/>
        <node resource-id=".../message_time"  text="11:23 PM"/>
        <node resource-id=".../quote_name"    text="..."/>   (replies only)
        <node resource-id=".../quote_text"    text="..."/>   (replies only)
        <node resource-id=".../text"          text="the message body"/>
    </node>
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from app.core.logging_setup import get_logger
from app.wakie.message_model import ChatMessage
from app.wakie.ui_mapper import UiSelectors

logger = get_logger(__name__)


class ChatExtractor:
    """Extracts :class:`ChatMessage` objects from a hierarchy XML dump."""

    def __init__(self, selectors: UiSelectors) -> None:
        self._sel = selectors
        # Precompute the id suffixes we look for inside each bubble.
        self._suffixes = {
            "name": _suffix(selectors.username),
            "message_time": _suffix(selectors.message_time),
            "quote_name": _suffix(selectors.quote_name),
            "quote_text": "quote_text",  # not exposed on UiSelectors; fixed id
            "text": _suffix(selectors.message_text),
        }
        self._bubble_suffix = _suffix(selectors.bubble)

    def extract(self, hierarchy_xml: str) -> list[ChatMessage]:
        """Return the messages visible in ``hierarchy_xml``, in order.

        Malformed XML yields an empty list (logged), never an exception — a bad
        dump must not crash the poll loop.
        """
        if not hierarchy_xml:
            return []
        try:
            root = ET.fromstring(hierarchy_xml)
        except ET.ParseError as exc:
            logger.warning("could not parse hierarchy XML: %s", exc)
            return []

        messages: list[ChatMessage] = []
        for node in root.iter("node"):
            if _rid(node).endswith(f":id/{self._bubble_suffix}"):
                msg = self._parse_bubble(node)
                if msg is not None:
                    messages.append(msg)
        return messages

    def _parse_bubble(self, bubble: ET.Element) -> ChatMessage | None:
        """Build a ChatMessage from a bubble subtree, or None if it has no text."""
        found: dict[str, str] = {}
        bounds: dict[str, str] = {}
        for child in bubble.iter("node"):
            rid = _rid(child)
            if not rid:
                continue
            suffix = rid.rsplit("/", 1)[-1]
            # Take the first occurrence of each field within the bubble.
            for field, want in self._suffixes.items():
                if suffix == want and field not in found:
                    found[field] = child.get("text", "") or ""
                    bounds[field] = child.get("bounds", "") or ""

        text = found.get("text", "").strip()
        if not text:
            # A bubble with no body (e.g. media-only) is not a text message.
            return None

        return ChatMessage(
            sender=found.get("name", "").strip(),
            text=text,
            time_label=found.get("message_time") or None,
            quote_sender=(found.get("quote_name") or None),
            quote_text=(found.get("quote_text") or None),
            bubble_class=bubble.get("class", ""),
            sender_bounds=bounds.get("name", ""),
            text_bounds=bounds.get("text", ""),
        )


def _rid(node: ET.Element) -> str:
    return node.get("resource-id", "") or ""


def _suffix(resource_id: str) -> str:
    """Return the id suffix after the last ``/`` (e.g. ``bubble``)."""
    return resource_id.rsplit("/", 1)[-1] if resource_id else ""
