"""Shared fixtures.

Tests run in-process against the FastAPI app, on whatever database TEST_DATABASE_URL
points to (PostgreSQL in CI and Docker; SQLite by default for a quick local run).
The schema is rebuilt once per test session.
"""
import os
import uuid
from dataclasses import dataclass
from decimal import Decimal

import pytest

os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", "sqlite:///./test_wallet.db")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402

PASSWORD = "Str0ng-Passw0rd"


@pytest.fixture(scope="session")
def client():
    from app import models  # noqa: F401

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def db():
    """Raw SQL access, used to verify what the API wrote to the database."""
    with engine.connect() as conn:
        yield conn


def sql(conn, query: str, **params):
    conn.rollback()  # always read the latest committed data
    return conn.execute(text(query), params)


@dataclass
class Account:
    client: TestClient
    email: str
    name: str
    user_id: int
    token: str

    @property
    def headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}

    def get(self, path, **kw):
        return self.client.get(path, headers=self.headers, **kw)

    def post(self, path, json=None, headers=None, **kw):
        return self.client.post(path, json=json, headers={**self.headers, **(headers or {})}, **kw)

    def wallet(self) -> dict:
        r = self.get("/wallets/me")
        assert r.status_code == 200, r.text
        return r.json()

    def balance(self) -> Decimal:
        return Decimal(self.wallet()["balance"])

    def top_up(self, amount, method="FPX", key=None):
        return self.post("/wallets/topup", {"amount": str(amount), "method": method},
                         headers={"Idempotency-Key": key or uuid.uuid4().hex})

    def transfer(self, to: "Account", amount, note=""):
        return self.post("/transfers", {"to_email": to.email, "amount": str(amount), "note": note})


@pytest.fixture
def make_account(client):
    def _make(name="Test User", funded=None) -> Account:
        email = f"{uuid.uuid4().hex[:10]}@example.com"
        r = client.post("/auth/register", json={"email": email, "name": name, "password": PASSWORD})
        assert r.status_code == 201, r.text
        token = client.post("/auth/login", json={"email": email, "password": PASSWORD}).json()["access_token"]
        acct = Account(client, email, name, r.json()["id"], token)
        if funded is not None:
            remaining = Decimal(str(funded))
            while remaining > 0:  # top-ups are capped at RM5,000 each
                step = min(remaining, Decimal("5000.00"))
                assert acct.top_up(step).status_code == 201
                remaining -= step
        return acct

    return _make


@pytest.fixture
def alice(make_account):
    return make_account("Alice Tan", funded=1000)


@pytest.fixture
def bob(make_account):
    return make_account("Bob Lim")
