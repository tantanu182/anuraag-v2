"""Parse a chat message into a command, if it is one.

A pure, side-effect-free unit: given text, return a :class:`ParsedCommand` or
``None``. The dispatcher owns the bus interaction; keeping parsing pure makes it
trivially testable and reusable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ParsedCommand:
    """A recognised command.

    Attributes
    ----------
    name:
        Command name in lowercase, without the prefix (alias resolution happens
        later, in the registry).
    arg_string:
        Everything after the command name, stripped (raw remainder).
    args:
        ``arg_string`` split on whitespace.
    """

    name: str
    arg_string: str
    args: tuple[str, ...]


class CommandParser:
    """Extracts a command from message text using a configurable prefix."""

    def __init__(self, prefix: str = "/") -> None:
        if not prefix:
            raise ValueError("command prefix must be non-empty")
        self._prefix = prefix
        # <prefix><name><whitespace><rest>. Name = letters/digits/_/- starting
        # with a letter. Anchored to the start of the (stripped) text so quoted
        # command text inside a sentence is not treated as a command.
        self._pattern = re.compile(
            rf"^{re.escape(prefix)}([a-zA-Z][\w-]*)(?:\s+(.*))?$",
            re.DOTALL,
        )

    def parse(self, text: str) -> ParsedCommand | None:
        """Return a :class:`ParsedCommand`, or ``None`` if ``text`` isn't one."""
        if not text:
            return None
        match = self._pattern.match(text.strip())
        if not match:
            return None
        name = match.group(1).lower()
        arg_string = (match.group(2) or "").strip()
        args = tuple(arg_string.split()) if arg_string else ()
        return ParsedCommand(name=name, arg_string=arg_string, args=args)
