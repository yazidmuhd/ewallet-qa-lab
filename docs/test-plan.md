# Test plan: release 0.1.0

## Scope
In scope: authentication, wallet and top-up, transfers, remittance quote and send, transaction history,
database integrity, and basic performance of the transfer flow.
Out of scope: a user interface, real payment gateways, real exchange-rate feeds.

## Approach
Automated API and SQL tests run on every push (GitHub Actions, PostgreSQL 16). The Postman collection runs
through Newman in CI and can also be run by hand for exploratory checks. A k6 smoke test runs in CI;
full load and stress runs are done manually and recorded in `docs/performance.md`.

## Coverage by feature
| Feature | Positive | Negative and boundary | Security | Data check |
|---|---|---|---|---|
| Register and login | Yes | Duplicate email, weak password, bad email | Expired, tampered and forged tokens | Passwords stored hashed |
| Top-up | All 3 methods | Limits, decimals, missing key | Idempotency (BUG-002) | Ledger reconciliation |
| Wallet read | Own wallet | Unknown ID | Other user's wallet (BUG-003) | API balance = DB balance |
| Transfer | Exact amounts, full balance, 1 sen | Insufficient, self, unknown, daily limit (BUG-004) | Requires login | Matching debit and credit |
| Remittance | Quote and send | Amount limits, country, expired and reused quote | Other user's quote | Fee stored separately (BUG-001) |
| History | Newest first | Limit bounds | Own entries only | n/a |

## Environments
| Environment | Database | Used for |
|---|---|---|
| CI (GitHub Actions) | PostgreSQL 16 service | Every push and pull request |
| Docker Compose | PostgreSQL 16 | Local runs, Postman, k6 |
| Quick local | SQLite | Fast feedback only; PostgreSQL is the reference |

## Defect handling
Every defect gets a report in `docs/bugs/` (steps, expected, actual, impact, root cause) and a failing test.
Severity: Critical = money or data exposure; High = wrong amount; Medium = valid action blocked; Low = cosmetic.
