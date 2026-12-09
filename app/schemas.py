from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

# Money arrives as JSON numbers or strings; at most 2 decimal places, always positive.
Money = Field(gt=0, max_digits=12, decimal_places=2)


class RegisterIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=8, max_length=128)


class UserOut(BaseModel):
    id: int
    email: str
    name: str


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class WalletOut(BaseModel):
    wallet_id: int
    owner_name: str
    balance: Decimal
    currency: str


class TopUpIn(BaseModel):
    amount: Decimal = Money
    method: Literal["FPX", "CARD", "DUITNOW"]


class TransferIn(BaseModel):
    to_email: EmailStr
    amount: Decimal = Money
    note: str = Field(default="", max_length=140)


class TxnResult(BaseModel):
    reference: str
    balance: Decimal


class QuoteIn(BaseModel):
    amount_myr: Decimal = Money
    country: str = Field(min_length=2, max_length=2)


class QuoteOut(BaseModel):
    quote_id: str
    amount_myr: Decimal
    fee: Decimal
    total_debit: Decimal
    rate: Decimal
    receive_amount: Decimal
    receive_currency: str
    expires_at: datetime


class RemitIn(BaseModel):
    quote_id: str
    beneficiary_name: str = Field(min_length=2, max_length=100)
    account_number: str = Field(pattern=r"^[0-9]{6,20}$")


class TransactionOut(BaseModel):
    id: int
    direction: str
    category: str
    amount: Decimal
    status: str
    reference: str
    description: str
    created_at: datetime
