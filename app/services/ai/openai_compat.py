"""LLM client for any OpenAI-compatible chat endpoint (Milestone 10).

One client covers every free provider that speaks the OpenAI ``/chat/completions``
API — Groq, Ollama (local), Google Gemini, OpenRouter, … — so switching providers
is a config change, not a code change. Uses only the standard library (``urllib``)
so no extra dependency is required; the blocking call runs in a worker thread.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from app.core.logging_setup import get_logger

logger = get_logger(__name__)


class OpenAICompatLLMClient:
    """Talks to an OpenAI-compatible ``{base_url}/chat/completions`` endpoint.

    Parameters
    ----------
    base_url:
        API base, e.g. ``https://api.groq.com/openai/v1`` or
        ``http://localhost:11434/v1`` (Ollama).
    model:
        Model id, e.g. ``llama-3.3-70b-versatile`` or ``llama3.2``.
    api_key:
        Bearer token. Optional for local servers (Ollama).
    requires_key:
        If True, the client is only ``available`` when an ``api_key`` is set.
    """

    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        api_key: str = "",
        requires_key: bool = True,
        max_tokens: int = 512,
        timeout: float = 30.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._api_key = api_key
        self._requires_key = requires_key
        self._max_tokens = max_tokens
        self._timeout = timeout

    @property
    def available(self) -> bool:
        if not self._base_url or not self._model:
            return False
        return bool(self._api_key) or not self._requires_key

    async def ask(self, prompt: str, *, system: str | None = None) -> str:
        if not self.available:
            return "AI features are not configured."

        import asyncio  # local import keeps module import light

        return await asyncio.to_thread(self._call, prompt, system)

    def _call(self, prompt: str, system: str | None) -> str:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        payload = json.dumps(
            {"model": self._model, "messages": messages, "max_tokens": self._max_tokens}
        ).encode("utf-8")

        request = urllib.request.Request(
            f"{self._base_url}/chat/completions", data=payload, method="POST"
        )
        request.add_header("Content-Type", "application/json")
        # A real User-Agent avoids Cloudflare bot blocks (error 1010) that reject
        # the default "Python-urllib" agent used by some providers (e.g. Groq).
        request.add_header("User-Agent", "wakie-music-bot/2.0")
        if self._api_key:
            request.add_header("Authorization", f"Bearer {self._api_key}")

        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:200]
            logger.error("LLM HTTP %s: %s", exc.code, detail)
            return "Sorry, the AI service returned an error."
        except Exception as exc:  # noqa: BLE001
            logger.error("LLM request failed: %r", exc)
            return "Sorry, I couldn't reach the AI service."

        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            logger.error("unexpected LLM response shape: %r", data)
            return "(no response)"
        return content.strip() or "(no response)"
