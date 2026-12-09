"""Wallet-to-wallet transfers. Daily limit: up to RM5,000.00 sent per day, inclusive."""
from decimal import Decimal

import pytest


def test_transfer_moves_exact_amount_between_wallets(alice, bob):
    r = alice.transfer(bob, "250.40", note="Lunch")
    assert r.status_code == 201
    assert alice.balance() == Decimal("749.60")
    assert bob.balance() == Decimal("250.40")


def test_transfer_shows_in_both_histories_with_same_reference(alice, bob):
    ref = alice.transfer(bob, "10.00").json()["reference"]
    sent = alice.get("/transactions").json()[0]
    received = bob.get("/transactions").json()[0]
    assert (sent["category"], sent["direction"], sent["reference"]) == ("TRANSFER_OUT", "DEBIT", ref)
    assert (received["category"], received["direction"], received["reference"]) == ("TRANSFER_IN", "CREDIT", ref)


def test_can_transfer_entire_balance(alice, bob):
    assert alice.transfer(bob, "1000.00").status_code == 201
    assert alice.balance() == Decimal("0.00")


def test_insufficient_balance_moves_no_money(alice, bob):
    r = alice.transfer(bob, "1000.01")
    assert r.status_code == 422
    assert r.json()["error"] == "INSUFFICIENT_BALANCE"
    assert alice.balance() == Decimal("1000.00")
    assert bob.balance() == Decimal("0.00")


def test_cannot_transfer_to_self(alice):
    r = alice.post("/transfers", {"to_email": alice.email, "amount": "10.00"})
    assert r.status_code == 422
    assert r.json()["error"] == "SELF_TRANSFER"


def test_unknown_recipient(alice):
    r = alice.post("/transfers", {"to_email": "ghost@example.com", "amount": "10.00"})
    assert r.status_code == 404
    assert alice.balance() == Decimal("1000.00")


@pytest.mark.parametrize("amount", ["0", "-1.00", "0.001", "ten"])
def test_invalid_transfer_amounts(alice, bob, amount):
    r = alice.post("/transfers", {"to_email": bob.email, "amount": amount})
    assert r.status_code == 422
    assert alice.balance() == Decimal("1000.00")


def test_smallest_transfer_is_one_sen(alice, bob):
    assert alice.transfer(bob, "0.01").status_code == 201
    assert bob.balance() == Decimal("0.01")


def test_transfer_over_daily_limit_is_rejected(make_account, bob):
    sender = make_account(funded=6000)
    assert sender.transfer(bob, "4000.00").status_code == 201
    r = sender.transfer(bob, "1000.01")     # would make RM5,000.01 today
    assert r.status_code == 422
    assert r.json()["error"] == "DAILY_LIMIT_EXCEEDED"


@pytest.mark.xfail(strict=True, reason="BUG-004: limit check uses >= so a total of exactly RM5,000.00 is rejected")
def test_transfer_reaching_exactly_the_daily_limit_is_allowed(make_account, bob):
    sender = make_account(funded=6000)
    assert sender.transfer(bob, "4000.00").status_code == 201
    assert sender.transfer(bob, "1000.00").status_code == 201   # total today = RM5,000.00, allowed


def test_recipient_wallet_limit_is_enforced(make_account, alice):
    full = make_account(funded=19995)
    r = alice.transfer(full, "10.00")
    assert r.status_code == 422
    assert r.json()["error"] == "RECIPIENT_LIMIT_EXCEEDED"
    assert alice.balance() == Decimal("1000.00")
