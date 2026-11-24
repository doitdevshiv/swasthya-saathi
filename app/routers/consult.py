import secrets
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import config, models as m, safety, security as sec, services as svc
from ..db import get_db

router = APIRouter(prefix="/api/consults", tags=["consultations"])


class ConsultIn(BaseModel):
    summary: str = Field(min_length=10, max_length=2000)
    specialization: str = Field("", max_length=80)
    urgent: bool = False
    language: str = "en"


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


def _verified(user: m.User) -> bool:
    return bool(user.doctor and user.doctor.status == "verified")


def out(c: m.Consultation, db: Session, viewer: m.User) -> dict:
    d = {"id": c.id, "status": c.status, "summary": c.summary, "specialization": c.specialization, "urgent": c.urgent,
         "language": c.language, "created_at": c.created_at.isoformat(), "video_url": c.video_url if c.status == "accepted" else ""}
    if viewer.role == "patient":
        doc = db.get(m.User, c.doctor_id) if c.doctor_id else None
        d["doctor"] = {"name": doc.name, "specialization": doc.doctor.specialization} if doc and doc.doctor else None
    else:
        pat = db.get(m.User, c.patient_id)
        d["patient"] = {"name": pat.name, "village": pat.village} if pat else None
    return d


def load(db: Session, user: m.User, cid: int) -> m.Consultation:
    c = db.get(m.Consultation, cid)
    if not c:
        raise HTTPException(404, "Not found")
    is_patient = user.role == "patient" and c.patient_id == user.id
    is_doctor = user.role == "doctor" and _verified(user) and (c.doctor_id == user.id or (c.status == "requested" and c.doctor_id is None))
    if not (is_patient or is_doctor):
        raise HTTPException(404, "Not found")
    return c


@router.post("")
def create(body: ConsultIn, request: Request, db: Session = Depends(get_db), user: m.User = Depends(sec.patient_required)):
    sec.limit("consult", str(user.id), 10, 3600)
    c = m.Consultation(patient_id=user.id, summary=body.summary.strip(), specialization=body.specialization.strip(),
                       urgent=body.urgent, language=body.language if body.language in config.LANGS else user.language)
    db.add(c)
    db.commit()
    lang = user.language if user.language in config.LANGS else "en"
    return {**out(c, db, user), "emergency_text": safety.EMERGENCY_MSG[lang] if safety.is_emergency(body.summary) else None}


@router.get("")
def mine(db: Session = Depends(get_db), user: m.User = Depends(sec.login_required)):
    if user.role == "patient":
        rows = db.scalars(select(m.Consultation).where(m.Consultation.patient_id == user.id).order_by(m.Consultation.id.desc()).limit(50))
        return {"mine": [out(c, db, user) for c in rows], "open": []}
    if not _verified(user):
        raise HTTPException(403, "Your account is waiting for verification")
    mine_rows = db.scalars(select(m.Consultation).where(m.Consultation.doctor_id == user.id).order_by(m.Consultation.id.desc()).limit(50))
    open_rows = db.scalars(select(m.Consultation).where(m.Consultation.status == "requested", m.Consultation.doctor_id.is_(None))
                           .order_by(m.Consultation.urgent.desc(), m.Consultation.id).limit(50))
    return {"mine": [out(c, db, user) for c in mine_rows], "open": [out(c, db, user) for c in open_rows]}


@router.get("/{cid}")
def detail(cid: int, db: Session = Depends(get_db), user: m.User = Depends(sec.login_required)):
    c = load(db, user, cid)
    msgs = db.scalars(select(m.Message).where(m.Message.consultation_id == cid).order_by(m.Message.id).limit(500))
    return {**out(c, db, user), "messages": [{"id": x.id, "mine": x.sender_id == user.id, "body": x.body,
                                              "at": x.created_at.isoformat()} for x in msgs]}


@router.post("/{cid}/accept")
def accept(cid: int, db: Session = Depends(get_db), user: m.User = Depends(sec.doctor_required)):
    c = load(db, user, cid)
    if not _verified(user):
        raise HTTPException(403, "Your account is waiting for verification")
    if c.status != "requested" or c.doctor_id not in (None, user.id):
        raise HTTPException(409, "This request is no longer open")
    c.doctor_id = user.id
    c.status = "accepted"
    c.video_url = "https://meet.jit.si/SwasthyaSaathi-" + secrets.token_urlsafe(12)
    svc.audit(db, user, "consult_accepted", "consultation", c.id)
    db.commit()
    return out(c, db, user)


@router.post("/{cid}/messages")
def send(cid: int, body: MessageIn, db: Session = Depends(get_db), user: m.User = Depends(sec.login_required)):
    sec.limit("msg", str(user.id), 60, 600)
    c = load(db, user, cid)
    if c.status not in ("requested", "accepted"):
        raise HTTPException(409, "This consultation is closed")
    if user.role == "doctor" and c.status != "accepted":
        raise HTTPException(409, "Accept the request first")
    db.add(m.Message(consultation_id=cid, sender_id=user.id, body=body.body.strip()))
    c.updated_at = m.now()
    db.commit()
    return {"ok": True}


@router.post("/{cid}/complete")
def complete(cid: int, db: Session = Depends(get_db), user: m.User = Depends(sec.doctor_required)):
    c = load(db, user, cid)
    if c.doctor_id != user.id or c.status != "accepted":
        raise HTTPException(409, "Cannot complete this consultation")
    c.status = "completed"
    db.commit()
    return out(c, db, user)


@router.post("/{cid}/cancel")
def cancel(cid: int, db: Session = Depends(get_db), user: m.User = Depends(sec.patient_required)):
    c = load(db, user, cid)
    if c.status not in ("requested", "accepted"):
        raise HTTPException(409, "Cannot cancel this consultation")
    c.status = "cancelled"
    db.commit()
    return out(c, db, user)
