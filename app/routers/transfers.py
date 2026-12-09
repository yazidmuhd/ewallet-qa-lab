import uuid
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import DAILY_TRANSFER_LIMIT, WALLET_MAX_BALANCE
from app.db import get_db
from app.models import Transaction, User, Wallet
from app.schemas import TransferIn, TxnResult
from app.security import current_user

router = APIRouter(prefix="/transfers", tags=["transfers"])

MYT = timezone(timedelta(hours=8))


def start_of_today_myt() -> datetime:
    """Daily limits reset at midnight Malaysia time."""
    return datetime.combine(datetime.now(MYT).date(), time.min, tzinfo=MYT)


def sent_today(db: Session, wallet_id: int) -> Decimal:
    total = db.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.wallet_id == wallet_id,
            Transaction.category == "TRANSFER_OUT",
            Transaction.status == "SUCCESS",
            Transaction.created_at >= start_of_today_myt(),
        )
    )
    return Decimal(total)


@router.post("", response_model=TxnResult, status_code=201)
def transfer(body: TransferIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    recipient = db.scalar(select(User).where(User.email == body.to_email.lower()))
    if recipient is None:
        raise HTTPException(404, {"error": "RECIPIENT_NOT_FOUND", "message": "No wallet is registered to that email"})
    if recipient.id == user.id:
        raise HTTPException(422, {"error": "SELF_TRANSFER", "message": "You cannot transfer to your own wallet"})

    # Lock both wallets in a fixed order (lowest id first) to avoid deadlocks under load.
    ids = sorted([user.wallet.id, recipient.wallet.id])
    locked = {w.id: w for w in db.scalars(select(Wallet).where(Wallet.id.in_(ids)).order_by(Wallet.id).with_for_update())}
    sender, receiver = locked[user.wallet.id], locked[recipient.wallet.id]

    if sender.balance < body.amount:
        raise HTTPException(422, {"error": "INSUFFICIENT_BALANCE", "message": "Not enough balance for this transfer"})

    # PLANTED BUG-004 (off-by-one on the daily limit): the rule says a user may send UP TO
    # RM5,000.00 per day, inclusive. Using >= rejects a transfer that brings the total to
    # exactly RM5,000.00. Expected: reject only when the new total is > DAILY_TRANSFER_LIMIT.
    if sent_today(db, sender.id) + body.amount >= DAILY_TRANSFER_LIMIT:
        raise HTTPException(422, {"error": "DAILY_LIMIT_EXCEEDED",
                                  "message": f"Daily transfer limit is RM{DAILY_TRANSFER_LIMIT}"})

    if receiver.balance + body.amount > WALLET_MAX_BALANCE:
        raise HTTPException(422, {"error": "RECIPIENT_LIMIT_EXCEEDED",
                                  "message": "The recipient's wallet cannot accept this amount"})

    reference = f"TRF-{uuid.uuid4().hex[:12].upper()}"
    sender.balance = sender.balance - body.amount
    receiver.balance = receiver.balance + body.amount
    note = body.note.strip()
    db.add_all([
        Transaction(wallet_id=sender.id, direction="DEBIT", category="TRANSFER_OUT", amount=body.amount,
                    reference=reference, description=note or f"Transfer to {recipient.name}"),
        Transaction(wallet_id=receiver.id, direction="CREDIT", category="TRANSFER_IN", amount=body.amount,
                    reference=reference, description=note or f"Transfer from {user.name}"),
    ])
    db.commit()
    return TxnResult(reference=reference, balance=sender.balance)
