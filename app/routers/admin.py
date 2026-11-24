"""Admin API. Every route needs an admin session (and optional IP allow-list).
New admin registration strictly requires a single-use invite key issued by the master email."""
import csv
import io
import re
import secrets
from datetime import date, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from .. import config, models as m, security as sec, services as svc
from ..db import get_db

router = APIRouter(prefix="/api/admin", tags=["admin"])
Admin = Depends(sec.admin_required)
MASTER_ADMIN_EMAIL = getattr(config, "MASTER_ADMIN_EMAIL", "shivxmu@gmail.com")


class AdminLoginIn(BaseModel):
    email: str = Field(max_length=160)
    password: str = Field(max_length=128)


class AdminRegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(max_length=160)
    phone: Optional[str] = Field(None, max_length=20)
    password: str = Field(min_length=8, max_length=128)
    invite_key: str = Field(min_length=8, max_length=64)


@router.post("/register")
def admin_register(body: AdminRegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    if not sec.admin_ip_ok(request):
        raise HTTPException(404, "Not found")
    ip = sec.client_ip(request)
    email = body.email.strip().lower()
    invite_key = body.invite_key.strip()
    sec.limit("admin-reg", ip, 5, 3600)

    # Validate the single-use invite key
    invite = db.scalar(
        select(m.AdminInvite).where(
            m.AdminInvite.invite_key == invite_key,
            m.AdminInvite.is_used.is_(False),
            m.AdminInvite.expires_at > m.now()
        )
    )
    if not invite:
        raise HTTPException(403, "Invalid, expired, or already-used Admin Invite Key. Only the master admin (shivxmu@gmail.com) can issue this key.")

    if db.scalar(select(m.User).where(m.User.email == email)):
        raise HTTPException(409, "An account with this email already exists.")

    admin_phone = re.sub(r"\D", "", body.phone or "")[-10:] if body.phone else None
    if admin_phone and db.scalar(select(m.User).where(m.User.phone == admin_phone)):
        admin_phone = None

    new_admin = m.User(
        role="admin",
        name=body.name.strip(),
        email=email,
        phone=admin_phone,
        password_hash=sec.hash_password(body.password),
        language="en",
        village="Admin Office",
        pincode=""
    )
    db.add(new_admin)
    invite.is_used = True
    invite.used_by = email
    db.flush()
    svc.audit(db, new_admin, "admin_registered", "user", new_admin.id, f"Used invite from {invite.created_by}", ip)
    db.commit()

    sec.set_admin_cookie(response, sec.create_session(db, new_admin, config.ADMIN_SESSION_HOURS), config.ADMIN_SESSION_HOURS)
    db.commit()
    return {"name": new_admin.name, "email": new_admin.email, "role": "admin", "is_master": False}


@router.post("/login")
def login(body: AdminLoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    if not sec.admin_ip_ok(request):
        raise HTTPException(404, "Not found")
    ip = sec.client_ip(request)
    email = body.email.strip().lower()
    sec.limit("admin-ip", ip, 20, 600)
    sec.limit("admin-acct", email, 5, 600)
    u = db.scalar(select(m.User).where(m.User.email == email, m.User.role == "admin"))
    if not u:
        sec.verify_password(body.password, sec.DUMMY_HASH)
    if not (u and u.is_active and sec.verify_password(body.password, u.password_hash)):
        svc.audit(db, None, "admin_login_failed", "", None, email[:100], ip)
        db.commit()
        raise HTTPException(401, "Wrong email or password")
    u.last_login = m.now()
    sec.set_admin_cookie(response, sec.create_session(db, u, config.ADMIN_SESSION_HOURS), config.ADMIN_SESSION_HOURS)
    svc.audit(db, u, "admin_login", "user", u.id, "", ip)
    db.commit()
    return {"name": u.name, "email": u.email, "is_master": u.email.lower() == MASTER_ADMIN_EMAIL.lower()}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db), admin: m.User = Admin):
    sec.end_admin_session(db, request)
    db.commit()
    sec.clear_admin_cookie(response)
    return {"ok": True}


@router.get("/me")
def me(admin: m.User = Admin):
    return {"name": admin.name, "email": admin.email, "is_master": (admin.email or "").lower() == MASTER_ADMIN_EMAIL.lower()}


@router.post("/generate-invite-key")
def generate_invite_key(request: Request, db: Session = Depends(get_db), admin: m.User = Admin):
    """Only the master admin (shivxmu@gmail.com) can generate a single-use admin registration key."""
    if (admin.email or "").lower() != MASTER_ADMIN_EMAIL.lower():
        raise HTTPException(403, f"Only the master admin ({MASTER_ADMIN_EMAIL}) can generate admin invite credentials.")

    # Invalidate previous unused keys: only one active invite at a time
    db.execute(
        update(m.AdminInvite)
        .where(m.AdminInvite.is_used.is_(False))
        .values(is_used=True, used_by="cancelled_by_new_key")
    )

    new_key = "SAATHI-ADM-" + secrets.token_hex(6).upper()
    expires = m.now() + timedelta(hours=48)
    inv = m.AdminInvite(
        invite_key=new_key,
        created_by=admin.email,
        is_used=False,
        expires_at=expires
    )
    db.add(inv)
    svc.audit(db, admin, "admin_invite_key_created", "security", None, f"Key: {new_key}", sec.client_ip(request))
    db.commit()
    return {"invite_key": new_key, "expires_at": expires.isoformat(), "created_by": admin.email}


@router.get("/active-invite-key")
def get_active_invite_key(db: Session = Depends(get_db), admin: m.User = Admin):
    if (admin.email or "").lower() != MASTER_ADMIN_EMAIL.lower():
        return {"invite_key": None, "is_master": False}
    inv = db.scalar(
        select(m.AdminInvite).where(
            m.AdminInvite.is_used.is_(False),
            m.AdminInvite.expires_at > m.now()
        ).order_by(m.AdminInvite.id.desc())
    )
    return {
        "invite_key": inv.invite_key if inv else None,
        "expires_at": inv.expires_at.isoformat() if inv else None,
        "is_master": True
    }


@router.get("/stats")
def stats(db: Session = Depends(get_db), admin: m.User = Admin):
    def n(model, *where):
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0
    now_dt = m.now().replace(microsecond=0)
    since = now_dt - timedelta(days=7)

    # 7-day traffic trend breakdown
    traffic_7d = []
    for i in range(6, -1, -1):
        day_start = (now_dt - timedelta(days=i)).replace(hour=0, minute=0, second=0)
        day_end = day_start + timedelta(days=1)
        day_label = day_start.strftime("%d %b")
        day_name = day_start.strftime("%a")

        events_cnt = db.scalar(
            select(func.count()).select_from(m.AuditLog).where(
                m.AuditLog.created_at >= day_start,
                m.AuditLog.created_at < day_end
            )
        ) or 0
        sos_cnt = db.scalar(
            select(func.count()).select_from(m.AuditLog).where(
                m.AuditLog.action == "sos_triggered",
                m.AuditLog.created_at >= day_start,
                m.AuditLog.created_at < day_end
            )
        ) or 0
        users_cnt = db.scalar(
            select(func.count()).select_from(m.User).where(
                m.User.created_at >= day_start,
                m.User.created_at < day_end,
                m.User.role != "admin"
            )
        ) or 0
        consults_cnt = db.scalar(
            select(func.count()).select_from(m.Consultation).where(
                m.Consultation.created_at >= day_start,
                m.Consultation.created_at < day_end
            )
        ) or 0
        traffic_7d.append({
            "date": day_label,
            "day": day_name,
            "requests": events_cnt,
            "sos": sos_cnt,
            "users": users_cnt,
            "consults": consults_cnt
        })

    # Grouped audit log actions breakdown
    audit_rows = db.execute(
        select(m.AuditLog.action, func.count(m.AuditLog.id))
        .group_by(m.AuditLog.action)
        .order_by(func.count(m.AuditLog.id).desc())
    ).all()
    audit_action_counts = [{"action": r[0], "count": int(r[1])} for r in audit_rows if r[0]]

    active_sessions = db.scalar(
        select(func.count()).select_from(m.SessionRow).where(m.SessionRow.expires_at > m.now())
    ) or 0
    total_audit_logs = db.scalar(select(func.count()).select_from(m.AuditLog)) or 0
    failed_logins_7d = db.scalar(
        select(func.count()).select_from(m.AuditLog).where(
            m.AuditLog.action == "admin_login_failed",
            m.AuditLog.created_at >= since
        )
    ) or 0
    successful_logins_7d = db.scalar(
        select(func.count()).select_from(m.AuditLog).where(
            m.AuditLog.action == "admin_login",
            m.AuditLog.created_at >= since
        )
    ) or 0

    return {
        "patients": n(m.User, m.User.role == "patient"),
        "doctors": n(m.User, m.User.role == "doctor"),
        "admins": n(m.User, m.User.role == "admin"),
        "doctors_pending": n(m.DoctorProfile, m.DoctorProfile.status == "pending"),
        "doctors_verified": n(m.DoctorProfile, m.DoctorProfile.status == "verified"),
        "hospitals": n(m.Hospital, m.Hospital.is_active.is_(True)),
        "hospitals_verified": n(m.Hospital, m.Hospital.verified.is_(True), m.Hospital.is_active.is_(True)),
        "consults_open": n(m.Consultation, m.Consultation.status == "requested"),
        "consults_active": n(m.Consultation, m.Consultation.status == "accepted"),
        "consults_total": n(m.Consultation),
        "sos_alerts_total": n(m.AuditLog, m.AuditLog.action == "sos_triggered"),
        "sos_alerts_7d": n(m.AuditLog, m.AuditLog.action == "sos_triggered", m.AuditLog.created_at >= since),
        "emergency_flags_7d": n(m.AuditLog, m.AuditLog.action == "emergency_flag", m.AuditLog.created_at >= since),
        "new_users_7d": n(m.User, m.User.created_at >= since, m.User.role != "admin"),
        "active_sessions": active_sessions,
        "total_audit_logs": total_audit_logs,
        "failed_logins_7d": failed_logins_7d,
        "successful_logins_7d": successful_logins_7d,
        "traffic_7d": traffic_7d,
        "audit_action_counts": audit_action_counts
    }


@router.get("/sos-alerts")
def get_sos_alerts(page: int = Query(1, ge=1), db: Session = Depends(get_db), admin: m.User = Admin):
    st = select(m.AuditLog).where(m.AuditLog.action == "sos_triggered").order_by(m.AuditLog.id.desc())
    total, rows = _page(st, db, page, 50)
    items = []
    for a in rows:
        u = db.get(m.User, a.actor_id) if a.actor_id else None
        items.append({
            "id": a.id,
            "user_id": a.actor_id,
            "user_name": u.name if u else "Anonymous Citizen",
            "user_phone": u.phone if u else "N/A",
            "location_detail": a.detail,
            "ip": a.ip,
            "timestamp": a.created_at.isoformat()
        })
    return {"total": total, "items": items}


def _page(q, db: Session, page: int, size: int = 25):
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(q.limit(size).offset((page - 1) * size)).all()
    return total, rows


# ---------------- users ----------------
def user_row(u: m.User) -> dict:
    return {"id": u.id, "role": u.role, "name": u.name, "phone": u.phone, "email": u.email, "language": u.language,
            "village": u.village, "pincode": u.pincode, "is_active": u.is_active, "created_at": u.created_at.isoformat(),
            "last_login": u.last_login.isoformat() if u.last_login else None,
            "doctor_status": u.doctor.status if u.doctor else None}


@router.get("/users")
def users(q: str = "", role: str = Query("", pattern="^(|patient|doctor|admin)$"), page: int = Query(1, ge=1),
          db: Session = Depends(get_db), admin: m.User = Admin):
    st = select(m.User).order_by(m.User.id.desc())
    if role:
        st = st.where(m.User.role == role)
    if q:
        like = f"%{q.strip()}%"
        st = st.where(or_(m.User.name.ilike(like), m.User.phone.ilike(like), m.User.email.ilike(like), m.User.village.ilike(like)))
    total, rows = _page(st, db, page)
    return {"total": total, "items": [user_row(u) for u in rows]}


class UserPatch(BaseModel):
    is_active: Optional[bool] = None
    name: Optional[str] = Field(None, min_length=2, max_length=120)
    language: Optional[Literal["en", "hi", "mr"]] = None
    village: Optional[str] = Field(None, max_length=120)
    pincode: Optional[str] = Field(None, pattern=r"^(\d{6})?$")


@router.patch("/users/{uid}")
def patch_user(uid: int, body: UserPatch, request: Request, db: Session = Depends(get_db), admin: m.User = Admin):
    u = db.get(m.User, uid)
    if not u:
        raise HTTPException(404, "Not found")
    data = body.model_dump(exclude_unset=True)
    if data.get("is_active") is False and u.id == admin.id:
        raise HTTPException(400, "You cannot deactivate your own account")
    for k, v in data.items():
        if v is not None:
            setattr(u, k, v)
    if data.get("is_active") is False:
        for row in db.scalars(select(m.SessionRow).where(m.SessionRow.user_id == u.id)):
            db.delete(row)
    svc.audit(db, admin, "user_updated", "user", u.id, ", ".join(sorted(data)), sec.client_ip(request))
    db.commit()
    return user_row(u)


@router.delete("/users/{uid}")
def delete_user(uid: int, request: Request, db: Session = Depends(get_db), admin: m.User = Admin):
    u = db.get(m.User, uid)
    if not u:
        raise HTTPException(404, "Not found")
    if u.role == "admin":
        raise HTTPException(400, "Admin accounts are managed with manage.py")
    svc.audit(db, admin, "user_deleted", "user", u.id, f"{u.role}: {u.name}"[:200], sec.client_ip(request))
    svc.delete_user(db, u)
    db.commit()
    return {"ok": True}


# ---------------- doctors ----------------
def doctor_row(p: m.DoctorProfile) -> dict:
    return {"user_id": p.user_id, "name": p.user.name, "phone": p.user.phone, "practitioner_type": p.practitioner_type,
            "council": p.council, "reg_number": p.reg_number, "qualification": p.qualification,
            "specialization": p.specialization, "languages": p.languages, "years_experience": p.years_experience,
            "facility": p.facility, "bio": p.bio, "status": p.status, "review_note": p.review_note,
            "has_document": bool(p.doc_file), "verified_at": p.verified_at.isoformat() if p.verified_at else None,
            "created_at": p.created_at.isoformat(), "is_active": p.user.is_active}


@router.get("/doctors")
def doctors(status: str = Query("", pattern="^(|pending|verified|rejected|suspended)$"), page: int = Query(1, ge=1),
            db: Session = Depends(get_db), admin: m.User = Admin):
    st = select(m.DoctorProfile).order_by(m.DoctorProfile.id.desc())
    if status:
        st = st.where(m.DoctorProfile.status == status)
    total, rows = _page(st, db, page)
    return {"total": total, "items": [doctor_row(p) for p in rows]}


class ReviewIn(BaseModel):
    status: Literal["pending", "verified", "rejected", "suspended"]
    note: str = Field("", max_length=500)


@router.post("/doctors/{uid}/review")
def review(uid: int, body: ReviewIn, request: Request, db: Session = Depends(get_db), admin: m.User = Admin):
    p = db.scalar(select(m.DoctorProfile).where(m.DoctorProfile.user_id == uid))
    if not p:
        raise HTTPException(404, "Not found")
    if body.status in ("rejected", "suspended") and not body.note.strip():
        raise HTTPException(422, "Please write a reason for the doctor")
    p.status = body.status
    p.review_note = body.note.strip()
    if body.status == "verified":
        p.verified_at, p.verified_by = m.now(), admin.id
    svc.audit(db, admin, f"doctor_{body.status}", "user", uid, body.note[:200], sec.client_ip(request))
    db.commit()
    return doctor_row(p)


@router.get("/doctors/{uid}/document")
def document(uid: int, request: Request, db: Session = Depends(get_db), admin: m.User = Admin):
    p = db.scalar(select(m.DoctorProfile).where(m.DoctorProfile.user_id == uid))
    if not p or not p.doc_file or not re.fullmatch(r"[0-9a-f]{32}\.(pdf|jpg|png)", p.doc_file):
        raise HTTPException(404, "No document")
    path = config.UPLOAD_DIR / p.doc_file
    if not path.is_file():
        raise HTTPException(404, "No document")
    svc.audit(db, admin, "doctor_document_viewed", "user", uid, "", sec.client_ip(request))
    db.commit()
    return FileResponse(path, headers={"Content-Disposition": f'inline; filename="{p.doc_file}"', "Cache-Control": "no-store"})


# ---------------- hospitals ----------------
Kind = Literal["govt_hospital", "phc", "chc", "private_hospital", "clinic", "pharmacy", "ambulance"]


class HospitalIn(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=200)
    kind: Optional[Kind] = None
    address: Optional[str] = Field(None, max_length=300)
    village: Optional[str] = Field(None, max_length=120)
    district: Optional[str] = Field(None, max_length=120)
    state: Optional[str] = Field(None, max_length=120)
    pincode: Optional[str] = Field(None, pattern=r"^(\d{6})?$")
    lat: Optional[float] = Field(None, ge=6, le=38)
    lng: Optional[float] = Field(None, ge=68, le=98)
    phone: Optional[str] = Field(None, max_length=40)
    emergency_phone: Optional[str] = Field(None, max_length=40)
    services: Optional[str] = Field(None, max_length=400)
    open_24x7: Optional[bool] = None
    verified: Optional[bool] = None
    notes: Optional[str] = Field(None, max_length=2000)
    is_active: Optional[bool] = None


def hospital_row(h: m.Hospital) -> dict:
    return {"id": h.id, "name": h.name, "kind": h.kind, "address": h.address, "village": h.village, "district": h.district,
            "state": h.state, "pincode": h.pincode, "lat": h.lat, "lng": h.lng, "phone": h.phone,
            "emergency_phone": h.emergency_phone, "services": h.services, "open_24x7": h.open_24x7, "verified": h.verified,
            "verified_on": h.verified_on.isoformat() if h.verified_on else None, "notes": h.notes, "is_active": h.is_active}


@router.get("/hospitals")
def hospitals(q: str = "", page: int = Query(1, ge=1), db: Session = Depends(get_db), admin: m.User = Admin):
    st = select(m.Hospital).order_by(m.Hospital.id.desc())
    if q:
        like = f"%{q.strip()}%"
        st = st.where(or_(m.Hospital.name.ilike(like), m.Hospital.district.ilike(like), m.Hospital.village.ilike(like),
                          m.Hospital.pincode.ilike(like)))
    total, rows = _page(st, db, page)
    return {"total": total, "items": [hospital_row(h) for h in rows]}


def _apply(h: m.Hospital, data: dict) -> None:
    for k, v in data.items():
        if v is None:
            continue
        setattr(h, k, v.strip() if isinstance(v, str) else v)
    if data.get("verified") is True:
        h.verified_on = date.today()
    elif data.get("verified") is False:
        h.verified_on = None


@router.post("/hospitals")
def create_hospital(body: HospitalIn, request: Request, db: Session = Depends(get_db), admin: m.User = Admin):
    data = body.model_dump(exclude_unset=True)
    for need in ("name", "kind", "lat", "lng"):
        if data.get(need) in (None, ""):
            raise HTTPException(422, f"'{need}' is required")
    h = m.Hospital(name=data["name"], kind=data["kind"], lat=data["lat"], lng=data["lng"])
    _apply(h, data)
    db.add(h)
    db.flush()
    svc.audit(db, admin, "hospital_created", "hospital", h.id, h.name[:200], sec.client_ip(request))
    db.commit()
    return hospital_row(h)


CSV_FIELDS = ("name", "kind", "address", "village", "district", "state", "pincode", "lat", "lng", "phone",
              "emergency_phone", "services", "open_24x7")


@router.post("/hospitals/import")
async def import_hospitals(request: Request, file: UploadFile = File(...), db: Session = Depends(get_db), admin: m.User = Admin):
    """Add many places from a CSV file. Imported places are 'listed' until a person verifies them."""
    raw = await file.read(1_000_001)
    if len(raw) > 1_000_000:
        raise HTTPException(413, "File is too large (maximum 1 MB)")
    try:
        rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    except (UnicodeDecodeError, csv.Error):
        raise HTTPException(415, "Please upload a UTF-8 CSV file")
    if len(rows) > 2000:
        raise HTTPException(413, "At most 2000 rows at a time")
    added, skipped, errors = 0, 0, []
    for line, row in enumerate(rows, start=2):
        data = {k: (row.get(k) or "").strip() for k in CSV_FIELDS if (row.get(k) or "").strip()}
        try:
            if "lat" in data:
                data["lat"] = float(data["lat"])
            if "lng" in data:
                data["lng"] = float(data["lng"])
            if "open_24x7" in data:
                data["open_24x7"] = data["open_24x7"].lower() in ("1", "yes", "true", "y")
            body = HospitalIn(**data)
            clean = body.model_dump(exclude_unset=True)
            for need in ("name", "kind", "lat", "lng"):
                if clean.get(need) in (None, ""):
                    raise ValueError(f"'{need}' is missing")
        except (ValidationError, ValueError) as e:
            why = e.errors()[0]["loc"][0] if isinstance(e, ValidationError) and e.errors() else str(e)
            errors.append(f"Line {line}: check '{why}'")
            continue
        dup = db.scalar(select(m.Hospital).where(m.Hospital.name == clean["name"], m.Hospital.pincode == clean.get("pincode", "")))
        if dup:
            skipped += 1
            continue
        h = m.Hospital(name=clean["name"], kind=clean["kind"], lat=clean["lat"], lng=clean["lng"])
        _apply(h, clean)
        db.add(h)
        db.flush()  # autoflush is off, so flush now or a repeated row inside this file would not be seen as a duplicate
        added += 1
    svc.audit(db, admin, "hospitals_imported", "hospital", None, f"added {added}, duplicates {skipped}, errors {len(errors)}",
              sec.client_ip(request))
    db.commit()
    return {"added": added, "duplicates": skipped, "errors": errors[:30], "error_count": len(errors)}


@router.patch("/hospitals/{hid}")
def patch_hospital(hid: int, body: HospitalIn, request: Request, db: Session = Depends(get_db), admin: m.User = Admin):
    h = db.get(m.Hospital, hid)
    if not h:
        raise HTTPException(404, "Not found")
    data = body.model_dump(exclude_unset=True)
    _apply(h, data)
    svc.audit(db, admin, "hospital_updated", "hospital", h.id, ", ".join(sorted(data)), sec.client_ip(request))
    db.commit()
    return hospital_row(h)


@router.delete("/hospitals/{hid}")
def delete_hospital(hid: int, request: Request, db: Session = Depends(get_db), admin: m.User = Admin):
    h = db.get(m.Hospital, hid)
    if not h:
        raise HTTPException(404, "Not found")
    svc.audit(db, admin, "hospital_deleted", "hospital", h.id, h.name[:200], sec.client_ip(request))
    db.delete(h)
    db.commit()
    return {"ok": True}


# ---------------- consultations and audit ----------------
@router.get("/consults")
def consults(status: str = Query("", pattern="^(|requested|accepted|completed|cancelled)$"), page: int = Query(1, ge=1),
             db: Session = Depends(get_db), admin: m.User = Admin):
    st = select(m.Consultation).order_by(m.Consultation.id.desc())
    if status:
        st = st.where(m.Consultation.status == status)
    total, rows = _page(st, db, page)
    items = []
    for c in rows:
        pat, doc = db.get(m.User, c.patient_id), (db.get(m.User, c.doctor_id) if c.doctor_id else None)
        items.append({"id": c.id, "status": c.status, "urgent": c.urgent, "specialization": c.specialization,
                      "patient": pat.name if pat else "", "doctor": doc.name if doc else "",
                      "created_at": c.created_at.isoformat()})
    return {"total": total, "items": items}


@router.get("/consults/{cid}/messages")
def consult_messages(cid: int, request: Request, db: Session = Depends(get_db), admin: m.User = Admin):
    c = db.get(m.Consultation, cid)
    if not c:
        raise HTTPException(404, "Not found")
    svc.audit(db, admin, "consult_messages_viewed", "consultation", cid, "", sec.client_ip(request))  # private data: always logged
    db.commit()
    msgs = db.scalars(select(m.Message).where(m.Message.consultation_id == cid).order_by(m.Message.id)).all()
    return {"summary": c.summary, "messages": [{"from": "patient" if x.sender_id == c.patient_id else "doctor", "body": x.body,
                                                "at": x.created_at.isoformat()} for x in msgs]}


@router.get("/audit")
def audit_log(action: str = "", page: int = Query(1, ge=1), db: Session = Depends(get_db), admin: m.User = Admin):
    st = select(m.AuditLog).order_by(m.AuditLog.id.desc())
    if action:
        st = st.where(m.AuditLog.action == action)
    total, rows = _page(st, db, page, 50)
    return {"total": total, "items": [{"id": a.id, "actor_id": a.actor_id, "action": a.action, "target_type": a.target_type,
                                       "target_id": a.target_id, "detail": a.detail, "ip": a.ip,
                                       "at": a.created_at.isoformat()} for a in rows]}
