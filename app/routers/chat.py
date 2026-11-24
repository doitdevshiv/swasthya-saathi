from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import ai, config, safety, security as sec, services as svc
from ..db import get_db

router = APIRouter(prefix="/api", tags=["ai"])


class Msg(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class ChatIn(BaseModel):
    messages: list[Msg] = Field(min_length=1, max_length=20)
    lang: str = "en"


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
    except Exception:
        raise HTTPException(502, "The assistant is busy. Please try again.")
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
    except Exception:
        raise HTTPException(502, "The assistant is busy. Please try again.")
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
