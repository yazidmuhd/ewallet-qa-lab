"""Database checks: what the API reports must match what is stored.

These run after a mix of money movements and query the database directly with SQL,
the way a QA engineer verifies a ledger in a real bank or e-wallet.
"""
from decimal import Decimal

import pytest

from tests.conftest import sql


@pytest.fixture
def activity(make_account):
    """A small day of activity: top-ups, transfers and a remittance."""
    a = make_account("Aina", funded=3000)
    b = make_account("Badrul", funded=500)
    c = make_account("Chong")
    a.transfer(b, "120.50")
    b.transfer(c, "75.25")
    a.transfer(c, "0.01")
    a.transfer(b, "99999.00")                                     # rejected: insufficient balance
    q = a.post("/remittance/quote", {"amount_myr": "1000.00", "country": "PH"}).json()
    a.post("/remittance", {"quote_id": q["quote_id"], "beneficiary_name": "Maria Santos", "account_number": "998877665"})
    return a, b, c


def test_every_balance_equals_its_ledger(activity, db):
    """Reconciliation: balance = credits - debits, for every wallet."""
    mismatches = sql(db, """
        SELECT w.id, w.balance,
               COALESCE(SUM(CASE WHEN t.direction = 'CREDIT' THEN t.amount ELSE -t.amount END), 0) AS ledger
        FROM wallets w
        LEFT JOIN transactions t ON t.wallet_id = w.id AND t.status = 'SUCCESS'
        GROUP BY w.id, w.balance
        HAVING w.balance <> COALESCE(SUM(CASE WHEN t.direction = 'CREDIT' THEN t.amount ELSE -t.amount END), 0)
    """).fetchall()
    assert mismatches == []


def test_no_wallet_is_negative(activity, db):
    assert sql(db, "SELECT COUNT(*) FROM wallets WHERE balance < 0").scalar() == 0


def test_every_transfer_has_matching_debit_and_credit(activity, db):
    unbalanced = sql(db, """
        SELECT reference
        FROM transactions
        WHERE category IN ('TRANSFER_OUT', 'TRANSFER_IN')
        GROUP BY reference
        HAVING COUNT(*) <> 2
            OR SUM(CASE WHEN category = 'TRANSFER_OUT' THEN amount ELSE 0 END)
            <> SUM(CASE WHEN category = 'TRANSFER_IN' THEN amount ELSE 0 END)
    """).fetchall()
    assert unbalanced == []


def test_rejected_transfer_left_no_ledger_rows(activity, db):
    a, _, _ = activity
    big = sql(db, "SELECT COUNT(*) FROM transactions WHERE amount = 99999.00").scalar()
    assert big == 0


def test_remittance_fee_is_recorded_separately(activity, db):
    a, _, _ = activity
    rows = sql(db, """
        SELECT t.category, t.amount
        FROM transactions t JOIN wallets w ON w.id = t.wallet_id JOIN users u ON u.id = w.user_id
        WHERE u.email = :email AND t.category IN ('REMITTANCE', 'FEE')
    """, email=a.email).fetchall()
    assert sorted((r[0], Decimal(r[1])) for r in rows) == [("FEE", Decimal("15.00")), ("REMITTANCE", Decimal("1000.00"))]


def test_api_balance_matches_database(activity, db):
    for acct in activity:
        stored = sql(db, """
            SELECT w.balance FROM wallets w JOIN users u ON u.id = w.user_id WHERE u.email = :email
        """, email=acct.email).scalar()
        assert Decimal(str(stored)).quantize(Decimal("0.01")) == acct.balance()


def test_passwords_are_not_stored_in_plain_text(activity, db):
    from tests.conftest import PASSWORD
    leaked = sql(db, "SELECT COUNT(*) FROM users WHERE password_hash = :p OR password_hash LIKE :like",
                 p=PASSWORD, like=f"%{PASSWORD}%").scalar()
    assert leaked == 0
