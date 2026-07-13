"""Manual diagnostic: watch the Event Bus deliver events end-to-end.

Run from the project root:

    py scripts/diag_event_bus.py

It registers a few subscribers (including one that raises, to demonstrate error
isolation), publishes a burst of events, and prints what each handler saw.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

# Allow running as a plain script (no install) by putting the repo root on path.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.logging_setup import setup_logging  # noqa: E402
from app.core.config import LoggingConfig  # noqa: E402
from app.events.event_bus import EventBus  # noqa: E402
from app.events.event_types import (  # noqa: E402
    AppStarted,
    AppStopping,
    BaseEvent,
    ErrorOccurred,
    Heartbeat,
)


async def main() -> None:
    setup_logging(LoggingConfig(level="INFO", to_file=False))
    bus = EventBus()

    def audit(event: BaseEvent) -> None:
        print(f"  [audit]  {event.name:12} id={event.event_id[:8]} source={event.source}")

    def on_heartbeat(event: Heartbeat) -> None:
        print(f"  [beat ]  sequence={event.sequence}")

    def broken(_event: BaseEvent) -> None:
        raise RuntimeError("intentional failure to show error isolation")

    def on_error(event: ErrorOccurred) -> None:
        print(f"  [ERROR]  isolated failure in {event.where}: {event.error}")

    bus.subscribe(BaseEvent, audit)
    bus.subscribe(Heartbeat, on_heartbeat)
    bus.subscribe(Heartbeat, broken)  # will raise; siblings must still run
    bus.subscribe(ErrorOccurred, on_error)

    print("Publishing AppStarted:")
    await bus.publish(AppStarted(source="diag"))

    print("\nPublishing 3 heartbeats (each triggers the broken handler):")
    for i in range(3):
        await bus.publish(Heartbeat(sequence=i, source="diag"))

    print("\nPublishing AppStopping:")
    await bus.publish(AppStopping(reason="diag-complete", source="diag"))

    print("\nDone. The broken handler failed on every heartbeat, yet every other")
    print("handler still ran and each failure was surfaced as ErrorOccurred.")


if __name__ == "__main__":
    asyncio.run(main())
