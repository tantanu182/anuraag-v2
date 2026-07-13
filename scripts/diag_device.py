"""Manual diagnostic: connect to the real device and report its state.

Requires LDPlayer running and reachable via ADB (``adb devices`` should list the
serial in config/config.yaml, default ``emulator-5554``). Run from the repo root:

    py scripts/diag_device.py

It connects through the real DeviceSession, prints a diagnostics snapshot, and
disconnects. It does NOT read messages or send anything (that is Milestone 3).
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import LoggingConfig, load_config  # noqa: E402
from app.core.container import build_container  # noqa: E402
from app.core.logging_setup import setup_logging  # noqa: E402
from app.events.device import (  # noqa: E402
    DeviceConnected,
    DeviceConnectionFailed,
    DeviceLost,
)
from app.wakie.device_session import DeviceConnectionError  # noqa: E402

_CONFIG = Path("config") / "config.yaml"


async def main() -> int:
    setup_logging(LoggingConfig(level="INFO", to_file=False))
    config = load_config(_CONFIG if _CONFIG.is_file() else None)
    container = build_container(config)

    container.bus.subscribe(
        DeviceConnected, lambda e: print(f"  [event] DeviceConnected serial={e.serial}")
    )
    container.bus.subscribe(
        DeviceConnectionFailed,
        lambda e: print(f"  [event] DeviceConnectionFailed: {e.error}"),
    )
    container.bus.subscribe(
        DeviceLost, lambda e: print(f"  [event] DeviceLost reason={e.reason}")
    )

    print(f"Connecting to serial={config.device.serial} package={config.device.package}")
    try:
        info = await container.device.connect()
    except DeviceConnectionError as exc:
        print(f"\nFAILED: {exc}")
        print("Check that LDPlayer is running and `adb devices` lists the serial.")
        return 1

    print("\nDevice diagnostics")
    print("  serial          :", info.serial)
    print("  model           :", info.model)
    print("  sdk             :", info.sdk)
    print("  resolution      :", f"{info.width}x{info.height}")
    print("  current package :", info.current_package)
    print("  wakie installed :", info.wakie_installed)
    print("  wakie running   :", info.wakie_running)

    await container.device.disconnect(reason="diag-complete")
    print("\nOK - device session connected, reported, and disconnected cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
