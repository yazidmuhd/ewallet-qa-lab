"""Wallet balance and top-up rules: RM10.00 to RM5,000.00 per top-up, max balance RM20,000.00."""
import uuid
from decimal import Decimal

import pytest


@pytest.mark.parametrize("method", ["FPX", "CARD", "DUITNOW"])
def test_top_up_credits_exact_amount(make_account, method):
    acct = make_account()
    r = acct.top_up("150.75", method)
    assert r.status_code == 201
    assert r.json()["balance"] == "150.75"
    assert acct.balance() == Decimal("150.75")


@pytest.mark.parametrize("amount, expected", [
    ("9.99", 422),      # just below minimum
    ("10.00", 201),     # minimum
    ("10.01", 201),
    ("4999.99", 201),
    ("5000.00", 201),   # maximum
    ("5000.01", 422),   # just above maximum
])
def test_top_up_amount_boundaries(make_account, amount, expected):
    assert make_account().top_up(amount).status_code == expected


@pytest.mark.parametrize("amount", ["0", "-50.00", "10.005", "abc", None])
def test_top_up_rejects_invalid_amounts(make_account, amount):
    acct = make_account()
    r = acct.post("/wallets/topup", {"amount": amount, "method": "FPX"}, headers={"Idempotency-Key": uuid.uuid4().hex})
    assert r.status_code == 422
    assert acct.balance() == Decimal("0.00")


def test_top_up_rejects_unknown_method(make_account):
    assert make_account().top_up("50.00", method="CRYPTO").status_code == 422


def test_top_up_requires_idempotency_key(make_account):
    acct = make_account()
    r = acct.post("/wallets/topup", {"amount": "50.00", "method": "FPX"})
    assert r.status_code == 422
    assert "Idempotency-Key" in [f["field"] for f in r.json()["fields"]]


def test_balance_cannot_exceed_wallet_limit(make_account):
    acct = make_account(funded=20000)
    r = acct.top_up("10.00")
    assert r.status_code == 422
    assert r.json()["error"] == "BALANCE_LIMIT_EXCEEDED"
    assert acct.balance() == Decimal("20000.00")


@pytest.mark.xfail(strict=True, reason="BUG-002: retried top-up with the same Idempotency-Key credits twice")
def test_retried_top_up_with_same_key_credits_only_once(make_account):
    acct = make_account()
    key = uuid.uuid4().hex
    first = acct.top_up("100.00", key=key)
    retry = acct.top_up("100.00", key=key)   # e.g. the app retries after a network timeout
    assert first.status_code == 201
    assert retry.status_code in (200, 201)
    assert retry.json()["reference"] == first.json()["reference"]
    assert acct.balance() == Decimal("100.00")


def test_user_can_read_own_wallet_by_id(alice):
    wallet_id = alice.wallet()["wallet_id"]
    assert alice.get(f"/wallets/{wallet_id}").status_code == 200


@pytest.mark.xfail(strict=True, reason="BUG-003: any user can read another user's wallet (broken access control)")
def test_user_cannot_read_another_users_wallet(alice, bob):
    bobs_wallet_id = bob.wallet()["wallet_id"]
    r = alice.get(f"/wallets/{bobs_wallet_id}")
    assert r.status_code == 404
    assert "balance" not in r.json()


def test_unknown_wallet_id_returns_404(alice):
    assert alice.get("/wallets/999999").status_code == 404
