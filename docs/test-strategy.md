# Test strategy

## Product and what matters most
Wallet QA Lab is a small e-wallet API: register, log in, top up, transfer between wallets, and send money abroad.
In a wallet, the worst failures are about money and data, not screens. Testing effort follows that.

## Risks, ranked
| # | Risk | Impact | Likelihood | How it is tested |
|---|---|---|---|---|
| 1 | Money created, lost or double-charged | Critical | Medium | Idempotency tests, ledger reconciliation in SQL, failed-transfer checks |
| 2 | One user sees or moves another user's money | Critical | Medium | Access-control tests with two users, token tampering and expiry |
| 3 | Fees or exchange amounts calculated wrongly | High | Medium | Rounding and boundary tests on the fee rule |
| 4 | Limits (top-up, balance, daily transfer) enforced wrongly | Medium | High | Boundary value analysis on every limit |
| 5 | Slow or failing under normal and peak load | Medium | Medium | k6 load and stress tests on the transfer flow |
| 6 | Invalid input accepted | Medium | High | Equivalence partitions: negative, zero, 3 decimals, wrong types |

## Test levels and tools
| Level | Tool | Where |
|---|---|---|
| API functional and negative tests | pytest + FastAPI TestClient | `tests/` |
| Data integrity (ledger, pairs, orphans) | SQL run from pytest | `tests/test_data_integrity.py` |
| API contract checks for manual and exploratory use | Postman, run by Newman in CI | `postman/` |
| Load and stress | k6 | `perf/` |

## Techniques
| Technique | Where it is used |
|---|---|
| Boundary value analysis | Every limit: RM9.99 / 10.00, RM5,000.00 / 5,000.01, daily total exactly RM5,000.00 |
| Equivalence partitioning | Amounts and inputs: valid, zero, negative, too many decimals, wrong type |
| Two-user scenarios | Access control |
| Database verification | After every money movement |
| Risk-based prioritisation | Risks 1 to 3 are covered before anything else |

## Known defects and how they are tracked
Planted bugs are documented in `docs/bugs/`. Each has a test marked `xfail(strict=True)` that names the bug.
While the bug exists, the test shows as an expected failure and CI stays green. When someone fixes the bug, the
test passes unexpectedly and CI goes red, which is the reminder to remove the marker and close the report.

## Entry criteria
- API starts, database is reachable, `/health` returns 200.

## Exit criteria
- All tests pass or are linked to an open bug.
- No open Critical bugs without a decision from the product owner.
- k6 smoke run meets its thresholds: p95 transfer under 500 ms, errors under 1%.
