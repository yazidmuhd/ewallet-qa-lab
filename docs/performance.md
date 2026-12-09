# Performance testing

## Scripts
| Script | Type | Profile |
|---|---|---|
| `perf/load-transfer.js` | Load | Ramp to 20 users, hold 1 minute. Thresholds: p95 transfer < 500 ms, p95 wallet read < 300 ms, errors < 1% |
| `perf/load-transfer.js` with `-e PROFILE=smoke` | Smoke | 5 users for 20 seconds; runs in CI on every push |
| `perf/stress-transfer.js` | Stress | Steps 20, 50, 100, 150 users, then recovery. Finds the breaking point |

Each user journey sends RM1.00 to another user and then reads the wallet balance.

## How to read a stress result
| Look for | What it means |
|---|---|
| p95 latency climbs sharply or errors appear while requests per second stop growing | That step is the breaking point |
| Latency does not return to its earlier level after the last step | Something is leaking (connections, memory, locks) |

Likely bottlenecks for this API: database connections, row locks on busy wallets, and CPU on the API workers.

## Results log
Record each run you do here, with the date, machine and numbers.

| Date | Script | Machine | Requests/s | p95 transfer | Errors | Notes |
|---|---|---|---|---|---|---|
| _fill in_ | | | | | | |
