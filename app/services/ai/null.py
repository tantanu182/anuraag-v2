"""No-op AI implementations — the safe default when nothing is configured."""

from __future__ import annotations


class NullLLMClient:
    """An LLM client that is never available and answers with a notice."""

    @property
    def available(self) -> bool:
        return False

    async def ask(self, prompt: str, *, system: str | None = None) -> str:
        return "AI features are not configured."


class NullTranscriber:
    """A transcriber that is never available."""

    @property
    def available(self) -> bool:
        return False

    async def transcribe(self, audio_path: str) -> str:
        raise RuntimeError("transcription is not configured")
