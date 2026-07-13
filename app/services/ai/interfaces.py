"""AI extension interfaces (Milestone 10).

These are the seams for the "future" AI features (LLM chat, Whisper transcription,
TTS). Defining them as small protocols now means the rest of the system depends
on the *interface*, and a real GPU/Whisper/LLM implementation can be dropped in
later without touching callers — the whole point of the milestone-10 groundwork.

Full model-backed implementations (Whisper on GPU, local LLMs, TTS) are
intentionally out of scope for this pass: they require model downloads / GPU /
API keys that can't be exercised here. A :mod:`app.services.ai.null` no-op and an
optional Claude-backed :class:`app.services.ai.claude.ClaudeLLMClient` ship as the
reference implementations.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class LLMClient(Protocol):
    """A large-language-model chat client."""

    @property
    def available(self) -> bool:
        """True if the client is configured and ready to answer."""
        ...

    async def ask(self, prompt: str, *, system: str | None = None) -> str:
        """Return a completion for ``prompt``."""
        ...


@runtime_checkable
class Transcriber(Protocol):
    """Speech-to-text (e.g. Whisper). Reserved for future voice features."""

    @property
    def available(self) -> bool: ...

    async def transcribe(self, audio_path: str) -> str: ...


@runtime_checkable
class SpeechSynthesizer(Protocol):
    """Text-to-speech. Reserved for future voice features."""

    @property
    def available(self) -> bool: ...

    async def synthesize(self, text: str, out_path: str) -> str: ...
