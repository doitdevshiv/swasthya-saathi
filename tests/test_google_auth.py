from unittest.mock import patch
import pytest
from app import models as m, security as sec
from app.db import SessionLocal
from tests.conftest import new_client


def mock_valid_google_token(sub="google_12345", email="patient@example.com", name="Test User", verified=True, iss="accounts.google.com"):
    return {
        "sub": sub,
        "email": email,
        "name": name,
        "email_verified": verified,
        "iss": iss,
        "aud": "mock-client-id"
    }


def test_google_auth_new_user(client):
    """New Google users must be registered strictly as patients with secure random credentials."""
    token_payload = mock_valid_google_token(sub="google_sub_new_001", email="newuser@example.com", name="New Google User")
    with patch("google.oauth2.id_token.verify_oauth2_token", return_value=token_payload):
        res = client.post("/api/auth/google", json={"credential": "mock_google_jwt_token_123"})
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["ok"] is True
        assert data["user"]["role"] == "patient"
        assert data["user"]["name"] == "New Google User"
        assert data["is_new_user"] is True
        assert data["needs_profile_completion"] is True
        assert "ss_session" in res.cookies

    # Verify database state
    with SessionLocal() as db:
        user = db.query(m.User).filter_by(email="newuser@example.com").first()
        assert user is not None
        assert user.role == "patient"
        # Standard empty password should never match
        assert not sec.verify_password("", user.password_hash)
        assert not sec.verify_password("password", user.password_hash)

        link = db.query(m.UserOAuthLink).filter_by(provider_user_id="google_sub_new_001").first()
        assert link is not None
        assert link.user_id == user.id
        assert link.email == "newuser@example.com"


def test_google_auth_existing_user_requires_password_link(client):
    """Existing accounts must NOT be automatically linked. Require password verification."""
    with SessionLocal() as db:
        user = m.User(
            role="patient",
            name="Existing Citizen",
            phone="9876543210",
            email="citizen@example.com",
            password_hash=sec.hash_password("MySecurePass123!"),
            language="en"
        )
        db.add(user)
        db.commit()

    token_payload = mock_valid_google_token(sub="google_sub_existing_002", email="citizen@example.com", name="Existing Citizen")
    with patch("google.oauth2.id_token.verify_oauth2_token", return_value=token_payload):
        # 1. Attempt login with Google
        res = client.post("/api/auth/google", json={"credential": "mock_google_jwt_token_123"})
        assert res.status_code == 200
        data = res.json()
        assert data.get("account_linking_required") is True
        assert data.get("email") == "citizen@example.com"
        # Must not establish session yet!
        assert "ss_session" not in res.cookies

        # 2. Attempt link with incorrect password
        bad_link_res = client.post("/api/auth/google/link", json={
            "credential": "mock_google_jwt_token_123",
            "password": "WrongPassword999!"
        })
        assert bad_link_res.status_code == 401
        assert "ss_session" not in bad_link_res.cookies

        # 3. Attempt link with correct password
        good_link_res = client.post("/api/auth/google/link", json={
            "credential": "mock_google_jwt_token_123",
            "password": "MySecurePass123!"
        })
        assert good_link_res.status_code == 200
        assert good_link_res.json()["ok"] is True
        assert "ss_session" in good_link_res.cookies

        # 4. Next time, Google Sign-In logs in directly without prompting for linking
        subsequent_res = client.post("/api/auth/google", json={"credential": "mock_google_jwt_token_123"})
        assert subsequent_res.status_code == 200
        assert subsequent_res.json()["ok"] is True
        assert subsequent_res.json().get("account_linking_required") is not True


def test_google_auth_token_validation_failures(client):
    """Ensure invalid, expired, unverified, or bad issuer tokens are rejected."""
    # Invalid token signature / expired
    with patch("google.oauth2.id_token.verify_oauth2_token", side_effect=ValueError("Token expired")):
        res = client.post("/api/auth/google", json={"credential": "invalid_expired_token_12345"})
        assert res.status_code == 401

    # Unverified email
    unverified = mock_valid_google_token(verified=False)
    with patch("google.oauth2.id_token.verify_oauth2_token", return_value=unverified):
        res = client.post("/api/auth/google", json={"credential": "unverified_email_token_12345"})
        assert res.status_code == 400
        assert "verified email" in res.json()["detail"].lower()

    # Invalid issuer
    bad_iss = mock_valid_google_token(iss="https://fake-google.evil.com")
    with patch("google.oauth2.id_token.verify_oauth2_token", return_value=bad_iss):
        res = client.post("/api/auth/google", json={"credential": "bad_issuer_token_12345"})
        assert res.status_code == 401
        assert "issuer" in res.json()["detail"].lower()


def test_google_auth_inactive_account(client):
    """Inactive accounts cannot authenticate via Google."""
    with SessionLocal() as db:
        user = m.User(
            role="patient",
            name="Deactivated",
            email="inactive@example.com",
            is_active=False,
            password_hash=sec.hash_password("Pass12345!")
        )
        db.add(user)
        db.commit()

    token_payload = mock_valid_google_token(sub="sub_inactive", email="inactive@example.com")
    with patch("google.oauth2.id_token.verify_oauth2_token", return_value=token_payload):
        res = client.post("/api/auth/google", json={"credential": "mock_token"})
        assert res.status_code == 403


def test_admin_privilege_isolation(client):
    """Google Sign-In must never grant admin session (ss_admin_session) or bypass admin login."""
    with SessionLocal() as db:
        admin = m.User(
            role="admin",
            name="Executive Admin",
            email="exec_admin@example.com",
            password_hash=sec.hash_password("AdminPassWord123!"),
            is_active=True
        )
        db.add(admin)
        db.commit()

    token_payload = mock_valid_google_token(sub="google_sub_admin_003", email="exec_admin@example.com", name="Executive Admin")
    with patch("google.oauth2.id_token.verify_oauth2_token", return_value=token_payload):
        # Linking admin account
        link_res = client.post("/api/auth/google/link", json={
            "credential": "mock_admin_token",
            "password": "AdminPassWord123!"
        })
        assert link_res.status_code == 200
        # Cookie set must be ss_session (citizen/portal), NEVER ss_admin_session
        assert "ss_session" in link_res.cookies
        assert "ss_admin_session" not in link_res.cookies

        # Verify admin console endpoints reject this session
        admin_res = client.get("/api/admin/stats")
        assert admin_res.status_code in (401, 403)


def test_doctor_privilege_isolation(client):
    """Google Sign-In must never automatically grant doctor privileges."""
    token_payload = mock_valid_google_token(sub="google_sub_doc_attempt", email="pretend_doc@example.com", name="Fake Doc")
    with patch("google.oauth2.id_token.verify_oauth2_token", return_value=token_payload):
        res = client.post("/api/auth/google", json={"credential": "mock_token"})
        assert res.status_code == 200
        assert res.json()["user"]["role"] == "patient"

        # Attempt to access doctor area
        doc_res = client.get("/api/doctors/me")
        assert doc_res.status_code in (401, 403)


def test_google_session_logout(client):
    """Session created via Google can be verified and invalidated cleanly."""
    token_payload = mock_valid_google_token(sub="google_sub_session_test", email="session_test@example.com", name="Session User")
    with patch("google.oauth2.id_token.verify_oauth2_token", return_value=token_payload):
        login_res = client.post("/api/auth/google", json={"credential": "token_session"})
        assert login_res.status_code == 200

        # Check authenticated session
        me_res = client.get("/api/auth/me")
        assert me_res.status_code == 200
        assert me_res.json()["user"]["email"] == "session_test@example.com"

        # Logout
        logout_res = client.post("/api/auth/logout")
        assert logout_res.status_code == 200

        # Check session invalidated
        after_res = client.get("/api/auth/me")
        assert after_res.status_code == 200
        assert after_res.json()["user"] is None
