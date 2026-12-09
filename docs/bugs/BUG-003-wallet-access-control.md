# BUG-003: Any logged-in user can read another user's wallet

Personal financial data exposed (OWASP A01, Broken Access Control).

| Severity | Priority | Endpoint | Status |
|---|---|---|---|
| Critical | Critical | `GET /wallets/{wallet_id}` | Open, planted on purpose |

## Steps to reproduce
1. Log in as Alice.
2. Call `GET /wallets/{id}` with the wallet ID of Bob (IDs are sequential, so they are easy to guess).

## Expected result
`404 Not Found`, with no balance or owner name returned.

## Actual result
`200 OK` with Bob's name and balance.

## Root cause
`app/routers/wallets.py`, `wallet_by_id()`: no check that `wallet.user_id == user.id`.

## Suggested fix
Return 404 (not 403, so the endpoint does not confirm the wallet exists) when the wallet belongs to someone else.

## Caught by
`tests/test_wallet.py::test_user_cannot_read_another_users_wallet`, marked `xfail(strict=True)` until the bug is fixed.
