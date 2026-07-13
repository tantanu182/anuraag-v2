"""Audio playback via python-vlc, behind a small status-polling interface.

The :class:`PlaybackEngine` drives this by polling :meth:`status`. Keeping the
interface tiny (play/stop/pause/resume/volume/status) makes it trivial to swap a
fake in tests — ``vlc`` is imported lazily so the suite needs neither VLC nor an
audio device.
"""

from __future__ import annotations

from enum import Enum
from typing import Protocol

from app.core.config import AudioConfig
from app.core.logging_setup import get_logger

logger = get_logger(__name__)


class PlaybackStatus(str, Enum):
    """Normalised player state the engine reasons about."""

    IDLE = "idle"        # nothing loaded / stopped
    BUFFERING = "buffering"
    PLAYING = "playing"
    PAUSED = "paused"
    ENDED = "ended"      # finished naturally
    ERROR = "error"


class Player(Protocol):
    """The playback contract the engine depends on (real or fake)."""

    def play(self, source: str) -> None: ...
    def stop(self) -> None: ...
    def pause(self) -> None: ...
    def resume(self) -> None: ...
    def set_volume(self, volume: int) -> None: ...
    def status(self) -> PlaybackStatus: ...
    def shutdown(self) -> None: ...


class VlcAudioPlayer:
    """python-vlc implementation of :class:`Player`.

    All methods are synchronous and fast; the engine calls them from a worker
    thread via ``asyncio.to_thread``.
    """

    def __init__(self, config: AudioConfig) -> None:
        self._config = config
        self._instance = None
        self._player = None
        self._volume = config.default_volume
        self._device_id: str | None = None

    def _ensure(self) -> None:
        if self._player is not None:
            return
        import vlc  # noqa: PLC0415 - lazy so tests/CI need no VLC

        # ``--quiet`` stops VLC's C-level log spam (e.g. a flood of audio-output
        # errors); network/live caching helps flaky stream URLs (as in V1).
        self._instance = vlc.Instance(
            "--quiet", "--no-video", "--network-caching=3000", "--live-caching=3000"
        )
        self._player = self._instance.media_player_new()
        self._device_id = self._resolve_device_id(self._config.vlc_audio_device)
        self._apply_audio_device()

    def _resolve_device_id(self, wanted: str) -> str | None:
        """Map a friendly device name to VLC's real device id (GUID on Windows).

        VLC's ``audio_output_device_set`` needs the device *id*, not the
        description shown to users — passing the description silently fails to
        open any output (the cause of the 'module not functional' flood).
        """
        wanted = (wanted or "").strip()
        if not wanted or self._player is None:
            return None
        import vlc  # noqa: PLC0415

        head = self._player.audio_output_device_enum()
        found: str | None = None
        available: list[str] = []
        node = head
        while node:
            desc = node.contents.description
            dev_id = node.contents.device
            if desc:
                desc_s = desc.decode(errors="replace")
                available.append(desc_s)
                if dev_id and wanted.lower() in desc_s.lower():
                    found = dev_id.decode(errors="replace")
                    break
            node = node.contents.next
        if head:
            vlc.libvlc_audio_output_device_list_release(head)
        if found is None:
            logger.warning(
                "audio device %r not found; using system default. Available: %s",
                wanted, "; ".join(available) or "(none)",
            )
        return found

    def _apply_audio_device(self) -> None:
        if self._player is None or not self._device_id:
            return
        try:
            self._player.audio_output_device_set(None, self._device_id)
            logger.info("audio output -> %s", self._config.vlc_audio_device)
        except Exception as exc:  # noqa: BLE001 - never fatal
            logger.warning("could not set audio device: %r", exc)

    def play(self, source: str) -> None:
        self._ensure()
        media = self._instance.media_new(source)
        self._player.set_media(media)
        # Re-assert the device: some VLC builds only bind it once an aout exists.
        if self._device_id:
            self._player.audio_output_device_set(None, self._device_id)
        self._player.audio_set_volume(self._volume)
        self._player.play()

    def stop(self) -> None:
        if self._player is not None:
            self._player.stop()

    def pause(self) -> None:
        if self._player is not None:
            self._player.set_pause(1)

    def resume(self) -> None:
        if self._player is not None:
            self._player.set_pause(0)

    def set_volume(self, volume: int) -> None:
        self._volume = max(0, min(self._config.max_volume, volume))
        if self._player is not None:
            self._player.audio_set_volume(self._volume)

    def status(self) -> PlaybackStatus:
        if self._player is None:
            return PlaybackStatus.IDLE
        import vlc  # noqa: PLC0415

        state = self._player.get_state()
        return {
            vlc.State.NothingSpecial: PlaybackStatus.IDLE,
            vlc.State.Opening: PlaybackStatus.BUFFERING,
            vlc.State.Buffering: PlaybackStatus.BUFFERING,
            vlc.State.Playing: PlaybackStatus.PLAYING,
            vlc.State.Paused: PlaybackStatus.PAUSED,
            vlc.State.Stopped: PlaybackStatus.IDLE,
            vlc.State.Ended: PlaybackStatus.ENDED,
            vlc.State.Error: PlaybackStatus.ERROR,
        }.get(state, PlaybackStatus.IDLE)

    def shutdown(self) -> None:
        try:
            if self._player is not None:
                self._player.stop()
                self._player.release()
            if self._instance is not None:
                self._instance.release()
        except Exception as exc:  # noqa: BLE001
            logger.warning("error during player shutdown: %r", exc)
        finally:
            self._player = None
            self._instance = None
