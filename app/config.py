"""Runtime settings, read from environment variables.

Defaults are for local development only. Real deployments set
DATABASE_URL and JWT_SECRET explicitly.
"""
import os
from decimal import Decimal

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./wallet.db")
JWT_SECRET = os.getenv("JWT_SECRET", "dev-only-secret-change-me-at-least-32-bytes")
JWT_ALGORITHM = "HS256"
TOKEN_TTL_MINUTES = int(os.getenv("TOKEN_TTL_MINUTES", "30"))

CURRENCY = "MYR"

# Business rules (the "requirements" the test suite checks against)
TOPUP_MIN = Decimal("10.00")
TOPUP_MAX = Decimal("5000.00")
WALLET_MAX_BALANCE = Decimal("20000.00")
DAILY_TRANSFER_LIMIT = Decimal("5000.00")

REMITTANCE_FEE_RATE = Decimal("0.015")   # 1.5% of the amount sent
REMITTANCE_MIN_FEE = Decimal("5.00")
REMITTANCE_MIN_AMOUNT = Decimal("50.00")
REMITTANCE_MAX_AMOUNT = Decimal("5000.00")
QUOTE_TTL_MINUTES = 15

# Fixed demo exchange rates: 1 MYR -> target currency
FX_RATES = {
    "ID": ("IDR", Decimal("3550.00")),
    "BD": ("BDT", Decimal("26.10")),
    "NP": ("NPR", Decimal("29.40")),
    "PH": ("PHP", Decimal("12.45")),
}
