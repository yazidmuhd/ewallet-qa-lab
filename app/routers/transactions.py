from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Transaction, User
from app.schemas import TransactionOut
from app.security import current_user

router = APIRouter(prefix="/transactions", tags=["transactions"])


@router.get("", response_model=list[TransactionOut])
def history(limit: int = Query(20, ge=1, le=100), user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Transaction).where(Transaction.wallet_id == user.wallet.id)
        .order_by(Transaction.created_at.desc(), Transaction.id.desc()).limit(limit)
    )
    return [TransactionOut.model_validate(r, from_attributes=True) for r in rows]
