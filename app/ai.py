import json
import logging
import re
import time
from typing import Optional

from . import config

logger = logging.getLogger("swasthya_saathi.ai")

_claude_client = None

GEMINI_FALLBACK_MODELS = [
    "gemini-flash-lite-latest",
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-flash-latest",
    "gemini-3-flash-preview",
]

_RETRYABLE_GEMINI_STATUSES = {404, 429, 500, 502, 503, 504}


def _gemini_key() -> str:
    if config.GEMINI_API_KEY:
        return config.GEMINI_API_KEY
    if config.ANTHROPIC_API_KEY and (
        config.ANTHROPIC_API_KEY.startswith("AQ") or config.ANTHROPIC_API_KEY.startswith("AIza")
    ):
        return config.ANTHROPIC_API_KEY
    return ""


def _claude_key() -> str:
    key = config.ANTHROPIC_API_KEY
    if key and not (key.startswith("AQ") or key.startswith("AIza")):
        return key
    return ""


def available() -> bool:
    return bool(_gemini_key() or _claude_key())


def _get_claude():
    global _claude_client
    if _claude_client is None:
        import anthropic
        _claude_client = anthropic.Anthropic(api_key=_claude_key(), timeout=30.0, max_retries=1)
    return _claude_client


def _extract_gemini_text(data: dict) -> str:
    candidates = data.get("candidates") or []
    if not candidates:
        return ""
    parts = candidates[0].get("content", {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()


def _ask_gemini(api_key: str, system: str, messages: list, max_tokens: int = 500) -> str:
    import httpx

    primary_model = config.GEMINI_MODEL or "gemini-flash-lite-latest"
    models_to_try = [primary_model] + [m for m in GEMINI_FALLBACK_MODELS if m != primary_model]

    contents = []
    for msg in messages:
        role = "model" if msg.get("role") == "assistant" else "user"
        contents.append({
            "role": role,
            "parts": [{"text": msg.get("content", "")}]
        })

    # Thinking models (3.5/3.6-flash) share maxOutputTokens with reasoning, so keep a healthy floor.
    payload = {
        "contents": contents,
        "generationConfig": {
            "maxOutputTokens": max(max_tokens, 600),
        }
    }
    if system:
        payload["system_instruction"] = {
            "parts": [{"text": system}]
        }

    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }

    last_error = None
    with httpx.Client(timeout=httpx.Timeout(10.0, connect=5.0)) as client:
        for round_idx in range(2):
            batch = models_to_try if round_idx == 0 else models_to_try[:2]
            for model in batch:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                try:
                    resp = client.post(url, headers=headers, json=payload)
                    if resp.status_code == 200:
                        text = _extract_gemini_text(resp.json())
                        if text:
                            return text
                        last_error = f"{model} returned empty candidate"
                        logger.warning("Gemini model %s returned empty text, trying next", model)
                        continue
                    if resp.status_code in _RETRYABLE_GEMINI_STATUSES:
                        last_error = f"{model} HTTP {resp.status_code}: {resp.text[:200]}"
                        logger.warning("Gemini fallback triggered (%s)", last_error)
                        continue
                    resp.raise_for_status()
                except (httpx.TimeoutException, httpx.TransportError) as e:
                    last_error = f"{model} {type(e).__name__}: {e}"
                    logger.warning("Gemini network/timeout on %s: %s", model, e)
                    continue
                except httpx.HTTPStatusError as e:
                    last_error = f"{model} HTTP {e.response.status_code}"
                    if e.response.status_code in _RETRYABLE_GEMINI_STATUSES:
                        continue
                    raise
            if round_idx == 0:
                time.sleep(0.4)

    raise RuntimeError(f"Gemini API error: {last_error or 'no response'}")


def _ask_claude(system: str, messages: list, max_tokens: int = 500) -> str:
    resp = _get_claude().messages.create(
        model=config.CLAUDE_MODEL,
        max_tokens=max_tokens,
        system=system,
        messages=messages
    )
    return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()


def ask(system: str, messages: list, max_tokens: int = 500) -> str:
    """Send conversation to Google Gemini (with Claude fallback) and return reply text."""
    gkey = _gemini_key()
    ckey = _claude_key()
    if gkey:
        try:
            return _ask_gemini(gkey, system, messages, max_tokens)
        except Exception as e:
            if ckey:
                logger.warning("Gemini failed (%s), falling back to Claude", e)
                return _ask_claude(system, messages, max_tokens)
            raise
    return _ask_claude(system, messages, max_tokens)


def normalize(messages: list) -> list:
    """Turns must start with the user and alternate. Merge repeats, drop a leading assistant turn."""
    out: list = []
    for msg in messages:
        if not out and msg["role"] != "user":
            continue
        if out and out[-1]["role"] == msg["role"]:
            out[-1]["content"] += "\n" + msg["content"]
        else:
            out.append({"role": msg["role"], "content": msg["content"]})
    return out


def parse_json(text: str) -> Optional[dict]:
    try:
        return json.loads(text)
    except Exception:
        pass
    match = re.search(r"\{.*\}", text, re.S)
    if match:
        try:
            return json.loads(match.group(0))
        except Exception:
            return None
    return None
