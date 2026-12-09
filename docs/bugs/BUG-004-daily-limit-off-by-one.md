# BUG-004: Daily transfer limit rejects a total of exactly RM5,000.00

| Field | Value |
|---|---|
| Severity | Medium: valid transfers are blocked |
| Priority | Medium |
| Area | `POST /transfers` |
| Found by | `tests/test_transfers.py::test_transfer_reaching_exactly_the_daily_limit_is_allowed` |
| Status | Open (planted on purpose) |

## Rule
A user may send **up to and including** RM5,000.00 per day (Malaysia time).

## Steps to reproduce
1. Fund a wallet with RM6,000.00.
2. Transfer RM4,000.00, then RM1,000.00 to another user on the same day.

## Expected
Both succeed: the day's total is exactly RM5,000.00, which is allowed.

## Actual
The second transfer returns `422 DAILY_LIMIT_EXCEEDED`.

## Root cause
`app/routers/transfers.py`: `sent_today + amount >= DAILY_TRANSFER_LIMIT` should be `>`.
A classic boundary-value defect: the test at the boundary itself catches it; tests either side do not.

## Suggested fix
Change `>=` to `>`. Keep both boundary tests (RM5,000.00 allowed, RM5,000.01 rejected).
