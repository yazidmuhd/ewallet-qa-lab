# BUG-002: Retried top-up with the same Idempotency-Key credits the wallet twice

Money is created that was never paid in.

| Severity | Priority | Endpoint | Status |
|---|---|---|---|
| Critical | Critical | `POST /wallets/topup` | Open, planted on purpose |

## Requirement
A retried request with the same `Idempotency-Key` must return the original result and must not credit again.
Mobile apps retry automatically after a timeout, so this is a normal production event.

## Steps to reproduce
1. `POST /wallets/topup` with header `Idempotency-Key: abc-12345678` and body `{"amount": "100.00", "method": "FPX"}`.
2. Send exactly the same request again.
3. `GET /wallets/me`.

## Expected result
Second response returns the same `reference`; balance is RM100.00.

## Actual result
Second response has a new reference; balance is RM200.00.

## Root cause
`app/routers/wallets.py`, `top_up()`: the key is saved after the credit but never looked up before it.
The saved key is also suffixed with the reference, so the database unique constraint cannot catch the repeat.

## Suggested fix
Look up `(user_id, key)` before crediting; if found, return the original transaction. Store the key as sent,
so the unique constraint protects against concurrent duplicates too.

## Caught by
`tests/test_wallet.py::test_retried_top_up_with_same_key_credits_only_once`, marked `xfail(strict=True)` until the bug is fixed.
