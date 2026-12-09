# BUG-001: Remittance fee is truncated instead of rounded

Customers are charged the wrong amount.

| Severity | Priority | Endpoint | Status |
|---|---|---|---|
| High | High | `POST /remittance/quote` | Open, planted on purpose |

## Requirement
Fee = 1.5% of the amount sent, minimum RM5.00, rounded half up to the nearest sen.

## Steps to reproduce
1. Log in and call `POST /remittance/quote` with `{"amount_myr": "1001.00", "country": "BD"}`.
2. Read `fee` in the response.

## Expected result
1.5% of RM1,001.00 is RM15.015, which rounds half up to RM15.02.

## Actual result
`"fee": "15.01"`. The third decimal is cut off instead of rounded.

## Impact
Every amount whose fee lands on half a sen is under-charged by RM0.01. Small per transaction, but it
breaks the published fee rule and causes reconciliation differences against the fee schedule at volume.

## Root cause
`app/routers/remittance.py`, `remittance_fee()`: `quantize(CENT, rounding=ROUND_DOWN)`.

## Suggested fix
Use `ROUND_HALF_UP`. Remove the `xfail` marker from the test once fixed.

## Caught by
`tests/test_remittance.py::test_fee_rounds_half_up_to_the_sen`, marked `xfail(strict=True)` until the bug is fixed.
