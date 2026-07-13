"""Optional Claude-backed LLM client (Milestone 10 reference implementation).

Uses the Anthropic SDK if it is installed and an API key is configured; otherwise
it reports itself unavailable and callers fall back to the null client. The SDK
is imported lazily so the dependency stays optional.
"""

from __future__ import annotations

import asyncio

from app.core.logging_setup import get_logger

logger = get_logger(__name__)

# Default to the latest capable model per project guidance.
_DEFAULT_MODEL = "claude-opus-4-8"


class ClaudeLLMClient:
    """LLM client backed by the Anthropic API."""

    def __init__(self, api_key: str, *, model: str = _DEFAULT_MODEL, max_tokens: int = 512) -> None:
        self._api_key = api_key
        self._model = model
        self._max_tokens = max_tokens
        self._client = None  # created lazily

    @property
    def available(self) -> bool:
        return bool(self._api_key)

    def _ensure(self):
        if self._client is not None:
            return self._client
        import anthropic  # noqa: PLC0415 - lazy optional dependency

        self._client = anthropic.Anthropic(api_key=self._api_key)
        return self._client

    async def ask(self, prompt: str, *, system: str | None = None) -> str:
        if not self.available:
            return "AI features are not configured."

        def _call() -> str:
            client = self._ensure()
            kwargs = {
                "model": self._model,
                "max_tokens": self._max_tokens,
                "messages": [{"role": "user", "content": prompt}],
            }
            if system:
                kwargs["system"] = system
            message = client.messages.create(**kwargs)
            parts = [block.text for block in message.content if getattr(block, "type", None) == "text"]
            return "".join(parts).strip() or "(no response)"

        try:
            return await asyncio.to_thread(_call)
        except Exception as exc:  # noqa: BLE001
            logger.error("LLM request failed: %r", exc)
            return "Sorry, I couldn't reach the AI service."
