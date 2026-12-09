# Wallet QA Lab

[![CI](https://github.com/yazidmuhd/ewallet-qa-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/yazidmuhd/ewallet-qa-lab/actions/workflows/ci.yml)

**An e-wallet API with four bugs planted on purpose, and a professional test suite that catches every one of them before release.**

I built this to practise the testing work fintech teams do every day: API testing, database verification,
performance testing and clear defect reporting, on a system where money has to be exactly right.

| | |
|---|---|
| System under test | E-wallet API: login, top-up, wallet-to-wallet transfer, international remittance with FX and fees |
| API and SQL tests | 79 pytest tests on PostgreSQL 16 (74 pass, 5 catch the planted bugs) |
| Postman | 21 requests, 65 assertions, run by Newman in CI |
| Performance | k6 load and stress tests with p95 and error-rate thresholds |
| CI | GitHub Actions on every push; HTML test report published to GitHub Pages |

## Bugs the suite catches

| ID | Bug | Severity | Caught by |
|---|---|---|---|
| [BUG-001](docs/bugs/BUG-001-remittance-fee-rounding.md) | Remittance fee truncated instead of rounded (RM15.015 charged as RM15.01) | High | Fee rounding test |
| [BUG-002](docs/bugs/BUG-002-topup-idempotency.md) | Retried top-up credits the wallet twice | Critical | Idempotency test |
| [BUG-003](docs/bugs/BUG-003-wallet-access-control.md) | Any user can read another user's wallet balance | Critical | Two-user access-control test |
| [BUG-004](docs/bugs/BUG-004-daily-limit-off-by-one.md) | Daily limit rejects a total of exactly RM5,000.00 | Medium | Boundary value test |

Each bug test is marked `xfail(strict=True)`. CI stays green while the bug is known, and turns red the moment
someone fixes it without updating the test, so the bug report and the test never drift apart.

## What is tested

- **Functional and negative API tests**: every endpoint, with invalid input, missing auth, and error codes.
- **Boundary values** on every limit: top-up RM10.00 to RM5,000.00, wallet cap RM20,000.00, daily transfer RM5,000.00.
- **Security**: expired, tampered and forged JWTs; one user accessing another's data; passwords stored hashed.
- **Data integrity in SQL**: every balance equals its ledger; every transfer has a matching debit and credit;
  failed transfers leave no ledger rows. See [`tests/test_data_integrity.py`](tests/test_data_integrity.py).
- **Performance**: k6 load test (20 users) and stress test (up to 150 users) on the transfer flow.

Strategy, plan and results: [test strategy](docs/test-strategy.md) · [test plan](docs/test-plan.md) ·
[performance](docs/performance.md) · [AI-assisted test design](docs/ai-assisted-test-design.md)

## Run it

**Everything with Docker** (API on http://localhost:8000, interactive docs at http://localhost:8000/docs):
```bash
docker compose up --build
```

**Tests** (needs Python 3.12 and the database from Docker Compose running):
```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1    macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt

# Windows PowerShell:
$env:TEST_DATABASE_URL="postgresql+psycopg2://wallet:wallet@localhost:5432/wallet"
# macOS/Linux:
export TEST_DATABASE_URL="postgresql+psycopg2://wallet:wallet@localhost:5432/wallet"

pytest --html=reports/index.html --self-contained-html
```
Without `TEST_DATABASE_URL`, tests run on SQLite for a quick check. PostgreSQL is the reference.

**Postman**: import `postman/wallet-qa-lab.postman_collection.json` and `postman/local.postman_environment.json`,
then run the collection in order. Or from the command line: `npx newman run postman/wallet-qa-lab.postman_collection.json -e postman/local.postman_environment.json`

**Performance** (with the API running):
```bash
k6 run perf/load-transfer.js
k6 run perf/stress-transfer.js
```

## API overview

| Method | Path | Purpose |
|---|---|---|
| POST | `/auth/register`, `/auth/login` | Create an account (wallet included), get a JWT |
| GET | `/wallets/me`, `/wallets/{id}` | Read balance |
| POST | `/wallets/topup` | Top up via FPX, card or DuitNow (requires `Idempotency-Key`) |
| POST | `/transfers` | Send money to another wallet by email |
| POST | `/remittance/quote`, `/remittance` | Quote and send money abroad (ID, BD, NP, PH) |
| GET | `/transactions` | Ledger history, newest first |

Built with FastAPI, SQLAlchemy and PostgreSQL. Money is handled as `Decimal`, never as floating point.
