"""Remittance: quote then send. Fee = 1.5% of the amount, minimum RM5.00, rounded half up to the sen."""
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from tests.conftest import sql


def quote(acct, amount, country="BD"):
    return acct.post("/remittance/quote", {"amount_myr": str(amount), "country": country})


def send(acct, quote_id):
    return acct.post("/remittance", {"quote_id": quote_id, "beneficiary_name": "Rahim Uddin", "account_number": "1234567890"})


def test_quote_shows_fee_total_and_received_amount(alice):
    r = quote(alice, "500.00", "BD")
    assert r.status_code == 201
    q = r.json()
    assert q["fee"] == "7.50"                    # 1.5% of 500.00
    assert q["total_debit"] == "507.50"
    assert q["rate"] == "26.10"
    assert q["receive_amount"] == "13050.00"     # 500.00 x 26.10
    assert q["receive_currency"] == "BDT"


@pytest.mark.parametrize("amount, fee", [
    ("50.00", "5.00"),      # 0.75 -> minimum fee applies
    ("333.33", "5.00"),     # 4.99995 -> minimum fee applies
    ("333.34", "5.00"),     # 5.0001 -> rounds to 5.00
    ("1000.00", "15.00"),
])
def test_fee_minimum_and_simple_rounding(alice, amount, fee):
    assert quote(alice, amount).json()["fee"] == fee


@pytest.mark.xfail(strict=True, reason="BUG-001: fee is truncated instead of rounded half up (RM15.015 -> 15.01)")
@pytest.mark.parametrize("amount, fee", [
    ("1001.00", "15.02"),   # 15.015  -> 15.02
    ("2333.00", "35.00"),   # 34.995  -> 35.00
])
def test_fee_rounds_half_up_to_the_sen(alice, amount, fee):
    assert quote(alice, amount).json()["fee"] == fee


@pytest.mark.parametrize("amount, expected", [("49.99", 422), ("50.00", 201), ("5000.00", 201), ("5000.01", 422)])
def test_quote_amount_boundaries(alice, amount, expected):
    assert quote(alice, amount).status_code == expected


@pytest.mark.parametrize("country", ["US", "XX", "bd"])
def test_quote_country_handling(alice, country):
    r = quote(alice, "100.00", country)
    if country == "bd":
        assert r.status_code == 201            # lower case is accepted
    else:
        assert r.status_code == 422
        assert r.json()["error"] == "UNSUPPORTED_COUNTRY"


def test_send_debits_amount_plus_fee(alice):
    q = quote(alice, "500.00").json()
    r = send(alice, q["quote_id"])
    assert r.status_code == 201
    assert alice.balance() == Decimal("1000.00") - Decimal("507.50")
    categories = {t["category"]: t["amount"] for t in alice.get("/transactions?limit=2").json()}
    assert categories == {"REMITTANCE": "500.00", "FEE": "7.50"}


def test_quote_cannot_be_used_twice(alice):
    q = quote(alice, "100.00").json()
    assert send(alice, q["quote_id"]).status_code == 201
    r = send(alice, q["quote_id"])
    assert r.status_code == 409
    assert r.json()["error"] == "QUOTE_ALREADY_USED"


def test_expired_quote_is_rejected(alice, db):
    q = quote(alice, "100.00").json()
    sql(db, "UPDATE remittance_quotes SET expires_at = :past WHERE id = :id",
        past=datetime(2000, 1, 1, tzinfo=timezone.utc), id=q["quote_id"])
    db.commit()
    r = send(alice, q["quote_id"])
    assert r.status_code == 410
    assert r.json()["error"] == "QUOTE_EXPIRED"
    assert alice.balance() == Decimal("1000.00")


def test_cannot_use_someone_elses_quote(alice, make_account):
    q = quote(alice, "100.00").json()
    other = make_account(funded=500)
    assert send(other, q["quote_id"]).status_code == 404


def test_insufficient_balance_for_amount_plus_fee(make_account):
    acct = make_account(funded=100)
    q = quote(acct, "99.00").json()          # 99.00 + 5.00 fee = 104.00
    r = send(acct, q["quote_id"])
    assert r.status_code == 422
    assert acct.balance() == Decimal("100.00")


@pytest.mark.parametrize("field, value", [("account_number", "12AB45"), ("account_number", "123"), ("beneficiary_name", "")])
def test_beneficiary_validation(alice, field, value):
    q = quote(alice, "100.00").json()
    body = {"quote_id": q["quote_id"], "beneficiary_name": "Rahim Uddin", "account_number": "1234567890", field: value}
    assert alice.post("/remittance", body).status_code == 422
