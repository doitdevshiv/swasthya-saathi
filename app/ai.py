import json
import logging
import re
import time
from typing import Optional

from . import config

logger = logging.getLogger("swasthya_saathi.ai")

_claude_client = None
_last_error: Optional[dict] = None

GEMINI_FALLBACK_MODELS = [
    "gemini-flash-lite-latest",
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-flash-latest",
    "gemini-3-flash-preview",
]

CLAUDE_FALLBACK_MODELS = [
    "claude-sonnet-4-5",
    "claude-3-5-sonnet-latest",
    "claude-3-5-haiku-latest",
]

_RETRYABLE_GEMINI_STATUSES = {404, 429, 500, 502, 503, 504}


class AIError(RuntimeError):
    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason
        self.detail = message


def last_error() -> Optional[dict]:
    return _last_error


def _record_error(reason: str, detail: str) -> None:
    global _last_error
    # Never store raw key strings
    clean = re.sub(r"(AIza|AQ\.|sk-)[A-Za-z0-9._-]+", "***", str(detail))[:300]
    _last_error = {"reason": reason, "detail": clean, "ts": int(time.time())}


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
        _claude_client = anthropic.Anthropic(api_key=_claude_key(), timeout=20.0, max_retries=1)
    return _claude_client


def _extract_gemini_text(data: dict) -> tuple[str, str]:
    candidates = data.get("candidates") or []
    if not candidates:
        return "", ""
    cand = candidates[0]
    finish = cand.get("finishReason") or ""
    parts = cand.get("content", {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    return text, finish


def _classify_status(status_code: int, body_text: str) -> str:
    low = (body_text or "").lower()
    if status_code in (401, 403) or (status_code == 400 and ("api key" in low or "api_key" in low or "expired" in low or "invalid" in low)):
        return "invalid_key"
    if status_code == 429:
        return "quota_exceeded"
    if status_code in (500, 502, 503, 504):
        return "high_demand"
    return "model_error"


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

    last_reason = "high_demand"
    last_err = "no response"
    deadline = time.monotonic() + 22.0
    with httpx.Client(timeout=httpx.Timeout(8.0, connect=4.0)) as client:
        for round_idx in range(2):
            batch = models_to_try if round_idx == 0 else models_to_try[:2]
            for model in batch:
                if time.monotonic() >= deadline:
                    last_reason = "timeout"
                    break
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                try:
                    resp = client.post(url, headers=headers, json=payload)
                    if resp.status_code == 200:
                        text, finish = _extract_gemini_text(resp.json())
                        if text:
                            return text
                        if finish in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT", "SPII"):
                            return "I cannot answer that safely here. Please consult a doctor or call 108 or 112 if this is an emergency."
                        last_reason = "model_error"
                        last_err = f"{model} returned empty candidate ({finish or 'empty'})"
                        logger.warning("Gemini model %s returned empty text, trying next", model)
                        continue
                    reason = _classify_status(resp.status_code, resp.text)
                    last_reason = reason
                    last_err = f"{model} HTTP {resp.status_code}: {resp.text[:200]}"
                    if reason == "invalid_key":
                        _record_error(reason, last_err)
                        raise AIError(reason, last_err)
                    if resp.status_code in _RETRYABLE_GEMINI_STATUSES:
                        logger.warning("Gemini fallback triggered (%s)", last_err)
                        continue
                    _record_error(reason, last_err)
                    raise AIError(reason, last_err)
                except AIError:
                    raise
                except (httpx.TimeoutException, httpx.TransportError) as e:
                    last_reason = "timeout"
                    last_err = f"{model} {type(e).__name__}: {e}"
                    logger.warning("Gemini network/timeout on %s: %s", model, e)
                    continue
                except httpx.HTTPStatusError as e:
                    last_reason = _classify_status(e.response.status_code, e.response.text)
                    last_err = f"{model} HTTP {e.response.status_code}"
                    if e.response.status_code in _RETRYABLE_GEMINI_STATUSES:
                        continue
                    _record_error(last_reason, last_err)
                    raise AIError(last_reason, last_err)
            if time.monotonic() >= deadline:
                break
            if round_idx == 0:
                time.sleep(0.3)

    _record_error(last_reason, last_err)
    raise AIError(last_reason, f"Gemini API error: {last_err}")


def _ask_claude(system: str, messages: list, max_tokens: int = 500) -> str:
    primary = config.CLAUDE_MODEL or "claude-sonnet-4-5"
    models = [primary] + [m for m in CLAUDE_FALLBACK_MODELS if m != primary]
    last_err = None
    for model in models:
        try:
            resp = _get_claude().messages.create(
                model=model,
                max_tokens=max_tokens,
                system=system,
                messages=messages
            )
            return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
        except Exception as e:
            last_err = e
            msg = str(e).lower()
            if "404" in msg or "not_found" in msg:
                continue
            reason = "invalid_key" if ("401" in msg or "403" in msg or "authentication" in msg) else ("quota_exceeded" if "429" in msg else "model_error")
            _record_error(reason, str(e))
            raise AIError(reason, f"Claude API error: {e}") from e
    _record_error("model_error", str(last_err))
    raise AIError("model_error", f"Claude API error: {last_err}")


def ask(system: str, messages: list, max_tokens: int = 500) -> str:
    """Send conversation to Google Gemini (with Claude fallback) and return reply text."""
    global _last_error
    gkey = _gemini_key()
    ckey = _claude_key()
    if gkey:
        try:
            res = _ask_gemini(gkey, system, messages, max_tokens)
            _last_error = None
            return res
        except Exception as e:
            if ckey:
                logger.warning("Gemini failed (%s), falling back to Claude", e)
                res = _ask_claude(system, messages, max_tokens)
                _last_error = None
                return res
            raise
    res = _ask_claude(system, messages, max_tokens)
    _last_error = None
    return res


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
