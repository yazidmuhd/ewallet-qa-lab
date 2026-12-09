"""Build the GitHub Pages summary for Wallet QA Lab from this CI run's real results.

Reads the artifacts the CI jobs upload and writes a static site:
  <out>/index.html   one-page summary (this script)
  <out>/report.html  the full pytest-html report, copied as is

Usage:
  python scripts/build_site.py --artifacts artifacts --out site

Expected layout (what actions/download-artifact@v4 produces with no name):
  artifacts/pytest-report/junit.xml, artifacts/pytest-report/index.html
  artifacts/newman-report/newman.xml
  artifacts/k6-summary/load-summary.json
Any missing input is shown as "not run" instead of failing the build.
Standard library only.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MYT = timezone(timedelta(hours=8))

AREAS = {
    "tests.test_auth": ("Auth", "Register, log in, tokens, password rules"),
    "tests.test_wallet": ("Wallet", "Top-up limits, balance cap, retries, access control"),
    "tests.test_transfers": ("Transfers", "Fees, daily limit, insufficient funds, self-transfer"),
    "tests.test_remittance": ("Remittance", "Quotes, FX rates, fee rounding, expiry"),
    "tests.test_data_integrity": ("Data integrity (SQL)", "Balances match the ledger, no money created or lost"),
}

e = html.escape


# ---------- readers ----------

def read_pytest(path: Path) -> dict | None:
    if not path.exists():
        return None
    root = ET.parse(path).getroot()
    cases = root.findall(".//testcase")
    areas: dict[str, dict] = {}
    bug_tests: dict[str, list[dict]] = {}
    passed = failed = xfailed = skipped = 0
    for tc in cases:
        area = areas.setdefault(tc.get("classname", "other"), {"passed": 0, "xfailed": 0, "failed": 0, "total": 0})
        area["total"] += 1
        skip = tc.find("skipped")
        if tc.find("failure") is not None or tc.find("error") is not None:
            failed += 1
            area["failed"] += 1
            node = tc.find("failure") if tc.find("failure") is not None else tc.find("error")
            msg = (node.get("message") or "") if node is not None else ""
            m = re.search(r"BUG-\d{3}", msg)
            if m:  # strict xfail that passed: the bug looks fixed
                bug_tests.setdefault(m.group(0), []).append({"name": tc.get("name"), "state": "xpass"})
        elif skip is not None and skip.get("type") == "pytest.xfail":
            xfailed += 1
            area["xfailed"] += 1
            m = re.search(r"BUG-\d{3}", skip.get("message", ""))
            if m:
                bug_tests.setdefault(m.group(0), []).append({"name": tc.get("name"), "state": "caught"})
        elif skip is not None:
            skipped += 1
        else:
            passed += 1
            area["passed"] += 1
    return {"total": len(cases), "passed": passed, "failed": failed, "xfailed": xfailed,
            "skipped": skipped, "areas": areas, "bug_tests": bug_tests}


def read_newman(path: Path) -> dict | None:
    if not path.exists():
        return None
    root = ET.parse(path).getroot()
    return {"requests": len(root.findall("testsuite")),
            "assertions": len(root.findall(".//testcase")),
            "failed": len(root.findall(".//failure")) + len(root.findall(".//error"))}


def read_k6(path: Path) -> dict | None:
    if not path.exists():
        return None
    m = json.loads(path.read_text())["metrics"]

    def p95(name):
        v = m.get(name, {}).get("values", {})
        return v.get("p(95)")

    thresholds_ok = all(t.get("ok", False) for metric in m.values() for t in metric.get("thresholds", {}).values())
    return {"requests": m["http_reqs"]["values"]["count"],
            "error_rate": m["http_req_failed"]["values"]["rate"],
            "p95_transfer": p95("http_req_duration{name:POST /transfers}"),
            "p95_wallet": p95("http_req_duration{name:GET /wallets/me}"),
            "checks": m.get("checks", {}).get("values", {}).get("rate"),
            "thresholds_ok": thresholds_ok}


def read_bugs(folder: Path) -> list[dict]:
    """Bug report layout: '# BUG-00X: title', a one-line impact, then a
    '| Severity | Priority | Endpoint | Status |' table."""
    bugs = []
    for f in sorted(folder.glob("BUG-*.md")):
        text = f.read_text(encoding="utf-8")
        title = re.search(r"^# (BUG-\d{3}): (.+)$", text, re.M)
        if not title:
            continue
        after = text[title.end():].strip().split("\n\n", 1)[0].strip()
        why = "" if after.startswith("|") else after.rstrip(".")
        row = re.search(r"^\| Severity \|.*\n\|[-| ]+\|\n\| ([^|]+) \|", text, re.M)
        bugs.append({"id": title.group(1), "title": title.group(2).strip(),
                     "severity": row.group(1).strip() if row else "Unknown", "why": why, "file": f.name})
    order = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
    return sorted(bugs, key=lambda b: (order.get(b["severity"], 9), b["id"]))


# ---------- page ----------

def build(artifacts: Path, out: Path) -> None:
    py = read_pytest(artifacts / "pytest-report" / "junit.xml")
    nm = read_newman(artifacts / "newman-report" / "newman.xml")
    k6 = read_k6(artifacts / "k6-summary" / "load-summary.json")
    bugs = read_bugs(ROOT / "docs" / "bugs")

    repo = os.environ.get("GITHUB_REPOSITORY", "yazidmuhd/ewallet-qa-lab")
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    sha = os.environ.get("GITHUB_SHA", "")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    repo_url = f"{server}/{repo}"
    blob = f"{repo_url}/blob/{sha or 'main'}"
    run_url = f"{repo_url}/actions/runs/{run_id}" if run_id else f"{repo_url}/actions"
    when = datetime.now(MYT).strftime("%d %B %Y, %H:%M MYT")

    out.mkdir(parents=True, exist_ok=True)
    report_src = artifacts / "pytest-report" / "index.html"
    if report_src.exists():
        shutil.copyfile(report_src, out / "report.html")

    problems = []
    if py is None or nm is None or k6 is None:
        problems.append("one or more suites did not produce results")
    if py and py["failed"]:
        problems.append(f"{py['failed']} API test(s) failed")
    if nm and nm["failed"]:
        problems.append(f"{nm['failed']} Postman assertion(s) failed")
    if k6 and not k6["thresholds_ok"]:
        problems.append("a k6 performance threshold was missed")
    ok = not problems

    caught = sum(1 for b in bugs if any(t["state"] == "caught" for t in (py or {}).get("bug_tests", {}).get(b["id"], [])))
    commit = f' <a href="{e(repo_url)}/commit/{e(sha)}">{e(sha[:7])}</a>' if sha else ""

    # results strip: one row per suite, no boxes
    def result(tool, value, unit, detail, good):
        cls = "good" if good else ("bad" if good is False else "muted")
        return (f'<div class="result {cls}"><dt>{e(tool)}</dt>'
                f'<dd class="figure">{value}<span>{e(unit)}</span></dd><dd class="detail">{detail}</dd></div>')

    results = []
    results.append(result("pytest, API and SQL", f"{py['passed']}" if py else "&ndash;",
                          f" / {py['passed'] + py['failed']} passed" if py else " not run",
                          f"{len(py['areas'])} test files on PostgreSQL 16" if py else "", (not py["failed"]) if py else None))
    results.append(result("Postman, run by Newman", f"{nm['assertions'] - nm['failed']}" if nm else "&ndash;",
                          f" / {nm['assertions']} assertions" if nm else " not run",
                          f"{nm['requests']} requests" if nm else "", (not nm["failed"]) if nm else None))
    if k6 and k6["p95_transfer"] is not None:
        results.append(result("k6, load smoke test", f"{k6['p95_transfer']:.0f}", " ms p95 transfer",
                              f"{k6['requests']} requests, {k6['error_rate'] * 100:.2f}% errors", k6["thresholds_ok"]))
    else:
        results.append(result("k6, load smoke test", "&ndash;", " not run", "", None))

    # bugs as a list of rows
    bug_rows = []
    for b in bugs:
        tests = (py or {}).get("bug_tests", {}).get(b["id"], [])
        if any(t["state"] == "xpass" for t in tests):
            status = '<span class="state warn">Test passed: bug may be fixed</span>'
        elif tests:
            status = '<span class="state pass"><svg aria-hidden="true"><use href="#tick"/></svg>Caught</span>'
        else:
            status = '<span class="state muted">No result</span>'
        names = ", ".join(f"<code>{e(t['name'])}</code>" for t in tests) or "no result in this run"
        why = (b["why"][:1].upper() + b["why"][1:]) if b["why"] else ""
        bug_rows.append(f"""
      <li class="bug">
        <div class="bug-meta">
          <span class="bug-id">{e(b['id'])}</span>
          <span class="sev sev-{e(b['severity'].lower())}">{e(b['severity'])}</span>
          {status}
        </div>
        <div class="bug-body">
          <h3><a href="{e(blob)}/docs/bugs/{e(b['file'])}">{e(b['title'])}</a></h3>
          <p>{e(why)}</p>
          <p class="test">Test: {names}</p>
        </div>
      </li>""")

    area_rows = []
    if py:
        for key, (name, what) in AREAS.items():
            a = py["areas"].get(key)
            if not a:
                continue
            n = a["xfailed"]
            extra = f'<span class="xf">+{n} bug test{"s" if n != 1 else ""}</span>' if n else ""
            fail = f'<span class="fail">{a["failed"]} failed</span>' if a["failed"] else ""
            area_rows.append(f'<tr><th scope="row">{e(name)}<span class="what-sm">{e(what)}</span></th>'
                             f'<td class="what">{e(what)}</td><td class="num">{a["passed"]}{extra}{fail}</td></tr>')

    hero_state = (f'<p class="hero-status good"><svg aria-hidden="true"><use href="#tick"/></svg>All checks passed</p>' if ok
                  else f'<p class="hero-status bad">Needs attention: {e("; ".join(problems))}</p>')
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Wallet QA Lab: test results</title>
<meta name="description" content="Live test results for Wallet QA Lab, an e-wallet API with four planted bugs, tested with pytest, SQL, Postman and k6 by Muhammad Yazid.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,600;12..96,700&family=Instrument+Sans:wght@400;500;600&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
:root {{
  --bg: #f7f8fb; --ink: #111a2e; --ink-2: #4b5870; --ink-3: #6b7890; --line: #d9dfe9;
  --accent: #2348d8;
  --pass: #137a46; --fail: #b42318; --warn: #9a5b00;
  --crit: #b42318; --high: #b8430b; --med: #8a5300;
  --display: "Bricolage Grotesque", ui-sans-serif, system-ui, sans-serif;
  --body: "Instrument Sans", ui-sans-serif, system-ui, sans-serif;
  --mono: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
}}
@media (prefers-color-scheme: dark) {{
  :root {{
    --bg: #0c1220; --ink: #e8ecf5; --ink-2: #a9b4c9; --ink-3: #8592aa; --line: #263149;
    --accent: #8ea7ff;
    --pass: #4fcf8c; --fail: #ff8f85; --warn: #f2bb5c;
    --crit: #ff8f85; --high: #fb9d62; --med: #f2bb5c;
  }}
}}
* {{ box-sizing: border-box; }}
html {{ -webkit-text-size-adjust: 100%; }}
body {{ margin: 0; background: var(--bg); color: var(--ink); font: 400 16px/1.6 var(--body); }}
.wrap {{ max-width: 1040px; margin: 0 auto; padding: 0 24px; }}
a {{ color: var(--accent); text-underline-offset: 3px; text-decoration-thickness: 1px; }}
a:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 3px; }}
code {{ font-family: var(--mono); font-size: .86em; }}
svg {{ width: 1em; height: 1em; flex: none; }}
h2 {{ font: 700 28px/1.2 var(--display); letter-spacing: -.01em; margin: 0 0 10px; }}
.intro {{ color: var(--ink-2); max-width: 64ch; margin: 0 0 28px; }}
section {{ padding: 64px 0 0; }}

/* top bar */
.top {{ display: flex; align-items: center; justify-content: space-between; height: 64px; border-bottom: 1px solid var(--line); }}
.top .name {{ font: 700 18px var(--display); color: var(--ink); text-decoration: none; }}
.top nav a {{ display: inline-flex; align-items: center; gap: 6px; font-weight: 500; }}

/* hero: message left, headline result right */
.hero {{ display: grid; grid-template-columns: 1.5fr 1fr; gap: 56px; align-items: end; padding: 64px 0 56px; border-bottom: 1px solid var(--line); }}
h1 {{ font: 700 clamp(34px, 5.2vw, 56px)/1.04 var(--display); letter-spacing: -.025em; margin: 0 0 18px; }}
.lede {{ font-size: 19px; color: var(--ink-2); max-width: 40ch; margin: 0 0 14px; }}
.byline {{ color: var(--ink-3); font-size: 15px; margin: 0; }}
.byline a {{ color: var(--ink); font-weight: 600; }}
.headline-result {{ border-left: 3px solid var(--pass); padding: 4px 0 4px 22px; }}
.headline-result .big {{ font: 700 clamp(56px, 8vw, 88px)/.95 var(--display); letter-spacing: -.03em; margin: 0; color: var(--ink); }}
.headline-result .big span {{ color: var(--ink-3); font-weight: 600; }}
.headline-result .label {{ font-size: 17px; margin: 8px 0 16px; color: var(--ink); }}
.hero-status {{ display: flex; align-items: center; gap: 6px; margin: 0; font-weight: 600; }}
.hero-status.good {{ color: var(--pass); }}
.hero-status.bad {{ color: var(--fail); }}
.headline-result .when {{ margin: 4px 0 0; font: 400 13px/1.5 var(--mono); color: var(--ink-3); }}
.headline-result .when a {{ color: inherit; }}

/* results: three columns divided by hairlines, no boxes */
.results {{ display: grid; grid-template-columns: repeat(3, 1fr); margin: 0; }}
.result {{ padding: 4px 28px; border-left: 1px solid var(--line); }}
.result:first-child {{ padding-left: 0; border-left: 0; }}
.result dt {{ font-size: 15px; color: var(--ink-2); margin-bottom: 6px; }}
.result dd {{ margin: 0; }}
.result .figure {{ font: 700 40px/1.1 var(--display); letter-spacing: -.02em; }}
.result .figure span {{ font: 500 15px var(--body); color: var(--ink-2); letter-spacing: 0; }}
.result.good .figure {{ color: var(--pass); }}
.result.bad .figure {{ color: var(--fail); }}
.result.muted .figure {{ color: var(--ink-3); }}
.result .detail {{ font-size: 14px; color: var(--ink-3); margin-top: 6px; }}

/* bugs: issue-list rows */
.bugs {{ list-style: none; margin: 0; padding: 0; border-top: 1px solid var(--line); }}
.bug {{ display: grid; grid-template-columns: 200px 1fr; gap: 24px; padding: 24px 0; border-bottom: 1px solid var(--line); }}
.bug-meta {{ display: flex; flex-direction: column; align-items: flex-start; gap: 6px; font: 500 13px/1.3 var(--mono); }}
.bug-id {{ color: var(--ink); }}
.sev-critical {{ color: var(--crit); }}
.sev-high {{ color: var(--high); }}
.sev-medium {{ color: var(--med); }}
.state {{ display: inline-flex; align-items: center; gap: 4px; }}
.state.pass {{ color: var(--pass); }}
.state.warn {{ color: var(--warn); }}
.state.muted {{ color: var(--ink-3); }}
.bug-body {{ min-width: 0; }}
.bug h3 {{ font: 600 19px/1.35 var(--body); margin: 0 0 4px; }}
.bug h3 a {{ color: var(--ink); text-decoration-color: var(--line); }}
.bug p {{ margin: 0; color: var(--ink-2); }}
.bug .test {{ margin-top: 8px; font-size: 14px; color: var(--ink-3); overflow-wrap: anywhere; }}
.bug .test code {{ color: var(--ink-2); }}

/* coverage table */
table {{ width: 100%; border-collapse: collapse; font-size: 15px; border-top: 1px solid var(--line); }}
th, td {{ text-align: left; padding: 14px 16px 14px 0; border-bottom: 1px solid var(--line); vertical-align: top; }}
thead th {{ font-weight: 500; font-size: 14px; color: var(--ink-3); }}
tbody th {{ font-weight: 600; white-space: nowrap; }}
td {{ color: var(--ink-2); }}
.num {{ font-family: var(--mono); color: var(--ink); text-align: right; white-space: nowrap; padding-right: 0; }}
.num span {{ display: block; font-size: 13px; }}
.xf {{ color: var(--warn); }}
.fail {{ color: var(--fail); }}
.what-sm {{ display: none; }}

/* links: grouped lists */
.more {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 32px; border-top: 1px solid var(--line); padding-top: 24px; }}
.more h3 {{ font: 500 14px var(--body); color: var(--ink-3); margin: 0 0 10px; }}
.more ul {{ list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }}
.more a {{ font-weight: 500; }}

footer {{ margin: 72px 0 0; padding: 24px 0 48px; border-top: 1px solid var(--line); color: var(--ink-3); font-size: 14px; }}
footer p {{ margin: 0 0 4px; max-width: 70ch; }}

@media (max-width: 860px) {{
  .hero {{ grid-template-columns: 1fr; gap: 36px; padding: 44px 0 40px; }}
  .results {{ grid-template-columns: 1fr; gap: 0; }}
  .result, .result:first-child {{ padding: 18px 0; border-left: 0; border-top: 1px solid var(--line); }}
  .result:first-child {{ border-top: 0; padding-top: 0; }}
  .bug {{ grid-template-columns: 1fr; gap: 10px; }}
  .bug-meta {{ flex-direction: row; flex-wrap: wrap; gap: 12px; }}
  .more {{ grid-template-columns: 1fr; gap: 24px; }}
  section {{ padding-top: 52px; }}
}}
@media (max-width: 600px) {{
  .wrap {{ padding: 0 18px; }}
  .what {{ display: none; }}
  .what-sm {{ display: block; font-weight: 400; white-space: normal; color: var(--ink-2); font-size: 14px; margin-top: 2px; }}
  tbody th {{ white-space: normal; }}
  .lede {{ font-size: 17px; }}
}}
</style>
</head>
<body>
<svg width="0" height="0" style="position:absolute" aria-hidden="true">
  <symbol id="tick" viewBox="0 0 16 16"><path d="M3.5 8.5l3 3 6-7" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></symbol>
  <symbol id="arrow" viewBox="0 0 16 16"><path d="M4 12L12 4M6 4h6v6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></symbol>
</svg>
<div class="wrap">
  <header class="top">
    <a class="name" href="./">Wallet QA Lab</a>
    <nav aria-label="Project"><a href="{e(repo_url)}">Source on GitHub <svg aria-hidden="true"><use href="#arrow"/></svg></a></nav>
  </header>

  <main>
    <div class="hero">
      <div>
        <h1>An e-wallet API, tested like a bank would test it</h1>
        <p class="lede">Four bugs are planted in this e-wallet API on purpose. The tests have to catch every one.</p>
        <p class="byline">Built and tested by <a href="https://github.com/yazidmuhd">Muhammad Yazid</a>, QA engineer, CTFL and CPRE certified.</p>
      </div>
      <div class="headline-result">
        <p class="big">{caught}<span>/{len(bugs)}</span></p>
        <p class="label">planted bugs caught by the tests</p>
        {hero_state}
        <p class="when">{e(when)}{', commit' + commit if commit else ''}</p>
      </div>
    </div>

    <section aria-labelledby="results-h">
      <h2 id="results-h">Results from this run</h2>
      <p class="intro">Every push to main runs all three suites in GitHub Actions and rebuilds this page from their output.</p>
      <dl class="results">{''.join(results)}</dl>
    </section>

    <section aria-labelledby="bugs-h">
      <h2 id="bugs-h">The four planted bugs</h2>
      <p class="intro">Each bug has a test that fails while the bug is still in the code. Those tests are marked
        as expected failures, so the build stays green. If anyone fixes a bug, its test passes unexpectedly and the
        build turns red until the test is updated.</p>
      <ul class="bugs">{''.join(bug_rows)}
      </ul>
    </section>

    <section aria-labelledby="cov-h">
      <h2 id="cov-h">What the API tests cover</h2>
      <p class="intro">The data integrity tests query PostgreSQL directly to check that every balance matches its transaction history.</p>
      <table>
        <thead><tr><th scope="col">Area</th><th scope="col" class="what">What is checked</th><th scope="col" class="num">Passed</th></tr></thead>
        <tbody>{''.join(area_rows) or '<tr><td colspan="3">No pytest results in this run.</td></tr>'}</tbody>
      </table>
    </section>

    <section aria-labelledby="more-h">
      <h2 id="more-h">Go deeper</h2>
      <div class="more">
        <div><h3>Results</h3><ul>
          <li><a href="report.html">Full pytest report</a></li>
          <li><a href="{e(run_url)}">This CI run</a></li>
        </ul></div>
        <div><h3>Test documents</h3><ul>
          <li><a href="{e(blob)}/docs/test-strategy.md">Test strategy</a></li>
          <li><a href="{e(blob)}/docs/test-plan.md">Test plan</a></li>
          <li><a href="{e(blob)}/docs/performance.md">Performance testing</a></li>
        </ul></div>
        <div><h3>Bug reports</h3><ul>
          {''.join(f'<li><a href="{e(blob)}/docs/bugs/{e(b["file"])}">{e(b["id"])}</a></li>' for b in sorted(bugs, key=lambda b: b["id"]))}
        </ul></div>
      </div>
    </section>
  </main>

  <footer>
    <p>Generated by GitHub Actions on every push to main. Every number on this page comes from that run.</p>
    <p>Python, FastAPI, PostgreSQL 16, pytest, Postman and Newman, k6, GitHub Actions.</p>
  </footer>
</div>
</body>
</html>
"""
    (out / "index.html").write_text(page, encoding="utf-8")
    print(f"Wrote {out / 'index.html'} ({'OK' if ok else '; '.join(problems)})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--artifacts", type=Path, default=Path("artifacts"))
    ap.add_argument("--out", type=Path, default=Path("site"))
    args = ap.parse_args()
    build(args.artifacts, args.out)
