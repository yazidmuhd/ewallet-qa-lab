# Wallet QA Lab

[![CI](https://github.com/yazidmuhd/ewallet-qa-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/yazidmuhd/ewallet-qa-lab/actions/workflows/ci.yml)
[![Latest test results](https://img.shields.io/badge/Latest_test_results-view-0b5d3b)](https://yazidmuhd.github.io/ewallet-qa-lab/)

> **[View the latest test results →](https://yazidmuhd.github.io/ewallet-qa-lab/)**
> Bugs caught, pass counts, load test timings and the full pytest report, rebuilt by CI on every push.

An e-wallet API with four bugs planted on purpose, and a test suite that catches every one of them before release.

I built this to practise the testing work fintech teams do every day: API testing, database verification,
performance testing and clear defect reporting, on a system where money has to be exactly right.

## Bugs the suite catches

| ID | Bug | Severity |
|---|---|---|
| [BUG-001](docs/bugs/BUG-001-remittance-fee-rounding.md) | Remittance fee truncated instead of rounded (RM15.015 charged as RM15.01) | High |
| [BUG-002](docs/bugs/BUG-002-topup-idempotency.md) | Retried top-up credits the wallet twice | Critical |
| [BUG-003](docs/bugs/BUG-003-wallet-access-control.md) | Any user can read another user's wallet balance | Critical |
| [BUG-004](docs/bugs/BUG-004-daily-limit-off-by-one.md) | Daily limit rejects a total of exactly RM5,000.00 | Medium |

Each bug test is marked `xfail(strict=True)`. CI stays green while the bug is known, and turns red the moment
someone fixes it without updating the test, so the bug report and the test never drift apart.

## How it is tested

| Layer | Tool | What it covers | Where |
|---|---|---|---|
| API | pytest | Every endpoint, with invalid input, missing auth and error codes. Boundary values on every limit: top-up RM10.00 to RM5,000.00, wallet cap RM20,000.00, daily transfer RM5,000.00 | `tests/` |
| Security | pytest | Expired, tampered and forged JWTs; one user accessing another's data; passwords stored hashed | `tests/test_auth.py`, `tests/test_wallet.py` |
| Database | SQL from pytest | Every balance equals its ledger; every transfer has a matching debit and credit; failed transfers leave no ledger rows | `tests/test_data_integrity.py` |
| API contract | Postman, run by Newman | 21 requests, 65 assertions, in CI and by hand | `postman/` |
| Performance | k6 | Load test (20 users) and stress test (up to 150 users) on the transfer flow | `perf/` |

79 pytest tests run on PostgreSQL 16: 74 pass and 5 catch the planted bugs.

## Run it locally

You need Docker, Python 3.12, and (for Postman and k6) Node.js and k6.

1. Start the API and database. The API runs on http://localhost:8000, with interactive docs at http://localhost:8000/docs.
   ```bash
   docker compose up --build
   ```
2. Install the test dependencies.
   ```bash
   python -m venv .venv
   # Windows PowerShell: .venv\Scripts\Activate.ps1    macOS/Linux: source .venv/bin/activate
   pip install -r requirements-dev.txt
   ```
3. Point the tests at the database and run them.
   ```bash
   # Windows PowerShell:
   $env:TEST_DATABASE_URL="postgresql+psycopg2://wallet:wallet@localhost:5432/wallet"
   # macOS/Linux:
   export TEST_DATABASE_URL="postgresql+psycopg2://wallet:wallet@localhost:5432/wallet"

   pytest --html=reports/index.html --self-contained-html
   ```
   Without `TEST_DATABASE_URL`, tests run on SQLite for a quick check. PostgreSQL is the reference.
4. Run the Postman collection. You can also import both files into Postman and run the collection in order.
   ```bash
   npx newman run postman/wallet-qa-lab.postman_collection.json -e postman/local.postman_environment.json
   ```
5. Run the performance tests, with the API still running.
   ```bash
   k6 run perf/load-transfer.js
   k6 run perf/stress-transfer.js
   ```

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/auth/register`, `/auth/login` | Create an account (wallet included), get a JWT |
| GET | `/wallets/me`, `/wallets/{id}` | Read balance |
| POST | `/wallets/topup` | Top up via FPX, card or DuitNow (requires `Idempotency-Key`) |
| POST | `/transfers` | Send money to another wallet by email |
| POST | `/remittance/quote`, `/remittance` | Quote and send money abroad (ID, BD, NP, PH) |
| GET | `/transactions` | Ledger history, newest first |

Built with FastAPI, SQLAlchemy and PostgreSQL. Money is handled as `Decimal`, never as floating point.

## Documents

- [Test strategy](docs/test-strategy.md): risks, test levels and techniques
- [Test plan](docs/test-plan.md): scope, coverage by feature, environments
- [Performance testing](docs/performance.md): k6 scripts and results log
- [AI-assisted test design](docs/ai-assisted-test-design.md): how I review AI-drafted test cases
- [Bug reports](docs/bugs/)
