import hashlib
import logging
import re
from typing import Literal, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import ai, config, safety, security as sec, services as svc
from ..db import get_db

logger = logging.getLogger("swasthya_saathi.ai")

router = APIRouter(prefix="/api", tags=["ai"])


class Msg(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class ChatIn(BaseModel):
    messages: list[Msg] = Field(min_length=1, max_length=20)
    lang: str = "en"


def _ai_http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, ai.AIError):
        if exc.reason == "unsupported_location":
            return HTTPException(502, "Gemini is blocked from this server's region. Recreate the Render service in Oregon (US West) or add a GROQ_API_KEY in Environment.")
        if exc.reason == "invalid_key":
            return HTTPException(502, "AI API key is invalid or blocked. Please check GEMINI_API_KEY in server settings.")
        if exc.reason == "quota_exceeded":
            return HTTPException(502, "The AI quota limit was reached on the server key. Please try again shortly.")
    return HTTPException(502, "The assistant is busy. Please try again.")


@router.post("/chat")
def chat(body: ChatIn, request: Request, db: Session = Depends(get_db)):
    ip = sec.client_ip(request)
    sec.limit("chat", ip, 40, 600)
    if body.messages[-1].role != "user":
        raise HTTPException(422, "The last message must be from the user")
    lang = body.lang if body.lang in config.LANGS else "en"
    last = body.messages[-1].content
    emergency = safety.is_emergency(last)
    selfharm = safety.is_selfharm(last)
    if emergency:
        svc.audit(db, None, "emergency_flag", "chat", None, "selfharm" if selfharm else "", ip)  # message text is never stored
        db.commit()
    banner = (safety.SELFHARM_MSG if selfharm else safety.EMERGENCY_MSG)[lang] if emergency else None
    if not ai.available():
        return {"reply": safety.NO_AI_MSG[lang], "emergency": emergency, "emergency_text": banner, "ai": False}
    try:
        msgs = ai.normalize([x.model_dump() for x in body.messages])
        reply = ai.ask(safety.system_prompt(lang), msgs)
    except Exception as exc:
        logger.exception("AI chat failed")
        raise _ai_http_error(exc)
    return {"reply": reply or safety.NO_AI_MSG[lang], "emergency": emergency, "emergency_text": banner, "ai": True}


class TriageIn(BaseModel):
    symptoms: str = Field(min_length=3, max_length=1500)
    age: Optional[int] = Field(None, ge=0, le=120)
    sex: str = Field("", max_length=10)
    pregnant: bool = False
    lang: str = "en"


@router.post("/triage")
def triage(body: TriageIn, request: Request, db: Session = Depends(get_db)):
    ip = sec.client_ip(request)
    sec.limit("triage", ip, 20, 600)
    lang = body.lang if body.lang in config.LANGS else "en"
    emergency = safety.is_emergency(body.symptoms)
    if emergency:
        svc.audit(db, None, "emergency_flag", "triage", None, "", ip)
        db.commit()
    base = {"urgency": "emergency" if emergency else "see_doctor_soon", "summary": "", "possible_causes": [],
            "home_care": [], "warning_signs": []}
    if emergency:
        base["summary"] = safety.EMERGENCY_MSG[lang]
    if not ai.available():
        if not emergency:
            base["summary"] = safety.NO_AI_MSG[lang]
        return base
    who = ", ".join(x for x in [f"Age: {body.age}" if body.age is not None else "", f"Sex: {body.sex}" if body.sex else "",
                                 "Pregnant: yes" if body.pregnant else ""] if x) or "not given"
    prompt = (
        f"You are a careful health triage assistant for people in rural India. Write all text values in {safety.LANG_NAME[lang]}.\n"
        f"Patient details: {who}\nSymptoms in the patient's words: {body.symptoms}\n\n"
        "Reply with ONLY one JSON object, no other text, in this shape:\n"
        '{"urgency":"emergency"|"see_doctor_soon"|"home_care","summary":"one plain sentence","possible_causes":["up to 4 short items"],'
        '"home_care":["up to 5 short practical steps"],"warning_signs":["up to 5 short signs that mean going to a clinic today"]}\n'
        "Rules: choose the safer, higher urgency when unsure. Use simple words. Never state a certain diagnosis. "
        "Do not name prescription drugs or doses. Use 'emergency' for chest pain, trouble breathing, unconsciousness, fits, stroke signs, "
        "heavy bleeding, poisoning, snake bite, pregnancy bleeding, a very sick infant or similar."
    )
    try:
        data = ai.parse_json(ai.ask("You output only valid JSON.", [{"role": "user", "content": prompt}], 700))
    except Exception as exc:
        logger.exception("AI triage failed")
        raise _ai_http_error(exc)
    if not isinstance(data, dict):
        raise HTTPException(502, "Could not read the answer. Please try again.")
    out = dict(base)
    if data.get("urgency") in ("emergency", "see_doctor_soon", "home_care"):
        out["urgency"] = data["urgency"]
    if emergency:
        out["urgency"] = "emergency"  # fixed rules always win over the AI
    out["summary"] = str(data.get("summary") or out["summary"])[:300]
    for k in ("possible_causes", "home_care", "warning_signs"):
        v = data.get(k)
        out[k] = [str(x)[:200] for x in v[:6]] if isinstance(v, list) else []
    return out


# ---------------- Neural Voice Pack (ElevenLabs TTS) ----------------
ELEVENLABS_VOICE_PACKS = [
    {
        "id": "EXAVITQu4vr4xnSDxMaL",
        "name": "Dr. Sarah",
        "title": "👩‍⚕️ Dr. Sarah (Warm & Reassuring - Recommended)",
        "gender": "female",
        "default": True
    },
    {
        "id": "nPczCjzI2devNBz1zQrb",
        "name": "Dr. Brian",
        "title": "👨‍⚕️ Dr. Brian (Calm & Comforting Physician)",
        "gender": "male",
        "default": False
    },
    {
        "id": "Xb7hH8MSUJpSbSDYk0k2",
        "name": "Alice",
        "title": "👩‍🏫 Alice (Clear Medical Educator)",
        "gender": "female",
        "default": False
    },
    {
        "id": "JBFqnCBsd6RMkjVDRZzb",
        "name": "Dr. George",
        "title": "👨‍⚕️ Dr. George (Friendly Senior Consultant)",
        "gender": "male",
        "default": False
    },
    {
        "id": "cgSgspJ2msm6clMCkdW9",
        "name": "Dr. Jessica",
        "title": "👩‍⚕️ Dr. Jessica (Bright & Empathetic)",
        "gender": "female",
        "default": False
    }
]

AUDIO_CACHE_DIR = config.BASE / "data" / "audio_cache"
AUDIO_CACHE_DIR.mkdir(parents=True, exist_ok=True)


class TTSIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    voice_id: Optional[str] = None
    lang: str = "en"


@router.get("/voices")
def get_voice_packs():
    """Return available neural voice packs and service status."""
    return {
        "elevenlabs_configured": bool(config.ELEVENLABS_API_KEY),
        "default_voice": config.ELEVENLABS_DEFAULT_VOICE,
        "model": config.ELEVENLABS_MODEL,
        "voices": ELEVENLABS_VOICE_PACKS
    }


@router.post("/tts")
def text_to_speech(body: TTSIn, request: Request):
    """Generate high-fidelity audio from text using ElevenLabs Multilingual v2 with local file caching."""
    ip = sec.client_ip(request)
    sec.limit("tts", ip, 80, 600)

    raw_text = (body.text or "").strip()
    if not raw_text:
        raise HTTPException(400, "Text is required")

    # Clean markdown and formatting for smooth spoken speech
    clean_text = re.sub(r"[*_#`>~|]", "", raw_text)
    clean_text = re.sub(r"\s*\n+\s*", ". ", clean_text).strip()
    clean_text = clean_text[:1200]

    if not config.ELEVENLABS_API_KEY:
        raise HTTPException(503, "Neural voice API is not configured on this server")

    voice_id = (body.voice_id or config.ELEVENLABS_DEFAULT_VOICE).strip()
    if voice_id.startswith("eleven:"):
        voice_id = voice_id.replace("eleven:", "", 1)

    # Valid voice id check
    allowed_ids = {v["id"] for v in ELEVENLABS_VOICE_PACKS}
    if voice_id not in allowed_ids:
        voice_id = config.ELEVENLABS_DEFAULT_VOICE

    # Check local cache
    cache_key = hashlib.sha256(f"{voice_id}:{config.ELEVENLABS_MODEL}:{clean_text}".encode("utf-8")).hexdigest()
    cache_file = AUDIO_CACHE_DIR / f"{cache_key}.mp3"

    if cache_file.exists():
        try:
            return Response(content=cache_file.read_bytes(), media_type="audio/mpeg", headers={"Cache-Control": "public, max-age=86400"})
        except Exception:
            pass

    # Call ElevenLabs API
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    headers = {
        "xi-api-key": config.ELEVENLABS_API_KEY,
        "Content-Type": "application/json",
        "Accept": "audio/mpeg"
    }
    payload = {
        "text": clean_text,
        "model_id": config.ELEVENLABS_MODEL,
        "voice_settings": {
            "stability": 0.5,
            "similarity_boost": 0.75
        }
    }

    try:
        res = httpx.post(url, headers=headers, json=payload, timeout=18.0)
        if res.status_code == 200:
            audio_data = res.content
            try:
                cache_file.write_bytes(audio_data)
            except Exception as e:
                logger.warning("Could not write audio cache: %s", e)
            return Response(content=audio_data, media_type="audio/mpeg", headers={"Cache-Control": "public, max-age=86400"})
        else:
            logger.warning("ElevenLabs error (%s): %s", res.status_code, res.text)
            raise HTTPException(502, f"ElevenLabs TTS service returned status {res.status_code}")
    except httpx.RequestError as e:
        logger.error("ElevenLabs network error: %s", e)
        raise HTTPException(504, f"ElevenLabs connection timed out: {e}")
