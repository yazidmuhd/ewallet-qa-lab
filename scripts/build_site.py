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

CSS = """
:root {
  --bg: #ffffff; --bg-soft: #f6f7f9; --bg-head: #eef1f4;
  --ink: #1b1f24; --ink-2: #474f5a; --ink-3: #6a737d; --line: #d8dde3; --line-2: #e7eaee;
  --brand: #0b5d3b; --brand-ink: #ffffff; --brand-soft: #e8f3ed; --link: #0a58a8;
  --pass: #1a7f37; --pass-bg: #e6f4ea; --fail: #b3261e; --fail-bg: #fbeaea;
  --warn: #8a5a00; --warn-bg: #fff4dc; --muted-bg: #f0f1f3;
  --crit: #b3261e; --high: #b54708; --med: #8a5a00;
  --sans: "IBM Plex Sans", ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
  --mono: "IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; scroll-padding-top: 72px; }
body { margin: 0; background: var(--bg-soft); color: var(--ink); font: 400 16px/1.65 var(--sans); }
a { color: var(--link); text-underline-offset: 2px; }
a:hover { text-decoration-thickness: 2px; }
:focus-visible { outline: 2px solid var(--link); outline-offset: 2px; }
code { font: 400 .86em var(--mono); background: var(--muted-bg); border: 1px solid var(--line-2); border-radius: 3px; padding: 1px 5px; overflow-wrap: anywhere; }
svg { width: 1em; height: 1em; flex: none; vertical-align: -.125em; }

/* site bar */
.bar { position: sticky; top: 0; z-index: 10; background: var(--brand); color: var(--brand-ink); }
.bar-in { max-width: 1200px; margin: 0 auto; padding: 0 20px; height: 56px; display: flex; align-items: center; gap: 28px; }
.bar .site { color: inherit; text-decoration: none; font-weight: 700; font-size: 17px; letter-spacing: .01em; white-space: nowrap; }
.bar nav { display: flex; gap: 22px; margin-left: auto; font-size: 15px; }
.bar nav a { color: rgba(255,255,255,.88); text-decoration: none; white-space: nowrap; }
.bar nav a:hover { color: #fff; text-decoration: underline; }

/* layout: sidebar + article */
.page { max-width: 1200px; margin: 0 auto; padding: 24px 20px 64px; display: grid; grid-template-columns: 240px minmax(0, 1fr); gap: 28px; align-items: start; }
.toc { position: sticky; top: 80px; background: var(--bg); border: 1px solid var(--line); border-radius: 4px; padding: 16px 0; font-size: 14.5px; }
.toc h2 { font-size: 13px; font-weight: 600; text-transform: uppercase; letter-spacing: .06em; color: var(--ink-3); margin: 0 18px 8px; }
.toc ol { list-style: none; margin: 0; padding: 0; }
.toc a { display: block; padding: 6px 18px; color: var(--ink-2); text-decoration: none; border-left: 3px solid transparent; }
.toc a:hover { color: var(--brand); background: var(--brand-soft); border-left-color: var(--brand); }

article { background: var(--bg); border: 1px solid var(--line); border-radius: 4px; padding: 28px 40px 40px; min-width: 0; }
.crumbs { font-size: 14px; color: var(--ink-3); margin: 0 0 14px; }
.crumbs a { color: var(--ink-3); }
h1 { font-size: clamp(28px, 3.6vw, 36px); line-height: 1.2; font-weight: 700; margin: 0 0 10px; letter-spacing: -.01em; }
.meta { display: flex; flex-wrap: wrap; gap: 6px 18px; font-size: 14px; color: var(--ink-3); margin: 0 0 22px; padding-bottom: 18px; border-bottom: 1px solid var(--line-2); }
.meta b { color: var(--ink-2); font-weight: 600; }
.lead { font-size: 17.5px; color: var(--ink-2); margin: 0 0 24px; max-width: 70ch; }

/* latest result: the main block */
.latest { border: 1px solid var(--line); border-top: 4px solid var(--pass); border-radius: 4px; margin: 0 0 12px; }
.latest.bad { border-top-color: var(--fail); }
.latest-head { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 16px; padding: 16px 22px; background: var(--pass-bg); }
.latest.bad .latest-head { background: var(--fail-bg); }
.latest-head .label { font-size: 13px; font-weight: 600; text-transform: uppercase; letter-spacing: .06em; color: var(--ink-2); }
.verdict { font-size: 20px; font-weight: 700; color: var(--pass); display: inline-flex; align-items: center; gap: 8px; }
.latest.bad .verdict { color: var(--fail); }
.latest-head .when { margin-left: auto; font: 400 13.5px var(--mono); color: var(--ink-2); }
.latest-body { display: grid; grid-template-columns: repeat(4, 1fr); border-top: 1px solid var(--line); }
.stat { padding: 18px 22px; border-left: 1px solid var(--line-2); }
.stat:first-child { border-left: 0; }
.stat .n { font-size: 30px; font-weight: 700; line-height: 1.1; font-variant-numeric: tabular-nums; }
.stat .n small { font-size: 16px; font-weight: 500; color: var(--ink-3); }
.stat .t { font-size: 14px; color: var(--ink-2); margin-top: 4px; }
.stat.good .n { color: var(--pass); } .stat.bad .n { color: var(--fail); } .stat.muted .n { color: var(--ink-3); }
.actions { display: flex; flex-wrap: wrap; gap: 12px; padding: 16px 22px; border-top: 1px solid var(--line); background: var(--bg-soft); }
.btn { display: inline-flex; align-items: center; gap: 8px; padding: 10px 18px; border-radius: 4px; font-weight: 600; font-size: 15px; text-decoration: none; border: 1px solid var(--brand); }
.btn.primary { background: var(--brand); color: #fff; }
.btn.primary:hover { background: #084a2f; text-decoration: none; }
.btn.secondary { background: var(--bg); color: var(--brand); }
.btn.secondary:hover { background: var(--brand-soft); text-decoration: none; }

/* article sections */
section { margin-top: 40px; }
h2 { font-size: 24px; line-height: 1.3; font-weight: 700; margin: 0 0 12px; padding-bottom: 8px; border-bottom: 1px solid var(--line-2); }
h2 .num { color: var(--brand); margin-right: 6px; }
p { margin: 0 0 14px; }
.note { border-left: 4px solid var(--brand); background: var(--brand-soft); padding: 12px 16px; margin: 16px 0; font-size: 15px; border-radius: 0 4px 4px 0; }
.note b { color: var(--brand); }

.table-wrap { overflow-x: auto; margin: 16px 0 0; border: 1px solid var(--line); border-radius: 4px; }
table { width: 100%; border-collapse: collapse; font-size: 15px; }
caption { text-align: left; font-size: 14px; color: var(--ink-3); padding: 0 0 8px; }
th, td { text-align: left; padding: 11px 14px; border-bottom: 1px solid var(--line-2); vertical-align: top; }
thead th { background: var(--bg-head); font-weight: 600; font-size: 14px; color: var(--ink); border-bottom: 1px solid var(--line); white-space: nowrap; }
tbody tr:last-child > * { border-bottom: 0; }
tbody tr:nth-child(even) { background: #fafbfc; }
tbody th { font-weight: 600; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.show-sm { display: none; }
.mono { font-family: var(--mono); font-size: 14px; white-space: nowrap; }

.pill { display: inline-flex; align-items: center; gap: 5px; font-size: 13px; font-weight: 600; padding: 2px 9px; border-radius: 999px; white-space: nowrap; }
.pill.pass { color: var(--pass); background: var(--pass-bg); }
.pill.fail { color: var(--fail); background: var(--fail-bg); }
.pill.warn { color: var(--warn); background: var(--warn-bg); }
.pill.muted { color: var(--ink-3); background: var(--muted-bg); }
.sev { font-weight: 600; font-size: 14px; }
.sev-critical { color: var(--crit); } .sev-high { color: var(--high); } .sev-medium { color: var(--med); }
.sub { display: block; font-size: 13.5px; color: var(--ink-3); margin-top: 2px; }
.xf { color: var(--warn); font-size: 13px; display: block; }
.failn { color: var(--fail); font-size: 13px; display: block; }

ol.steps { margin: 0 0 14px; padding-left: 22px; }
ol.steps li { margin-bottom: 6px; }
.docs { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; margin-top: 16px; }
.docs div { border: 1px solid var(--line); border-radius: 4px; padding: 14px 18px; }
.docs h3 { font-size: 14px; text-transform: uppercase; letter-spacing: .05em; color: var(--ink-3); margin: 0 0 8px; font-weight: 600; }
.docs ul { margin: 0; padding-left: 18px; }
.docs li { margin: 4px 0; }

footer { border-top: 1px solid var(--line); background: var(--bg); color: var(--ink-3); font-size: 14px; }
footer .in { max-width: 1200px; margin: 0 auto; padding: 20px; }
footer p { margin: 0 0 4px; }

@media (max-width: 960px) {
  .page { grid-template-columns: 1fr; }
  .toc { display: none; }
  .bar nav { display: none; }
  .latest-body { grid-template-columns: repeat(2, 1fr); }
  .stat:nth-child(3) { border-left: 0; }
  .stat:nth-child(n+3) { border-top: 1px solid var(--line-2); }
  .docs { grid-template-columns: 1fr; }
}
@media (max-width: 600px) {
  .page { padding: 0 0 40px; }
  article { border-radius: 0; border-left: 0; border-right: 0; padding: 20px 18px 32px; }
  .latest-head .when { margin-left: 0; width: 100%; }
  .actions .btn { flex: 1 1 100%; justify-content: center; }
  .hide-sm { display: none; }
  .show-sm { display: block; margin-top: 4px; font-family: var(--sans); font-size: 13px; }
  th, td { padding: 10px 10px; }
}
@media print {
  .bar, .toc, .actions { display: none; }
  body { background: #fff; }
  .page { display: block; padding: 0; }
  article { border: 0; padding: 0; }
}
"""


def pill(kind: str, text: str, tick: bool = False) -> str:
    icon = '<svg aria-hidden="true"><use href="#tick"/></svg>' if tick else ""
    return f'<span class="pill {kind}">{icon}{e(text)}</span>'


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
    has_report = report_src.exists()
    if has_report:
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

    bug_tests = (py or {}).get("bug_tests", {})
    caught = sum(1 for b in bugs if any(t["state"] == "caught" for t in bug_tests.get(b["id"], [])))
    short = sha[:7]
    commit_link = f'<a href="{e(repo_url)}/commit/{e(sha)}" class="mono">{e(short)}</a>' if sha else "local build"

    # ----- latest result block -----
    def stat(n, small, text, good):
        cls = "good" if good else ("bad" if good is False else "muted")
        return f'<div class="stat {cls}"><div class="n">{n}<small>{small}</small></div><div class="t">{text}</div></div>'

    stats = [stat(caught, f" / {len(bugs)}", "planted bugs caught", caught == len(bugs) if py else None)]
    if py:
        stats.append(stat(py["passed"], f" / {py['passed'] + py['failed']}", "API and SQL tests passed", not py["failed"]))
    else:
        stats.append(stat("&ndash;", "", "API and SQL tests: not run", None))
    if nm:
        stats.append(stat(nm["assertions"] - nm["failed"], f" / {nm['assertions']}", "Postman assertions passed", not nm["failed"]))
    else:
        stats.append(stat("&ndash;", "", "Postman: not run", None))
    if k6 and k6["p95_transfer"] is not None:
        stats.append(stat(f"{k6['p95_transfer']:.0f}", " ms", "p95 transfer time under load", k6["thresholds_ok"]))
    else:
        stats.append(stat("&ndash;", "", "k6 load test: not run", None))

    verdict = ('<span class="verdict"><svg aria-hidden="true"><use href="#tick"/></svg>All checks passed</span>' if ok
               else f'<span class="verdict">Needs attention: {e("; ".join(problems))}</span>')
    report_btn = (f'<a class="btn primary" href="report.html"><svg aria-hidden="true"><use href="#doc"/></svg>Open the full test report</a>'
                  if has_report else "")

    # ----- suite summary table -----
    def suite_row(name, tool, result, detail, good):
        status = pill("pass", "Passed", True) if good else (pill("fail", "Failed") if good is False else pill("muted", "Not run"))
        return (f'<tr><th scope="row">{e(name)}</th><td class="hide-sm">{e(tool)}</td><td class="num">{result}</td>'
                f'<td class="hide-sm">{detail}</td><td>{status}</td></tr>')

    suites = [
        suite_row("API and SQL tests", "pytest on PostgreSQL 16",
                  f"{py['passed']} / {py['passed'] + py['failed']}" if py else "&ndash;",
                  f"{py['xfailed']} more tests are expected failures that catch the planted bugs" if py else "",
                  (not py["failed"]) if py else None),
        suite_row("API contract", "Postman, run by Newman",
                  f"{nm['assertions'] - nm['failed']} / {nm['assertions']}" if nm else "&ndash;",
                  f"{nm['requests']} requests" if nm else "", (not nm["failed"]) if nm else None),
        suite_row("Load smoke test", "k6",
                  f"{k6['p95_transfer']:.0f} ms p95" if k6 and k6["p95_transfer"] is not None else "&ndash;",
                  (f"{k6['requests']} requests, {k6['error_rate'] * 100:.2f}% errors; thresholds: transfer p95 under 500 ms, errors under 1%"
                   if k6 else ""), k6["thresholds_ok"] if k6 else None),
    ]

    # ----- bugs table -----
    bug_rows = []
    for b in bugs:
        tests = bug_tests.get(b["id"], [])
        if any(t["state"] == "xpass" for t in tests):
            status = pill("warn", "Test passed: bug may be fixed")
        elif tests:
            status = pill("pass", "Caught", True)
        else:
            status = pill("muted", "No result")
        names = "<br>".join(f"<code>{e(t['name'])}</code>" for t in tests) or "No result in this run"
        why = (b["why"][:1].upper() + b["why"][1:]) if b["why"] else ""
        bug_rows.append(
            f'<tr><td class="mono"><a href="{e(blob)}/docs/bugs/{e(b["file"])}">{e(b["id"])}</a><span class="sev show-sm sev-{e(b["severity"].lower())}">{e(b["severity"])}</span></td>'
            f'<td><a href="{e(blob)}/docs/bugs/{e(b["file"])}">{e(b["title"])}</a><span class="sub">{e(why)}</span></td>'
            f'<td class="hide-sm"><span class="sev sev-{e(b["severity"].lower())}">{e(b["severity"])}</span></td>'
            f'<td class="hide-sm">{names}</td><td>{status}</td></tr>')

    # ----- coverage table -----
    area_rows = []
    if py:
        for key, (name, what) in AREAS.items():
            a = py["areas"].get(key)
            if not a:
                continue
            n = a["xfailed"]
            extra = f'<span class="xf">+{n} bug test{"s" if n != 1 else ""}</span>' if n else ""
            fail = f'<span class="failn">{a["failed"]} failed</span>' if a["failed"] else ""
            area_rows.append(f'<tr><th scope="row">{e(name)}</th><td>{e(what)}</td>'
                             f'<td class="num">{a["passed"]}{extra}{fail}</td></tr>')

    bug_links = "".join(f'<li><a href="{e(blob)}/docs/bugs/{e(b["file"])}">{e(b["id"])}: {e(b["title"])}</a></li>'
                        for b in sorted(bugs, key=lambda b: b["id"]))

    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Wallet QA Lab: latest test results</title>
<meta name="description" content="Latest test results for Wallet QA Lab, an e-wallet API with four planted bugs, tested with pytest, SQL, Postman and k6 by Muhammad Yazid.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>{CSS}</style>
</head>
<body>
<svg width="0" height="0" style="position:absolute" aria-hidden="true">
  <symbol id="tick" viewBox="0 0 16 16"><path d="M3.5 8.5l3 3 6-7" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></symbol>
  <symbol id="doc" viewBox="0 0 16 16"><path d="M4 1.5h5l3.5 3.5v9.5h-8.5zM9 1.5V5h3.5M6 8.5h4.5M6 11h4.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></symbol>
  <symbol id="run" viewBox="0 0 16 16"><path d="M8 1.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM6.5 5.5l4 2.5-4 2.5z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></symbol>
  <symbol id="code" viewBox="0 0 16 16"><path d="M5.5 4.5L2 8l3.5 3.5M10.5 4.5L14 8l-3.5 3.5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></symbol>
</svg>

<header class="bar">
  <div class="bar-in">
    <a class="site" href="./">Wallet QA Lab</a>
    <nav aria-label="Site">
      <a href="#latest">Latest results</a>
      <a href="#bugs">Planted bugs</a>
      <a href="#coverage">Coverage</a>
      <a href="#documents">Documents</a>
      <a href="{e(repo_url)}">GitHub</a>
    </nav>
  </div>
</header>

<div class="page">
  <aside class="toc" aria-label="On this page">
    <h2>On this page</h2>
    <ol>
      <li><a href="#latest"><b>Latest test results</b></a></li>
      <li><a href="#suites">1. Results by suite</a></li>
      <li><a href="#bugs">2. Planted bugs</a></li>
      <li><a href="#coverage">3. Coverage by area</a></li>
      <li><a href="#method">4. How the tests work</a></li>
      <li><a href="#documents">5. Documents</a></li>
    </ol>
  </aside>

  <article>
    <p class="crumbs"><a href="{e(repo_url)}">ewallet-qa-lab</a> &rsaquo; Test results</p>
    <h1>Wallet QA Lab: Latest Test Results</h1>
    <div class="meta">
      <span><b>Run:</b> {e(when)}</span>
      <span><b>Commit:</b> {commit_link}</span>
      <span><b>Author:</b> <a href="https://github.com/yazidmuhd">Muhammad Yazid</a>, QA engineer (CTFL, CPRE)</span>
    </div>

    <p class="lead">Wallet QA Lab is an e-wallet API with four bugs planted on purpose. This page shows the result of
      the latest test run: whether the tests caught every bug, and whether everything else passed.</p>

    <div class="latest{'' if ok else ' bad'}" id="latest">
      <div class="latest-head">
        <span class="label">Latest run</span>
        {verdict}
        <span class="when">{e(when)}</span>
      </div>
      <div class="latest-body">{''.join(stats)}</div>
      <div class="actions">
        {report_btn}
        <a class="btn secondary" href="{e(run_url)}"><svg aria-hidden="true"><use href="#run"/></svg>View this CI run</a>
        <a class="btn secondary" href="{e(repo_url)}"><svg aria-hidden="true"><use href="#code"/></svg>Source code</a>
      </div>
    </div>

    <section id="suites" aria-labelledby="suites-h">
      <h2 id="suites-h"><span class="num">1.</span>Results by suite</h2>
      <p>GitHub Actions runs three test suites on every push to <code>main</code>, then rebuilds this page from their output.
        Every number here comes from that run.</p>
      <div class="table-wrap"><table>
        <thead><tr><th scope="col">Suite</th><th scope="col" class="hide-sm">Tool</th><th scope="col" class="num">Result</th><th scope="col" class="hide-sm">Details</th><th scope="col">Status</th></tr></thead>
        <tbody>{''.join(suites)}</tbody>
      </table></div>
    </section>

    <section id="bugs" aria-labelledby="bugs-h">
      <h2 id="bugs-h"><span class="num">2.</span>Planted bugs</h2>
      <p>Each bug has a written report and a test that fails while the bug is still in the code. Bugs are listed by severity.</p>
      <div class="table-wrap"><table>
        <thead><tr><th scope="col">ID</th><th scope="col">Bug</th><th scope="col" class="hide-sm">Severity</th><th scope="col" class="hide-sm">Test that catches it</th><th scope="col">Status</th></tr></thead>
        <tbody>{''.join(bug_rows)}</tbody>
      </table></div>
      <div class="note"><b>Note:</b> the bug tests are marked <code>xfail(strict=True)</code>, so the build stays green while
        the bugs are known. If anyone fixes a bug, its test passes unexpectedly and the build turns red until the test and
        the bug report are updated.</div>
    </section>

    <section id="coverage" aria-labelledby="cov-h">
      <h2 id="cov-h"><span class="num">3.</span>Coverage by area</h2>
      <p>Passed tests per area of the API in this run. The data integrity tests query PostgreSQL directly to check that every
        balance matches its transaction history.</p>
      <div class="table-wrap"><table>
        <thead><tr><th scope="col">Area</th><th scope="col">What is checked</th><th scope="col" class="num">Passed</th></tr></thead>
        <tbody>{''.join(area_rows) or '<tr><td colspan="3">No pytest results in this run.</td></tr>'}</tbody>
      </table></div>
    </section>

    <section id="method" aria-labelledby="method-h">
      <h2 id="method-h"><span class="num">4.</span>How the tests work</h2>
      <ol class="steps">
        <li><b>API tests (pytest)</b> call every endpoint with valid, invalid and boundary inputs, such as top-ups of
          RM9.99 and RM10.00, and a daily transfer total of exactly RM5,000.00.</li>
        <li><b>Security tests</b> use expired, tampered and forged tokens, and check that one user cannot see another user's data.</li>
        <li><b>SQL checks</b> run after money moves: every balance equals its ledger, and every transfer has a matching debit and credit.</li>
        <li><b>Postman (Newman)</b> runs the same API flow as a collection, the way a tester would by hand.</li>
        <li><b>k6</b> runs a short load test on the transfer flow, with limits on p95 response time and error rate.</li>
      </ol>
    </section>

    <section id="documents" aria-labelledby="docs-h">
      <h2 id="docs-h"><span class="num">5.</span>Documents</h2>
      <div class="docs">
        <div><h3>Results</h3><ul>
          {'<li><a href="report.html">Full pytest report</a></li>' if has_report else ''}
          <li><a href="{e(run_url)}">This CI run</a></li>
        </ul></div>
        <div><h3>Test documents</h3><ul>
          <li><a href="{e(blob)}/docs/test-strategy.md">Test strategy</a></li>
          <li><a href="{e(blob)}/docs/test-plan.md">Test plan</a></li>
          <li><a href="{e(blob)}/docs/performance.md">Performance testing</a></li>
        </ul></div>
        <div><h3>Bug reports</h3><ul>{bug_links}</ul></div>
      </div>
    </section>
  </article>
</div>

<footer><div class="in">
  <p>Generated by GitHub Actions on every push to main. Every number on this page comes from that run.</p>
  <p>Python, FastAPI, PostgreSQL 16, pytest, Postman and Newman, k6, GitHub Actions.</p>
</div></footer>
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
