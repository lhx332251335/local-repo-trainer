import json
import os
import random
import time
from typing import Any, Dict, List

import requests

from backend.config import MODEL_NAME, OPENAI_API_KEY, OPENAI_BASE_URL


class LLMError(Exception):
    """Custom exception for LLM invocation failures."""


def _fake_content(prompt_hint: str) -> str:
    """Generate mocked answers for dry-run to support offline testing."""
    if "Project Context" in prompt_hint or "design" in prompt_hint.lower():
        # Scenario 2: Design Generation Mock
        return json.dumps({
            "instruction": "Add a new audit logging system.",
            "thinking_trace": (
                "The project lacks a centralized audit log. "
                "I should add an AuditLog entity and a corresponding service."
            ),
            "design_output": {
                "new_files": ["backend/audit/service.py", "backend/audit/model.py"],
                "api_changes": ["GET /api/audit-logs"],
                "description": "Implemented audit logging using AOP."
            }
        }, ensure_ascii=False, indent=2)

    # Scenario 1: Business Q&A Mock
    samples = [
        {
            "question": "How does the endpoint handle insufficient permissions?",
            "thinking_trace": (
                "Reviewing the method signature shows no explicit authorization. "
                "It likely relies on upstream gateway or security filters."
            ),
            "answer": "The endpoint delegates permission checks to upstream security layers.",
        },
        {
            "question": "What happens when an upload cannot find a matching strategy?",
            "thinking_trace": (
                "Comments mention raising ServerError when no handler exists; "
                "return type Mono<Attachment> suggests the exception bubbles up."
            ),
            "answer": "A ServerError is raised and the upload flow stops.",
        },
        {
            "question": "How is the default retry delay determined?",
            "thinking_trace": (
                "DefaultController sets minDelay to 5ms and maxDelay to 1000s; "
                "failed reconciliations back off exponentially until maxDelay."
            ),
            "answer": "Starts at 5ms with exponential backoff up to 1000s.",
        },
    ]
    random.shuffle(samples)
    return json.dumps(samples, ensure_ascii=False, indent=2)


def chat_completion(
    messages: List[Dict[str, str]],
    *,
    model: str = MODEL_NAME,
    temperature: float = 0.3,
    max_tokens: int = 1200,
    dry_run: bool = False,
) -> str:
    """
    Call an OpenRouter/OpenAI-compatible chat completion API.

    Returns the text content of the first choice. When `dry_run` is enabled
    (or DRY_RUN=1 in the environment), mocked content is returned instead.
    """
    if dry_run or os.getenv("DRY_RUN") == "1":
        return _fake_content(messages[-1]["content"])

    if not OPENAI_API_KEY:
        raise LLMError("OPENAI_API_KEY is not set; cannot call the LLM.")

    url = OPENAI_BASE_URL.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    headers = {
        "Authorization": f"Bearer {OPENAI_API_KEY}",
        "Content-Type": "application/json",
    }
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=120)
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]
    except requests.HTTPError as e:
        raise LLMError(f"HTTP error: {e.response.status_code}, {e.response.text}") from e
    except Exception as e:
        raise LLMError(f"LLM call failed: {e}") from e


