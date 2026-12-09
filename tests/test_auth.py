"""Authentication: registration, login and token handling."""
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.config import JWT_ALGORITHM, JWT_SECRET
from tests.conftest import PASSWORD


def test_register_returns_user_without_password(client):
    r = client.post("/auth/register", json={"email": "new.user@example.com", "name": "New User", "password": PASSWORD})
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "new.user@example.com"
    assert "password" not in body and "password_hash" not in body


def test_register_creates_empty_wallet(make_account):
    wallet = make_account().wallet()
    assert wallet["balance"] == "0.00"
    assert wallet["currency"] == "MYR"


def test_duplicate_email_is_rejected_case_insensitively(make_account, client):
    acct = make_account()
    r = client.post("/auth/register", json={"email": acct.email.upper(), "name": "Copy", "password": PASSWORD})
    assert r.status_code == 409
    assert r.json()["error"] == "EMAIL_TAKEN"


@pytest.mark.parametrize("payload, field", [
    ({"email": "not-an-email", "name": "X", "password": PASSWORD}, "email"),
    ({"email": "short@example.com", "name": "X", "password": "1234567"}, "password"),   # 7 chars: below minimum
    ({"email": "blank@example.com", "name": "", "password": PASSWORD}, "name"),
    ({"email": "missing@example.com", "password": PASSWORD}, "name"),
])
def test_register_validation(client, payload, field):
    r = client.post("/auth/register", json=payload)
    assert r.status_code == 422
    assert field in [f["field"] for f in r.json()["fields"]]


def test_password_of_exactly_eight_characters_is_accepted(client):
    r = client.post("/auth/register", json={"email": "eight@example.com", "name": "Eight", "password": "12345678"})
    assert r.status_code == 201


def test_login_returns_bearer_token(make_account, client):
    acct = make_account()
    r = client.post("/auth/login", json={"email": acct.email, "password": PASSWORD})
    assert r.status_code == 200
    assert r.json()["token_type"] == "bearer"


@pytest.mark.parametrize("email_kind", ["wrong_password", "unknown_email"])
def test_login_failure_does_not_reveal_which_part_was_wrong(make_account, client, email_kind):
    acct = make_account()
    email = acct.email if email_kind == "wrong_password" else "nobody@example.com"
    r = client.post("/auth/login", json={"email": email, "password": "Wrong-Passw0rd"})
    assert r.status_code == 401
    assert r.json()["message"] == "Email or password is incorrect"


def test_protected_endpoint_without_token(client):
    assert client.get("/wallets/me").status_code == 401


def test_tampered_token_is_rejected(make_account, client):
    acct = make_account()
    tampered = acct.token[:-2] + ("aa" if not acct.token.endswith("aa") else "bb")
    assert client.get("/wallets/me", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401


def test_expired_token_is_rejected(make_account, client):
    acct = make_account()
    past = datetime.now(timezone.utc) - timedelta(hours=1)
    expired = jwt.encode({"sub": str(acct.user_id), "iat": past, "exp": past + timedelta(minutes=1)},
                         JWT_SECRET, algorithm=JWT_ALGORITHM)
    r = client.get("/wallets/me", headers={"Authorization": f"Bearer {expired}"})
    assert r.status_code == 401
    assert r.json()["message"] == "Token has expired"


def test_token_signed_with_another_secret_is_rejected(make_account, client):
    acct = make_account()
    forged = jwt.encode({"sub": str(acct.user_id)}, "attacker-secret-that-is-long-enough!!", algorithm="HS256")
    assert client.get("/wallets/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
