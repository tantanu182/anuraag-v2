"""Manual diagnostic: read live Wakie chat and show new-message detection.

Requires LDPlayer running with Wakie open on a chat. Run from the repo root:

    py scripts/diag_reader.py            # live: poll the device a few times
    py scripts/diag_reader.py <file.xml> # offline: parse a captured dump

Live mode connects, primes on the first poll (existing messages are treated as
history), then polls repeatedly. Send a message in the room to watch it appear
exactly once. It parses only — no commands are handled (that is Milestone 4).
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import LoggingConfig, load_config  # noqa: E402
from app.core.container import build_container  # noqa: E402
from app.core.logging_setup import setup_logging  # noqa: E402
from app.events.message import MessageReceived  # noqa: E402
from app.wakie.device_session import DeviceConnectionError  # noqa: E402
from app.wakie.extractor import ChatExtractor  # noqa: E402
from app.wakie.ui_mapper import UiSelectors  # noqa: E402

_CONFIG = Path("config") / "config.yaml"
_POLLS = 12
_DELAY = 1.0


def _offline(path: Path) -> int:
    config = load_config(_CONFIG if _CONFIG.is_file() else None)
    ext = ChatExtractor(UiSelectors.for_package(config.device.package))
    msgs = ext.extract(path.read_text(encoding="utf-8"))
    print(f"Parsed {len(msgs)} bubble(s) from {path}:")
    for m in msgs:
        tag = "OWN" if m.bubble_class.endswith("FrameLayout") else "   "
        quote = f"  (reply to {m.quote_sender!r})" if m.quote_sender else ""
        print(f"  [{tag}] {m.sender!r}: {m.text!r}{quote}")
    return 0


async def _live() -> int:
    setup_logging(LoggingConfig(level="INFO", to_file=False))
    config = load_config(_CONFIG if _CONFIG.is_file() else None)
    container = build_container(config)

    def on_message(e: MessageReceived) -> None:
        quote = f"  (reply to {e.quote_sender!r})" if e.quote_sender else ""
        print(f"  NEW  {e.sender!r} @ {e.time_label}: {e.text!r}{quote}")

    container.bus.subscribe(MessageReceived, on_message)

    try:
        await container.device.connect()
    except DeviceConnectionError as exc:
        print(f"FAILED: {exc}")
        return 1

    print(f"Polling {_POLLS} times ({_DELAY}s apart). Send a message to see it appear.")
    print("(First poll primes; existing messages are treated as history.)\n")
    for i in range(_POLLS):
        events = await container.reader.poll_once()
        marker = "primed" if i == 0 else f"{len(events)} new"
        print(f"poll {i + 1:2}: {marker}")
        await asyncio.sleep(_DELAY)

    await container.device.disconnect(reason="diag-complete")
    print("\nOK - reader polled, deduplicated, and reported new messages only.")
    return 0


def main() -> int:
    if len(sys.argv) > 1:
        return _offline(Path(sys.argv[1]))
    return asyncio.run(_live())


if __name__ == "__main__":
    raise SystemExit(main())
