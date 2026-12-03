"""Provider-based LLM Client (OpenAI & Gemini) with safe fallback.

When LLM_PROVIDER='none' or LLM_API_KEY is unset, returns None so callers
execute their honest deterministic fallback and report pending_external_ai.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Optional

import httpx

from app.core.config import settings

logger = logging.getLogger("pakfind.llm")

MAX_PROMPT_CHARS = 4000
LLM_TIMEOUT_SECONDS = 12.0


@dataclass(frozen=True)
class LlmCompletion:
    provider: str
    model: str
    text: str
    parsed_json: Optional[dict[str, Any]] = None


def is_llm_configured() -> bool:
    return (settings.LLM_PROVIDER or "none") != "none" and bool((settings.LLM_API_KEY or "").strip())


def _safe_json_extract(text: str) -> Optional[dict[str, Any]]:
    raw = (text or "").strip()
    if not raw:
        return None
    if raw.startswith("```"):
        lines = raw.splitlines()
        if len(lines) >= 3:
            raw = "\n".join(lines[1:-1]).strip()
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


async def generate_completion(
    *,
    system_prompt: str,
    user_prompt: str,
    expect_json: bool = False,
    max_tokens: int = 500,
) -> Optional[LlmCompletion]:
    """Call the configured external LLM provider safely. Never raises to break core UX."""
    if not is_llm_configured():
        return None

    provider = settings.LLM_PROVIDER.lower()
    api_key = (settings.LLM_API_KEY or "").strip()
    sys_clean = system_prompt[:MAX_PROMPT_CHARS]
    usr_clean = user_prompt[:MAX_PROMPT_CHARS]

    try:
        async with httpx.AsyncClient(timeout=LLM_TIMEOUT_SECONDS) as client:
            if provider == "openai":
                model = settings.LLM_MODEL or "gpt-4o-mini"
                payload: dict[str, Any] = {
                    "model": model,
                    "messages": [
                        {"role": "system", "content": sys_clean},
                        {"role": "user", "content": usr_clean},
                    ],
                    "max_tokens": max_tokens,
                    "temperature": 0.3,
                }
                if expect_json:
                    payload["response_format"] = {"type": "json_object"}
                resp = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json=payload,
                )
                resp.raise_for_status()
                data = resp.json()
                text = data["choices"][0]["message"]["content"]
                return LlmCompletion(
                    provider="openai",
                    model=model,
                    text=text,
                    parsed_json=_safe_json_extract(text) if expect_json else None,
                )

            if provider == "gemini":
                model = settings.LLM_MODEL or "gemini-2.0-flash"
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                payload = {
                    "systemInstruction": {"parts": [{"text": sys_clean}]},
                    "contents": [{"role": "user", "parts": [{"text": usr_clean}]}],
                    "generationConfig": {
                        "maxOutputTokens": max_tokens,
                        "temperature": 0.3,
                        **({"responseMimeType": "application/json"} if expect_json else {}),
                    },
                }
                resp = await client.post(
                    url,
                    params={"key": api_key},
                    headers={"Content-Type": "application/json"},
                    json=payload,
                )
                resp.raise_for_status()
                data = resp.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                return LlmCompletion(
                    provider="gemini",
                    model=model,
                    text=text,
                    parsed_json=_safe_json_extract(text) if expect_json else None,
                )
    except Exception as exc:
        logger.warning("LLM provider '%s' failed; falling back to deterministic mode: %s", provider, type(exc).__name__)
        return None

    return None
