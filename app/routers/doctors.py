import re
import uuid
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config, models as m, security as sec, services as svc
from ..db import get_db
from .auth import new_user, start_session, user_out

router = APIRouter(prefix="/api/doctors", tags=["doctors"])


class DoctorRegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    phone: str = Field(max_length=20)
    password: str = Field(min_length=8, max_length=128)
    language: str = "en"
    practitioner_type: Literal["doctor", "nurse", "anm", "asha", "pharmacist", "other"]
    council: str = Field("", max_length=120)
    reg_number: str = Field(min_length=3, max_length=60)
    qualification: str = Field("", max_length=160)
    specialization: str = Field("", max_length=80)
    languages: str = Field("", max_length=160)
    years_experience: int = Field(0, ge=0, le=70)
    facility: str = Field("", max_length=160)
    bio: str = Field("", max_length=1000)


def profile_out(p: m.DoctorProfile, private: bool = False) -> dict:
    d = {"id": p.user_id, "name": p.user.name, "practitioner_type": p.practitioner_type, "qualification": p.qualification,
         "specialization": p.specialization, "languages": p.languages, "years_experience": p.years_experience,
         "facility": p.facility, "bio": p.bio}
    if private:
        d.update({"status": p.status, "council": p.council, "reg_number": p.reg_number, "review_note": p.review_note,
                  "has_document": bool(p.doc_file)})
    return d


@router.post("/register")
def register(body: DoctorRegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    sec.limit("register", sec.client_ip(request), 10, 3600)
    u = new_user(db, "doctor", body.name, body.phone, body.password, body.language, "", "")
    db.add(m.DoctorProfile(user_id=u.id, practitioner_type=body.practitioner_type, council=body.council.strip(),
                           reg_number=body.reg_number.strip(), qualification=body.qualification.strip(),
                           specialization=body.specialization.strip(), languages=body.languages.strip(),
                           years_experience=body.years_experience, facility=body.facility.strip(), bio=body.bio.strip()))
    svc.audit(db, u, "doctor_registered", "user", u.id, body.practitioner_type, sec.client_ip(request))
    db.flush()
    db.refresh(u)
    start_session(db, response, u, config.SESSION_HOURS)
    db.commit()
    return user_out(u)


@router.get("/me")
def my_profile(user: m.User = Depends(sec.doctor_required)):
    return profile_out(user.doctor, private=True)


class DoctorUpdateIn(BaseModel):
    specialization: Optional[str] = Field(None, max_length=80)
    languages: Optional[str] = Field(None, max_length=160)
    facility: Optional[str] = Field(None, max_length=160)
    bio: Optional[str] = Field(None, max_length=1000)
    qualification: Optional[str] = Field(None, max_length=160)
    council: Optional[str] = Field(None, max_length=120)
    reg_number: Optional[str] = Field(None, min_length=3, max_length=60)


@router.patch("/me")
def update_profile(body: DoctorUpdateIn, db: Session = Depends(get_db), user: m.User = Depends(sec.doctor_required)):
    p = user.doctor
    data = body.model_dump(exclude_unset=True)
    for k, v in data.items():
        if v is not None:
            setattr(p, k, v.strip())
    if ("reg_number" in data or "council" in data) and p.status == "verified":
        p.status = "pending"  # changed credentials need a new check
        p.review_note = "Registration details changed. Waiting for re-verification."
    db.commit()
    return profile_out(p, private=True)


MAGIC = {b"%PDF": "pdf", b"\xff\xd8\xff": "jpg", b"\x89PNG": "png"}


@router.post("/document")
async def upload_document(file: UploadFile = File(...), db: Session = Depends(get_db), user: m.User = Depends(sec.doctor_required)):
    limit = config.MAX_UPLOAD_MB * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File is too large (maximum {config.MAX_UPLOAD_MB} MB)")
    ext = next((e for magic, e in MAGIC.items() if data.startswith(magic)), None)
    if not ext:
        raise HTTPException(415, "Please upload a PDF, JPG or PNG file")
    name = f"{uuid.uuid4().hex}.{ext}"
    (config.UPLOAD_DIR / name).write_bytes(data)
    svc.remove_upload(user.doctor.doc_file)
    user.doctor.doc_file = name
    if user.doctor.status in ("rejected",):
        user.doctor.status = "pending"
        user.doctor.review_note = ""
    svc.audit(db, user, "doctor_document_uploaded", "user", user.id)
    db.commit()
    return {"ok": True}


@router.get("")
def list_verified(specialization: str = "", db: Session = Depends(get_db)):
    q = select(m.DoctorProfile).where(m.DoctorProfile.status == "verified").order_by(m.DoctorProfile.id)
    items = [profile_out(p) for p in db.scalars(q)]
    if specialization:
        s = specialization.lower()
        items = [i for i in items if s in i["specialization"].lower()]
    return {"items": items[:100]}
