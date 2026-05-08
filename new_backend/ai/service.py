from __future__ import annotations

import importlib.util
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx
from openai import OpenAI

from common.types import AIProviderRuntimeConfig
from config import get_settings


class AIServiceError(Exception):
    """Raised when AI generation cannot be completed."""


ANTHROPIC_MESSAGES_URL = "https://api.anthropic.com/v1/messages"
DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-4-20250514"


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


def identify_provider_for_model(model: str | None) -> str | None:
    normalized = str(model or "").strip().lower()
    if not normalized:
        return None
    if normalized.startswith("claude"):
        return "anthropic"
    return "openai"


def resolve_brd_openai_settings(selected_model: str | None = None) -> tuple[str, str]:
    settings = get_settings()
    fallback_key, fallback_model = _load_comprehensive_ai_defaults()
    requested_model = str(selected_model or "").strip()
    requested_provider = identify_provider_for_model(requested_model)

    api_key = (
        os.getenv("OPENAI_API_KEY", "").strip()
        or settings.ai.openai_api_key.strip()
        or fallback_key
    )
    model = (
        (requested_model if requested_provider in {None, "openai"} else "")
        or os.getenv("OPENAI_MODEL", "").strip()
        or settings.ai.openai_model_brd.strip()
        or fallback_model
    )

    if not api_key:
        raise AIServiceError("OPENAI_API_KEY is not configured")
    if not model:
        raise AIServiceError("OPENAI model is not configured")

    return api_key, model


def resolve_anthropic_settings(selected_model: str | None = None) -> tuple[str, str]:
    settings = get_settings()
    requested_model = str(selected_model or "").strip()
    requested_provider = identify_provider_for_model(requested_model)

    api_key = (
        os.getenv("ANTHROPIC_API_KEY", "").strip()
        or settings.ai.anthropic_api_key.strip()
    )
    model = (
        (requested_model if requested_provider in {None, "anthropic"} else "")
        or os.getenv("ANTHROPIC_MODEL", "").strip()
        or settings.ai.anthropic_model_brd.strip()
        or DEFAULT_ANTHROPIC_MODEL
    )

    if not api_key:
        raise AIServiceError("ANTHROPIC_API_KEY is not configured")
    if not model:
        raise AIServiceError("Anthropic model is not configured")

    return api_key, model


def get_brd_runtime_config(
    selected_model: str | None = None,
    provider: str | None = None,
) -> AIProviderRuntimeConfig:
    settings = get_settings()
    resolved_provider = str(provider or identify_provider_for_model(selected_model) or "openai").strip().lower()
    if resolved_provider == "anthropic":
        _, model = resolve_anthropic_settings(selected_model)
    else:
        resolved_provider = "openai"
        _, model = resolve_brd_openai_settings(selected_model)
    return AIProviderRuntimeConfig(
        provider=resolved_provider,
        model=model,
        timeout_seconds=settings.ai.timeout_seconds,
    )


def resolve_openai_settings(selected_model: str | None = None) -> tuple[str, str]:
    return resolve_brd_openai_settings(selected_model)


def get_available_ai_providers(selected_model: str | None = None) -> dict[str, AIProviderRuntimeConfig]:
    providers: dict[str, AIProviderRuntimeConfig] = {}
    selected_provider = identify_provider_for_model(selected_model)
    for provider_name in ("openai", "anthropic"):
        provider_model = selected_model if selected_provider == provider_name else None
        try:
            providers[provider_name] = get_brd_runtime_config(provider_model, provider=provider_name)
        except AIServiceError:
            continue
    return providers


def _extract_response_text(response) -> str:
    output_text = str(getattr(response, "output_text", "") or "").strip()
    if output_text:
        return output_text

    fragments: list[str] = []
    for item in getattr(response, "output", []) or []:
        for content in getattr(item, "content", []) or []:
            text_value: Any = getattr(content, "text", None)
            if isinstance(text_value, str) and text_value.strip():
                fragments.append(text_value.strip())
            elif text_value is not None and not isinstance(text_value, str):
                val = str(getattr(text_value, "value", None) or "").strip()
                if val:
                    fragments.append(val)
    return "\n".join(fragment for fragment in fragments if fragment).strip()


def _extract_anthropic_response_text(response_json: dict) -> str:
    fragments: list[str] = []
    for item in response_json.get("content", []) or []:
        if str(item.get("type") or "").strip().lower() != "text":
            continue
        text = str(item.get("text") or "").strip()
        if text:
            fragments.append(text)
    return "\n".join(fragments).strip()


def create_chat_completion(
    system_prompt: str,
    user_prompt: str,
    max_tokens: int = 4000,
    temperature: float = 0.3,
    selected_model: str | None = None,
    provider: str | None = None,
    timeout_seconds: float | None = None,
    max_retries: int | None = None,
) -> str:
    settings = get_settings()
    runtime_config = get_brd_runtime_config(selected_model, provider=provider)
    request_timeout = float(timeout_seconds) if timeout_seconds is not None else settings.ai.timeout_seconds

    if runtime_config.provider == "anthropic":
        api_key, _ = resolve_anthropic_settings(runtime_config.model)
        headers = {
            "x-api-key": api_key,
            "anthropic-version": settings.ai.anthropic_version,
            "anthropic-beta": "prompt-caching-2024-07-31",
            "content-type": "application/json",
        }
        payload = {
            "model": runtime_config.model,
            "system": [
                {
                    "type": "text",
                    "text": system_prompt,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            "messages": [{"role": "user", "content": user_prompt}],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        response = httpx.post(
            ANTHROPIC_MESSAGES_URL,
            headers=headers,
            json=payload,
            timeout=request_timeout,
        )
        response.raise_for_status()
        return _extract_anthropic_response_text(response.json())

    api_key, _ = resolve_brd_openai_settings(runtime_config.model)
    openai_kwargs: dict[str, Any] = {"api_key": api_key, "timeout": request_timeout}
    if max_retries is not None:
        openai_kwargs["max_retries"] = max(0, int(max_retries))
    client = OpenAI(**openai_kwargs)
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


def create_streaming_completion(
    system_prompt: str,
    user_prompt: str,
    max_tokens: int = 4000,
    temperature: float = 0.3,
    selected_model: str | None = None,
    timeout_seconds: float | None = None,
):
    """Generator that yields SSE-formatted text chunks from Anthropic streaming API."""
    settings = get_settings()
    runtime_config = get_brd_runtime_config(selected_model, provider="anthropic")
    request_timeout = float(timeout_seconds) if timeout_seconds is not None else settings.ai.timeout_seconds
    api_key, _ = resolve_anthropic_settings(runtime_config.model)

    headers = {
        "x-api-key": api_key,
        "anthropic-version": settings.ai.anthropic_version,
        "anthropic-beta": "prompt-caching-2024-07-31",
        "content-type": "application/json",
    }
    payload = {
        "model": runtime_config.model,
        "system": [
            {
                "type": "text",
                "text": system_prompt,
                "cache_control": {"type": "ephemeral"},
            }
        ],
        "messages": [{"role": "user", "content": user_prompt}],
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": True,
    }

    import json as _json

    with httpx.stream(
        "POST",
        ANTHROPIC_MESSAGES_URL,
        headers=headers,
        json=payload,
        timeout=request_timeout,
    ) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line or not line.startswith("data:"):
                continue
            raw = line[len("data:"):].strip()
            if raw == "[DONE]":
                break
            try:
                event = _json.loads(raw)
            except Exception:
                continue
            delta = event.get("delta") or {}
            text = delta.get("text") or ""
            if text:
                yield f"data: {_json.dumps({'text': text})}\n\n"

    yield "data: [DONE]\n\n"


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


def ai_heal_locator(
    broken_xpath: str,
    page_dom: str,
    selected_model: str | None = None,
) -> str | None:
    """
    Use AI to heal a broken XPath selector by analyzing the DOM structure.
    
    Args:
        broken_xpath: The XPath that failed to locate an element
        page_dom: The current page DOM/HTML snippet for context
        selected_model: Optional specific model to use
    
    Returns:
        A healed XPath string if AI can find a match, None otherwise
    """
    try:
        settings = get_settings()
        api_key, model = resolve_openai_settings(selected_model)
        
        # Truncate DOM if too large to avoid token limits
        max_dom_length = 8000
        if len(page_dom) > max_dom_length:
            page_dom = page_dom[:max_dom_length] + "\n... [DOM truncated for token limit]"
        
        system_prompt = (
            "You are an expert in XPath selectors and web automation. "
            "Given a broken XPath and a DOM snippet, return the best replacement XPath that would locate the intended element. "
            "Return ONLY the XPath string with no explanation, no markdown, no JSON. "
            "If you cannot find a suitable replacement, return 'NONE'."
        )
        
        user_prompt = (
            f"Broken XPath: {broken_xpath}\n\n"
            f"Current DOM snippet:\n{page_dom}\n\n"
            "Analyze the DOM and provide a corrected XPath that would locate the same element. "
            "Consider:\n"
            "- Changed element IDs or class names\n"
            "- Changed element hierarchy\n"
            "- Alternative attributes (data-*, aria-*, etc.)\n"
            "- Text content changes\n"
            "Return only the XPath string or 'NONE' if no suitable match found."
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
            max_output_tokens=200,
        )
        
        healed_xpath = _extract_response_text(response).strip()
        
        # Return None if AI couldn't find a match
        if not healed_xpath or healed_xpath.upper() == "NONE":
            return None
        
        return healed_xpath
        
    except Exception as e:
        import logging
        logger = logging.getLogger(__name__)
        logger.warning(f"AI healing failed: {str(e)}")
        return None
