from __future__ import annotations

import importlib.util
import os
from functools import lru_cache
from pathlib import Path

from openai import OpenAI

from common.types import AIProviderRuntimeConfig
from config import get_settings


class AIServiceError(Exception):
    """Raised when AI generation cannot be completed."""


@lru_cache(maxsize=1)
def _load_comprehensive_ai_defaults() -> tuple[str, str]:
    repo_root = Path(__file__).resolve().parents[2]
    helper_path = repo_root / "Artificial intelligence" / "comprehensive_ai_integration.py"
    if not helper_path.exists():
        return "", "gpt-5.2"

    spec = importlib.util.spec_from_file_location("comprehensive_ai_integration", helper_path)
    if spec is None or spec.loader is None:
        return "", "gpt-5.2"

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fallback_key = str(getattr(module, "OPENAI_API_KEY", "") or "").strip()
    fallback_model = str(getattr(module, "OPENAI_DEFAULT_MODEL", "gpt-5.2") or "gpt-5.2").strip()
    return fallback_key, fallback_model


def resolve_brd_openai_settings(selected_model: str | None = None) -> tuple[str, str]:
    settings = get_settings()
    fallback_key, fallback_model = _load_comprehensive_ai_defaults()

    api_key = (
        os.getenv("OPENAI_API_KEY", "").strip()
        or settings.ai.openai_api_key.strip()
        or fallback_key
    )
    model = (
        str(selected_model or "").strip()
        or os.getenv("OPENAI_MODEL", "").strip()
        or settings.ai.openai_model_brd.strip()
        or fallback_model
    )

    if not api_key:
        raise AIServiceError("OPENAI_API_KEY is not configured")
    if not model:
        raise AIServiceError("OPENAI model is not configured")

    return api_key, model


def get_brd_runtime_config(selected_model: str | None = None) -> AIProviderRuntimeConfig:
    settings = get_settings()
    _, model = resolve_brd_openai_settings(selected_model)
    return AIProviderRuntimeConfig(
        provider="openai",
        model=model,
        timeout_seconds=settings.ai.timeout_seconds,
    )


def resolve_openai_settings(selected_model: str | None = None) -> tuple[str, str]:
    return resolve_brd_openai_settings(selected_model)


def _extract_response_text(response) -> str:
    output_text = str(getattr(response, "output_text", "") or "").strip()
    if output_text:
        return output_text

    fragments: list[str] = []
    for item in getattr(response, "output", []) or []:
        for content in getattr(item, "content", []) or []:
            text_value = getattr(content, "text", None)
            if isinstance(text_value, str) and text_value.strip():
                fragments.append(text_value.strip())
            elif hasattr(text_value, "value") and str(text_value.value or "").strip():
                fragments.append(str(text_value.value).strip())
    return "\n".join(fragment for fragment in fragments if fragment).strip()


def create_chat_completion(
    system_prompt: str,
    user_prompt: str,
    max_tokens: int = 4000,
    temperature: float = 0.3,
    selected_model: str | None = None,
) -> str:
    del temperature

    settings = get_settings()
    api_key, _ = resolve_brd_openai_settings(selected_model)
    runtime_config = get_brd_runtime_config(selected_model)

    client = OpenAI(api_key=api_key, timeout=settings.ai.timeout_seconds)
    response = client.responses.create(
        model=runtime_config.model,
        input=[
            {
                "role": "system",
                "content": [{"type": "input_text", "text": system_prompt}],
            },
            {
                "role": "user",
                "content": [{"type": "input_text", "text": user_prompt}],
            },
        ],
        max_output_tokens=max_tokens,
        text={"format": {"type": "json_object"}},
    )
    return _extract_response_text(response)


def generate_test_value(
    *,
    element_name: str,
    test_step_description: str,
    action_type: str,
    page: str,
    selected_model: str | None = None,
) -> tuple[str, str]:
    settings = get_settings()
    api_key, model = resolve_openai_settings(selected_model)

    system_prompt = (
        "You generate a single realistic test value for UI automation. "
        "Return only the value text with no JSON, no markdown, and no explanation."
    )
    user_prompt = (
        "Generate one context-aware test value for this UI automation step.\n"
        f"Page: {page or 'Unknown'}\n"
        f"Element name: {element_name or 'Unknown'}\n"
        f"Action type: {action_type or 'Unknown'}\n"
        f"Step description: {test_step_description or 'Unknown'}\n\n"
        "Rules:\n"
        "- Return exactly one concise value.\n"
        "- If this looks like a URL/browser navigation action, return a valid URL.\n"
        "- If this looks like a date, city, count, text input, email, phone, or code field, return a realistic value.\n"
        "- Do not include labels or commentary."
    )

    client = OpenAI(api_key=api_key, timeout=settings.ai.timeout_seconds)
    response = client.responses.create(
        model=model,
        input=[
            {
                "role": "system",
                "content": [{"type": "input_text", "text": system_prompt}],
            },
            {
                "role": "user",
                "content": [{"type": "input_text", "text": user_prompt}],
            },
        ],
        max_output_tokens=120,
    )

    value = _extract_response_text(response).strip()
    if not value:
        raise AIServiceError("OpenAI returned an empty value")

    return value, model
