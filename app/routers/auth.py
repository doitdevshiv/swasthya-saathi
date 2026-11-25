import re
import secrets
from typing import Optional
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .. import config, models as m, security as sec, services as svc
from ..db import get_db

router = APIRouter(prefix="/api/auth", tags=["auth"])
MASTER_ADMIN_EMAIL = getattr(config, "MASTER_ADMIN_EMAIL", "shivxmu@gmail.com")


class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    phone: str = Field(max_length=20)
    password: str = Field(min_length=8, max_length=128)
    language: str = "en"
    village: str = Field("", max_length=120)
    pincode: str = Field("", pattern=r"^(\d{6})?$")
    emergency_contact_name: str = Field("", max_length=120)
    emergency_contact_phone: str = Field("", max_length=20)
    emergency_contact_relation: str = Field("", max_length=60)
    emergency_contact2_name: str = Field("", max_length=120)
    emergency_contact2_phone: str = Field("", max_length=20)
    emergency_contact2_relation: str = Field("", max_length=60)


class LoginIn(BaseModel):
    phone: str = Field(max_length=160)
    password: str = Field(max_length=128)


def user_out(u: m.User) -> dict:
    return {
        "id": u.id,
        "role": u.role,
        "name": u.name,
        "phone": u.phone or "",
        "email": u.email or "",
        "language": u.language,
        "village": u.village,
        "pincode": u.pincode,
        "emergency_contact_name": u.emergency_contact_name or "",
        "emergency_contact_phone": u.emergency_contact_phone or "",
        "emergency_contact_relation": u.emergency_contact_relation or "",
        "emergency_contact2_name": getattr(u, "emergency_contact2_name", "") or "",
        "emergency_contact2_phone": getattr(u, "emergency_contact2_phone", "") or "",
        "emergency_contact2_relation": getattr(u, "emergency_contact2_relation", "") or "",
        "doctor_status": u.doctor.status if u.doctor else None,
    }


def start_session(db: Session, response: Response, user: m.User, hours: int) -> None:
    token = sec.create_session(db, user, hours)
    sec.set_cookie(response, token, hours)


def clean_contact_fields(name: str, phone: str, relation: str):
    name = (name or "").strip()
    phone = (phone or "").strip()
    rel = (relation or "").strip()
    nd = re.sub(r"\D", "", name)
    pd = re.sub(r"\D", "", phone)
    if (len(nd) == 10 or (len(nd) == 12 and nd.startswith("91"))) and len(pd) < 10:
        phone = name
        name = "Emergency Contact"
    if phone:
        phone = svc.normalize_phone(phone)
        if phone and not svc.PHONE_RE.match(phone):
            phone = ""
    return name, phone, rel


def new_user(
    db: Session,
    role: str,
    name: str,
    phone: str,
    password: str,
    language: str,
    village: str,
    pincode: str,
    emergency_name: str = "",
    emergency_phone: str = "",
    emergency_relation: str = "",
    emergency2_name: str = "",
    emergency2_phone: str = "",
    emergency2_relation: str = "",
) -> m.User:
    phone = svc.normalize_phone(phone)
    if not svc.PHONE_RE.match(phone):
        raise HTTPException(422, "Enter a valid 10-digit mobile number")
    if db.scalar(select(m.User).where(m.User.phone == phone)):
        raise HTTPException(409, "This mobile number is already registered")

    en1, ep1, er1 = clean_contact_fields(emergency_name, emergency_phone, emergency_relation)
    en2, ep2, er2 = clean_contact_fields(emergency2_name, emergency2_phone, emergency2_relation)

    u = m.User(
        role=role,
        name=name.strip(),
        phone=phone,
        password_hash=sec.hash_password(password),
        language=language if language in config.LANGS else "en",
        village=village.strip(),
        pincode=pincode,
        emergency_contact_name=en1,
        emergency_contact_phone=ep1,
        emergency_contact_relation=er1,
        emergency_contact2_name=en2,
        emergency_contact2_phone=ep2,
        emergency_contact2_relation=er2,
    )
    db.add(u)
    db.flush()
    return u


@router.post("/register")
def register(body: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    sec.limit("register", sec.client_ip(request), 10, 3600)
    u = new_user(
        db,
        "patient",
        body.name,
        body.phone,
        body.password,
        body.language,
        body.village,
        body.pincode,
        body.emergency_contact_name,
        body.emergency_contact_phone,
        body.emergency_contact_relation,
        body.emergency_contact2_name,
        body.emergency_contact2_phone,
        body.emergency_contact2_relation,
    )
    start_session(db, response, u, config.SESSION_HOURS)
    db.commit()
    return user_out(u)


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    raw_id = (body.phone or "").strip().lower()
    ip = sec.client_ip(request)
    sec.limit("login-ip", ip, 30, 600)
    sec.limit("login-acct", raw_id[:60], 8, 600)

    u = None
    if "@" in raw_id:
        u = db.scalar(select(m.User).where(m.User.email == raw_id))
    else:
        norm_phone = svc.normalize_phone(raw_id)
        u = db.scalar(select(m.User).where(m.User.phone == norm_phone))

    if not u:
        sec.verify_password(body.password, sec.DUMMY_HASH)
    if not (u and u.is_active and sec.verify_password(body.password, u.password_hash)):
        raise HTTPException(401, "Wrong mobile number/email or password")

    u.last_login = m.now()

    start_session(db, response, u, config.SESSION_HOURS)
    if u.role == "admin":
        svc.audit(db, u, "admin_login", "user", u.id, "via_citizen_portal", ip)
    db.commit()

    out = user_out(u)
    if u.role == "admin":
        out["is_master"] = (u.email or "").lower() == MASTER_ADMIN_EMAIL.lower()
    return out


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    sec.end_session(db, request)
    db.commit()
    sec.clear_cookie(response)
    sec.clear_admin_cookie(response)
    return {"ok": True}


@router.get("/me")
def me(user: Optional[m.User] = Depends(sec.current_user)):
    if not user:
        return {"user": None}
    out = user_out(user)
    if user.role == "admin":
        out["is_master"] = (user.email or "").lower() == MASTER_ADMIN_EMAIL.lower()
    return {"user": out}


@router.get("/config")
def auth_config():
    return {
        "google_client_id": config.GOOGLE_CLIENT_ID or ""
    }


def verify_google_id_token(token: str) -> dict:
    """
    Verifies a Google ID token using Google's official oauth2 library.
    Validates token signature, audience, issuer, expiration, and verified email.
    """
    try:
        from google.oauth2 import id_token
        from google.auth.transport import requests as google_requests

        request = google_requests.Request()
        audience = config.GOOGLE_CLIENT_ID if config.GOOGLE_CLIENT_ID else None
        idinfo = id_token.verify_oauth2_token(token, request, audience=audience)
    except ValueError as exc:
        raise HTTPException(401, f"Invalid or expired Google token: {exc}")
    except Exception as exc:
        raise HTTPException(502, f"Failed to verify Google token: {exc}")

    iss = idinfo.get("iss")
    if iss not in ("accounts.google.com", "https://accounts.google.com"):
        raise HTTPException(401, f"Invalid token issuer: {iss}")

    if not idinfo.get("email_verified"):
        raise HTTPException(400, "Google account does not have a verified email address")

    if not idinfo.get("email"):
        raise HTTPException(400, "Google token does not contain an email address")

    if not idinfo.get("sub"):
        raise HTTPException(400, "Google token does not contain a subject identifier (sub)")

    return idinfo


class GoogleAuthIn(BaseModel):
    credential: str = Field(min_length=10, max_length=4096)


class GoogleLinkIn(BaseModel):
    credential: str = Field(min_length=10, max_length=4096)
    password: str = Field(min_length=1, max_length=128)


@router.post("/google")
def google_auth(body: GoogleAuthIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = sec.client_ip(request)
    sec.limit("login-ip", ip, 30, 600)
    sec.limit("google-auth-ip", ip, 20, 600)

    idinfo = verify_google_id_token(body.credential)
    sub = str(idinfo["sub"]).strip()
    email = str(idinfo["email"]).strip().lower()
    name = (idinfo.get("name") or "").strip() or (idinfo.get("given_name") or "").strip() or "Google User"

    # 1. Check if this Google identity is already linked
    existing_link = db.scalar(
        select(m.UserOAuthLink).where(
            m.UserOAuthLink.provider == "google",
            m.UserOAuthLink.provider_user_id == sub
        )
    )

    if existing_link:
        user = db.get(m.User, existing_link.user_id)
        if not user or not user.is_active:
            raise HTTPException(403, "This account is inactive")
        user.last_login = m.now()
        svc.audit(db, user, "google_login", "user", user.id, ip=ip)
        start_session(db, response, user, config.SESSION_HOURS)
        db.commit()
        return {"ok": True, "user": user_out(user)}

    # 2. If not linked, check whether an existing user account has this email
    existing_user = db.scalar(select(m.User).where(m.User.email == email))
    if existing_user:
        # SECURITY REQUIREMENT: Never automatically link accounts without proof of ownership!
        if not existing_user.is_active:
            raise HTTPException(403, "This account is inactive")
        svc.audit(
            db, None, "google_link_required", "user", existing_user.id,
            f"Google login attempted for unlinked existing email {email}", ip
        )
        return {
            "account_linking_required": True,
            "email": email,
            "name": name,
            "message": "An account with this email already exists in Swasthya Saathi. To securely link your Google account, please enter your existing account password."
        }

    # 3. If account does not exist, create a new PATIENT account exclusively
    # Generate a cryptographically secure random password that cannot be guessed or used for direct password login
    unusable_random_secret = secrets.token_urlsafe(32)
    new_patient = m.User(
        role="patient",  # Strictly patient! Never doctor or admin
        name=name,
        email=email,
        phone=None,
        password_hash=sec.hash_password(unusable_random_secret),
        language="en",
        village="",
        pincode="",
        emergency_contact_name="",
        emergency_contact_phone="",
        emergency_contact_relation="",
        emergency_contact2_name="",
        emergency_contact2_phone="",
        emergency_contact2_relation="",
    )
    db.add(new_patient)
    db.flush()

    new_link = m.UserOAuthLink(
        user_id=new_patient.id,
        provider="google",
        provider_user_id=sub,
        email=email
    )
    db.add(new_link)
    svc.audit(db, new_patient, "google_register", "user", new_patient.id, ip=ip)
    start_session(db, response, new_patient, config.SESSION_HOURS)
    db.commit()

    return {
        "ok": True,
        "user": user_out(new_patient),
        "is_new_user": True,
        "needs_profile_completion": True
    }


@router.post("/google/link")
def google_link_account(body: GoogleLinkIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = sec.client_ip(request)
    sec.limit("login-ip", ip, 30, 600)
    sec.limit("google-link-ip", ip, 15, 600)

    idinfo = verify_google_id_token(body.credential)
    sub = str(idinfo["sub"]).strip()
    email = str(idinfo["email"]).strip().lower()

    # Rate limit password attempts per email to prevent brute-force
    sec.limit("google-link-acc", email, 6, 600)

    # Verify if sub is already linked to another user
    existing_link = db.scalar(
        select(m.UserOAuthLink).where(
            m.UserOAuthLink.provider == "google",
            m.UserOAuthLink.provider_user_id == sub
        )
    )
    if existing_link:
        user = db.get(m.User, existing_link.user_id)
        if user and user.email != email:
            raise HTTPException(409, "This Google identity is already linked to another account")

    user = db.scalar(select(m.User).where(m.User.email == email))
    if not user:
        raise HTTPException(404, "No existing account found with this verified Google email")

    if not user.is_active:
        raise HTTPException(403, "This account is inactive")

    # Securely verify existing password before linking
    if not sec.verify_password(body.password, user.password_hash):
        svc.audit(db, user, "google_link_failed", "user", user.id, "Incorrect password provided during Google linking", ip)
        raise HTTPException(401, "Incorrect password. Could not verify account ownership.")

    # Link the account
    if not existing_link:
        new_link = m.UserOAuthLink(
            user_id=user.id,
            provider="google",
            provider_user_id=sub,
            email=email
        )
        db.add(new_link)
    else:
        existing_link.user_id = user.id
        existing_link.linked_at = m.now()

    user.last_login = m.now()
    svc.audit(db, user, "google_account_linked", "user", user.id, f"Google identity securely linked ({email})", ip)
    start_session(db, response, user, config.SESSION_HOURS)
    db.commit()

    return {
        "ok": True,
        "message": "Google account linked successfully!",
        "user": user_out(user)
    }


class DeleteIn(BaseModel):
    password: str = Field(max_length=128)


@router.post("/delete-account")
def delete_account(body: DeleteIn, response: Response, db: Session = Depends(get_db), user: m.User = Depends(sec.login_required)):
    if not sec.verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong password")
    svc.audit(db, None, "account_deleted_by_user", "user", user.id)
    svc.delete_user(db, user)
    db.commit()
    sec.clear_cookie(response)
    return {"ok": True}


class EmergencyContactIn(BaseModel):
    name: str = Field("", max_length=120)
    phone: str = Field("", max_length=20)
    relation: str = Field("", max_length=60)
    emergency_contact2_name: str = Field("", max_length=120)
    emergency_contact2_phone: str = Field("", max_length=20)
    emergency_contact2_relation: str = Field("", max_length=60)


@router.patch("/emergency-contact")
def update_emergency_contact(body: EmergencyContactIn, db: Session = Depends(get_db), user: m.User = Depends(sec.login_required)):
    n1, p1, r1 = clean_contact_fields(body.name, body.phone, body.relation)
    n2, p2, r2 = clean_contact_fields(body.emergency_contact2_name, body.emergency_contact2_phone, body.emergency_contact2_relation)

    user.emergency_contact_name = n1
    user.emergency_contact_phone = p1
    user.emergency_contact_relation = r1
    user.emergency_contact2_name = n2
    user.emergency_contact2_phone = p2
    user.emergency_contact2_relation = r2
    db.commit()
    return user_out(user)


def format_contact_item(name: str, raw_phone: str, relation: str, sos_msg: str):
    nd = re.sub(r"\D", "", name or "")
    pd = re.sub(r"\D", "", raw_phone or "")
    if (len(nd) == 10 or (len(nd) == 12 and nd.startswith("91"))) and len(pd) < 10:
        raw_phone = name
        name = "Emergency Contact"

    digits = re.sub(r"\D", "", raw_phone or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]

    is_valid = bool(svc.PHONE_RE.match(digits))
    if is_valid:
        intl = "91" + digits
        formatted = f"+91 {digits[:5]} {digits[5:]}"
        sms_url = f"sms:+{intl}?body={quote(sos_msg)}"
        wa_url = f"https://wa.me/{intl}?text={quote(sos_msg)}"
        call_url = f"tel:+{intl}"
    else:
        intl = ("91" + digits) if (len(digits) == 10 and digits[0] in "6789") else digits
        formatted = raw_phone
        sms_url = f"sms:+91{digits}?body={quote(sos_msg)}" if digits else ""
        wa_url = f"https://wa.me/{intl}?text={quote(sos_msg)}" if intl else f"https://wa.me/?text={quote(sos_msg)}"
        call_url = f"tel:{raw_phone}" if raw_phone else ""

    return {
        "name": name or "Emergency Contact",
        "phone": formatted,
        "raw_phone": intl,
        "relation": relation or "",
        "is_valid": is_valid,
        "sms_url": sms_url,
        "whatsapp_url": wa_url,
        "call_url": call_url,
    }


class SosIn(BaseModel):
    lat: Optional[float] = None
    lng: Optional[float] = None
    details: str = Field("", max_length=500)


@router.post("/sos")
def trigger_sos(body: SosIn, request: Request, db: Session = Depends(get_db), user: Optional[m.User] = Depends(sec.current_user)):
    ip = sec.client_ip(request)
    sec.limit("sos", ip, 15, 300)
    loc_str = f"lat={body.lat:.5f},lng={body.lng:.5f}" if (body.lat and body.lng) else "location unavailable"
    user_id = user.id if user else None
    svc.audit(db, user, "sos_triggered", "emergency", user_id, loc_str, ip)
    db.commit()

    user_name = user.name if user else "A citizen"
    user_phone = user.phone if user else ""

    lat = body.lat
    lng = body.lng
    is_approximate = False
    if lat is None or lng is None or (lat == 0 and lng == 0):
        lat = 19.6967
        lng = 72.7699
        is_approximate = True

    coords_label = f"📍 Live GPS Coordinates: {lat:.5f}, {lng:.5f}" + (" (Approx Regional Center)" if is_approximate else " (Accurate Satellite Pin)")
    maps_line = f"🗺️ Google Map: https://maps.google.com/?q={lat:.5f},{lng:.5f}"
    directions_line = f"🚗 Direct Route & Navigation: https://www.google.com/maps/dir/?api=1&destination={lat:.5f},{lng:.5f}"
    area_line = f"🏠 Registered Area: {user.village}, PIN: {user.pincode}" if (user and (user.village or user.pincode)) else ""

    loc_lines = [coords_label, maps_line, directions_line]
    if area_line:
        loc_lines.append(area_line)
    loc_section = "\n".join(loc_lines)

    sos_message = (
        f"🚨 EMERGENCY SOS ALERT: {user_name} needs URGENT medical help!\n"
        f"📞 Caller Mobile: {user_phone or 'N/A'}\n"
        f"{loc_section}\n"
        f"⚠️ Please call {user_name} immediately or dispatch emergency services (Ambulance: 108, National Helpline: 112)!"
    )

    contacts = []
    if user:
        if user.emergency_contact_phone or user.emergency_contact_name:
            c1 = format_contact_item(user.emergency_contact_name, user.emergency_contact_phone, user.emergency_contact_relation, sos_message)
            contacts.append(c1)
        ec2_name = getattr(user, "emergency_contact2_name", "") or ""
        ec2_phone = getattr(user, "emergency_contact2_phone", "") or ""
        ec2_rel = getattr(user, "emergency_contact2_relation", "") or ""
        if ec2_phone or ec2_name:
            c2 = format_contact_item(ec2_name, ec2_phone, ec2_rel, sos_message)
            contacts.append(c2)

    all_sms_phones = [f"+{c['raw_phone']}" for c in contacts if c.get("is_valid") and c.get("raw_phone")]
    group_sms_url = f"sms:{','.join(all_sms_phones)}?body={quote(sos_message)}" if all_sms_phones else ""
    wa_share_url = f"https://api.whatsapp.com/send?text={quote(sos_message)}"

    primary = contacts[0] if contacts else {
        "name": "",
        "phone": "",
        "raw_phone": "",
        "relation": "",
        "is_valid": False,
        "sms_url": "",
        "whatsapp_url": wa_share_url,
        "call_url": ""
    }

    return {
        "status": "alert_dispatched",
        "timestamp": m.now().isoformat(),
        "sos_message": sos_message,
        "location": {
            "lat": lat,
            "lng": lng,
            "is_approximate": is_approximate,
            "coordinates": f"{lat:.5f}, {lng:.5f}",
            "maps_url": f"https://maps.google.com/?q={lat:.5f},{lng:.5f}",
            "directions_url": f"https://www.google.com/maps/dir/?api=1&destination={lat:.5f},{lng:.5f}"
        },
        "government_emergency_services": [
            {
                "name": "112 National Emergency Helpline",
                "number": "112",
                "authority": "Govt of India - Police, Fire & Health Emergency Response Support System (ERSS)",
                "action": "tel:112",
                "free": True
            },
            {
                "name": "108 Emergency Medical Response (Ambulance)",
                "number": "108",
                "authority": "Govt 24x7 Free Medical Transport & Paramedic Support",
                "action": "tel:108",
                "free": True
            },
            {
                "name": "102 Janani Shishu Ambulance",
                "number": "102",
                "authority": "Govt Free Transport for Pregnant Mothers & Sick Neonates",
                "action": "tel:102",
                "free": True
            }
        ],
        "emergency_contacts": contacts,
        "emergency_contact": primary,
        "has_dual_contacts": len(all_sms_phones) >= 2,
        "whatsapp_share_url": wa_share_url,
        "group_sms_url": group_sms_url
    }


# ---------------- password reset (forgot password) ----------------
class ForgotPasswordIn(BaseModel):
    identifier: str = Field(min_length=3, max_length=160)


class ResetPasswordIn(BaseModel):
    token: str = Field(min_length=16, max_length=64)
    otp: str = Field(min_length=4, max_length=10)
    new_password: str = Field(min_length=8, max_length=128)


@router.post("/forgot-password")
def forgot_password(body: ForgotPasswordIn, request: Request, db: Session = Depends(get_db)):
    ip = sec.client_ip(request)
    sec.limit("forgot-pw", ip, 10, 900)
    raw_id = body.identifier.strip()

    user = None
    if "@" in raw_id:
        email_clean = raw_id.lower().strip()
        user = db.scalar(select(m.User).where(func.lower(func.trim(m.User.email)) == email_clean))
    else:
        phone_digits = svc.normalize_phone(raw_id)
        if phone_digits and len(phone_digits) >= 10:
            target_phone = phone_digits[-10:]
            user = db.scalar(select(m.User).where(m.User.phone == target_phone))
        elif phone_digits:
            user = db.scalar(select(m.User).where(m.User.phone == phone_digits))

    if not user:
        raise HTTPException(
            404,
            f"No registered account was found matching '{raw_id}'. Please check your registered email address or mobile number."
        )

    if not user.email or not user.email.strip():
        raise HTTPException(
            400,
            f"Account '{user.name}' ({raw_id}) does not have a registered email address. Password reset requires an email address. Please contact the administrator at shivxmu@gmail.com."
        )

    from datetime import timedelta
    db.execute(
        update(m.PasswordReset)
        .where(m.PasswordReset.user_id == user.id, m.PasswordReset.is_used.is_(False))
        .values(is_used=True)
    )

    otp = f"{secrets.randbelow(900000) + 100000}"
    reset_token = secrets.token_urlsafe(32)
    expires = m.now() + timedelta(minutes=15)

    pr = m.PasswordReset(
        user_id=user.id,
        otp=otp,
        token=reset_token,
        is_used=False,
        expires_at=expires
    )
    db.add(pr)
    svc.audit(db, user, "password_reset_requested", "user", user.id, f"OTP dispatched to email {user.email}", ip)
    db.commit()

    # Mask email cleanly
    e_parts = user.email.split("@")
    name_part = e_parts[0]
    dom_part = e_parts[1] if len(e_parts) > 1 else ""
    if len(name_part) > 2:
        masked_email = f"{name_part[:2]}***{name_part[-1]}@{dom_part}"
    else:
        masked_email = f"{name_part[:1]}*@{dom_part}"

    # Dispatch email via mailer service
    from .. import mailer
    sent, mail_err = mailer.send_otp_email(user.email, user.name, otp)
    hint_code = None
    if not sent:
        import logging
        logging.getLogger("swasthya_saathi").error("OTP email dispatch failed for %s: %s (OTP: %s)", user.email, mail_err, otp)
        # If Resend trial restriction prevents sending to secondary test address:
        if "only send testing emails to your own email address" in (mail_err or "").lower():
            hint_code = otp
        else:
            raise HTTPException(
                502,
                f"Failed to deliver verification code to {masked_email}. Email dispatch error: {mail_err}. Please ensure SMTP settings are active on your deployment or contact support."
            )

    res_payload = {
        "ok": True,
        "token": reset_token,
        "masked_target": masked_email,
        "message": f"A 6-digit verification code has been dispatched to {masked_email}. Enter it below with your new password."
    }
    if hint_code:
        res_payload["test_otp_hint"] = hint_code
    return res_payload


@router.post("/reset-password")
def reset_password(body: ResetPasswordIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = sec.client_ip(request)
    sec.limit("reset-pw", ip, 10, 900)

    pr = db.scalar(
        select(m.PasswordReset).where(
            m.PasswordReset.token == body.token.strip(),
            m.PasswordReset.is_used.is_(False),
            m.PasswordReset.expires_at > m.now()
        )
    )
    if not pr:
        raise HTTPException(400, "Reset session has expired or is invalid. Please request a new verification code.")

    if pr.otp.strip() != body.otp.strip():
        raise HTTPException(400, "Invalid 6-digit verification code. Please check and try again.")

    user = db.get(m.User, pr.user_id)
    if not user:
        raise HTTPException(404, "User not found")

    user.password_hash = sec.hash_password(body.new_password)
    pr.is_used = True

    for s in db.scalars(select(m.SessionRow).where(m.SessionRow.user_id == user.id)):
        db.delete(s)

    svc.audit(db, user, "password_reset_completed", "user", user.id, "Password reset successfully", ip)
    start_session(db, response, user, config.SESSION_HOURS)
    db.commit()
    return {"ok": True, "message": "Password updated successfully!", "user": user_out(user)}
