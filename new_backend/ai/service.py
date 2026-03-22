from __future__ import annotations

import httpx
from groq import Groq

from common.types import AIProviderRuntimeConfig
from config import get_settings


class AIServiceError(Exception):
    """Raised when AI generation cannot be completed."""


def get_brd_runtime_config() -> AIProviderRuntimeConfig:
    settings = get_settings()
    if settings.ai.provider == "openai":
        return AIProviderRuntimeConfig(
            provider="openai",
            model=settings.ai.openai_model_brd,
            timeout_seconds=settings.ai.timeout_seconds,
        )
    return AIProviderRuntimeConfig(
        provider="groq",
        model=settings.ai.groq_model_brd,
        timeout_seconds=settings.ai.timeout_seconds,
    )


def create_chat_completion(system_prompt: str, user_prompt: str, max_tokens: int = 4000, temperature: float = 0.3) -> str:
    settings = get_settings()
    runtime_config = get_brd_runtime_config()

    if runtime_config.provider == "groq":
        if not settings.ai.groq_api_key:
            raise AIServiceError("AI_GROQ_API_KEY is not configured")
        http_client = httpx.Client(timeout=settings.ai.timeout_seconds)
        client = Groq(api_key=settings.ai.groq_api_key, http_client=http_client)
        response = client.chat.completions.create(
            model=runtime_config.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            max_tokens=max_tokens,
            temperature=temperature,
        )
        return (response.choices[0].message.content or "").strip()

    raise AIServiceError(f"Unsupported AI provider: {runtime_config.provider}")
