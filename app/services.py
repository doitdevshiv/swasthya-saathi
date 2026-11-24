import math
import re
from typing import Optional

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from . import config, models as m

PHONE_RE = re.compile(r"^[6-9]\d{9}$")


def normalize_phone(raw: str) -> str:
    d = re.sub(r"\D", "", raw or "")
    if len(d) == 12 and d.startswith("91"):
        d = d[2:]
    if len(d) == 11 and d.startswith("0"):
        d = d[1:]
    return d


def audit(db: Session, actor: Optional[m.User], action: str, target_type: str = "",
          target_id: Optional[int] = None, detail: str = "", ip: str = "") -> None:
    db.add(m.AuditLog(actor_id=actor.id if actor else None, action=action, target_type=target_type,
                      target_id=target_id, detail=detail[:500], ip=ip[:64]))


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def remove_upload(name: str) -> None:
    if name and re.fullmatch(r"[0-9a-f]{32}\.(pdf|jpg|png)", name):
        try:
            (config.UPLOAD_DIR / name).unlink(missing_ok=True)
        except OSError:
            pass


def delete_user(db: Session, user: m.User) -> None:
    """Remove a person and everything linked to them (used for account deletion)."""
    mine = [c.id for c in db.scalars(select(m.Consultation).where(m.Consultation.patient_id == user.id))]
    if mine:
        db.execute(delete(m.Message).where(m.Message.consultation_id.in_(mine)))
        db.execute(delete(m.Consultation).where(m.Consultation.id.in_(mine)))
    db.execute(delete(m.Message).where(m.Message.sender_id == user.id))
    db.execute(update(m.Consultation).where(m.Consultation.doctor_id == user.id, m.Consultation.status == "accepted")
               .values(doctor_id=None, status="requested", video_url=""))
    db.execute(update(m.Consultation).where(m.Consultation.doctor_id == user.id).values(doctor_id=None))
    if user.doctor:
        remove_upload(user.doctor.doc_file)
        db.delete(user.doctor)
    db.execute(delete(m.SessionRow).where(m.SessionRow.user_id == user.id))
    db.execute(update(m.AuditLog).where(m.AuditLog.actor_id == user.id).values(actor_id=None))
    db.delete(user)
