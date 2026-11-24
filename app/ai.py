import json
import re
from typing import Optional

from . import config

_claude_client = None

GEMINI_FALLBACK_MODELS = [
    "gemini-flash-lite-latest",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash-lite",
    "gemini-pro-latest",
]


def _gemini_key() -> str:
    if config.GEMINI_API_KEY:
        return config.GEMINI_API_KEY
    if config.ANTHROPIC_API_KEY and (
        config.ANTHROPIC_API_KEY.startswith("AQ") or config.ANTHROPIC_API_KEY.startswith("AIza")
    ):
        return config.ANTHROPIC_API_KEY
    return ""


def available() -> bool:
    return bool(_gemini_key() or config.ANTHROPIC_API_KEY)


def _get_claude():
    global _claude_client
    if _claude_client is None:
        import anthropic
        _claude_client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY, timeout=45.0, max_retries=1)
    return _claude_client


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

    payload = {
        "contents": contents,
        "generationConfig": {
            "maxOutputTokens": max_tokens,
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
    with httpx.Client(timeout=45.0) as client:
        for model in models_to_try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            try:
                resp = client.post(url, headers=headers, json=payload)
                if resp.status_code == 200:
                    data = resp.json()
                    candidates = data.get("candidates", [])
                    if candidates:
                        parts = candidates[0].get("content", {}).get("parts", [])
                        return "".join(p.get("text", "") for p in parts).strip()
                    return ""
                # If 503 (high demand) or 404 (model deprecated), try next fallback model
                if resp.status_code in (503, 404):
                    last_error = resp.text
                    continue
                resp.raise_for_status()
            except httpx.HTTPStatusError as e:
                last_error = str(e)
                if e.response.status_code in (503, 404):
                    continue
                raise

    if last_error:
        raise RuntimeError(f"Gemini API error: {last_error}")
    return ""


def _ask_claude(system: str, messages: list, max_tokens: int = 500) -> str:
    resp = _get_claude().messages.create(
        model=config.CLAUDE_MODEL,
        max_tokens=max_tokens,
        system=system,
        messages=messages
    )
    return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()


def ask(system: str, messages: list, max_tokens: int = 500) -> str:
    """Send conversation to Google Gemini (or Claude fallback) and return reply text."""
    gkey = _gemini_key()
    if gkey:
        return _ask_gemini(gkey, system, messages, max_tokens)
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
