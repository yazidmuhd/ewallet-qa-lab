# CLAUDE.md: Wallet QA Lab

Portfolio project for Muhammad Yazid bin Zulfar Shariel (QA engineer). Audience: QA leads and hiring managers
at Malaysian fintech and software companies. The repo must prove real testing skill, so accuracy beats size.

## What this is
An e-wallet API (FastAPI + SQLAlchemy + PostgreSQL) with four **planted bugs** (docs/bugs/BUG-001..004) and a
test suite that catches them: pytest API + SQL tests, a Postman collection run by Newman, k6 load and stress tests,
all in GitHub Actions.

## Rules
1. **Never fix a planted bug** unless Yazid asks. Each one has a test marked `xfail(strict=True)` naming the bug.
   If a bug is fixed on purpose: remove the marker, set the bug report's status to Fixed, update the README table.
2. **Commits are Yazid's only.** Do not add `Co-Authored-By` or any Claude/AI trailer to commit messages or PR descriptions.
3. Money is always `Decimal` with 2 decimal places. Never use float for amounts.
4. Every new feature or rule gets: positive tests, negative and boundary tests, and a SQL integrity check where money moves.
5. Keep numbers in README.md true: test count, assertion count, results. Re-run before changing them.
6. Bug reports keep their layout: `# BUG-00X: title`, a one-line impact, then the `| Severity | Priority | Endpoint | Status |`
   table. `scripts/build_site.py` reads them to build the results page.
7. Do not invent results in docs/performance.md or docs/ai-assisted-test-design.md: those record Yazid's real runs and examples.

## Commands
```bash
docker compose up --build                          # API on :8000, Postgres on :5432
pip install -r requirements-dev.txt
TEST_DATABASE_URL=postgresql+psycopg2://wallet:wallet@localhost:5432/wallet pytest
npx newman run postman/wallet-qa-lab.postman_collection.json -e postman/local.postman_environment.json
k6 run -e PROFILE=smoke perf/load-transfer.js
```

## Layout
```
app/            FastAPI app (routers/: auth, wallets, transfers, remittance, transactions)
tests/          pytest: auth, wallet, transfers, remittance, data integrity (SQL)
postman/        collection + local environment
perf/           k6 load and stress scripts
scripts/        build_site.py: builds the GitHub Pages results page from CI artifacts
docs/           test strategy, test plan, performance log, AI-assisted test design, bugs/
.github/        CI workflow
```

## Ideas for next steps (only when Yazid asks)
- A JMeter test plan for the same transfer flow, to compare with k6
- A small web UI with Playwright end-to-end tests
- Fix one planted bug in a pull request, showing the test turning from xfail to pass
