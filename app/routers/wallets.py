import uuid

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import CURRENCY, TOPUP_MAX, TOPUP_MIN, WALLET_MAX_BALANCE
from app.db import get_db
from app.models import IdempotencyKey, Transaction, User, Wallet
from app.schemas import TopUpIn, TxnResult, WalletOut
from app.security import current_user

router = APIRouter(prefix="/wallets", tags=["wallets"])


def lock_wallet(db: Session, user_id: int) -> Wallet:
    """Load a wallet row with a row lock, so concurrent requests can't race on the balance."""
    return db.scalar(select(Wallet).where(Wallet.user_id == user_id).with_for_update())


def wallet_out(wallet: Wallet) -> WalletOut:
    return WalletOut(wallet_id=wallet.id, owner_name=wallet.user.name, balance=wallet.balance, currency=CURRENCY)


@router.get("/me", response_model=WalletOut)
def my_wallet(user: User = Depends(current_user)):
    return wallet_out(user.wallet)


@router.get("/{wallet_id}", response_model=WalletOut)
def wallet_by_id(wallet_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    wallet = db.get(Wallet, wallet_id)
    if wallet is None:
        raise HTTPException(404, {"error": "WALLET_NOT_FOUND", "message": "Wallet not found"})
    # PLANTED BUG-003 (broken access control): there is no check that the wallet
    # belongs to the logged-in user, so any user can read anyone's balance.
    # Expected: return 404 when wallet.user_id != user.id.
    return wallet_out(wallet)


@router.post("/topup", response_model=TxnResult, status_code=201)
def top_up(
    body: TopUpIn,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=100),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if not (TOPUP_MIN <= body.amount <= TOPUP_MAX):
        raise HTTPException(422, {"error": "AMOUNT_OUT_OF_RANGE",
                                  "message": f"Top-up must be between RM{TOPUP_MIN} and RM{TOPUP_MAX}"})

    # PLANTED BUG-002 (missing idempotency): the key is saved after the top-up but never
    # checked first, so a retried request with the same Idempotency-Key credits the wallet twice.
    # Expected: if (user, key) already exists, return the original result without crediting again.

    wallet = lock_wallet(db, user.id)
    if wallet.balance + body.amount > WALLET_MAX_BALANCE:
        raise HTTPException(422, {"error": "BALANCE_LIMIT_EXCEEDED",
                                  "message": f"Wallet balance cannot exceed RM{WALLET_MAX_BALANCE}"})

    reference = f"TOP-{uuid.uuid4().hex[:12].upper()}"
    wallet.balance = wallet.balance + body.amount
    db.add(Transaction(wallet_id=wallet.id, direction="CREDIT", category="TOPUP", amount=body.amount,
                       reference=reference, description=f"Top-up via {body.method}"))
    db.add(IdempotencyKey(user_id=user.id, key=f"{idempotency_key}:{reference}", transaction_reference=reference))
    db.commit()
    return TxnResult(reference=reference, balance=wallet.balance)
