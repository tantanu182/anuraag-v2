"""AI extension services (Milestone 10): interfaces + reference implementations.

``build_llm_client`` selects a backend from :class:`~app.core.config.AiConfig`.
Free options (Groq, Ollama, Gemini) and any OpenAI-compatible endpoint are served
by :class:`~app.services.ai.openai_compat.OpenAICompatLLMClient`; Anthropic by
:class:`~app.services.ai.claude.ClaudeLLMClient`; anything else falls back to the
no-op :class:`~app.services.ai.null.NullLLMClient`.
"""

from __future__ import annotations

from app.core.config import AiConfig
from app.core.logging_setup import get_logger
from app.services.ai.interfaces import LLMClient, SpeechSynthesizer, Transcriber
from app.services.ai.null import NullLLMClient, NullTranscriber

logger = get_logger(__name__)

# Default endpoints for the built-in providers.
_ENDPOINTS = {
    "groq": "https://api.groq.com/openai/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "ollama": "http://localhost:11434/v1",
}
_DEFAULT_MODEL = {
    "groq": "llama-3.3-70b-versatile",
    "gemini": "gemini-2.0-flash",
    "ollama": "llama3.2",
}


def build_llm_client(config: AiConfig) -> LLMClient:
    """Return an LLM client for the configured provider (null if disabled)."""
    provider = (config.provider or "none").strip().lower()

    if provider in ("none", ""):
        return NullLLMClient()

    if provider in ("claude", "anthropic"):
        from app.services.ai.claude import ClaudeLLMClient

        return ClaudeLLMClient(config.api_key, model=config.model or "claude-opus-4-8")

    from app.services.ai.openai_compat import OpenAICompatLLMClient

    if provider in ("groq", "gemini", "ollama"):
        base_url = config.base_url or _ENDPOINTS[provider]
        model = config.model or _DEFAULT_MODEL[provider]
        # Ollama is local and needs no key.
        return OpenAICompatLLMClient(
            base_url,
            model,
            api_key=config.api_key or ("ollama" if provider == "ollama" else ""),
            requires_key=(provider != "ollama"),
        )

    if provider in ("openai-compat", "openai"):
        if not config.base_url:
            logger.warning("ai.provider=%s requires ai.base_url; disabling AI", provider)
            return NullLLMClient()
        return OpenAICompatLLMClient(config.base_url, config.model, api_key=config.api_key)

    logger.warning("unknown ai.provider %r; disabling AI", provider)
    return NullLLMClient()


__all__ = [
    "LLMClient",
    "Transcriber",
    "SpeechSynthesizer",
    "NullLLMClient",
    "NullTranscriber",
    "build_llm_client",
]
