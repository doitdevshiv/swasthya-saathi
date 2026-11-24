"""Command-line tools. Admin accounts can only be created here, never through the website.

  python manage.py create-admin --name "Your Name" --email you@example.org
  python manage.py list-admins
  python manage.py reset-admin-password --email you@example.org
  python manage.py disable-admin --email you@example.org
  python manage.py seed-demo        (sample records for trying the site; not real people or facilities)
"""
import argparse
import getpass
import secrets
import sys

from sqlalchemy import select

from app import models as m, security as sec
from app.db import Base, SessionLocal, engine


def ask_password() -> str:
    pw = getpass.getpass("Password (at least 12 characters): ")
    if len(pw) < 12:
        sys.exit("Password is too short.")
    if pw != getpass.getpass("Repeat password: "):
        sys.exit("Passwords do not match.")
    return pw


def seed_demo(db) -> None:
    """Adds clearly labelled sample records so every screen has something to show."""
    pw = secrets.token_urlsafe(9)
    if db.scalar(select(m.User).where(m.User.phone == "9000000001")):
        sys.exit("Demo data already exists.")
    patient = m.User(role="patient", name="Demo Patient", phone="9000000001", password_hash=sec.hash_password(pw),
                     language="hi", village="Demo Village", pincode="401404")
    verified = m.User(role="doctor", name="Dr Demo Verified", email="demo.doctor@example.org",
                      phone="9000000002", password_hash=sec.hash_password(pw), language="en")
    pending = m.User(role="doctor", name="Demo Nurse Pending", email="demo.nurse@example.org",
                     phone="9000000003", password_hash=sec.hash_password(pw), language="mr")
    db.add_all([patient, verified, pending])
    db.flush()
    db.add(m.DoctorProfile(user_id=verified.id, practitioner_type="doctor", council="Demo Council",
                           reg_number="DEMO-0001", qualification="MBBS", specialization="General medicine",
                           languages="English, Hindi", years_experience=5, facility="Demo clinic",
                           status="verified", review_note="Demo record"))
    db.add(m.DoctorProfile(user_id=pending.id, practitioner_type="nurse", council="Demo Council",
                           reg_number="DEMO-0002", qualification="GNM", languages="Marathi, Hindi",
                           years_experience=3, facility="Demo PHC", status="pending"))
    for name, kind, lat, lng in (("[DEMO] Sample Primary Health Centre", "phc", 19.6967, 72.7699),
                                 ("[DEMO] Sample Government Hospital", "govt_hospital", 19.7137, 72.7600),
                                 ("[DEMO] Sample Pharmacy", "pharmacy", 19.6900, 72.7800)):
        db.add(m.Hospital(name=name, kind=kind, lat=lat, lng=lng, district="Demo District", state="Maharashtra",
                          pincode="401404", phone="", verified=False, notes="Demo data. Not a real facility."))
    print("Demo data added. Password for all three demo accounts:", pw)
    print("  patient: phone 9000000001 | verified doctor: demo.doctor@example.org | pending nurse: demo.nurse@example.org")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-admin")
    c.add_argument("--name", required=True)
    c.add_argument("--email", required=True)
    sub.add_parser("list-admins")
    sub.add_parser("seed-demo")
    for name in ("reset-admin-password", "disable-admin"):
        sub.add_parser(name).add_argument("--email", required=True)
    args = ap.parse_args()

    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if args.cmd == "seed-demo":
            seed_demo(db)
            db.commit()
            return
        if args.cmd == "list-admins":
            for u in db.scalars(select(m.User).where(m.User.role == "admin")):
                print(u.id, u.email, u.name, "active" if u.is_active else "disabled")
            return
        email = args.email.strip().lower()
        u = db.scalar(select(m.User).where(m.User.email == email))
        if args.cmd == "create-admin":
            if u:
                sys.exit("That email is already used.")
            db.add(m.User(role="admin", name=args.name.strip(), email=email, password_hash=sec.hash_password(ask_password())))
            print("Admin created. Sign in at /admin")
        elif not u or u.role != "admin":
            sys.exit("No admin with that email.")
        elif args.cmd == "reset-admin-password":
            u.password_hash = sec.hash_password(ask_password())
            print("Password changed.")
        elif args.cmd == "disable-admin":
            u.is_active = False
            print("Admin disabled.")
        db.commit()


if __name__ == "__main__":
    main()
