import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["UPLOAD_DIR"] = f"{_tmp}/uploads"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["GEMINI_API_KEY"] = ""
os.environ["GROQ_API_KEY"] = ""
os.environ["OPENAI_API_KEY"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from fastapi.testclient import TestClient

from app import models as m, security as sec
from app.db import Base, SessionLocal, engine
from app.main import app


@pytest.fixture(autouse=True)
def fresh():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    sec.reset_limits()
    yield


def new_client():
    return TestClient(app, headers={"X-Requested-With": "fetch"})


@pytest.fixture
def client():
    return new_client()


@pytest.fixture
def admin_client():
    with SessionLocal() as db:
        db.add(m.User(role="admin", name="Root", email="root@example.org", password_hash=sec.hash_password("a-long-admin-pass-1")))
        db.commit()
    c = new_client()
    r = c.post("/api/admin/login", json={"email": "root@example.org", "password": "a-long-admin-pass-1"})
    assert r.status_code == 200, r.text
    return c
