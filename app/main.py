"""Application bootstrap.

Wiring order: load config → set up logging → build the DI container → register
the demo audit subscriber → run the lifecycle until Ctrl+C. Milestone 1 has no
Wakie logic; this simply proves the foundation runs end-to-end.
"""

from __future__ import annotations

import argparse
import asyncio
import signal
from pathlib import Path

from app.core.config import load_config
from app.core.container import Container, build_container
from app.core.lifecycle import AppRunner
from app.core.logging_setup import get_logger, setup_logging
from app.events.event_types import BaseEvent

_DEFAULT_CONFIG = Path("config") / "config.yaml"


def _register_audit_subscriber(container: Container) -> None:
    """Log every event that flows across the bus (subscribes to BaseEvent)."""
    log = get_logger("app.audit")

    def _on_event(event: BaseEvent) -> None:
        log.info("event %s id=%s source=%s", event.name, event.event_id, event.source)

    container.bus.subscribe(BaseEvent, _on_event)


async def _run(config_path: Path, *, dry_run: bool) -> None:
    config = load_config(config_path)
    setup_logging(config.logging)
    log = get_logger(__name__)
    log.info("configuration loaded from %s", config_path)

    container = build_container(config, dry_run=dry_run)
    _register_audit_subscriber(container)

    runner = AppRunner(container)

    # Wire OS signals to a graceful shutdown where the platform supports it.
    loop = asyncio.get_running_loop()
    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is None:
            continue
        try:
            loop.add_signal_handler(
                sig, lambda s=sig_name: runner.request_shutdown(f"signal:{s}")
            )
        except NotImplementedError:
            # add_signal_handler is unavailable on Windows event loops; the
            # KeyboardInterrupt path below handles Ctrl+C there.
            pass

    try:
        await runner.run()
    except asyncio.CancelledError:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Wakie Music Bot V2")
    parser.add_argument(
        "--config",
        type=Path,
        default=_DEFAULT_CONFIG,
        help=f"path to config YAML (default: {_DEFAULT_CONFIG})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="read and process messages but log replies instead of sending them",
    )
    args = parser.parse_args()

    try:
        asyncio.run(_run(args.config, dry_run=args.dry_run))
    except KeyboardInterrupt:
        # Windows Ctrl+C path: asyncio.run surfaces KeyboardInterrupt. The
        # lifecycle's finally-block still runs teardown during cancellation.
        get_logger(__name__).info("interrupted; exiting")


if __name__ == "__main__":
    main()
