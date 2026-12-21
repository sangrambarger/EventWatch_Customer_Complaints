#!/usr/bin/env python3
"""Load every dashboard page and report exceptions or empty renders. No screenshots.

`validate.py` checks the data and the workbook; nothing checked the app itself. A
silently broken chart shipped here once -- `chart()` was called with its title in
the `value_col` position, so most bar charts rendered "Chart cannot be rendered
because required fields are missing" instead of failing loudly. That was only
caught by looking at a screenshot. This script catches that class of bug by reading
the DOM instead, which costs a fraction of the tokens an image does.

Starts Streamlit against the local CSV, clicks each page, and asserts:
  - no Streamlit exception container is present
  - no in-app error text ("cannot be rendered", "required fields are missing", ...)
  - each page renders the number of charts/tables it should

Usage:
  python3 scripts/smoke_app.py            # starts and stops Streamlit itself
  python3 scripts/smoke_app.py --port 8502
Requires playwright with chromium available (PLAYWRIGHT_BROWSERS_PATH honoured).
Exits non-zero if any page has a problem.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CHROMIUM = "/opt/pw-browsers/chromium"

# page -> (minimum charts, minimum tables). A page that should draw a chart but
# renders zero is the exact symptom of the bug this script exists to catch.
# These counts move with the DATA, not only with the code: the Executive Summary and
# Root cause each draw one card and one driver chart per root cause that carries at
# least one confirmed miss. The owner's October rulings moved all four Process misses
# to Product or People, so Process carries none and both pages draw one chart fewer.
# Lowering a minimum here is only correct once you have confirmed the missing chart is
# a real absence in the data -- otherwise it is a gate being filed down to pass.
EXPECTED: dict[str, tuple[int, int]] = {
    # 9/7 before the donuts and Nature of complaints left: the two rings and their two
    # tables, and Nature's chart and table. Both numbers came DOWN by exactly what the
    # two blocks drew, and one of those blocks moved rather than went -- Analysis is up
    # by Nature's 1 and 1 in the same commit, which is what says it was moved and not
    # lost.
    # Still 7 charts, and the churn underneath is the point: the event-type block went
    # from two near-identical ranked bars to one, and the trend line -- the dashboard's
    # first time-series chart -- took the freed slot. The 5th table is that trend's
    # months. The Sankey replaced the funnel bars one-for-one and draws no table: its
    # splits are a computed caption, because a table of them would be the cards a third
    # time in a fourth place.
    #
    # 8 now: the Sankey became TWO nested rings side by side, so one chart became two.
    # Tables are unchanged at 5 -- the rings draw none either, and their four equations
    # ride in one computed caption for the same reason the Sankey's did.
    #
    # Tables 5 -> 6 and Analysis 18 -> 19: "Errors in the bulletins we sent", the 17
    # complaints that section 5 does not cover. It adds NO chart on either page -- the
    # pills are HTML chips, not a plot -- so the chart counts are unchanged, which is
    # itself the check that nothing was quietly redrawn as plotly.
    # Tables 8 -> 9 here and 20 -> 21 on Analysis: "which kinds of event never
    # arrived", the source-gap against keyword-gap split by event type, added
    # inside the country section. It is ONE renderer on two pages, so the pair of
    # increments is the matched check -- a lone one would mean the block landed on
    # one page only, which for a shared renderer is a bug rather than a design.
    # Charts 11 -> 12 here and 12 -> 13 on Analysis, in a later commit: the same
    # block gained its picture, a heatmap of the two gaps by event type. A SECOND
    # matched pair, and the two pairs together are what say the chart and its table
    # are one block on two pages. A chart increment with no table increment beside it
    # would mean a ranked bar had been added to a section that already carries two.
    "Executive Summary": (12, 9),
    # **This number tracks whether ANY row is `Pending`, and it moved twice in one
    # day.** The sixth table is "Under investigation", which renders only while some
    # row carries `Short Term Fix Status = Pending`; with none left, `records.py` draws
    # its `st.info` fallback instead.
    #
    # 6 -> 5 on 26-Oct-2026 when the owner closed the last four Pending rows. 5 -> 6 on
    # 05-Nov-2026 when EAO-59 landed Pending. 6 -> 5 again hours later when its RCA was
    # shared. 5 -> 6 the same day when EAO-58 and EAO-61 went in Pending, awaiting
    # Engineering.
    #
    # **Do not read a lowering here as a gate being filed down, and do not read a
    # raising as a new block.** Check the Pending count against the tracker and move
    # the number to match -- it is a property of the data on the day, not of the page.
    "All customer emails": (0, 6),
    # Analysis is the merge of Root cause (4 charts, 12 tables) and Top customer
    # complaints (5, 5), plus Nature of complaints (1, 1) off the Executive Summary.
    # The minimum is their sum, because nothing was dropped in either move -- only the
    # duplicate page heading. If this number ever has to come DOWN, confirm the missing
    # block is a real absence before lowering it.
    "Analysis": (13, 21),
}

# Streamlit renders an expander as <details>; collapsed, its contents lay out at zero
# height and `innerText` reads empty, so a gate would go on passing while silently
# checking none of the rows inside. CLAUDE.md records that as the reason the monthly
# table was a scroll box rather than an expander -- the tables are expanders now, so
# this is the line that condition always required. Re-run after each poll, because a
# Streamlit rerun rebuilds the element and loses the flag.
OPEN_EXPANDERS = "document.querySelectorAll('details').forEach(d => {d.open = true})"

ERROR_TEXT = [
    "Traceback", "StreamlitAPIException", "KeyError", "ValueError", "AttributeError",
    "cannot be rendered", "required fields are missing",
    "could not be loaded",
]


def wait_for_server(url: str, timeout: int = 60) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(1)
    return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8599)
    ap.add_argument("--keep-running", action="store_true", help="leave Streamlit up after the run")
    args = ap.parse_args()
    url = f"http://localhost:{args.port}"

    # No secrets are written: the app resolves the tracker sitting next to app.py on
    # its own, which is the same zero-config path a Streamlit Cloud deploy takes. If
    # that discovery regresses, this smoke test fails, which is the point.
    proc = subprocess.Popen(
        [sys.executable, "-m", "streamlit", "run", "app.py",
         "--server.headless", "true", "--server.port", str(args.port)],
        cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
    )
    try:
        if not wait_for_server(url):
            print(f"FAIL — Streamlit did not come up on {url}")
            return 1
        return run_checks(url)
    finally:
        if not args.keep_running:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


def dialog_problems(page) -> list[str]:
    """Open a month panel, dismiss it, then open a card panel, on one page load.

    Every check above this one loads a page and counts what it drew. Nothing clicked
    anything, so the two `st.dialog` panels on the Executive Summary -- which exist
    only after a click -- were outside the gate entirely, and a crash in them reached
    the deployed dashboard: a plotly selection is sticky, so a month clicked once went
    on being reported on every later rerun, and the next card click opened a second
    dialog in the same script run. Streamlit permits one and raises
    `StreamlitInvalidLayoutContextError`, which took the whole page down.

    The sequence is the point, not either click on its own. Each opens cleanly in
    isolation; only month-then-card reproduces it, so the check has to carry both in
    that order against one session's state.
    """
    out: list[str] = []
    try:
        page.get_by_text("Executive Summary", exact=True).first.click()
    except Exception as exc:
        return [f"dialogs: Executive Summary not reachable ({type(exc).__name__})"]
    page.wait_for_timeout(2500)

    # Scoped to the month chart's own widget key, NOT to "the third bar on the page".
    # It was the latter, and a chart landing above the month chart silently re-pointed this
    # check at a segment that opens no dialog -- the click timed out and took the whole
    # gate down with it. An index into every bar on a page is a selector that any new
    # chart breaks; `st-key-monthly-stack` is the container Streamlit builds from the
    # chart's own key, so only renaming that key can move it.
    bars = page.locator('[class*="st-key-monthly-stack"] .js-plotly-plot .barlayer .point')
    if not bars.count():
        return ["dialogs: no month bars to click on Executive Summary"]
    bars.nth(2).click(force=True)
    page.wait_for_timeout(3000)
    if not page.locator('[role="dialog"]').count():
        out.append("dialogs: clicking a month opened no panel")
    page.keyboard.press("Escape")
    page.wait_for_timeout(2000)

    cards = page.locator('[class*="st-key-kpi"] button')
    if not cards.count():
        return out + ["dialogs: no KPI card buttons on Executive Summary"]
    cards.first.click()
    page.wait_for_timeout(3000)

    if page.locator('[data-testid="stException"]').count():
        line = next((l for l in page.inner_text("body").split("\n")
                     if "Error" in l), "exception container")
        out.append(f"dialogs: month-then-card raised -- {line[:140]}")
    elif not page.locator('[role="dialog"]').count():
        out.append("dialogs: clicking a card after a month opened no panel")

    status = "ok" if not out else "; ".join(s.split(": ", 1)[1] for s in out)
    print(f"{'Card and month dialogs':34s} {'':16s}{status}")
    return out


def run_checks(url: str) -> int:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("FAIL — playwright is not installed (pip install playwright)")
        return 1

    problems: list[str] = []
    with sync_playwright() as p:
        launch = {"executable_path": CHROMIUM} if os.path.exists(CHROMIUM) else {}
        browser = p.chromium.launch(**launch)
        page = browser.new_page(viewport={"width": 1440, "height": 1200})
        page.goto(url, wait_until="networkidle", timeout=45000)
        page.wait_for_timeout(2500)

        for name, (min_charts, min_tables) in EXPECTED.items():
            try:
                page.get_by_text(name, exact=True).first.click()
            except Exception as exc:
                # A missing nav item is usually a symptom, not the fault. `app.py` stops
                # before drawing the sidebar when PAGES and RENDERERS disagree, so every
                # page then reports "nav item not found" and the real message -- which is
                # sitting on the screen -- goes unread. Report what the page actually
                # says before falling back to the click failure.
                said = sorted({t for t in ERROR_TEXT if t in page.inner_text("body")})
                if said:
                    problems.append(f"{name}: page is showing {said}, nav never rendered")
                else:
                    problems.append(f"{name}: nav item not found ({type(exc).__name__})")
                continue
            # Poll until the page has drawn what it owes, rather than sleeping a fixed
            # 1800ms and counting whatever happened to exist. That fixed wait was a
            # measurement bug waiting to fire, and it fired: at 119 rows Root cause
            # reported 11 tables of 12 on every run, reproducibly, and a 9-second wait
            # showed all twelve present. A gate that fails because the data grew is a
            # gate that gets ignored. Polling also keeps the fast pages fast -- it
            # returns the moment the counts are met, so only a page that genuinely
            # falls short pays the full deadline.
            # The settle wait stays: Streamlit swaps the page body a beat after the
            # click, and polling straight away reads the PREVIOUS page's DOM. Dropping
            # it made every page pass against its predecessor's counts -- Monthly trend
            # reporting the Executive Summary's 10 charts and 7 tables -- which is a
            # gate that passes on stale content, strictly worse than the short wait it
            # replaced. Settle first, then poll for the render to finish.
            page.wait_for_timeout(1800)
            page.evaluate(OPEN_EXPANDERS)
            charts = tables = 0
            deadline = time.time() + 12
            while True:
                charts = page.locator(".js-plotly-plot").count()
                tables = page.locator("table.excel-table").count()
                if (charts >= min_charts and tables >= min_tables) or time.time() > deadline:
                    break
                page.wait_for_timeout(300)
                page.evaluate(OPEN_EXPANDERS)

            exceptions = page.locator('[data-testid="stException"]').count()
            body = page.inner_text("body")
            hits = sorted({t for t in ERROR_TEXT if t in body})

            issues = []
            if exceptions:
                issues.append(f"{exceptions} exception container(s)")
            if hits:
                issues.append(f"error text {hits}")
            if charts < min_charts:
                issues.append(f"{charts} chart(s), expected >= {min_charts}")
            if tables < min_tables:
                issues.append(f"{tables} table(s), expected >= {min_tables}")

            status = "ok" if not issues else "; ".join(issues)
            print(f"{name:34s} charts={charts:2d} tables={tables:2d}  {status}")
            if issues:
                problems.append(f"{name}: {status}")

        problems += dialog_problems(page)
        browser.close()

    if problems:
        print(f"\nFAIL — {len(problems)} page(s) with problems:")
        for p_ in problems:
            print(f"  ✗ {p_}")
        return 1
    print(f"\nPASS — {len(EXPECTED)} pages rendered with no exceptions or empty charts.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
