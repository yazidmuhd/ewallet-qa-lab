import uuid
from datetime import datetime, timedelta, timezone
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import (FX_RATES, QUOTE_TTL_MINUTES, REMITTANCE_FEE_RATE, REMITTANCE_MAX_AMOUNT,
                        REMITTANCE_MIN_AMOUNT, REMITTANCE_MIN_FEE)
from app.db import get_db
from app.models import RemittanceQuote, Transaction, User, Wallet
from app.schemas import QuoteIn, QuoteOut, RemitIn, TxnResult
from app.security import current_user

router = APIRouter(prefix="/remittance", tags=["remittance"])
CENT = Decimal("0.01")


def remittance_fee(amount: Decimal) -> Decimal:
    """Fee = 1.5% of the amount sent, minimum RM5.00, rounded to the nearest sen (half up)."""
    # PLANTED BUG-001 (rounding): the fee is truncated (ROUND_DOWN) instead of rounded half up,
    # so amounts like RM1,001.00 are charged RM15.01 instead of RM15.02.
    fee = (amount * REMITTANCE_FEE_RATE).quantize(CENT, rounding=ROUND_DOWN)
    return max(fee, REMITTANCE_MIN_FEE)


def to_out(q: RemittanceQuote) -> QuoteOut:
    return QuoteOut(quote_id=q.id, amount_myr=q.amount, fee=q.fee, total_debit=q.amount + q.fee, rate=q.rate,
                    receive_amount=q.receive_amount, receive_currency=q.receive_currency, expires_at=q.expires_at)


@router.post("/quote", response_model=QuoteOut, status_code=201)
def quote(body: QuoteIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    country = body.country.upper()
    if country not in FX_RATES:
        raise HTTPException(422, {"error": "UNSUPPORTED_COUNTRY",
                                  "message": f"Supported countries: {', '.join(sorted(FX_RATES))}"})
    if not (REMITTANCE_MIN_AMOUNT <= body.amount_myr <= REMITTANCE_MAX_AMOUNT):
        raise HTTPException(422, {"error": "AMOUNT_OUT_OF_RANGE",
                                  "message": f"Remittance must be between RM{REMITTANCE_MIN_AMOUNT} and RM{REMITTANCE_MAX_AMOUNT}"})
    currency, rate = FX_RATES[country]
    q = RemittanceQuote(
        id=str(uuid.uuid4()), user_id=user.id, country=country, amount=body.amount_myr,
        fee=remittance_fee(body.amount_myr), rate=rate,
        receive_amount=(body.amount_myr * rate).quantize(CENT, rounding=ROUND_HALF_UP),
        receive_currency=currency,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=QUOTE_TTL_MINUTES),
    )
    db.add(q)
    db.commit()
    return to_out(q)


@router.post("", response_model=TxnResult, status_code=201)
def send(body: RemitIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = db.scalar(select(RemittanceQuote).where(RemittanceQuote.id == body.quote_id).with_for_update())
    if q is None or q.user_id != user.id:
        raise HTTPException(404, {"error": "QUOTE_NOT_FOUND", "message": "Quote not found"})
    if q.used:
        raise HTTPException(409, {"error": "QUOTE_ALREADY_USED", "message": "This quote has already been used"})
    expires_at = q.expires_at if q.expires_at.tzinfo else q.expires_at.replace(tzinfo=timezone.utc)
    if expires_at < datetime.now(timezone.utc):
        raise HTTPException(410, {"error": "QUOTE_EXPIRED", "message": "This quote has expired, request a new one"})

    wallet = db.scalar(select(Wallet).where(Wallet.user_id == user.id).with_for_update())
    total = q.amount + q.fee
    if wallet.balance < total:
        raise HTTPException(422, {"error": "INSUFFICIENT_BALANCE", "message": "Not enough balance for amount plus fee"})

    reference = f"REM-{uuid.uuid4().hex[:12].upper()}"
    wallet.balance = wallet.balance - total
    q.used = True
    db.add_all([
        Transaction(wallet_id=wallet.id, direction="DEBIT", category="REMITTANCE", amount=q.amount,
                    reference=reference, description=f"To {body.beneficiary_name} ({q.country}) {q.receive_amount} {q.receive_currency}"),
        Transaction(wallet_id=wallet.id, direction="DEBIT", category="FEE", amount=q.fee,
                    reference=reference, description="Remittance fee"),
    ])
    db.commit()
    return TxnResult(reference=reference, balance=wallet.balance)
