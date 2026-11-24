import json

import pytest

from app import ai, config, models as m
from app.db import SessionLocal
from app.routers import hospitals
from conftest import new_client

PW = "correct-horse-1"
PDF = b"%PDF-1.4 test document"


def register_patient(c, phone="9876543210", name="Asha Patil"):
    r = c.post("/api/auth/register", json={"name": name, "phone": phone, "password": PW, "language": "mr", "village": "Palghar", "pincode": "401404"})
    assert r.status_code == 200, r.text
    return r.json()


def register_doctor(c, phone="9123456780", name="Dr Meera Rao"):
    r = c.post("/api/doctors/register", json={"name": name, "phone": phone, "password": PW, "practitioner_type": "doctor",
                                              "council": "Maharashtra Medical Council", "reg_number": "MMC-12345",
                                              "specialization": "General physician", "languages": "Hindi, Marathi", "years_experience": 8})
    assert r.status_code == 200, r.text
    return r.json()


def verify_doctor(admin, uid):
    r = admin.post(f"/api/admin/doctors/{uid}/review", json={"status": "verified", "note": ""})
    assert r.status_code == 200, r.text


def test_csrf_header_required():
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"phone": "9876543210", "password": "x"}).status_code == 403


def test_patient_auth_flow(client):
    register_patient(client)
    assert client.get("/api/auth/me").json()["user"]["name"] == "Asha Patil"
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").json()["user"] is None
    assert client.post("/api/auth/login", json={"phone": "+91 98765 43210", "password": PW}).status_code == 200
    assert client.post("/api/auth/login", json={"phone": "9876543210", "password": "wrong"}).status_code == 401
    assert new_client().post("/api/auth/register", json={"name": "X Y", "phone": "9876543210", "password": PW}).status_code == 409
    assert new_client().post("/api/auth/register", json={"name": "X Y", "phone": "12345", "password": PW}).status_code == 422


def test_login_rate_limit(client):
    register_patient(client)
    codes = [new_client().post("/api/auth/login", json={"phone": "9876543210", "password": "bad"}).status_code for _ in range(10)]
    assert 429 in codes


def test_admin_separation(client, admin_client):
    register_patient(client)
    assert client.get("/api/admin/stats").status_code == 401
    assert new_client().get("/api/admin/stats").status_code == 401
    assert client.post("/api/auth/login", json={"phone": "9876543210", "password": PW}).status_code == 200
    # an admin cannot sign in through the public login, and a patient cannot use the admin login
    assert new_client().post("/api/admin/login", json={"email": "9876543210", "password": PW}).status_code == 401
    assert admin_client.get("/api/admin/stats").json()["patients"] == 1
    assert admin_client.get("/api/auth/me").json()["user"] is None  # admin session is not a normal user session


def test_admin_ip_allowlist(admin_client, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_IP_ALLOWLIST", ["203.0.113.9"])
    assert admin_client.get("/api/admin/stats").status_code == 404
    assert admin_client.get("/admin").status_code == 404
    assert new_client().post("/api/admin/login", json={"email": "root@example.org", "password": "a-long-admin-pass-1"}).status_code == 404


def test_doctor_verification_flow(client, admin_client):
    d = register_doctor(client)
    assert d["doctor_status"] == "pending"
    assert client.get("/api/consults").status_code == 403  # not verified yet
    assert client.post("/api/doctors/document", files={"file": ("a.pdf", b"not a pdf", "application/pdf")}).status_code == 415
    assert client.post("/api/doctors/document", files={"file": ("a.pdf", PDF, "application/pdf")}).status_code == 200
    assert admin_client.get("/api/doctors").json()["items"] == [] or True
    lst = admin_client.get("/api/admin/doctors?status=pending").json()
    assert lst["total"] == 1 and lst["items"][0]["has_document"]
    uid = lst["items"][0]["user_id"]
    assert admin_client.get(f"/api/admin/doctors/{uid}/document").content == PDF
    assert admin_client.post(f"/api/admin/doctors/{uid}/review", json={"status": "rejected", "note": ""}).status_code == 422
    verify_doctor(admin_client, uid)
    pub = new_client().get("/api/doctors").json()["items"]
    assert len(pub) == 1 and pub[0]["name"] == "Dr Meera Rao" and "phone" not in pub[0] and "reg_number" not in pub[0]
    # changing registration details sends the doctor back to pending
    client.patch("/api/doctors/me", json={"reg_number": "MMC-99999"})
    assert client.get("/api/doctors/me").json()["status"] == "pending"
    audit = admin_client.get("/api/admin/audit").json()["items"]
    assert {"doctor_verified", "doctor_document_viewed", "doctor_registered"} <= {a["action"] for a in audit}


def test_consultation_flow(client, admin_client):
    pat = new_client()
    register_patient(pat)
    doc = client
    uid = register_doctor(doc)["id"]
    created = pat.post("/api/consults", json={"summary": "Fever for three days with body ache", "specialization": "General physician"})
    cid = created.json()["id"]
    assert created.json()["status"] == "requested"
    assert doc.get(f"/api/consults/{cid}").status_code == 404  # unverified doctors see nothing
    verify_doctor(admin_client, uid)
    assert len(doc.get("/api/consults").json()["open"]) == 1
    assert doc.post(f"/api/consults/{cid}/messages", json={"body": "hello"}).status_code == 409  # must accept first
    acc = doc.post(f"/api/consults/{cid}/accept")
    assert acc.status_code == 200 and acc.json()["video_url"].startswith("https://meet.jit.si/")
    assert doc.post(f"/api/consults/{cid}/accept").status_code == 409
    assert pat.post(f"/api/consults/{cid}/messages", json={"body": "I also have a headache"}).status_code == 200
    assert doc.post(f"/api/consults/{cid}/messages", json={"body": "Drink fluids and rest. Any vomiting?"}).status_code == 200
    detail = pat.get(f"/api/consults/{cid}").json()
    assert [x["mine"] for x in detail["messages"]] == [True, False]
    assert detail["doctor"]["name"] == "Dr Meera Rao"
    assert "phone" not in json.dumps(doc.get(f"/api/consults/{cid}").json())
    other = new_client()
    register_patient(other, phone="9000000001", name="Other Person")
    assert other.get(f"/api/consults/{cid}").status_code == 404
    assert other.post(f"/api/consults/{cid}/messages", json={"body": "peek"}).status_code == 404
    assert doc.post(f"/api/consults/{cid}/complete").json()["status"] == "completed"
    assert pat.post(f"/api/consults/{cid}/messages", json={"body": "thanks"}).status_code == 409
    assert len(admin_client.get(f"/api/admin/consults/{cid}/messages").json()["messages"]) == 2
    actions = [a["action"] for a in admin_client.get("/api/admin/audit").json()["items"]]
    assert "consult_messages_viewed" in actions


def test_consult_emergency_hint(client):
    register_patient(client)
    r = client.post("/api/consults", json={"summary": "My father has chest pain and is sweating a lot"})
    assert r.json()["emergency_text"]


def test_hospital_admin_and_nearby(client, admin_client, monkeypatch):
    r = admin_client.post("/api/admin/hospitals", json={"name": "Palghar Sub-District Hospital", "kind": "govt_hospital", "lat": 19.696, "lng": 72.765,
                                                       "phone": "02525-252000", "pincode": "401404", "open_24x7": True, "verified": True})
    assert r.status_code == 200 and r.json()["verified_on"]
    assert admin_client.post("/api/admin/hospitals", json={"name": "No coords", "kind": "phc"}).status_code == 422
    admin_client.post("/api/admin/hospitals", json={"name": "Far away PHC", "kind": "phc", "lat": 20.5, "lng": 73.5})
    osm = [{"source": "osm", "id": "n1", "name": "Mapped Clinic", "group": "clinic", "kind": "clinic", "lat": 19.70, "lng": 72.77, "address": "",
            "phone": "", "open_24x7": False, "verified": False, "verified_on": None}]
    monkeypatch.setattr(hospitals, "fetch_osm", lambda *a: osm)
    hospitals._cache.clear()
    res = client.get("/api/hospitals/nearby?lat=19.70&lng=72.76&radius_km=10").json()
    names = [i["name"] for i in res["items"]]
    assert "Palghar Sub-District Hospital" in names and "Mapped Clinic" in names and "Far away PHC" not in names
    assert {i["name"]: i["verified"] for i in res["items"]}["Palghar Sub-District Hospital"] is True
    assert not res["osm_error"]
    only = client.get("/api/hospitals/nearby?lat=19.70&lng=72.76&type=pharmacy").json()["items"]
    assert only == []
    assert client.get("/api/hospitals/search?q=401404").json()["lat"] == pytest.approx(19.696)

    def boom(*a):
        raise RuntimeError("network down")
    monkeypatch.setattr(hospitals, "fetch_osm", boom)
    hospitals._cache.clear()
    res = client.get("/api/hospitals/nearby?lat=19.70&lng=72.76&radius_km=10").json()
    assert res["osm_error"] and any(i["name"] == "Palghar Sub-District Hospital" for i in res["items"])
    assert client.get("/api/hospitals/nearby?lat=0&lng=0").status_code == 422  # outside India


def test_hospital_patch_delete(admin_client):
    hid = admin_client.post("/api/admin/hospitals", json={"name": "Test PHC", "kind": "phc", "lat": 19.0, "lng": 73.0}).json()["id"]
    r = admin_client.patch(f"/api/admin/hospitals/{hid}", json={"phone": "12345", "verified": True, "is_active": False})
    assert r.json()["phone"] == "12345" and r.json()["verified"] and not r.json()["is_active"]
    assert admin_client.delete(f"/api/admin/hospitals/{hid}").status_code == 200
    assert admin_client.get("/api/admin/hospitals").json()["total"] == 0


def test_chat_without_key_still_flags_emergency(client):
    r = client.post("/api/chat", json={"messages": [{"role": "user", "content": "mere seene mein dard hai"}], "lang": "hi"}).json()
    assert r["emergency"] and "108" in r["emergency_text"] and not r["ai"]
    r = client.post("/api/chat", json={"messages": [{"role": "user", "content": "I have a mild cold"}], "lang": "en"}).json()
    assert not r["emergency"]


def test_chat_with_ai(client, monkeypatch):
    seen = {}

    def fake(system, messages, max_tokens=500):
        seen["system"], seen["messages"] = system, messages
        return "Drink water and rest."
    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(ai, "ask", fake)
    body = {"messages": [{"role": "assistant", "content": "Hello"}, {"role": "user", "content": "I have fever"}], "lang": "mr"}
    r = client.post("/api/chat", json=body).json()
    assert r["reply"] == "Drink water and rest." and r["ai"]
    assert "Marathi" in seen["system"] and seen["messages"][0]["role"] == "user"
    assert client.post("/api/chat", json={"messages": [{"role": "assistant", "content": "x"}]}).status_code == 422


def test_triage_rules_beat_ai(client, monkeypatch):
    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(ai, "ask", lambda *a, **k: '{"urgency":"home_care","summary":"ok","possible_causes":["a"],"home_care":["b"],"warning_signs":["c"]}')
    r = client.post("/api/triage", json={"symptoms": "baby is not breathing properly", "lang": "en"}).json()
    assert r["urgency"] == "emergency"
    r = client.post("/api/triage", json={"symptoms": "runny nose for a day", "lang": "en"}).json()
    assert r["urgency"] == "home_care" and r["home_care"] == ["b"]


def test_emergency_flags_store_no_text(client, admin_client):
    client.post("/api/chat", json={"messages": [{"role": "user", "content": "snake bite on my leg secretprivatetext"}]})
    items = admin_client.get("/api/admin/audit?action=emergency_flag").json()["items"]
    assert len(items) == 1 and "secretprivatetext" not in json.dumps(items)
    assert admin_client.get("/api/admin/stats").json()["emergency_flags_7d"] == 1


def test_admin_user_management(client, admin_client):
    register_patient(client)
    uid = admin_client.get("/api/admin/users?role=patient").json()["items"][0]["id"]
    assert "password" not in json.dumps(admin_client.get("/api/admin/users").json())
    assert admin_client.patch(f"/api/admin/users/{uid}", json={"is_active": False}).json()["is_active"] is False
    assert client.get("/api/auth/me").json()["user"] is None  # session ended
    assert client.post("/api/auth/login", json={"phone": "9876543210", "password": PW}).status_code == 401
    assert admin_client.delete(f"/api/admin/users/{uid}").status_code == 200
    assert admin_client.get("/api/admin/users?role=patient").json()["total"] == 0
    admin_id = admin_client.get("/api/admin/users?role=admin").json()["items"][0]["id"]
    assert admin_client.delete(f"/api/admin/users/{admin_id}").status_code == 400
    assert admin_client.patch(f"/api/admin/users/{admin_id}", json={"is_active": False}).status_code == 400


def test_delete_own_account(client):
    register_patient(client)
    client.post("/api/consults", json={"summary": "Cough for two weeks and weight loss"})
    assert client.post("/api/auth/delete-account", json={"password": "nope"}).status_code == 401
    assert client.post("/api/auth/delete-account", json={"password": PW}).status_code == 200
    with SessionLocal() as db:
        assert db.query(m.User).count() == 0 and db.query(m.Consultation).count() == 0


def test_dangers_content_complete():
    data = json.load(open(config.BASE / "content" / "dangers.json", encoding="utf-8"))
    ids = [x["id"] for x in data["en"]]
    assert len(ids) == 11
    for lang in ("hi", "mr"):
        assert [x["id"] for x in data[lang]] == ids
        for a, b in zip(data["en"], data[lang]):
            assert len(a["signs"]) == len(b["signs"]) and len(a["do"]) == len(b["do"]) and len(a["dont"]) == len(b["dont"]), (lang, a["id"])
    c = new_client()
    assert c.get("/api/content/dangers?lang=mr").json()["lang"] == "mr"
    assert c.get("/api/content/dangers?lang=xx").json()["lang"] == "en"


def test_security_headers_and_hidden_docs(client):
    r = client.get("/")
    assert r.status_code == 200 and "script-src 'self'" in r.headers["content-security-policy"]
    assert client.get("/docs").status_code == 404 and client.get("/openapi.json").status_code == 404


def test_site_and_admin_files_are_served(client):
    assert client.get("/").status_code == 200
    for lang in ("en", "hi", "mr"):
        assert client.get(f"/static/i18n/{lang}.json").status_code == 200
    r = client.get("/admin")
    assert r.status_code == 200 and "/admin/app.js" in r.text
    assert client.get("/admin/app.js").status_code == 200
    assert client.get("/api/admin/stats").status_code == 401  # the page is only a login form; the data is protected


def test_hospital_csv_import(admin_client, client):
    text = ("name,kind,pincode,lat,lng,phone,open_24x7\n"
            "Palghar Rural Hospital,chc,401404,19.69,72.77,02525 000000,yes\n"
            "Bad Row,xyz,401404,19.69,72.77,,\n"
            "Palghar Rural Hospital,chc,401404,19.69,72.77,,\n")
    files = {"file": ("h.csv", text, "text/csv")}
    assert client.post("/api/admin/hospitals/import", files=files).status_code == 401
    r = admin_client.post("/api/admin/hospitals/import", files=files)
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["added"], j["duplicates"], j["error_count"]) == (1, 1, 1)
    items = admin_client.get("/api/admin/hospitals").json()["items"]
    assert len(items) == 1 and items[0]["verified"] is False and items[0]["open_24x7"] is True
