"""Manual diagnostic: play a short clip to the configured audio device.

Confirms VLC opens the VB-Audio cable (or whatever ``audio.vlc_audio_device`` is)
and that sound flows into it. Run from the repo root:

    py scripts/diag_audio.py                  # plays a default test song ~10s
    py scripts/diag_audio.py "song name"      # plays your search ~10s

This plays AUDIBLY into the configured device — if that's the VB-Audio cable,
it will reach Wakie and the room. Use a quiet clip or a test room.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import LoggingConfig, load_config  # noqa: E402
from app.core.logging_setup import setup_logging  # noqa: E402
from app.music.player import PlaybackStatus, VlcAudioPlayer  # noqa: E402
from app.music.youtube import YouTubeService  # noqa: E402

_CONFIG = Path("config") / "config.yaml"
_SECONDS = 10


def main() -> int:
    setup_logging(LoggingConfig(level="INFO", to_file=False))
    config = load_config(_CONFIG if _CONFIG.is_file() else None)
    query = sys.argv[1] if len(sys.argv) > 1 else "lofi test tone"

    print(f"Configured device: {config.audio.vlc_audio_device!r}")
    yt = YouTubeService(config)
    track = yt.resolve(query, "diag")
    print(f"Resolved: {track.title}")
    url = yt.stream_url(track)

    player = VlcAudioPlayer(config.audio)
    player._ensure()
    print(f"Resolved device id: {player._device_id or '(system default)'}")
    player.play(url)

    for _ in range(int(_SECONDS / 0.5)):
        status = player.status()
        if status is PlaybackStatus.ERROR:
            print("ERROR: playback failed — check the audio device.")
            player.shutdown()
            return 1
        time.sleep(0.5)

    player.stop()
    player.shutdown()
    print(f"OK - played ~{_SECONDS}s to {config.audio.vlc_audio_device!r} with no output errors.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
