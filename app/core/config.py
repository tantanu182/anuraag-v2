"""Typed, layered configuration.

Configuration is loaded from a YAML file and then overridden by environment
variables. It is validated into immutable dataclasses so the rest of the app
reads well-typed attributes instead of scattered ``os.getenv`` calls (V1 had
40+ module-level env reads, which made the effective config impossible to see in
one place and impossible to pass around explicitly).

Override precedence (lowest → highest):
    dataclass defaults  <  config.yaml  <  environment variables

Environment override syntax
---------------------------
``WAKIE_`` prefix, ``__`` (double underscore) to descend into a nested section::

    WAKIE_DEVICE__SERIAL=127.0.0.1:5555
    WAKIE_POLLING__INTERVAL=1.0
    WAKIE_LOGGING__LEVEL=DEBUG

Values are coerced to the target field's type; a bad value raises
:class:`ConfigError` with a clear message.
"""

from __future__ import annotations

import dataclasses
import os
from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any, Mapping, get_type_hints

try:
    import yaml
except ImportError as exc:  # pragma: no cover - dependency guard
    raise ImportError(
        "PyYAML is required for configuration. Install with: pip install pyyaml"
    ) from exc


ENV_PREFIX = "WAKIE_"
ENV_NESTING_SEP = "__"


class ConfigError(Exception):
    """Raised when configuration cannot be loaded or validated."""


# --- config sections --------------------------------------------------------
# Values are seeded from V1 (config.py / storage/.env) so V2 behaves the same
# once the corresponding milestones are implemented. Fields owned by later
# milestones are present but unused in Milestone 1.


@dataclass(frozen=True, slots=True)
class DeviceConfig:
    """LDPlayer / ADB connection (used from Milestone 2)."""

    serial: str = "emulator-5554"
    package: str = "com.wakie.android"
    connect_timeout: int = 30


@dataclass(frozen=True, slots=True)
class PollingConfig:
    """Message-read cadence (Milestone 3).

    ``interval`` is the idle cadence; ``active_interval`` is the (shorter) delay
    used right after a poll that found new messages, so bursts of chat are caught
    quickly instead of being lost between slow polls (mitigates V1 #1/#2).
    """

    interval: float = 1.0
    active_interval: float = 0.3
    reader_retry_attempts: int = 3
    reader_retry_delay: float = 1.0


@dataclass(frozen=True, slots=True)
class AudioConfig:
    """VLC playback settings (used from Milestone 6)."""

    vlc_audio_device: str = "CABLE Input (VB-Audio Virtual Cable)"
    default_volume: int = 80
    max_volume: int = 200


@dataclass(frozen=True, slots=True)
class IdentityConfig:
    """Who the bot is and who may command it (used from Milestone 3/4/9).

    ``own_bubble_class`` is the Android layout class Wakie uses for the logged-in
    account's *own* outgoing message bubbles. Determined empirically: the bot's
    bubbles render as ``android.widget.FrameLayout`` while other users' render as
    ``android.widget.RelativeLayout``. Used as a hard, string-independent
    self-message signal alongside ``bot_username`` (fixes V1 #4). Set to empty to
    rely on ``bot_username`` alone.
    """

    bot_username: str = ""
    owner_username: str = "owner"
    delegated_users: tuple[str, ...] = ()
    own_bubble_class: str = "android.widget.FrameLayout"


@dataclass(frozen=True, slots=True)
class MusicConfig:
    """Queue/playback/autoplay settings (Milestones 5-8)."""

    songs_dir: str = "songs"
    max_queue_size: int = 15        # global cap on the user queue
    max_per_user: int = 3           # max pending songs one user may have queued
    max_track_seconds: int = 900    # reject songs longer than this (0 = no limit)
    autoplay: str = "local"  # "local" | "none"


@dataclass(frozen=True, slots=True)
class AiConfig:
    """AI extension settings (Milestone 10).

    ``provider`` selects the LLM backend for ``/ask``:

    * ``"groq"``   — free hosted API (needs a free key from console.groq.com)
    * ``"ollama"`` — fully local, no key (needs Ollama running)
    * ``"gemini"`` — Google's free tier (needs a free key)
    * ``"claude"`` — Anthropic (paid)
    * ``"openai-compat"`` — any endpoint via ``base_url``
    * ``"none"``   — AI disabled

    Empty ``api_key`` (for providers that need one) leaves ``/ask`` disabled.
    Prefer setting the key via ``WAKIE_AI__API_KEY`` rather than committing it.
    ``base_url`` overrides the provider's default endpoint (required for
    ``openai-compat``).
    """

    provider: str = "groq"
    model: str = "llama-3.3-70b-versatile"
    api_key: str = ""
    base_url: str = ""
    # Base *personality* for /talk. Describe tone/character only — the bot's real
    # facts (its command list, what's playing, its creator/admins) are injected
    # automatically each message, so don't hard-code those here. "{name}" is
    # filled from identity.bot_username (or "Anuraag").
    persona: str = (
        "You are {name}, a reserved, kind, caring, music-loving guy hanging out in "
        "this Wakie room — smart and a little charming. Your creator is Siya."
    )


@dataclass(frozen=True, slots=True)
class CommandsConfig:
    """Command parsing/dispatch settings (Milestone 4)."""

    prefix: str = "/"
    cooldown_seconds: float = 2.0
    respond_to_unknown: bool = True
    unknown_cooldown: float = 30.0  # min seconds between "unknown command" replies per user


@dataclass(frozen=True, slots=True)
class SenderConfig:
    """UI-send settings (Milestone 4).

    ``wait_timeout`` is how long to wait for the input field / send button to
    exist before giving up — using explicit waits instead of V1's fixed sleeps
    (fixes #8).
    """

    wait_timeout: float = 5.0
    verify_cleared_timeout: float = 3.0


@dataclass(frozen=True, slots=True)
class MessagesConfig:
    """Chat announcements posted on startup/shutdown (empty string disables)."""

    startup: str = "🎵 Music bot is online! Type /help for commands."
    shutdown: str = "Music bot going offline. See you!"


@dataclass(frozen=True, slots=True)
class LoggingConfig:
    """Structured-logging settings (Milestone 1)."""

    level: str = "INFO"
    log_dir: str = "logs"
    to_file: bool = True
    to_console: bool = True


@dataclass(frozen=True, slots=True)
class AppConfig:
    """Root configuration object passed through the DI container."""

    device: DeviceConfig = field(default_factory=DeviceConfig)
    polling: PollingConfig = field(default_factory=PollingConfig)
    audio: AudioConfig = field(default_factory=AudioConfig)
    identity: IdentityConfig = field(default_factory=IdentityConfig)
    commands: CommandsConfig = field(default_factory=CommandsConfig)
    sender: SenderConfig = field(default_factory=SenderConfig)
    music: MusicConfig = field(default_factory=MusicConfig)
    ai: AiConfig = field(default_factory=AiConfig)
    messages: MessagesConfig = field(default_factory=MessagesConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)


# --- loading ----------------------------------------------------------------


def _coerce(value: Any, target_type: Any, path: str) -> Any:
    """Coerce a scalar ``value`` to ``target_type``, raising ConfigError.

    Handles the field types actually used above: ``str``, ``int``, ``float``,
    ``bool``, and ``tuple[str, ...]``. Anything already of the right type is
    passed through.
    """
    # tuple[str, ...] — accept a list (YAML) or comma-separated string (env).
    origin = getattr(target_type, "__origin__", None)
    if origin is tuple:
        if isinstance(value, str):
            items = [v.strip() for v in value.split(",") if v.strip()]
        elif isinstance(value, (list, tuple)):
            items = [str(v).strip() for v in value]
        else:
            raise ConfigError(f"{path}: expected a list, got {value!r}")
        return tuple(items)

    if target_type is bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in ("1", "true", "yes", "on"):
                return True
            if lowered in ("0", "false", "no", "off"):
                return False
        raise ConfigError(f"{path}: expected a boolean, got {value!r}")

    if target_type in (int, float, str):
        try:
            return target_type(value)
        except (TypeError, ValueError) as exc:
            raise ConfigError(
                f"{path}: expected {target_type.__name__}, got {value!r}"
            ) from exc

    return value


def _build(dc_type: type, data: Mapping[str, Any], path: str = "") -> Any:
    """Recursively build a dataclass instance from a mapping.

    Unknown keys raise ConfigError (typos should fail loudly, not silently do
    nothing — a V1 debugging pain point).
    """
    if not is_dataclass(dc_type):
        raise ConfigError(f"{path or '<root>'}: {dc_type!r} is not a dataclass")

    field_map = {f.name: f for f in fields(dc_type)}
    # Resolve annotations to real types (``from __future__ import annotations``
    # makes ``field.type`` a string, so use get_type_hints).
    resolved = get_type_hints(dc_type)
    for key in data:
        if key not in field_map:
            where = f"{path}." if path else ""
            raise ConfigError(f"unknown config key: {where}{key}")

    kwargs: dict[str, Any] = {}
    for name in field_map:
        if name not in data:
            continue
        child_path = f"{path}.{name}" if path else name
        value = data[name]
        field_type = resolved[name]
        if isinstance(field_type, type) and is_dataclass(field_type):
            if not isinstance(value, Mapping):
                raise ConfigError(f"{child_path}: expected a mapping, got {value!r}")
            kwargs[name] = _build(field_type, value, child_path)
        else:
            kwargs[name] = _coerce(value, field_type, child_path)
    return dc_type(**kwargs)


def _apply_env_overrides(
    data: dict[str, Any], environ: Mapping[str, str]
) -> dict[str, Any]:
    """Merge ``WAKIE_``-prefixed env vars into the raw config dict in place."""
    for raw_key, raw_value in environ.items():
        if not raw_key.startswith(ENV_PREFIX):
            continue
        path = raw_key[len(ENV_PREFIX) :].lower().split(ENV_NESTING_SEP)
        if not path or not path[0]:
            continue
        cursor = data
        for part in path[:-1]:
            node = cursor.get(part)
            if not isinstance(node, dict):
                node = {}
                cursor[part] = node
            cursor = node
        cursor[path[-1]] = raw_value
    return data


def load_config(
    path: str | Path | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> AppConfig:
    """Load, override, validate, and return the application configuration.

    Parameters
    ----------
    path:
        Path to a YAML config file. If ``None`` or the file is absent, defaults
        (plus env overrides) are used.
    environ:
        Environment mapping to read overrides from. Defaults to ``os.environ``.
        Injectable for tests.
    """
    environ = os.environ if environ is None else environ

    raw: dict[str, Any] = {}
    if path is not None:
        path = Path(path)
        if path.is_file():
            with path.open("r", encoding="utf-8") as fh:
                loaded = yaml.safe_load(fh) or {}
            if not isinstance(loaded, dict):
                raise ConfigError(f"{path}: top-level YAML must be a mapping")
            raw = loaded

    _apply_env_overrides(raw, environ)
    return _build(AppConfig, raw)


def to_dict(config: AppConfig) -> dict[str, Any]:
    """Return a plain nested dict of the config (handy for logging)."""
    return dataclasses.asdict(config)
