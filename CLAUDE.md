# EventWatch Customer Complaints

Streamlit dashboard over a complaint tracker that exists in two synced forms:
`customer_tracker.csv` (preferred source) and `EventWatch_Customer_Complaints_2026.xlsx`
(Data sheet + a live Dashboard).

`app.py` hardcodes no owner, repo or branch. `data_sources()` resolves, in order:
`GITHUB_CSV_URL`/`GITHUB_WORKBOOK_URL` (secret or env), then the data files sitting
next to `app.py` (the zero-config path a Streamlit Cloud deploy takes), then a raw URL
built from `GITHUB_REPO` + `GITHUB_BRANCH`. `scripts/smoke_app.py` deliberately writes
no secrets so it exercises that middle path.

## The shape of the code

`app.py` is **61 lines** and holds no logic: configuration, the data load, the one shared
filter call, navigation, and a dict from page name to page module. It was 3,389 lines,
which is why nobody could find the rule behind a figure without reading the lot.

| Module | What lives there |
| --- | --- |
| `dashboard/config.py` | titles, `PAGES`, `DESCRIPTIONS`, `NAV_GROUPS`, where the data sits |
| `dashboard/styles.py` | `CSS`, `NAV_CSS`, `RED_BLUE`, `BLUE_RAMP`, `ROOT_COLOURS`, `esc()` |
| `dashboard/taxonomy.py` | `PLAIN_SUBTYPE`, `OWNED_SUBTYPE`, `failure_label`, `DRIVERS`, `REASON_CATEGORIES`, `owner_pills` |
| `dashboard/data.py` | `data_sources()`, `load_data()` |
| `dashboard/filters.py` | `sidebar_filters()`, `date_filter()`, `customer_names()` |
| `dashboard/metrics.py` | every number: miss buckets, exposure, totals, trend windows, reconciliation |
| `dashboard/components.py` | cards, tables, charts, page furniture -- drawing only, no arithmetic |
| `dashboard/staging.py` | the All customer emails entry form and its session rows |
| `dashboard/sections.py` | the `render_*` sections the summary and the internal pages share |
| `dashboard/pages/` | one module per page, each exposing `render(df, filtered, selected_page)` |

**The import graph is strictly one-way** and there is no cycle:

```
config -> styles -> taxonomy -> filters -> metrics -> components -> staging
                         \__________________________________________> sections -> pages
```

Two placements are load-bearing rather than tidy. `esc()` sits in `styles` because
`owner_pills()` is the one function that writes HTML into a cell, and it belongs with the
classification vocabulary in `taxonomy`; putting `esc` in `components` would make
`taxonomy` import from `components` and close a loop. `source_page()` sits in `sections`,
not `components`, because it calls the section renderers -- in `components` it dragged
`sections` back in the other direction. **If a new import makes the graph bidirectional,
the symbol is in the wrong module; move the symbol, do not add a function-local import.**

**`dashboard/pages/` is inside the package on purpose.** Streamlit auto-discovers a
`pages/` directory sitting **next to the entry point** and turns every file in it into a
page of its own, which would draw a second navigation beside the one `PAGES` builds.
Inside the package it is an ordinary module directory and Streamlit never looks at it.
Do not move it to the repository root.

**`APP_DIR` is `Path(__file__).resolve().parent.parent`, and the second `.parent` is the
whole point.** `data_sources()` looks for the tracker beside the *entry point*, which is
the zero-config path a Streamlit Cloud deploy takes. Written the obvious way inside
`dashboard/config.py` it points at `dashboard/`, finds nothing, and every page renders
"No data source found" -- which is exactly what happened on the first run of the
refactored app, and what `smoke_app.py` caught.

**`validate.py` and `audit_pages.py` import from `dashboard.taxonomy`, not from `app.py`.**
They used to do `from app import REASON_CATEGORIES`, which executed the entire Streamlit
application to read a dict. One copy of each map, and a gate that no longer has to boot a
web app to check a value.

**The refactor was proved, not asserted.** Before it, the rendered text of all seven pages
and the sidebar was captured from the DOM -- 171 KB -- and all four gates were recorded.
After it, both were identical byte for byte. **Any further structural change here should
clear the same bar**: snapshot the pages first, refactor, diff. A green gate alone does
not prove a layout or a wording survived.

**The tracker read is cached; the sidebar lines around it are not.**
`read_tracker(src, fingerprint)` carries `@st.cache_data` and is deliberately free of
Streamlit calls -- a cached function replays the elements written inside it, so caching
`load_data()` whole would have made the cache responsible for the five sidebar lines as
well as the data. Streamlit reruns the whole script on every click, so before this every
interaction re-read and re-parsed the file: ~10ms against a local checkout, and a full
HTTP round trip on a deploy whose source is a URL, paid on every filter change, every
page click and every keystroke in the search box. Measured after: 1.6ms.

**`source_fingerprint()` is `(mtime, size)`, and it is why the cache is safe to keep.**
The source path alone never changes, so without it a tracker edited on disk would go on
serving whatever the process first read -- and `audit_pages.py` and `smoke_app.py` would
check a stale frame. A URL has nothing cheap to fingerprint and caches for the life of
the process, which is what a Cloud deploy wants: a redeploy restarts it.

**The sidebar's fifth line is the build stamp, and `BUILD_SHA` is read once at import
on purpose.** Streamlit Cloud's hot update path (`Pulling code changes -> Updated app!`)
pulls the new files but does not reliably re-import package modules, so the process can
serve code days behind the repository: three merges landed, the files were on the
server, and the page went on drawing the commit the process had loaded. Nothing on
screen said so, and it cost an hour to establish from the outside -- diffing rendered
strings against `git log -S` -- because the sidebar said which *data* was loaded and
nothing said which *code* was.

Reading the sha when the sidebar draws would read the **disk**, which after a hot pull
is the new commit while the running modules are old, so the stamp would be freshest
exactly when it is lying. `config.BUILD_SHA` is therefore what this process loaded and
`head_sha()` is what the checkout holds now; `build_note()` compares them and the
sidebar prints a **warning** rather than a caption when they disagree, because at that
point no amount of reloading the tab helps and only a restart does. Its one limit,
stated rather than papered over: `config` is the module whose import time is recorded,
so a reload that refreshed it while leaving `sections` stale would read current and
still be wrong -- in the failure actually seen nothing reloaded at all, which is the
case it catches. Two plain-text reads of files git maintains, no subprocess and no
network: `app.py` makes neither and a build stamp is not the place to start.

## Run these before exploring by hand

```bash
python3 scripts/validate.py                 # data + workbook integrity, exits non-zero on failure
python3 scripts/smoke_app.py                # loads all 7 pages, flags exceptions/empty charts
python3 scripts/jira_sync.py                # EAO tickets vs tracker, prints only the delta
python3 scripts/jira_sync.py --describe EAO-7 EAO-9   # bodies, when prose judgement is needed
python3 scripts/refresh_caches.py --dry-run # what in the workbook has drifted from the CSV
python3 scripts/refresh_caches.py           # rewrite the drifted caches
python3 scripts/sort_tracker.py Jul Aug     # put those months back in date order, both files
python3 scripts/sort_tracker.py --all       # ...or the whole tracker
python3 scripts/selftest.py                 # prove each validate.py rule still fires
python3 scripts/audit_pages.py              # every rendered figure vs the tracker, page by page
python3 scripts/export_definitions.py       # regenerate definitions.json from the workbook sheet
python3 scripts/append_row.py --json r.json # add one record to the CSV and the Data sheet together
python3 scripts/update_row.py --json c.json # change fields on records already in both files
python3 scripts/delete_row.py --json d.json # remove records from both files, renumbering the sheet
python3 scripts/add_definition.py --json t.json # document a new taxonomy value on the Definitions sheet
```

`validate.py` covers every bug class that has actually shipped here: characters decayed
to `?` (both shapes — beside a letter, and standing alone between words where an arrow
was lost), records sitting in the wrong month, a status value the Dashboard's fixed
tables don't list (so it silently drops from a chart total), a month with records but no
row in the monthly trend block, CSV/workbook drift on **any** shared column, stripped
dynamic-array metadata, stale caches, a `ComplaintTracker` table ref left short after an
append (which silently undercounts every Dashboard COUNTIFS), Data rows appended in
a different font, the same complaint logged twice, a tracker column with no row in the
workbook's own data dictionary, a resolution date that contradicts
its own record (dated but still `Pending`, or dated before the record was raised --
a negative cycle time), an enumerated *value* in use with no row in that
dictionary (six event types, four reason labels and the `Pending` fix status were all
in circulation undefined), a `DefinitionsTable` ref left short after an append, and a
`ComplaintTracker[...]` reference on any sheet
naming a column that no longer exists (which turns the Management Readout -- twelve
formulas, no cached values -- into #REF! on next open). Read its output instead of re-deriving the checks.

`selftest.py` is why you can trust that list. It breaks the data on purpose, one fault
per failure mode (21 fixtures over 20 rules), and asserts the rule blocks — a validator nobody has watched fail is a
validator nobody should trust. Two checks here were silent no-ops when first written,
and the mojibake pattern passed clean for months over four corrupted cells because its
regex needed a letter beside the `?` and the real corruption had spaces both sides.
Add a rule to `validate.py`, add a case to `selftest.py`. A **warning**-level rule needs
its fixture asserted differently: the exit code stays 0, and mere presence of the warning
proves nothing when the rule already fires on the real data -- so the case carries
`"warn"` and `selftest.py` compares the count the warning reports against the baseline's.
Written the obvious way, the `cause_agreement` fixture passed with its fault commented
out.

`refresh_caches.py` (with `dashboard_calc.py`) re-derives every cached value in the
workbook from the CSV, by reading each Dashboard cell's own formula -- COUNTIFS, the
`LET`/`TAKE` arrays, the `ANCHORARRAY` columns -- and evaluating it. It rewrites the
six chart `<numCache>`/`<strCache>` blocks and the three dynamic-array spill regions,
including an array's `ref` and its Total-row styling when the array has grown. Nothing
about the layout is hardcoded; move a block or add a row and the values still come from
the formula that row carries. `validate.py` calls its `audit()` and fails if anything
is stale, so this is a gate, not a habit. It is idempotent -- a second run reports
nothing.

Why it matters even though `fullCalcOnLoad` is set: Excel recalculates on open, so the
caches are not what *Excel* reads. They are what everything else reads -- GitHub's xlsx
preview, a Google Sheets or LibreOffice import, `openpyxl(data_only=True)`, a file
manager's preview pane. Four of six charts and all three Top Customers columns were
showing the pre-EAO 80-row figures against a 93-row tracker before this landed.

`sort_tracker.py` is the fix for `validate.py`'s `row_order` warning. Rows get appended
in triage order, not event order, so the tracker drifts; this re-sorts a chosen set of
records by date across the CSV and the Data sheet together. Records are sorted among
the positions they already occupy, so naming two months never disturbs the rest. It
moves whole rows, so a highlight fill (`fillId=2` -- rows a human has flagged, e.g.
Data row 55) travels with its record, and it rewrites the CSV line-by-line rather than
re-serialising it, so quoting stays byte-identical and the diff shows only what moved.
It also restyles cells appended in the wrong font: sorting scatters them, turning a
tidy odd-looking block at the bottom into odd-looking rows throughout.

`append_row.py` is the only supported way to add a record. Appending by hand is the
most error-prone edit here and has gone wrong before: the workbook's column order is
not the CSV's -- `Jira Key` is the third CSV column and column W on the sheet -- so a
positional write lands one column off and only the full-width `parity` check notices.
`ComplaintTracker`'s ref must grow with the row or every Dashboard COUNTIFS silently
undercounts. `Month` is `Sep 2026` in the CSV and a first-of-month serial on the sheet,
while `Reporting Month` is an inline string in both. The script reads the sheet's own
header row for column order, derives Month / Reporting Month / Month_Sort / Number of
Customers / Routed To, refuses to write unless all ten required fields are present, and
writes both files or neither. It deliberately does not refresh caches: run
`refresh_caches.py` then `validate.py` after.

`update_row.py` is its counterpart, for the edit that always follows. A row is staged
from an open ticket before anyone knows why the event was missed, and the answer lands
days later in a comment: EAO-41 and EAO-42 were both staged as `Source Coverage` misses
and both turned out to be keyword gaps in the same bankruptcy algorithm, a week apart.

**The staging default is `Keyword Update`, not `Source Coverage`, on a bankruptcy,
insolvency or utility miss** -- changed on the owner's call after the old default went
0 for 3 (EAO-41, EAO-42, EAO-52, all three a keyword gap in the algorithm). **Its record
since is five right and two wrong**: those three, plus both EAO-54 rows, against EAO-53
and the BorgWarner / Tecmaplast insolvency of 18-Nov-2026, where the owner established
that the vendor had been asked to add the sources -- the EAO-53 shape exactly. It is a
good default and it is not a law -- this line said it had been right every time it was
tested, which stopped being true the moment EAO-53 closed, and a rule that cannot record
its own exception is a rule nobody can check. **Both exceptions are source gaps caught
the same way**, by somebody asking whether the carrying outlet is monitored rather than
reading non-capture as a cause.

**`Source Coverage` means the story never arrived at all**, so reach for it only where
the evidence says the feed was not received. Two cases are what that evidence looks
like: the Bombardier / STELIA thread ("the feed associated with that URL has not been
received by our application"), and **EAO-53**, where engineering wrote "Neither of the
sources is part of the vendor's network. We have requested them to add it." Either way
the Comments say the `Sub-type` is a staging guess, because it is one.

**Non-capture is a symptom, not a cause, and this is where the sub-type is most often
got wrong.** `Source Coverage` and `Keyword Update` produce the identical symptom --
nothing in the system, nothing shown to the customer -- so a finding that "neither the
exact titles nor similar articles were found for that date window" settles nothing by
itself. **One question separates them: was the carrying outlet monitored.** Monitored
means the article arrived and the matching terms missed it, which is a keyword gap;
not monitored means it never arrived, which is a source gap. Ask that before filing
either, and record the answer in `RCA Details` with the reason it is not the other one.

**The two EAO-54 rows are the first where that question was actually asked**, rather
than the cause being inferred from the symptom. Belden raised one ticket covering a
Reuters report on gallium and germanium under Chinese export curbs and a DigiTimes
report on GaAs and InP epiwafer prices; the owner confirmed both outlets are in the
monitoring network, which ruled out a source gap and established the keyword gap
positively. It took two corrections to get there -- the row was filed `Source Coverage`
on a reading of "the sources were not captured" that the owner then narrowed -- and that
is the round trip the question above is meant to save.

**EAO-51 is the case that shows how far a staged guess can travel, and that the owner
ends it.** It was staged `Product` / `Source Coverage`, corrected to `People` / `Review`
on one engineer's comment, corrected again to `Product` / `Keyword Update` on the owner's
reading of the overall miss, and settled by the owner as a **People issue**: `People` /
`Review`, routed to EventWatch Ops, focus `WarRoom & Decision Validation`. Four rounds on
one row. None of the intermediate guesses was evidence; the investigation never concluded
and still has not -- EAO-51 is `Sent to PM` with no resolution, and three of the four
articles are unaccounted for.

What settled it is the analyst-overlooked test, not the count of failures. Engineering
traced the one article that *was* captured (undercodenews) to a cluster later marked
`Not Impactful`, and the owner confirms a person made that call. The story was ingested,
it reached the portal, and a human closed it -- all three conditions, so `People` /
`Review`. The keyword gap on the other three is real and still open with PM, but it is
not what the row is filed under: **a record carries the failure that stopped delivery,
not every failure in the incident.**

**An incident with two causes still gets one row.** The tracker holds one `Root Cause`,
and the Murata pair (CSV rows 27 and 28) looks like a precedent for splitting and is not:
those are two customer emails a day apart, and **a row is a customer email**. EAO-51 is
one email, so a second row would invent one -- taking the tracker to 121 emails and the
headline miss count to 83 for an event that was missed once -- and it would need a
different title to get past `validate.py`'s `duplicates` rule, which is gaming the gate
rather than passing it. Showing two owners on one record would need a second owner
column, a rewritten Data sheet, a wider `ComplaintTracker` ref and three scripts changed;
it has not been asked for.

That is four fields on a row that already exists in two files, with the same failure
modes as appending by hand. It takes `{"match": {...}, "set": {...}}`, refuses a match
that selects anything other than exactly one row, re-serialises every CSV line and
compares it to itself before touching anything (so a file whose quoting it could not
reproduce byte-for-byte is refused untouched), locates the sheet row by position and
then *verifies* it against the CSV row's own key columns, and keeps each cell's
existing style. Same rule on caches: `refresh_caches.py` then `validate.py` after.

`delete_row.py` completes the trio, and was missing the first time it was needed. A row
logged in good faith turns out not to be a record at all -- a customer's follow-up
question on a query already in the tracker is part of that query, not a second incident
-- and taking it back out by hand is worse than putting it in: every `<row r>` and every
`<c r>` below the gap has to be renumbered, and the sheet `dimension` and
`ComplaintTracker`'s ref both have to shrink, that ref being the one that silently
undercounts every Dashboard COUNTIFS when it disagrees with the data. It carries the
same guards, and resolves every target against the original row numbers before applying
any of them, so deleting two rows at once cannot have the first shift the second out
from under it.

`add_definition.py` documents a new taxonomy value, which `enum_definitions` requires
before that value may appear on a record. Introducing one is two edits, not one -- the
value on the row, and its row on the Definitions sheet -- and the second was the fiddly
one: a row appended to sheet3, `DefinitionsTable`'s `ref` extended and the sheet
`dimension` extended, all three or the workbook opens with the table short and the new
row outside it. It reads the style ids off the sheet's own last row rather than
hardcoding them, so a row it adds cannot be the one in the wrong font that `styling`
blocks, and it refuses a term the sheet already carries. Run `export_definitions.py`
after it.

**Pass `source`, not just `allowed`.** The entry is
`{"section", "term", "definition", "allowed", "source"}` and the docstring says the last
two may be omitted -- true only for an operational term. For a *value* taxonomy, `source`
is the tracker column the value belongs to (`"Event type"`, `"Root Cause"`, ...), and
`enum_definitions` keys on exactly that: it groups documented terms by their Source
column, so a row written without one defines a term the rule can never match. Adding
`Price Fluctuation` without `source` wrote a complete-looking row -- section, term,
definition, notes, `DefinitionsTable` ref and sheet `dimension` all correct -- and
`validate.py` still failed with "used in the tracker but have no row in the Definitions
sheet". There is no script to edit a Definitions row, so the fix was a direct zip-member
patch of the one empty `<c r="E153">`, then `export_definitions.py` again. An `Event type` needs nothing on the Dashboard -- the Event Type block is a
dynamic array -- but `Root Cause`, `Fix Status`, `Severity` and `Automation Focus` still
need their hand-listed Dashboard row as well.

## The Jira scheduler

A Routine (scheduled Claude session) runs daily with the Atlassian connector attached,
and it has **two** jobs. The first is the key diff: search the EAO project, diff the
keys against the tracker, classify each new ticket, append it with `append_row.py`,
refresh the caches, run the full gate and push.

**The second is a silent re-check of every row still marked `Pending`.** A row staged
from an open ticket is a placeholder, and nothing used to go back and finish it -- the
diff is keyed on tickets the tracker has never seen, so a ticket already recorded is
invisible to it forever after. The re-check pulls each `Pending` row's ticket and acts
on what moved.

**Silent means the dashboard gains nothing from it.** No marker, badge, highlight,
banner or "last re-checked" note, and **no change to `app.py`** -- the dashboard's job
is to show corrected data, not to advertise that a correction happened. (The
`Under investigation` card and section on All customer emails predate this and stay:
they are a view of the tracker's own column, which the owner confirmed, not an artifact
of the re-check.)

**What the re-check may apply on its own is bounded, and the boundary is judgement.**
Mechanical where the ticket settles it in terms -- moving `Short Term Fix Status` off
`Pending` once an outcome is stated, taking `Resolution Date` from the ticket's own
`resolutiondate` (never a guessed one), putting a comment's RCA text into `RCA Details`
close to its wording. It **holds and proposes** anything touching `Root Cause`,
`Sub-type`, `Missed_Flag`, `Issue Type` or `Standard Automation Focus`: the owner has
reversed classifications here more than once, and the record's own fields usually do not
settle them. `update_row.py` carries established causes back either way. **No API credentials exist anywhere in this repo or in Streamlit** -- the
connector belongs to the scheduled session, not to the app, which is why `app.py` still
makes no network calls. Appended rows follow the house convention for pre-triage
records: `Comments` opens with `Staged from Jira EAO-NN (<status>).` so a row a human
has not yet reviewed is identifiable at a glance. **Clearing that preamble is part of
reviewing the row, and nothing was doing it.** Twenty-seven rows still carried it with a
status frozen at staging time -- seventeen of them stale, four Ford-facing and reading
`(Open)` on tickets closed weeks earlier -- while every one of them had since been
classified, had its RCA written and in most cases been closed. A marker that says "no
human has looked at this" on a row a human has settled is worse than no marker: it is
read on a customer call. **Strip it when you review the row**; `Short Term Fix Status`
is the field that carries whether the work is open, and it does not go stale. If any gate fails the run opens a PR
instead of pushing, so a bad row cannot reach the dashboard silently.

`Resolution Date` is what makes any timing metric possible, and the app treats it as
the record's closing date. `days_to_close()` is the cycle time and is what
`days_to_close()`, `days_open()` and `age_days()` are all gone with the pages that used
them, so **no cycle-time figure is computed anywhere in the app**. The column is blank on 83 closed records: most predate the
EAO project and carry no ticket to read a date from, so every cycle-time figure names
its own denominator rather than treating a blank as zero. Backfill came from each
ticket's Jira `resolutiondate` via the connector -- never guessed, and never taken for
a merged incident unless every one of its keys resolved.

**And never taken when it would date the close BEFORE the email that raised it.** EAO-5
resolved on 22-Jun-2026 against a row dated 26-Jun-2026, so the ticket's own date would
write a negative cycle time -- which `validate.py`'s `resolution_date` rule fails on,
correctly. The row keeps its blank: which of the two dates is wrong is a judgement about
the record, not something a re-check may settle. **Expect it on every re-check** and
leave it until somebody rules on it.

`date_filter()` is one control in the sidebar, not one per page. Every page used to own a
private copy, so narrowing Executive Summary to September and then opening Root cause
showed the full year with nothing to say the two disagreed -- a reader comparing the
pages was comparing different populations. It now sits beside Customer and Severity,
inside `sidebar_filters()`, and `filter_note()` prints the surviving count at the top of
each page so a thin page still reads as a filter choice rather than broken data. It
filters on `Email/JIRA Date`, and re-seeds its own date boxes when the data moves. Streamlit ignores a widget's `value` once its key exists in session state,
so the pickers froze at whatever span the tracker had when the page first rendered:
records that arrived afterwards -- a merge to main, a row staged on the Complaint
Tracker, a sidebar filter changing the population -- fell outside an end date nobody
chose, and the page went on showing the old set while looking like a working filter.
It now remembers the span the widgets were built from and moves a bound only while that
bound still sits on the old edge, so growth is followed and a range narrowed on purpose
is left alone. It used to prefer `Reporting Month`,
which holds the first of the month on every row, so "2 Sep to 30 Sep" matched nothing
while nine September records existed and the end-date box read 01-Sep against a newest
record of the 14th. It now also prints how many rows survived, so an empty page reads as
a filter choice rather than a broken dashboard -- which is exactly how that bug went
unreported for months.

**Eight pages were removed**, on the owner's instruction and in two rounds: Delivery
performance, Open items and Definitions, then SOURCE 02 Fix status, SOURCE 03 Severity,
SOURCE 06 Automation focus, Repeat patterns and Automation urgency. Their functions went
with them (`close_stats`, `close_trend`, `open_items`, `days_open`,
`definitions_payload`, `repeat_patterns`, `urgency_table`, `recommendation_for_focus`,
`filled`, `rate_chart`).

**Seven then became three, on the owner's call**, and that round took five more page
modules with it (`monthly_trend`, `event_workload`, `source_discovery`, `root_cause`,
`top_customers`) plus the functions only they reached: `render_trend`,
`missed_verdict`, `trend_chart`, `trend_table` and `long_pair_table`. **`PAGES` is
three**, and each one answers a different question:

| Page | What it is |
| --- | --- |
| Executive Summary | what a VP reads, month by month |
| All customer emails | the records, and the vocabulary every figure is written in |
| Analysis | where a figure came from, for whoever is asked to prove it |

**What went in that round, and why each one earned it.** `DETAIL Event workload`
rendered one Executive Summary block and nothing else -- a page with zero unique
content. `Monthly trend` was the month chart, which now lives on the summary, plus a
miss-rate chart of a figure the summary already prints above every bar.
`Dynamic Source Discovery` selected itself on `Standard Automation Focus`, **a field
this file documents as deliberately spanning BOTH source gaps and keyword gaps** -- a
page whose own filter is not evidence of a cause cannot answer the question in its
title. `Root cause` and `Top customer complaints` merged into **Analysis**; both
already ran the summary's own renderers, so the merge moved code nowhere.

**The merge was proved the way this file requires, not asserted.** The rendered text of
all seven pages was captured first. After: Executive Summary and All customer emails
are **byte-identical**, and Analysis carries every content line of both merged pages --
the only six lines that moved are the two discarded page headings, replaced by one.
`smoke_app.EXPECTED` for Analysis was `(9, 17)` at that point, the exact **sum** of
Root cause's `(4, 12)` and Top customer complaints' `(5, 5)`, which is what proves
nothing was dropped in the merge rather than quietly lost. It is `(10, 18)` now, and
the Executive Summary is `(7, 4)`: it went to `(6, 4)` from `(9, 7)` when Nature of
complaints and the two donuts left -- Analysis up by exactly Nature's one chart and one
table, the summary down by that pair plus the two donuts and their two tables -- and
back to 7 charts when the funnel bars landed under the cards. The funnel draws no table;
its three equations are a computed caption, because a table of them would be the cards a
third time in a fourth place. **A block that moved shows as a matched pair across two
entries; a block that was lost shows as a lone decrement.** That is what these numbers
are for, so change both sides in the one commit.

**The `PAGES` / `RENDERERS` check is `st.error` + `st.stop()`, never a bare `assert`,
and the cut is what proved why.** `app.py` is the main script, so Streamlit re-reads it
from disk on every rerun -- but the modules it imports are **not** re-imported. After
the Cloud hot update that pulled this commit, `app.py` was new and `dashboard.config`
was the old one still in `sys.modules`: `RENDERERS` held the three current pages while
`PAGES` still listed the seven they replaced, the `assert` fired, and the deployed app
died with `AssertionError` and a line number -- Cloud redacts exception messages, so
that was the whole of what a reader got.

**And it raised ABOVE `load_data()`, which is where the build stamp draws**, so the one
diagnostic built for exactly this situation could not reach the screen. A guard that
kills the page before the explanation renders is a guard that costs more than it saves.

`st.error` renders as an element rather than an exception, so Cloud shows the text; the
message names which side is missing which page, prints the build stamp, and says to
reboot. The string **"could not be loaded" is already in `smoke_app.ERROR_TEXT`**, so a
genuine mismatch still fails the gate -- this is not the check being softened into a
warning nobody reads. Proved by seeding a page with no renderer and watching the gate
fail, then removing it and watching it pass. `build_note()` is imported inside the
branch and wrapped, because a process stale enough to cause this may predate
`build_note()` itself and an `ImportError` there would swap a legible message for a
redacted one -- the one place a function-local import earns its keep.

**`smoke_app` now reports what the page says before reporting a failed click.** With
`st.stop()` nothing draws, so every page reported "nav item not found" and the real
message sitting on screen went unread. A missing nav item is usually a symptom.

**`source_page()` grew a `header` flag, and it closed a real defect.** Analysis calls it
twice -- once for the Root Cause blocks, once for the Customer blocks -- and a page may
carry only one heading. The old Root cause page called `render_root_cause()` *before*
`source_page()`, so its own heading and filter line rendered **three hundred lines down
the page**, underneath the section they were supposed to introduce. Nobody had reported
it because nobody scrolls back up to look for a heading.

**The six Executive Summary sections are functions now** -- `render_root_cause`,
`render_customers`, `render_event_types`, `render_nature`, `render_trend`,
`render_deeper_root_cause` -- and the internal pages call the same ones. Two of them
have since left the summary itself (`render_trend` to Monthly trend,
`render_deeper_root_cause` to Root cause -- and `render_trend` has since been deleted
outright with that page, while `render_deeper_root_cause` moved on to Analysis), which cost nothing precisely
because they were already functions: the move is one call deleted, not a block of code
rewritten somewhere else. That is the
only honest way to satisfy "put the summary's views on the internal pages" and "stop
repeating the same details" at once: the internal page runs the summary's code, so the
two cannot drift, and then adds the cuts that do not belong on a summary. Where a page
now renders one of these, `source_page(..., summary=False)` drops the generic
count-table-and-chart pair it used to draw, because that was the same numbers a second
time in weaker words.

SOURCE 01 is the case that proves it: the page drew its own miss-rate line from
`missed_rate()` while the Executive Summary drew `trend_chart()` from pooled three-month
windows. Two charts of one number, comparing different months, with nothing on either
saying which was real. What the first of
them used to say is kept here because the reasoning still binds anything that quotes a
cycle time:

The Delivery performance page answered "how well are we responding", which no page did.
**Time to close** (`close_stats`, `close_trend`) is median, p90, worst and the share
closed inside 14 days -- and every one of them prints its denominator, because only 28 of
116 emails carry a `Resolution Date` and a median quoted bare invites a reader to apply
it to the whole book. A month whose median rests on fewer than three closes is named as
thin rather than drawn like the rest. That is now the whole page: the RCA funnel that sat
under it is gone, with `rca_funnel()` itself.

The page briefly carried a third block charting `Fixed` against `RCA Shared` as a share
of each month, and it was removed because it was an artifact, not a finding. `Fixed` ran
at 100% of January and reached 0% by September while `RCA Shared` went the other way,
crossing in June -- which reads as operations changing until you check what else changed
in June. The EAO project did. Jan-May had 5 ticketed records of 53; Jun-Sep had 49 of 58,
and records with no Jira key split 36 `Fixed` to 4 `RCA Shared` while ticketed ones split
9 to 25. Before there was a ticket to record an RCA against, work got written down as
`Fixed`. **Any trend that starts in June is suspect for this reason**: the tracker's
recording practice changed then, so a shift in what the fields say is not evidence that
the work changed. Test the June hypothesis before publishing a trend line.

**Top customer complaints is one account at a time**, chosen from a dropdown. The three
tables it used to end with were `long_pair_table` dumps -- one row per customer-and-value
pair, thirty-three accounts deep, unranked and ungrouped, so reading one account meant
scanning past thirty-two others, and "Customer root-cause patterns" said only Product /
People / Process, which names the team and not the problem. `render_account_view()`
replaces all three: a KPI row for the account, one computed sentence
(`account_headline()`), `account_failures()` keyed on the **(Root Cause, Sub-type)** pair
so the owner is a pill and the failure sits beside it in the dashboard's own words, then
the reason categories and the event types with a chart each. The selector narrows that
block only; the tables above keep following the sidebar.

`account_scorecard()` is gone, on the owner's call. It was one row per account across
five columns, and every one of those columns is now either on the dropdown view above or
on the Customers impacted table this page already carries.

## No RCA figure is published anywhere

**`RCA Requested`, `RCA Details` and `Short Term Fix Status` do not agree about whether an
RCA was delivered**: 85 emails are marked `RCA Requested`, 38 carry any text in
`RCA Details`, and 31 are marked `RCA Shared`. Three numbers for one thing, none of them
matching, so every share quoted from them picked one of three and hoped. **No count,
share, funnel or "owed" figure derived from those fields appears on any page.** Removed
together, not one page at a time: hiding a wrong number on one page while two others
still show it leaves the pages disagreeing, which is worse than showing it everywhere.

What went: the Executive Summary's RCA card, Delivery performance's RCA funnel
(`rca_funnel()`, deleted), Open items' `RCA never delivered` and `RCA on file` cards and
its "RCA promised but never delivered" table, `open_items()`'s second return value
(`owed`), `age_days()` (it existed only for that mixed open/closed table), and the
`RCA owed` column on the account scorecard, itself since removed.

What stayed, and why: **the RCA text itself**, on Open items' "Root cause analyses on
file" table and on the record card -- that is what somebody wrote, not a statistic. And
`urgency_table()` used to score `RCA Requested` on the Automation urgency page; that
page and that function are both gone, so **no RCA field is read anywhere in the app at
all** now. The reasoning for the exception is kept because it is the one that would
apply if any RCA figure came back: the defect is on the *discharge* side, whether the
customer asked is one field with no contradicting sibling, and it is the three delivery
fields that disagree.

Before any RCA figure comes back, the three fields have to be reconciled on the records
themselves. Publishing one again without that is republishing the same guess.

`definitions.json`, `scripts/export_definitions.py` and `validate.py`'s
`definitions_export` all stay although no page renders the glossary any more: they are
what keeps the workbook's Definitions sheet honest, and `enum_definitions` -- the rule
that refuses a taxonomy value with no row on that sheet -- rests on the same sheet. The
page went; the guard did not.

`insights()` is gone, and with it the "What stands out this period" panel at the foot of
the Executive Summary. It computed sub-type drift over two windows, customer
concentration, accounts whose every email was a miss and the worst recurring
customer+sub-type pair. Every one of those is now said better by a section above it: the
eight cards carry the concentration, the trend section carries the movement, and the
root-cause table carries the recurring failure with its own denominator beside it. A
panel that restates the page in different words is a panel a reader has to reconcile.

## Inquiries are in the data and not in the graphs

**The owner's call of 26-Oct-2026: a VP does not want inquiries in the charts, so keep
them in the tables and the cards and stop drawing them.** They are not dropped from the
tracker, from any count table, or from the KPI cards, where the email total still prints
beside its complaint and inquiry split. The earlier instruction is not contradicted --
*"do not drop because it tells how many customer emails we receive and all of them are
not complains or our fault"* was about the data, and the data keeps them.

**`MONTH_PARTS` is four segments, not five, and that changes what a bar MEANS.** Every
chart built from it -- `monthly_stack()` and `flow_bar()` -- now sums to **complaints**
rather than emails. So both scale to `Complaints`, both title their axis with it, and
`monthly_note()` opens by saying which figure the picture carries and which the table
does. **A chart whose segments add to one total under a caption naming another is the
fault this file keeps recording**, and it would have landed here silently: the bars
would simply have come up short against the Emails column beside them.

**The rings open on complaints, because an email whole cannot show its inquiry half.**
Ring one was 127 emails = 103 complaints + 24 inquiries on the inside; take the
inquiries out and the inner ring is one slice filling the circle, which is no chart at
all. It now carries 103 = 86 + 17 inside and 86 = 51 + 35 outside, and ring two is
unchanged. **Ring one's outer band repeating ring two's inner split is the join, not a
duplication** -- that was already the design, which is why ring two's centre prints ring
one's outer slice. `RING_TEAL` and `RING_TEAL_DEEP` went with the inquiry slices; no
caller remained.

**The email count is not lost and must not be put back into a chart to prove it.** It is
the first KPI card, with its complaint and inquiry split on the cards beside it and in
every table on the page. A reader who wants emails has them in four places.

**`smoke_app.EXPECTED` for All customer emails went 6 to 5, and the missing table is a
real absence.** The sixth is "Under investigation", which renders only while some row
carries `Short Term Fix Status = Pending`. The owner closed the last four Pending rows
the same day, so `records.py` draws its `st.info` fallback instead. Checked before
lowering, which is what this file requires of every lowered minimum; it returns to 6 on
its own the next time the daily Routine stages a row.

**`selftest.py`'s `resolution_dates` fixture had to stop depending on the live data.**
It hunted for a row already marked `Pending` and gave it a date -- which worked only
while some row was Pending, and raised "no Pending row to break" the moment the last one
closed. **A fixture that depends on the tracker holding a particular value is a fixture
the tracker can retire**, and a rule nobody can run is a rule nobody trusts. It now takes
any dated row and sets the status itself, building both halves of the contradiction.

## The card popups

Clicking any of the eight cards opens that card's own breakdown in an `st.dialog`;
a **Break it down** hint appears on the card on hover, and there is no separate strip.
`metrics.card_details()` builds one payload per card and
`components.detail_panel()` draws it -- the same split the rest of the package keeps, so
a panel can be restyled without touching a total and a total cannot move on a styling
edit.

**Every figure is computed off the frame on screen, and from the functions the cards
already use.** The eight panels were designed as mockups first, with their numbers
typed into the markup, and they went stale in three days. `card_details()` reads
`miss_bucket_series()`, `miss_by_customer()` and `trend_windows()`
rather than recomputing anything: a popup that re-derives a figure its own card prints
is a second implementation waiting to disagree with the first. The panels follow the
sidebar filter for the same reason -- they are built from `filtered`, so a popup can
never describe a different population from the card that opened it.

**One anatomy on all eight**, because eight panels that each invent their own shape are
eight things a reader has to learn: a chain line saying where the figure sits in the
funnel (`127 emails > 103 complaints > 86 misses`), the question, the figure with its
base, **one** short sentence, a rule, a row of **stat cards**, a rule, and one footer
line carrying the arithmetic on the left and the single caveat on the right. **The chain
is the anti-confusion device**: the eight cards quote five different denominators, and
"42 of what" was the question every one of them left open.

**A stat card puts the number first and its label under it**, and that is a correction.
The first cut ran each breakdown as a line of prose with the figure at the right edge
and a sentence of gloss beneath -- the owner's reading was that the numbers were
stranded at the corner, which is exactly what that arrangement does: the words are read
and the number is not. The cards sit on a **fixed-column grid**, not a flex row, so five
cards over three columns read as 3 + 2 of equal width; flexed, the trailing two stretch
to half the panel each and a 1 looks like an 8. The paragraph under every row and the
stack of note boxes under that are gone with it, on the same instruction -- a panel
exists to answer the one question the card raises, not to brief the reader.

**Two cards must not be told apart only by their count.** `Supplier left off` (1) on
the analyst panel and `A system fault` (1) on the delivered-but-wrong panel read as the
same kind of thing in different words, and the owner asked what the difference was.
They are different fields entirely: the first is META / EAO-15, where the supplier was
on file under two names, the analyst checked one, **no WarRoom was created and nothing
reached the customer** -- a miss. The second is Hitachi, where **a bulletin was
delivered** and the Disruption Agent then returned only Tier 1 suppliers -- a confirmed
defect, `Missed_Flag` No. They now read `They missed a supplier / On file, never
selected, so no WarRoom` and `A confirmed software bug / The bulletin landed; the
platform then failed`. **A label that could sit on either panel is not a label.**

**A card that says "a confirmed software bug" twice has told an ELT nothing.** The
label appears on two panels and they are two different defects with two different
outcomes -- Harman's impact-confirmation requests that never went to four Tier 2 sites
(a miss), and Hitachi's Disruption Agent returning only Tier 1 suppliers after a
bulletin had landed (not a miss). The bug groups carry `NAME_THEM` in place of a note
and `defect_name()` reads each record's own `Event/Bulletin Title`, so the panels now
print the defects rather than the category.

**`NAME_THEM` is on the bug groups and nowhere else, and that is not timidity.** The
house title convention is `<event> - <what went wrong> (<Customer>)`, which names the
defect on a `Platform Bug` row and names the **event** on most others: put it on the
clustering group and the panel explains a defect with "Fire at the Isselguss GmbH
Facility", which is worse than the generic line it replaced. **Read what the titles
actually say before putting it on another group.**

**One short name per cause, and `SHORT_CAUSE` is where it lives.** Card 8's owner
cards read `4 failures · biggest 12` in the first cut, which is two words a reader
cannot act on: "failures" names nothing and "biggest" ranks something they cannot see.
They now read `no monitored source 12 · keywords missed it 7 · and 3 more` -- the same
short words the stat cards on cards 3, 5 and 6 print, from one map rather than a
wording per panel. It is keyed on the sub-type with the owner-aware overrides
`OWNED_SUBTYPE` already makes, because `Review` under Product is the model deciding and
under People is a person deciding; `short_cause()` is the accessor and `named_causes()`
builds the line. The long plain label is still what the tables print -- at 46 characters
it is a paragraph under a 28px number in a box a third of the panel wide, and Root cause
is one click away for the full taxonomy.

**Every popup ends with the records behind its own figure**, on the owner's ask of
26-Nov-2026: a table of date, ticket, customer, event title and what the record says
went wrong, directly under the stat cards. The seven record-bearing cards carry it
(the trend card is a rate over two windows and has no record set), from 14 rows on the
platform card to 153 on the email card, in a 320px box that scrolls.

**Every column is read off the record, and the last one is `what_happened()`** -- the
first sentence of `RCA Details` falling back to `Comments`, staging preamble stripped,
which is the same accessor the delivered-but-wrong pills already print. Nothing here is
a summary written by hand, so a row cannot go stale when a ticket moves, and a reader
who asks "which 14" gets the tickets rather than a number to trust.

**The date is formatted, never `str()`d.** `data.py` parses `Email/JIRA Date` into a
Timestamp, so the obvious `str(row.get(...))` printed `2026-11-24 00:00:00` -- a
midnight nobody wrote down, in a column a reader compares against a ticket. `_date_text()`
renders the tracker's own `%d-%b-%Y`, and the sort reads the parsed column rather than
re-parsing it with a format string it no longer matches. **Both faults were caught by
screenshotting one panel**, which is what a screenshot is for here; neither is visible
to any of the four gates, because a correctly-rendered wrong string reconciles fine.

**It prints `plural()`, not `record(s)`** -- the rule this file already states for
`miss(es)`, broken in the first cut of a block written the same afternoon.

**No popup prints a number that has to be remembered.** Card 6's late bucket read
"18 hours to 25 days", a figure typed from a reading of the twelve `Reported late`
rows, which is the fault this file exists to prevent. It says "Published, but not in
time to act" -- a definition, which cannot go stale.

**Card 1's four account cards do not sum to its hero, and the foot says so.** Accounts
split on the slash, so the five emails naming two accounts are counted for both and the
column adds to 132 against a tracker of 127. There is no partition to be had and the
card is not wrong; a reader who adds four numbers under a hero of 127 and finds 81 will
challenge the page, which is exactly what happened to the Customers impacted table
before its caption explained the same overshoot. Both figures are computed. **Where a
panel's parts cannot sum to its headline, say why on the panel** -- the same rule as
"a total row is a reconciliation, not a sum".

**The groupings are tables with a fall-through, not a fixed list.** `ANALYST_ACTIONS`
folds the People-rooted misses onto what the analyst did and `WRONG_GROUPS` folds the
delivered-but-wrong complaints onto what was wrong with the bulletin; both apply in
order, each group claims only what the ones before it did not, and a sub-type outside
every group keeps its own plain label and its own card. Nothing lands in an `Other`
bucket, for the reason `miss_categories()` has none: a residue row is how a mis-filed
record stays mis-filed, and it hides a sub-type added tomorrow.

**Colour carries one thing and nothing else: who fixes it.** Product `--blue`,
EventWatch Ops `--red`, a delivered bulletin that was wrong `--amber`, a row that
belongs to nobody `--muted`. **Nothing is shaded by its own size.** The first cut faded
each bar by its value -- darkest first, palest last -- which spends the only free
channel restating the bar's own length; `dataviz` names it as a value ramp on nominal
categories. Every pair that actually sits on one panel clears the colourblind floor
(`--blue` against `--red` is dE 17.0 protan, against `--amber` 20.6). `--red` against
`--amber` is the one weak pair at dE 13.9 and never co-occurs, because Process carries
no misses; if it ever does, that panel needs a different encoding, not a new hue.

**The whole card is the click target, and there is no button.** The first cut put a
quiet strip under each card; the owner's answer was that the card itself should open
its own breakdown. That leaves two ways to do it and only one that is safe. An
`<a href="?card=...">` would need no widget at all and is the wrong answer: a real
anchor navigates, Streamlit hands back a fresh session, and **every sidebar filter
resets** -- a popup that silently clears the filters is a worse bug than the one it
fixes. So `clickable_kpis()` draws each card in its own `st.container(key=...)` and
lays a real `st.button` over it, made invisible with a transparent colour and a zero
font size rather than removed, so a screen reader still announces which card it opens.
The click stays in the session and the filters are untouched. `kpi_card()` is the one
source of the card markup, so the plain grid and the clickable row cannot drift.

**Both rows of cards are drawn on every rerun, and `opened = opened or clickable_kpis(...)`
is why they were not.** Python short-circuits `or`: once a card in the top row returned
its key, the right-hand side was never evaluated, so the second row of four was never
drawn -- the reader clicked a card, closed the dialog, and the bottom four cards had
vanished. Call both rows, then combine. **Never fold a call that draws something into
a boolean expression.**

**The overlay is pinned to `--kpi-h`, and three attempts to let it inherit a height
each landed 16px short.** Streamlit lays the markdown out through a flex wrapper with
a definite height; the card overflowed it, so every ancestor measured under the card
and the bottom strip of each card was not clickable. The card and the container that
positions the overlay now share one height this stylesheet owns, which a Streamlit
release renaming a wrapper cannot break. **Measure the box chain before changing it** --
the two wrong fixes before this both guessed at the row gap.

**Every button property carries `!important`.** Streamlit's own rule is
`.stButton > button`, specificity (0,2,1) against the (0,1,1) of a `.st-key-...`
descendant, so the unqualified version lost every declaration and the first cut
rendered as a default blue pill. Only a screenshot caught it; the DOM probe had
confirmed the buttons existed and said nothing about how they looked.

`st.dialog` is applied at call time rather than at module level so each panel's title is
its own card's eyebrow, and `width="medium"`: at `large` the panel stretches past
1200px and the gloss under each row becomes a line nobody tracks back to its start.

**`audit_pages.card_detail_problems()` is what keeps them honest.** The panels are only
in the DOM once a reader clicks, so the scrape that reconciles every rendered figure
never sees them -- which would leave eight panels of numbers outside the only gate that
says whether a figure is right. The payloads are plain data, so the check is a pure
call with no browser: the rows a panel prints must match the equation printed under
them, and that equation must be true. Only the blocks marked `partition` are compared against the equation, so a block
that is context rather than a split is not matched against one. **This is the whole reason a
popup prints a visible `N + M = T` line at all.**

`kpis(items, columns=n)` sizes the grid to the count. Both the auto-fitting variant and
a fixed five were wrong: auto-fit wrapped a five-card row to four-plus-one on any window
under about 1200px -- which is the width these are actually read at -- and a fixed five
leaves a hole when there are four. Pass the count. The ticket-
traceability finding was dropped: it measured when the EAO project started, which is
the same recording artifact the June rule above warns about.

**`miss_categories()` has no `Other` bucket, and that is deliberate.** `MISS_BUCKETS`
holds only the four rules where the **owner changes the answer** -- `Source not in our
vendor or monitoring network` (Sub-type `Source Coverage`), `Keyword Miss` (`Keyword
Update`), `An analyst let it through` and `The model did not spot it` (both `Review` /
`Model Classification Defect` / `Analyst Review Miss`, split on `Root Cause` People
against Product).
The first two take their wording from `PLAIN_SUBTYPE` rather than repeating it, so a
label cannot be renamed in one place and not the other. The last two are the only labels
on the page that may name an actor, because the owner is part of the rule that selects
their rows rather than a property of the sub-type.

Every other missed email takes a bucket **named after its own sub-type**, generated in
`miss_bucket_series()` from `PLAIN_SUBTYPE`. Eleven buckets on the current data: an
analyst let it through 29, source not in our network 23, keyword miss 12, the model did
not spot it 6, then supplier not mapped by the customer 2, published but not visible 2, reporting
guidelines clarified 1, incorrect industry selection 1, captured but notified late 1,
scoring or rules 1, WarRoom missed 1.

A residue bucket is how eleven real and different failures became one grey slice nobody
could act on, and it also hides a sub-type added to the tracker tomorrow -- which would
land in `Other` and never be seen. Generating the tail means a new value appears under
its own name, because `plain()` falls back to the value itself.

Eleven categories is past where a donut works, so the block is a **ranked horizontal
bar**, biggest first, and colour says *who fixes it* (`miss_colours()`: the four named
buckets keep theirs, the rest take their dominant owner's) rather than trying to give
eleven buckets eleven hues. Every bar carries its own name, count and share, so nothing
rests on colour alone.

`audit_pages.py` recomputes every bucket from the CSV **under the same names** -- the
four rules independently, the tail by sub-type through an imported `PLAIN_SUBTYPE` -- and
asserts they sum to the miss count. A bucket renamed in `app.py` and not in the audit
fails it rather than quietly ceasing to be checked (the audit records a label it cannot
find as "not rendered", not as a mismatch).

`miss_bucket_series()` is the one implementation: it returns the bucket for each row and
`miss_categories()`, the per-account table and everything else aggregate it, so no two
blocks on the page can disagree about which bucket an email is in. Non-misses start out
claimed, so they can never take a bucket.

Those were 20 / 9 / 25 / 13 / 10 until six records were found whose `Automation
Opportunity` read "Source coverage expansion" or "Keyword expansion" -- the team's own
name for the fix -- while `Sub-type` read `Event Identification`. The buckets key on
`Sub-type`, so all six counted as model misses. `validate.py`'s **`cause_agreement`**
now compares the two fields, as a warning rather than a failure because which of them
is wrong is a judgement. Data row 29 was the case that proves the point: a
People/Prioritization record whose Product half is row 28, already `Source Coverage`, so
reclassifying it would have counted one Murata incident as two source misses. There the
**remedy text was the wrong field**, and it was rewritten rather than the `Sub-type`.
The rule reports nothing on the current data.

EAO-12 was the same fault the rule does **not** catch, found by reading the ticket. Its
`Standard Automation Focus` said `Dynamic Source Discovery` and its `Sub-type` said
`Event Identification`, but the thread says plainly that the articles *were* captured by
the vendor and by the Spanish-language algorithm and *were* clustered -- what failed was
the cluster's own state (`Update` while also `Not Impactful`), which kept them off the
analyst portal. Neither a source gap nor a model miss: `Visibility`, `Cluster Integrity &
Duplicate Prevention`, and the third **`Bug`** in the tracker, since the thread asks
whether it is a recurrence of a cluster-state defect fixed in the June-end release.
A loose rule keyed on "source discovery" would have caught it and eight correctly
classified rows with it, which is why `cause_agreement` stays narrow: **the umbrella
automation programme is not evidence of the cause**, and a record whose focus is
`Dynamic Source Discovery` may legitimately be a keyword gap.

**`Dynamic Source Discovery` deliberately spans source AND keyword gaps.** It is the
umbrella automation programme, not a claim about the cause: of the twelve `Keyword
Update` records it holds five, including EAO-41 and EAO-42 whose own RCA text says "Not
a source-coverage gap" in terms. That contradiction is **known and accepted** -- it was
put to the tracker's owner and left as it stands, because the alternatives were to
invent a language cause the records do not support (`Multilingual Keyword Expansion`
means multilingual: Swedish on Data row 2, Spanish on row 61, and the Turkish, Chinese
and foreign-language border-closing rows) or to bury an algorithm keyword gap in a
catch-all. Do not "fix" it. `Multilingual Keyword Expansion` takes a record **only with
explicit language evidence in its own Comments**.

Two `Keyword Update` records, Data rows 15 and 58, keep `Dynamic Source Discovery`
because their Comments say "Feeds not ingested" and "Feed ingestion investigation
raised" -- there the focus is right and it is the `Sub-type` that is doubtful.

The focus was `Dynamic Source Discovery` on three records that were
not source problems at all -- it is the largest value and had become the default anything
unclassified fell into. Row 24 (an SEC notification delivered late, whose own remedy is a
regulatory-feed timeliness check) is `Other Control Automation`, which is where eight of
the fourteen `Process Clarification` records already sit; row 29 (an analyst
misclassification fixed by retraining) is `WarRoom & Decision Validation`, with the
nineteen `Review` records. When a focus and a `Sub-type` disagree, check which one the
record's own `Comments` support before assuming the taxonomy field is the right one.

**The slide this block reproduces (38 total, 53% source) is not reproducible from this
tracker at any cut** -- through June it holds 48 missed records with 9 source misses
(19%), not 38 with 20 (53%), and no complaints-only or other subset gets there either.
Whatever built that deck, it was not this file. Do not reconcile to it.

**And the cumulative ring hides the quarter.** `miss_recent_note()` prints a line under
the donut naming the last three months whenever the frame spans more than six, because
reading the ring as "the picture" gets the wrong two priorities: over nine months the
source bucket is 30% and second, over Jul-Sep it is 38% and first, while the model bucket
falls to zero -- no email in the last three months is a model miss at all. It lists only buckets that moved 5 points or more, biggest recent share first -- the
same threshold rule `insights()` applies. This exists because a claim that source misses
"had not moved" survived review here, on the coincidence that the slide's 20 equals
today's 20; 11 of those 20 had landed in the previous three months. **Two equal numbers
taken from different totals are not evidence that nothing changed** -- check the monthly
series before saying a bucket is flat.

Analyst and model are two slices because they have **different owners**: an item a human
reviewer saw and did not raise is EventWatch Ops' to fix, one the model did not identify
is Product's. They were briefly merged, and merging them threw away the only part of the
number that says who acts on it. The last bucket is the other honest part -- the named
categories do not cover the taxonomy (Mapping, Tagging, Visibility, Policy/Logic,
Captured Late, WarRoom Creation, and a Process-rooted `Review`), and folding them into
the analyst number would overstate it by the size of the residue. Buckets apply in order
and the last claims whatever is left, so the slices always sum to the missed count
however the taxonomy grows. `audit_pages.py` recomputes all five from the CSV
independently, so a bucket quietly redefined in `app.py` fails the audit rather than
agreeing with itself.

Colour: the source and keyword buckets are one family in two steps of `BLUE_RAMP` (both
are "it never reached a person"); the analyst and model buckets take `--red` and
`--amber`; the residue is
`--muted`. `--green` is **deliberately unused here even though it measures clean** --
`--red` against `--green` is dE 9.7 deutan and 20.5 normal, so the dE 3.6 pair warned
about above is a saturated red/green, not these two tokens -- because every slice on this
chart is a failure and green would say one of them went well. The five-slot palette
passes CVD separation (dE 8.5 worst all-pairs, 10.7 worst adjacent) and fails the
normal-vision floor on the grey residue against `--blue` (dE 9.5), which is legal only
with secondary encoding: every slice and every card carries its own label, count and
share. A hue from outside the app's tokens would clear it and break the one-palette rule,
which is worse.

`Severity split` and `Automation opportunities` are not on this page. They were moved to
SOURCE 03 and SOURCE 06, and those pages have since been removed too, so neither figure
appears anywhere -- which is the point: the owner's call was that they add no value, and
half-removing a view leaves the summary and an internal page disagreeing about whether
it matters.

**The `Event type` value is `Legal Action`, not `Litigation/Legal`.** Renamed on both
rows that carry it (EAO-17 and EAO-46) with `update_row.py`, and on the Definitions
sheet -- that row is an inline string appearing once on sheet3, so it was renamed in
place rather than added and pruned, which leaves the row, its styles, `DefinitionsTable`'s
ref and the sheet `dimension` untouched. `refresh_caches.py` then rewrote the Event Type
spill cache on the Dashboard, which carried the old value.

## The Executive Summary, section by section

The page is a story in eight parts, separated by `add_rule()` -- a full-width hairline,
because the heading card alone was not enough and two adjacent sections read as one.
Every section is chart-then-table, in that order, so the eye learns the shape once --
and **the table is collapsed**, behind a `Show the numbers` expander, so a reader meets
the picture first and the grid only if they want it.

**The prose between them was cut on the owner's instruction**, and the cut was broad:
every `add_section` description on this page is now empty, the way the month chart's
already was. What survives is the one computed caption under each block, because those
reconcile figures rather than commenting on them. **A paragraph explaining a chart is a
paragraph the chart has failed to be** -- write the chart better before writing another
sentence under it.

**The order is a reading order, not a granularity one, and that is a correction.** A
coarse-to-fine sort was tried -- cards, rings, months, categories, event types, root
causes, the taxonomy, then every account -- on the reasoning that the widest table
belongs last. It put **Customers impacted eighth**, and the owner reversed it in terms:
that section is the one a reader comes to this page for, and burying the account view
under five blocks because its table has seventeen columns optimises for layout against
the question being asked. It is back at **fourth**, directly under the failure analysis
it belongs to.

The order now is **eight sections**: what came in (the cards), **how those figures
join** (the two nested rings), **when it arrived and where it failed** (the monthly breakdown,
moved to second on the owner's call), **whether it is moving** (the trend line and its
arrow), **why we missed** (the root causes and their drivers), **what we got wrong in
the bulletins we did send** (the 17), **who it hit** (Customers impacted), and **what
kind of event** it was. Two sections left on the owner's call and neither
was replaced -- the rings that were "how much of it was ours", and Nature of
complaints, "what the customer themselves called it", which moved to Analysis.
**Do not re-sort this page by table width**, and do not read a shorter page as licence
to add a block back: both cuts were made because the page already said the thing.

**Every table on the page carries a Total row** (`excel_bar_table(..., total_row=True)`,
which is the default). It is summed inside the table function rather than by a generic
helper, because the share column is a formatted string: "29.5%" cannot be added up after
the fact, and the total of a column of shares is 100% of whatever base the table was
built from, not the sum of the strings in it.

1. **Eight cards**, two rows of four via `kpis(..., columns=4)`. Never eight across: at
   the width this is read at that is 180px a card, and the number is the first thing to
   shrink.

   **Row one is the funnel** -- emails, complaints, confirmed misses, complaints that
   were not a miss. **Row two is where the misses stopped, and it carries all THREE
   stages**: `Never reached us` 42, `Lost before an analyst` 9, `An analyst saw it` 35,
   then the last three months' rate.

   **The middle card is the fix for a real defect.** The row used to carry two stages
   and one account's share, so a reader adding 42 and 35 against a headline of 86 came
   up **nine short with nowhere to put them** -- the stage where we had the story and
   no person ever saw it had no card at all. The owner found it by adding the two
   numbers on screen, which is the first thing anyone does with a row of figures. The
   three stages come from `_miss_parts()`, the same function the popups use, so they
   are a partition by construction.

   **A line under the row printed `42 + 9 + 35 = 86` and the owner removed it, then
   asked for the joins back and got section 2.** What was objected to was a bare line of
   arithmetic restating the row; what answers it is a chart that shows how the levels
   nest, carrying the equations as its caption. The guarantee never depended on either:
   `_miss_parts()` is what makes the three a partition, and each card's own panel still
   prints the equation for the split it shows. **Do not put a stage on this row that is
   not part of that partition** -- the funnel under it would stop reconciling, which is
   now a visible failure rather than a silent one.

   **The account card went to make room, and it was the right one to lose.** Ford's
   share was on card one's own panel, on this page's Customers impacted section and on
   Top customer complaints -- a fourth telling is a fourth thing to reconcile, and the
   owner named the repetition before the arithmetic. `_account_card()` and
   `_account_share()` went with it.

   **Every foot says what the number means in plain words**, not what field it came
   from: `we did not get the event to them in time`, `we had the story and our own
   system stopped it`, `a person had it, and it still did not go out`.

   **The middle card's foot used to read `we had the story and no person ever saw
   it`, and that is false.** Three of its nine rows are `Model Classification
   Defect`, and **Not Impactful stories ARE checked by an analyst** -- the owner's
   correction, on a screenshot of the popup. What makes those rows Product's is that
   **the model's call was the FIRST error**, not that nobody looked. The same claim
   had reached four places (the foot, the popup's lead, the popup's own stat-card
   note, and both nested rings, where the slice read `No person saw it`) and all four
   were corrected together, because a wrong sentence hidden on one panel while two
   others still carry it is the state this file already refuses for a wrong figure.
   The ring slice is `Failed in the system` now, which is true of every row under it.

   **The rule: a note may say which failure came FIRST; it may never say a step was
   skipped that nobody skipped.** Checking who was absent is cheap -- read the RCAs
   under the group before writing a sentence about them -- and the cost of getting it
   wrong is the owner reading it aloud to a customer. `Filed with a cluster nobody
   worked` was the same fault on the clustering group: the Nemak RCA records the
   reporting team accepting the cluster at review, so a person was there.

   **`Lost before an analyst` is now `Failed in the system`, on the owner's correction
   of 26-Nov-2026, and this file had already named the fault and then declined to fix
   it.** The note here used to say the label was loose in the same direction as the
   middle card's foot -- an analyst DID see several of these stories -- and left it, on
   the ground that the eight cards are what the VP asked for. The owner settled it on
   EAO-58: *even if the story was marked non-event by the model, an analyst also viewed
   it,* so any wording saying it never reached a person is wrong. The card, its popup
   title, its chain line and its lead all moved together, because the claim had reached
   four places and this file already refuses a wrong sentence left standing on one panel
   while two others carry it.

   **What the stage actually means is first-failure, not absence**, so the lead reads
   *We had the story. A person may well have seen it; the FIRST failure was the
   platform's.* and the card's foot reads *the first failure was ours, not a person's
   call.* The partition is untouched -- `_miss_parts()` still splits on the same rows --
   which is what made this a wording change rather than an arithmetic one.

   **The lesson: naming a label as loose in a file nobody reads at a VP review is not
   fixing it.** The old note is quoted above rather than deleted, because the failure
   was the decision to leave it, not the wording.

   **A card's eyebrow is its popup's title.** The dialog is headed with the words on
   the card the reader clicked; a panel headed something else reads as the wrong panel.

   **No label says "Product fixes it".** The owner asked what that meant, and the
   question is the right one -- it names no team a reader could take the number to.
   The two values of `Routed To` do: `Product & Platform` and `EventWatch Ops`.
2. **How the numbers above fit together** -- `nested_donut()` twice, **two nested
   rings side by side**, directly under the cards because they explain them.
   `inbox_totals()` is the one source for the cards as well, so a slice and the card
   above it cannot disagree, and `inbox_rings()` only arranges those figures -- it
   computes nothing.

   **Four forms have now been tried here and the first three each failed differently.**
   A single donut was asked for twice and refused on the arithmetic: a ring draws ONE
   whole split into parts, and these are three wholes nested inside each other. Then
   three left-aligned stacked bars shipped, called a funnel -- **a bar chart named after
   the thing it was meant to be**, where the join between levels was real but implicit
   and a reader had to notice that one bar's grey segment was the next bar's total.
   The owner's verdict was "nowhere close to it". Then a **Sankey**, which drew the
   join honestly and correctly, and the owner's verdict -- twice, the second time after
   a palette rework -- was that it was not worth looking at. `FLOW_COLOURS`,
   `FLOW_SPINE`, `flow_chart()` and `flow_graph()`'s nodes and links all went with it;
   `flow_graph()` itself became `inbox_totals()`, which is the half every caller used.

   **Two rings of two levels each is what covers three levels, and containment is the
   join.** Ring one carries 127 = 103 + 24 on the inside and 103 = 86 + 17 on the
   outside; ring two carries 86 = 51 + 35 inside and 51 = 42 + 9 outside. An outer band
   sits bodily inside the inner slice it belongs to, so nothing has to be added and
   nothing has to be spotted. **The one join a reader still makes by hand is between
   the two rings**, which is why ring two's centre prints ring one's outer slice -- 86,
   in words -- rather than leaving it to be carried across.

   **That also answers the objection that killed the single donut.** The reason three
   rings were refused was that nothing joined them and the reader carried 103 from the
   first to the second. Two rings carry one join, not two, and that join is named on
   the second ring's own face.

   **Colour: the inner ring is the parent and the outer ring is the meaning.** Every
   value is a token this dashboard already uses or a deep step of one. `Reported, but
   wrong` keeps `CAT_SLATE` and `Inquiries` keeps the month chart's teal, because those
   are the colours those two categories wear everywhere else. **`Confirmed misses`
   takes the channel colour rather than a hue of its own** -- it is not a category, it
   is the whole of the second ring, and the two owner hues that would otherwise be free
   (blue, red) are already spoken for one ring to its right.

   **Three layout facts, each found by screenshotting rather than reasoned about.**
   Plotly merges slices that share a label inside one trace, which silently added two
   into one the first time this was built: the rings are separate traces and no two
   slices within either repeat a label. The centre total and the inner ring's own
   labels collided at `hole=0.42`, so the inner ring is fat (`hole=0.30`) and the unit
   rides in the title rather than under the number. And an inner label is **wrapped at
   ten characters, not rotated**: left horizontal it was dropped outright by
   `uniformtext` -- a sixteen-character label does not fit a 65px band -- and set to
   `auto` plotly ran it tangentially, which is read at an angle on the one ring a VP
   reads first. `uniformtext` is `mode="hide"`, never plotly's default shrink, which
   scaled a label to 6px: present, unreadable, and worse than absent because it looks
   like a rendering fault.

   The four equations ride in one computed caption under the pair, for the reason the
   card row's own `42 + 9 + 35 = 86` line was removed: a line of bare arithmetic
   restating the picture is the thing the picture failed to be. Here it is the receipt,
   not the chart.


3. **Complaints by month, and where each one failed** -- `render_monthly_breakdown()`,
   moved here from sixth on the owner's call. It is the view a VP comes to this page
   for, and it sat behind five other blocks.

   **The heading was "Month by month: what came in, and where it failed", and it had
   become false.** "What came in" is the inbox, and the bars stopped drawing the inbox
   the day inquiries left the graphs -- `MONTH_PARTS` went five segments to four and
   every bar sums to **complaints**. So the heading promised emails over a chart of
   complaints, which is the fault this file keeps recording in other words: *a chart
   whose segments add to one total under a caption naming another*. The computed
   caption under the table said the right thing; the heading over it did not, and the
   heading is what a VP reads. **Renaming it was a correctness fix, not a style edit.**

   **One bar per month, five segments**, and every level of the hierarchy sums into the
   one above it:

   ```
   Emails     = Complaints + Inquiries
   Complaints = Misses + Reported, but wrong
   Misses     = Product + Analyst + Process
   ```

   That is a **nest, not two competing cuts of one total** -- which is the fault that
   made the event-type table read as broken arithmetic. `monthly_note()` prints all
   three lines under the table so nobody adds Complaints to Misses.

   **It replaced a grouped complaint-against-inquiry pair that was volume only**: how
   many arrived, and nothing about how many we got wrong, which is the whole of what
   the block was asked for. `monthly_breakdown()` reads `_miss_parts()` and
   `Root Cause`, the same source the eight cards use, so a month here cannot disagree
   with the headline above it.

   **Colour comes straight from `ROOT_COLOURS`** -- Product `--blue`, Analyst `--red`,
   Process `--amber` -- so a Product miss is the same blue here as on the cards. The
   two segments that are not a miss owner take neutral tokens: `--line2` for
   `Reported, but wrong` and `--teal` for an inquiry. The blue-against-green pair this
   replaced carried no meaning at all. **One cost, accepted:** `--red` against
   `--amber` is the weak colourblind pair at dE 13.9 and they would sit adjacent the
   day the first Process miss lands. Every segment prints its own count and the table
   carries all of them, which is the secondary encoding that makes it legal -- but it
   is a real constraint, not a non-issue.

   **Process is zero in every month and the column stays.** All four Process misses
   moved off the flag in the October rulings, so the honest answer to "what about
   process errors" is *none, all year*. A VP who sees no Process column concludes
   nobody measured it. Process is not absent from the book -- it sits inside
   `Reported, but wrong`, which is where it belongs.

   **The miss rate rides above each bar**, so the chart answers "is it getting worse"
   without the reader going to the table. **A month under `THIN_MONTH` emails prints
   its rate muted**: Jan is 3 of 4, where one record moves the figure 25 points, and a
   rate that thin in the same white as a 19-email month invites a comparison that is
   not there. Same rule `missed_verdict()` applies to the trend windows.

   **Three layout facts, each measured rather than guessed.** A segment under about a
   sixteenth of the tallest bar gets no label -- plotly clips the digit vertically
   rather than dropping it, `uniformtext` does not catch it because the text fits
   *horizontally*, and a clipped `1` reads as a stray mark on the bar. The legend needs
   `traceorder="normal"` or a stacked chart lists it upside down against its own stack.
   And the table is **`roomy`, not `wide roomy`**: naming the bases in the headers
   (`Miss rate (of emails)`, `Product share (of misses)`) ran it 300px past its panel,
   and even shortened it was 44px over at content width, so the last column lived
   behind a sideways scroll. Full width fits twelve columns; `nowrap` on `Month` stops
   "Jan 2026" wrapping and doubling every row.

   **No descriptive paragraph under the heading**, on the owner's call -- `add_section`
   now emits no `<p>` at all when `desc` is empty, rather than an empty one the card's
   flex gap spaces as though it held a sentence. The one caption line is a
   reconciliation, not commentary.

   **The hover names the FAILURE, never the team.** It read `Product & Platform
   investigate it` and `EventWatch Ops investigate it`, which is `Routed To` -- an
   internal routing field filled in after the investigation, answering whose desk the
   record sits on rather than what happened to the customer. The fourth read `Reported
   in time, and something about it was wrong`, which is the vaguest line this page ever
   carried: eighteen records over ten distinct failures under one constant sentence,
   leaving "wrong how?" unanswered on the one segment a reader most wants explained.

   `metrics.month_causes()` replaces all four with the causes actually inside that
   month's segment, in the vocabulary the card popups already print -- so May reads
   `9 product misses - keywords missed it 4 · no monitored source 3 · it never surfaced
   to an analyst 2`. `MONTH_PARTS` keeps a meaning each as the **fallback**, reworded to
   say what happened rather than who routes it; the event-type chart, which pools the
   year and has no per-row hover, still draws on them.

   **It lists every cause and folds nothing** -- `named_causes(..., top=None)`. The cap
   was `top=2` and the owner's question was the right one: *what is 2 more?* There is no
   month in the tracker where an owner carries more than **three** distinct causes, so
   the cap hid nothing and only invited the question. The card popups keep `top=2`
   because they pool the whole year, where the tail is real.

   **Every cause carries a reason, and the reason is in the PANEL, not the hover.**
   The owner's questions after the causes landed were the right ones -- *"it never
   surfaced to an analyst -- why?"*, *"platform bug also needs some supporting
   detail"* -- and the first answer put the reason on each hover bullet. That was
   wrong, and the owner named it: *text heavy, miss matching and very confusing.*

   **Screenshotting it showed six faults, and THREE OF THEM WERE THE PROBE LYING.**
   What the screenshot caught was three separate boxes, 360 / 381 / 396px wide, covering
   four months of the chart; no month header on any of them; and a reverse reading order,
   `reported, but wrong` first and `product misses` last. All three were written up here
   as defects. **The owner then sent a screenshot of the real thing and none of them
   exists**: a real mouse draws **one unified box, headed with the month, reading
   Product then Analyst then Wrong** -- the legend's own order.

   **`Plotly.Fx.hover(gd, [{curveNumber, pointNumber}, ...])` does not exercise
   `hovermode="x unified"`.** Passing explicit points takes plotly's per-trace path, so
   it draws one box per trace, positions each by its own y value and drops the shared
   header. That is the probe's layout, not the page's. The array form is still the right
   way to read a hovertemplate's TEXT back -- which is what this file already prescribes
   it for, and what it got right -- but **a unified hover's layout cannot be judged from
   it**, and `mouse.move` fires nothing here, so the only way to see it is a human with
   a mouse.

   **The lesson is the one this file keeps relearning in other costumes: a measurement
   taken down a different code path is not a measurement of the thing.** Three
   screenshot-derived "defects" went into a commit message and a PR before anyone saw
   the real render. What survived the correction were the three faults that were about
   the content rather than the frame: the count buried mid-line, two registers in one
   box (lowercase verb phrases against capitalised terms), and a redundant line whenever
   a segment held one cause. Those were real, the rewrite was still right, and the
   box-size figures below describe the probe's boxes -- useful as a before-and-after of
   the same path, not as the page's own dimensions.

   **The division now is: the hover answers WHAT and HOW MANY, the panel answers WHY.**
   A hover is transient -- nobody reads a paragraph before the mouse moves -- and the
   panel is one click away and stays still. So `_hover_lines()` drops the reasons,
   leads with the count in bold, and folds a single-cause segment onto the segment's
   own line:

   ```
   9 product misses
     4  Keywords missed it
     3  No monitored source
     2  It never surfaced to an analyst
   1 reported, but wrong - Wrong sites called impacted
   ```

   Measured after: the boxes are **205 / 233 / 201px** against 360 / 381 / 396, the
   worst month is **11 lines** rather than 13, and **nothing wraps**, so no line is
   ragged and the wrap-at-76 machinery is gone with the prose.

   **Sentence case, never `.lower()`.** Lower-casing everything was the obvious way to
   get one register and it prints `warroom not raised`, flattening a product noun.
   `_sentence()` raises the first character only -- never `.capitalize()`, which
   lower-cases the tail and gives `Warroom` and `Gaas` -- so a hover line reads
   **identically to that failure's label on Analysis**, which is what deriving
   `PLAIN_SUBTYPE` from `SHORT_CAUSE` was for.

   **`driver_bar()` carries the reason as a second tick line**, quieter and smaller
   under the driver, which is the `fault-why` arrangement the delivered-but-wrong rows
   already use. It was hover-only, and moving the month chart's reasons into a panel
   whose own reasons are also a hover would have moved the problem one level down
   rather than solving it. Rows go 38px to 46px to hold two lines.

   **The reason cap is 56 and the longest `CAUSE_WHY` is 48.** At 46 it cut two of them
   mid-word -- *"captured, but it never reached the analyst..."* -- which is the fault
   this file already records against ellipsis truncation on the record grid. The cap is
   a guard against a future long entry, not a trim of the current ones.

   **That open question is closed, by the owner's own screenshot of the live page.**
   One box, headed `Jun 2026`, trace order correct, ten lines for the worst month on
   screen, sitting over about two neighbouring bars rather than four. The compaction was
   deliberately written not to depend on the answer, which is the only reason the wrong
   diagnosis cost nothing.

   **`CAUSE_WHY` is a DEFINITION per sub-type, not a paraphrase per row.** A definition
   is true of every row under that cause and cannot go stale; a per-row summary would
   be four lines where a cause holds four records and would move every time a ticket is
   edited. All four `Alerting Gap` rows prove the point -- they say the same thing in
   their own words and two carry it as a field (*Captured Feed Surfaced Late*,
   *Feed/Application-to-Analyst Handoff Gap*), so the one line is "captured, but it
   never reached the analyst queue".

   **`RECORD_WHY` is the exception, and it exists because one line would be false.**
   The three `Visibility` rows are three unrelated production faults -- a query timeout
   (Eaton CAN-3242), a WarRoom published empty (Danaher CAN-3278), a bulletin missing
   from the news dashboard (Ford CAN-3377) -- and the two `Platform Bug` rows are two
   unrelated defects. So those five records carry the owner's own one-line answer,
   keyed on the **ticket**, which is the one identifier that does not move when a row is
   re-sorted or re-worded. It is typed text, which this file normally refuses: the
   justification is that `what_happened()` reads the first sentence of `RCA Details`,
   and on CAN-3377 that is "The ticket carries no root-cause statement" -- true, and
   useless as a tooltip. Kept to five records and nowhere near a figure.

   **`_cause_ranking()` and `wrong_ranking()` key on `(name, why)`, never the name
   alone**, so a cause whose rows do not share one answer splits into two bullets
   instead of one of them standing for all three.

   **`audit_pages.month_panel_problems()` fails on a bullet with no reason.**
   `CAUSE_WHY` has no fallback and `_bullets()` simply omits the clause, so a sub-type
   added tomorrow would print a bare bullet silently. Proved by deleting one entry and
   watching it fire on eight months.

   **`name_bugs=True` answers "what bug?".** `SHORT_CAUSE` gives `Platform Bug` the
   category "a confirmed software bug", which names no defect anyone can act on -- the
   same objection `NAME_THEM` exists for on the card popups. With the flag such a row
   contributes its own `defect_name()`, so April reads `impact confirmation not sent for
   4 tier 2 sites`. There is exactly **one** bug in the whole miss book (Harman,
   CAN-3298), so this costs one line and removes one dead end. It is opt-in because a
   defect name is long and the card popups' lines are short.

   **Click a month and it opens its own breakdown** in an `st.dialog`:
   `render_root_tier()`, the owner cards and driver bars split out of
   `render_root_cause()`, run against that one month. The popup looks like the Root
   cause page because it **is** the Root cause page's code -- a second implementation of
   those cards would be a second set of numbers waiting to disagree.

   **The panel carries THREE sections because the bar does, and it carried two.**
   `render_root_tier()` draws confirmed misses only, so a reader clicking a bar of 17
   met a panel accounting for 16 -- the slate segment visible on the chart had no
   representation in the dialog at all, and nothing on the panel said where the missing
   record went. It now ends with the delivered-but-wrong block for that month, drawn
   from `bulletin_errors()`: the same fold the summary's pills and the fourth card's
   popup use, so the 18 cannot be told three different ways on one page. `Process` is
   zero in every month, so what a reader actually sees on the chart and in the panel is
   Product, Analyst and Reported-but-wrong -- three each, which is the match.

   **The panel opens with both equations on one line, and that is where the inquiry
   count lives.** It used to open with a chain (`19 emails > 17 complaints > 16 misses`)
   and close with a caption carrying the other two figures, so a reader held three
   numbers from the top of the dialog to the bottom to check it added up. It is now
   `19 emails = 17 complaints + 2 inquiries  ·  17 complaints = 16 confirmed misses + 1
   reported, but wrong`. **Inquiries are named in words and drawn nowhere** -- not a
   segment, not a slice, not a hover -- which is the owner's rule applied to the one
   place the email total would otherwise be lost.

   **`audit_pages.month_panel_problems()` gained both.** It asserted the owner cards
   and the driver bars; it now also checks that each clause of that line is true and
   that the wrong-bulletin groups sum to the month's own `Wrong` count. Proved by
   seeding a dropped record and watching it fire on nine months, then restoring it.

   **The month is the click target, not the segment, and that is a correction to the
   obvious design.** A segment of one or two emails is about 10px tall, which is the
   fault already recorded on the driver bars: *"a one-miss bar is fourteen pixels wide,
   and Other and Needs Review are exactly the short ones -- the rows a reader most wants
   explained were the hardest to hit."* Vertically it is worse. There are also 19
   non-empty owner cells against 10 months, **four of them holding two records or
   fewer** and six drawing a single bar, so segment panels would be more panels and
   thinner ones. And the figure the owner asked this to look like shows two owners side
   by side, which is a month, not a segment.

   **`selected` and `unselected` pin the MARKER and the TEXTFONT, and pinning only
   the marker was a shipped bug.** Streamlit's selection styling dims every point the
   reader did not click -- bars and their labels alike. The first fix named `marker`
   and stopped there, so the bars stayed solid, **21 of the 22 in-bar counts dropped to
   `fill-opacity: 0.2`, and they stayed faded after the dialog closed**: a reader
   clicked one month and the numbers vanished off every other month of a chart that
   otherwise looked fine. The owner reported it as "the divisions of complaints
   disappeared", which is exactly what it looks like.

   **A half-pinned selection is worse than an unpinned one**, because the half that
   works hides the half that does not -- the bars looked right, so nothing suggested a
   selection was the cause. Measured both times by reading `fill-opacity` back off
   every bar AND every label after an Escape; the first pass read it off the bars only,
   which is why it passed. **Anything on this trace that plotly can dim -- text, a
   marker line, error bars -- has to be named in both dicts.**

   **Only the Executive Summary passes `clickable=True`.** The chart's widget key is one
   piece of session state; two pages sharing it would have a month opened here open
   again on Monthly trend.

   **That guard was broken for as long as it existed, by a shadowed loop variable.**
   `monthly_stack(frame, key=None)` built its traces with `for key, colour, meaning in
   MONTH_PARTS`, which rebinds the parameter: after the loop `key` was always
   `"Inquiries"`, the last entry in `MONTH_PARTS`, whatever the caller passed. So
   `if not key` could never fire and the plain non-clickable chart was **unreachable
   code** -- every caller got a click handler -- and the chart's widget key was the
   literal string `"Inquiries"`, so the one piece of session state documented as
   belonging to exactly one page was filed under a name no page chose. Neither had a
   visible symptom, because only one page draws the chart. The loop variable is `part`
   now. **A parameter named for what a loop iterates over is a parameter a loop will
   eat** -- and nothing on screen says so.

   It was found by probing the live DOM for `st-key-monthly-stack` and getting zero
   elements while `st-key-Inquiries` returned one.

   The dialog is **`width="large"`**, the one departure from `medium` on this dashboard.
   `large` was rejected for the card popups because a line of prose stretches past
   1200px and nobody tracks it back to its start -- cards and bars have no such problem,
   and two owner cards with their driver charts do not fit 700px.

   **Two chart-furniture facts, both found by screenshotting.** Plotly's modebar floats
   over the top-right of the graph on hover, exactly where the click hint sits, so the
   modebar is docked `orientation="v"` down the right edge instead -- cheaper than
   hiding it, which would take the download and zoom buttons with it. And under
   `hovermode="x unified"` the box already prints the month as its header, so a
   hovertemplate carrying `%{x}` reads "May 2026 · 9 product miss" under a heading that
   says May 2026.

   **Only one `st.dialog` may open per script run, and a plotly selection is sticky.**
   `st.plotly_chart(on_select="rerun")` goes on reporting the clicked month on every
   later rerun for the life of the session, so a month clicked once and then any card
   clicked afterwards opened two dialogs in one run. Streamlit raises
   `StreamlitInvalidLayoutContextError: Only one dialog is allowed to be opened at the
   same time`, and because the raise happens inside `render()` nothing below it draws
   -- the whole Executive Summary goes down, on the deployed app, after one ordinary
   pair of clicks. `render_monthly_breakdown()` therefore remembers the month it last
   acted on in `st.session_state["monthly-stack-opened"]` and opens only on the run
   where the selection **changes**; `None` is stored too, so clearing the selection
   re-arms the same month. That also stops a dismissed panel re-opening on the next
   filter change. **Any new dialog on a page that already has one has to answer the
   same question: can both fire in a single run.**

   **`smoke_app.dialog_problems()` is why that cannot ship again.** Every other check
   in that script loads a page and counts what it drew, so a panel that exists only
   after a click was outside the gate entirely -- which is exactly how this reached the
   dashboard. It clicks a month, dismisses it, then clicks a card, in that order
   against one session's state: **the sequence is the bug**, each click is clean on its
   own. Verified the way `selftest.py` verifies a rule -- reverted the fix and watched
   the gate fail with the real error, then restored it and watched it pass.

   **`audit_pages.month_panel_problems()` is what keeps the dialogs honest.** A month
   panel is only in the DOM once a reader clicks, so the scrape never sees it -- the
   same hole `card_detail_problems()` closed for the eight cards. The panel reuses the
   renderer rather than carrying a payload, which is what stops it drifting and also
   means there is nothing to read back, so the check **recomputes both levels from the
   CSV**: a month's owner cards sum to that month's confirmed misses, and each owner's
   driver bars sum to that owner's card. It derives `Month Label` the way `data.py`
   does, because a check that silently found no months would pass on every tracker. Ten
   panels, thirty assertions; seeding one wrong owner count fires all three levels.

   **The tables ARE expanders now, and the condition this file set was met in the same
   commit.** On the owner's call every big table sits in a collapsed
   `st.expander("Show the numbers")`, with its chart above it. A collapsed expander lays
   out at zero height, so `innerText` reads empty and a gate goes on passing while
   checking none of the rows it hides. `OPEN_EXPANDERS` in both `smoke_app.py` and
   `audit_pages.py` sets `open` on every `<details>` before counting and again before
   scraping -- re-run after each poll, because a Streamlit rerun rebuilds the element
   and loses the flag.

   **Proved, not assumed.** Measured on the live page: 6 expanders, 0 open by default,
   and every table's `innerText` reads **0 characters** while collapsed against
   544 / 260 / 955 / 2060 / 896 after the opener runs. That is exactly the blindness
   this note warned about, now closed rather than merely described. `stickytotal` keeps
   the monthly foot on screen inside its box.

   It is shared with **Monthly trend**, for the same reason every other shared block
   is: two pages drawing the same months from two copies is how they end up disagreeing.
**What customers sent us is GONE, and so is the rule that said not to remove it.**
Two donuts sat here -- `overview_split()`, the inbox in three mutually exclusive
parts, and `miss_owner_split()`, the misses by who fixes them. The owner removed
both, in the owner's own words: *"I liked the donut view actually, so I am still confused.
But you are right it is not adding any value. So remove it."*

**This file previously said "Do not remove it again", and that line was written
about a different event.** The second ring had been deleted here once on my own
reasoning, with nobody asking -- which is what the prohibition was for. It does not
bind the owner's own instruction, and a rule that cannot tell those two apart is a
rule that freezes a page against its owner. The record of why it stood is kept
because the argument is still sound where nobody has asked: the rings answered
"what came in and how much of it was ours", the cards answer "and what do we do
about each".

**What makes the removal defensible on the merits, not just on instruction:** the
left ring's three slices are the first row of cards, which prints all four figures
with their bases, and the right ring's two are the month chart's own segments and
the root-cause cards' own shares. Three tellings of one split, which is the test
`insights()` failed. The 127 / 103 / 86 / 17 on the cards is the same arithmetic
with more of it visible.

`donut()`, `overview_split()`, `miss_owner_split()`, `MISS_COLOURS`, `SPLIT_COLOURS`,
`SPLIT_MEANING` and the `.donut-pair` CSS all went with it -- no caller remained for
any of them. **The two rings on the page now are `nested_donut()`, a different
function and a different chart**: `donut()` drew one flat ring and is still only in
history, so a reader asking for one of those back is asking for it to be restored, not
for a variant of what section 2 draws.

**And a donut was then asked for again, three times, and the third answer is the one
that stands: two NESTED rings, side by side.** The owner's reason was right throughout
-- *"just by looking at the cards a user might have to sit and do the additions"* --
and what was wrong was the form each time. **The eight cards are a three-level NEST,
not one partition**: 127 = 103 + 24, then 103 = 86 + 17, then 86 = 42 + 9 + 35. A flat
ring draws one whole split into parts, so covering that takes three of them with
nothing joining them, and the reader still carries 103 from the first to the second --
which is the addition the block exists to remove. A **nested** ring draws two levels at
once by containment, so two of them cover three levels with exactly one join left, and
that join is printed in the second ring's centre.

**The rule, corrected:** reach for a flat ring only when there is exactly one whole;
reach for nested rings, a funnel or a cascade when the parts of one level are the whole
of the next -- and when you do, say on the chart where the levels join.

The two donuts removed above are not these two. Those were `overview_split()` and
`miss_owner_split()`, two flat rings telling the same split the cards and the month
chart already told. These draw the nest the cards cannot show, which is the thing
neither of those did.

4. **Is it getting better** -- `render_trend()`: an arrow, the dashboard's only
   time-series chart, and the months behind it. Set out in full below, with the two
   things that make it honest -- three-sigma control limits so it reads flat on noise,
   and `_volume_caveat()` saying out loud that at these volumes the test can only ever
   detect an improvement.

   **It is written for a VP, and the first cut was not.** The owner said they did not
   understand the timeline, and that was a verdict on the wording rather than on the
   statistics. A control chart is unreadable to anyone who has not met one, so: the
   legend says **Usual swing** and **Year average**, not "Normal variation" and
   "Average"; `trend_note()` answers in one sentence beginning **No change** / **Worse**
   / **Better** rather than describing what a band is; and **one caption teaches the
   whole chart** -- *"The shaded band is how much this number normally bounces about. A
   month inside it means nothing changed; only a month outside is news."* Nothing on
   screen says sigma, pooled or p-chart. That reasoning lives here, where the next
   person to move the threshold will look for it.
5. **Why the events were missed** -- two tiers, and the page's headline above both:
   *N of 78 misses never entered our system*, computed from the source and keyword
   buckets so it cannot go stale. That sentence is the number Product sizes the
   source-and-keyword problem with; what to buy against it is deliberately not on the
   dashboard.

   **Top tier**: `root_summary()` gives one card per root cause, biggest first -- the
   count, its share of all confirmed misses, and who owns it (`ROOT_OWNERSHIP`: Product
   *Detection and system coverage*, People *Analyst assessment and review*, Process
   *Workflow and control*). Blue, muted coral and amber, the app's own `--blue`, `--red`
   and `--amber`.

   **Card and bars sit in one column each**, not in two rows of three. As two separate
   `st.columns` calls the cards were one row and their drivers another, so at the width
   this is read at the eye had to carry "Product" down past a card border to know whose
   bars it was looking at, and three equal-height cards pushed every bar a full card
   below the fold.

   **All three driver charts share one x scale** (`driver_bar(..., xmax=widest)`). Each
   autoscaled before, so Process's 2-miss bar drew almost as long as Product's 24 --
   three panels side by side are read as a comparison whether or not they are labelled
   one, and bar length is what a reader takes from a bar chart before the number beside
   it. The axis stays hidden; the count still rides on the end of every bar.

   **The driver table is `wide roomy` with a wrapped meaning column.** This was the
   worst thing on the page: `wide` sets `white-space:nowrap` on every cell, and
   `excel_bar_table` had no wrap support at all, so a column of sentences ran the table
   off the right of the panel and the reader scrolled sideways to read an explanation.
   `excel_bar_table` now takes `wrap` (columns that hold a sentence: left-aligned,
   340-640px, `white-space:normal`), `raw` (columns whose value is already HTML --
   the owner pills, and nothing else; everything a human typed still goes through
   `esc()`), `classes` and `caption`. The `roomy` variant is the typography: 12px
   padding, 1.5 line-height, a 14px first column, tabular figures on every number and a
   quieter header. Measure the result with
   `table.getBoundingClientRect().width` against `.table-wrap` `clientWidth` -- every
   table on the page now fits its panel except Customers impacted, which scrolls
   sideways by design.

   **The Owner column is one pill per owner** (`owner_pills()`), in that owner's colour
   from `ROOT_COLOURS`. It was the string "Product 12 · People 3", which reads as a
   single value and makes a reader parse two names and two numbers out of one run of
   text, in the column a VP actually looks for. `downloads()` strips the tags on the way
   out, so the CSV reads "Product 12 People 3" rather than a span.

   **Bottom tier**: `root_drivers()` under each card -- **every driver, no `Other`**.
   It used to name the top four and fold the tail into one `Other` whose hover listed
   what was inside, and the owner asked where `Other` was still coming from. It is a
   residue bucket, the exact thing `miss_categories()` refuses to have for the reason
   given there: nobody can act on it, and a driver added tomorrow lands in it and is
   never seen. The owners carry six and five drivers on the current data, which fits
   without folding anything. `top` survives for a caller that wants a head and defaults
   to the whole list. All three charts pad their axis to the longest list (`slots`)
   rather than stretching their bars to fill the panel: equal panel height with three
   different bar thicknesses compares shapes, not numbers. `takeaway()` states the
   finding underneath in one computed sentence, and `driver_table()` lists every driver
   with its meaning and a Total row -- it calls `root_drivers(top=99)`, so nothing is
   folded there and the chart's `Other` can always be looked up in full.

   **`root_drivers()` groups on the Driver alone, never on the driver AND its meaning
   text** -- and that was a live defect a VP would have met. Keyed on both, two
   `(Root Cause, Sub-type)` pairs sharing a driver but carrying different plain-English
   wording split into two bars with the same name: the People chart drew
   **`People / Analyst Miss` twice, 26 and 2**, which is one label in two places and the
   same fault the owner caught on `Event Identification`. It is one bar of 28 now. The
   meaning shown is the biggest contributor's, because the bar is labelled by driver and
   the sentence has to describe the rows actually in it. **Anything that aggregates on a
   label groups on the label and nothing else** -- the rule this file already states for
   `root_frame()`, `account_failures()` and `audit_pages.miss_buckets()`.

   **The hover rules below were written for the `Other` row and still bind every bar:**

   * **`hovermode="y"`**, so the tooltip fires anywhere along the row rather than only on
     the bar. A one-miss bar is fourteen pixels wide, and `Other` and `Needs Review` are
     exactly the short ones -- the rows a reader most wants explained were the hardest to
     hit.
   * **The text is wrapped with `<br>` at 44 characters before it reaches plotly.**
     Plotly's hover label does not wrap and is not clipped to the panel: at a third of
     the page width the meaning ran off both edges and lost its own ends.
   * `plural()` writes "1 confirmed miss" and "2 confirmed misses". A leadership page does
     not print "miss(es)".

   **Verifying a tooltip needs plotly's own API, not a synthetic mouse.** Playwright's
   `mouse.move` fires no hover on any chart on this page -- checked against all eight, not
   assumed -- so the test drives `Plotly.Fx.hover(gd, [{curveNumber, pointNumber}])` and
   reads `g.hoverlayer`'s text back. That tests the hovertemplate and its customdata,
   which is the part that can actually be wrong. The clipping was only visible in a
   screenshot taken while the label was up.
**Errors in the bulletins we sent** -- `render_bulletin_errors()`, directly under the
root-cause section, because between them they are every complaint. Section 5 covers the
**86 misses and stops**; these are the **17** where the event reached the customer in
time and the bulletin itself was wrong, and until this landed they existed only behind a
click on the fourth KPI card. The caption prints the join rather than leaving a reader to
subtract: **86 + 17 = 103**.

**It is pills, and four other forms were built and rejected first.** A second bar series
on the driver charts broke the card above it. A third owner card asserted that "Product
reported it", which is false -- **analysts report every event, Product reports nothing**,
and that correction is why the block is its own section rather than a card in the tier.
A treemap turned nine groups into a wall of rectangles. A unit chart of plotly squares
read as a different product beside the KPI cards. **Seventeen records is not a bar
chart**: a bar of 3 against a bar of 1 exaggerates a difference of two emails, and five
of the nine groups hold a single record.

**One tapered pill is one complaint, and it carries the customer's name.** The owner
colour starts solid at the pill's left edge and fades across it -- a flat fill strong
enough to read as a colour was too strong to read text on, and one quiet enough for the
text stopped telling Product from Analyst apart; the gradient is the only version that
does both. The name costs nothing in space and changes what the block is worth: **Eaton
appears on four of the nine failures**, which no aggregate shows. Drawn in HTML, not as
plotly markers, because these are chips and the rest of the page's chips are HTML.

**One pill is one ACCOUNT, not one Customer cell, and the slash is why.** `Eaton/Ford`
and `Penske/Ford` are two companies each, and every other count in the app already reads
them that way -- `customer_exposure()` explodes on the slash, `names_match()` matches
either side. The pills were the one place still printing the raw cell, and the owner
found it from the filter: narrow the sidebar to Penske and the `Penske/Ford` row
survives, so a pill reading `Penske/Ford` names Ford inside a view Ford was filtered out
of. `accounts_on()` splits it, so Penske and Ford get a pill each.

**The cost is that pills outnumber records, and it is stated on the panel.** Two of the
seventeen name two accounts, so nineteen pills cover seventeen complaints, and the
number on the right of each row stays the **record** count throughout. The caption names
the gap -- computed from `bulletin_errors()["pills"]`, never typed -- which is the same
rule the Customers impacted table's total row follows: **where the parts cannot sum to
the headline, say why on the panel.**

**Pills fold on `(customer, owner)`, never on the customer alone.** Two identical pills
on one row is repetition rather than a finding, so `Eaton` twice becomes `Eaton x2` and
the row count still prints the real total. Folding on the name alone would hide a
customer appearing under two owners on one failure, which is a real split.

**`WRONG_GROUPS` is the one fold, shared with the card popup**, so the 17 cannot be told
two different ways on one page. Three groups were split out of broader ones when this
was built, each because the owner of the fix differs: `Incorrect geocode` left the
supplier group (the Data team, not an analyst), `Wrong routing data` left it too (tenant
linkage is Platform's), and `Wrong industry tag` left `Not visible on portal`, because a
tag an analyst set is not a portal that failed to render. Seven groups became nine.

**Three more labels were renamed on the owner's reading, and the test each time was
whether a reader could get from the label to the record.**

* **`Wrong routing data` is `Another customer's sites appeared`.** The old label named
  a data field. The one record is Molex / CAN-3263, where an **Arrow Electronics site
  belonging to another tenant showed inside Molex's own portal** -- which no reader
  could have recovered from "wrong routing data".
* **`Wrong industry tag` is `Wrong industry selection`.** The owner asked whether the
  two meant the same thing; they do, and the field is selection. On the one record
  (Ford, 02-Apr) the tag was **missing**, not wrong, so the reason allows for either.
* **`Not visible on portal` KEPT its label and gained three reasons.** The label is
  accurate -- we published it and their portal did not show it -- and what was missing
  was the why, which differs on all three rows. That is the case `RECORD_WHY` was
  built for.

**`Wrong impact call` is `Wrong sites called impacted`, and the rename fixes an
unanswerable label.** The owner's question was the test: does it mean we raised impact
that was not needed, or failed to raise impact that was? **All three records are
over-inclusion** -- Winter Storm Fern's geofence, Eaton's commodity alerts against a
customer who buys software supply-chain risk, and Woodward's California sites pulled in
by two storms merged into one WarRoom. The other direction cannot land here by
construction: if nothing reached them it is a confirmed miss, and if a bulletin went out
with a supplier left off it is the supplier group. **The day an under-call on a
delivered bulletin does land here, this label is a lie and the group needs splitting**,
the way `Incorrect Geocode` was split out of the supplier group. Say it now rather than
have it caught on a customer call. `Incorrect suppliers selected` became
`Incorrect supplier selection` in the same pass, on the owner's wording.

**`Alerting Gap` came OUT of the `Platform bug` group, and that is the `NAME_THEM`
check being applied rather than skipped.** `NAME_THEM` prints each record's own
`defect_name()` in place of a category line, and this file already warns to read the
titles before putting it on a group. It was on `Alerting Gap` anyway, and those titles
name the **event**: "Bain Fire", "Vigo Metropolitan Area, Spain", and on the one
delivered-but-wrong row of the set "No EventWatch Notification", which tells a reader
nothing at all. The sub-type's own sentence is the clear answer here, so it takes its
own group -- `Captured, never reached an analyst / We had the story and it never
surfaced to an analyst` -- and only `Platform Bug` keeps `NAME_THEM`. Ten groups now.

**`Review` and `Analyst Review Miss` read `the analyst overlooked it` in `SHORT_CAUSE`,
not `an analyst judged it not impactful`.** The second is the softer reading of the same
rows and it describes a decision taken; the owner's own definition of this failure is a
look not taken -- *the news came on the portal, but the analyst did not look at it
carefully and moved it to Not Impactful*. `SHORT_OWNED` keeps the Product reading of
`Review`, which is the **model** deciding, so the word "analyst" can never print over a
Product row.

**Every label is a TERM, and its sentence is a VISIBLE line under it -- not a hover.**
They read "The supplier list was wrong", "We called the event wrong", "Sent twice, or
merged wrong" until the owner named the fault: a label competing with its own number is
a label nobody scans. So the sentence moved to `note` -- **and `note` was only a `title`
attribute**, which is how "Not visible on portal" and "Platform bug" came to sit on the
page as bare terms the owner then asked about twice. **A term that needs a hover to be
understood is a term nobody scans either**, which is the same objection one step on.
`fault-why` prints it under the label, quieter and smaller, so the term carries the row
and the sentence answers it. The `title` hover stays on the **pills**, where it does the
job a title is actually good for: the per-complaint date, ticket, event and finding.

**Keep both halves or neither**: terms as labels with no sentence beside them is the
state that instruction was written against, and the hover-only version was half of it.

**A group holding ONE record prints that record's own reason**, from `RECORD_WHY`. The
group note is a sentence true of every row under the label, which is right on the
summary -- where `Not visible on portal` pools three unrelated production faults -- and
needlessly vague inside a month dialog, where it is one of them.

**The hover names the complaint, not the row the pill is sitting in.** The first cut
printed the failure, the owner and the customer -- and the failure is already the label
at the head of that row while the customer is already written on the pill, so two of
its three lines told a reader what they were looking at. `_pill_title()` opens with the
account and who fixes it, then the failure and its meaning, then **one block per
complaint folded into that chip**: the date the customer wrote in, the ticket to open,
the event, and what the record says went wrong. A `title` attribute is plain text, so
the structure is `&#10;` line breaks and every value goes through `esc()`. All four
lines are columns on the record (`record_note()`), so none of them can go stale -- the
same constraint `what_happened()` is held to below.

**`what_happened()` is derived, never typed.** The table's last column is the first
sentence of the record's own `RCA Details`, falling back to `Comments`, with the daily
Routine's `Staged from Jira EAO-NN (status).` preamble stripped. Seventeen hand-written
explanations would be seventeen strings that go stale the day a ticket moves. Two
records say "No cause recorded on the ticket" and that is the honest reading, not a gap
to be filled in.

**The accent is `CAT_SLATE`, not an owner hue**, because the 17 are 9 Product, 7 People
and 1 Process -- the same rule `Reported, but wrong` is held to everywhere else.

**It adds a table and no chart to each page**, which is itself the check: `smoke_app`
went `(8, 5) -> (8, 6)` and `(10, 18) -> (10, 19)`. A chart count that moved would mean
the pills had been quietly redrawn as plotly.

6. **Customers impacted** -- `miss_by_customer()`, the eight worst as a stacked bar and
   **every** account in a scrolling table. The row carries **both bases**: `Emails` with
   `Complaints` and `Inquiries` beside it (every email that named the account), then the
   failure columns and `Misses` (confirmed misses only, a smaller number from a different
   base). "44" on its own does not say 44 of what. It is a scroll box, not a collapsed
   expander: a collapsed expander lays out at zero height, so `innerText` reads empty and
   `audit_pages.py` silently stops reconciling every row it hides. All 33 accounts are
   audited because of that choice, and the table is `variant="wide"` so seventeen columns
   do not wrap every header into seven lines. The total row is `position:sticky` at the
   foot of the box (`stickytotal`, added only when `height` is set -- on a table that does
   not scroll, `bottom:0` would pin the row to the *page's* scroll instead), because
   otherwise the one row a reader opens the table for sits twenty-three rows below the
   fold.

   **The chart carries an account dropdown, and the picked view is a RANKED bar rather
   than a one-row stack.** The owner's ask was "the graph type remains the same just add
   a customer dropdown and the graph will show us the issues we observed for the selected
   customer". The literal reading -- filter the stacked bar to one row -- was built and
   rejected: one account is one bar, so every failure name lives in the **legend and
   nowhere else**, and Ford carries ten of them. The rows become the failures instead,
   one bar each in that bucket's own colour from `miss_colours()`, so the picture answers
   "what failed for Ford" at a glance in the same words and the same colours as the
   all-accounts view above it. Horizontal bar, same vocabulary, same palette -- what
   changes is what a row IS.

   **The selector narrows the CHART only, and that is not a style choice.**
   `audit_pages.total_row_problems()` checks this table's foot against the CSV-wide
   distinct counts through `reconciled_totals()`, which is keyed on the miss-bucket
   column signature; narrowing the table to one account would make that foot disagree
   with the tracker and fail the gate. It is also the precedent the sub-type heatmap and
   the geography block already set: a selector that filters a block fits the pattern.

   **Its key is prefixed**, like `render_geography()`'s and `render_account_view()`'s,
   because the block draws on two pages and one piece of session state shared between
   them would have an account picked here picked again over there.

   **`smoke_app.EXPECTED` does not move**, because the default state is All accounts and
   the chart count is one either way -- which is the matched-pair check saying nothing
   was added or lost, only switched.

   **`render_account_view()` is folded in here and is OFF on the Executive Summary**
   (`account=False`), which is two owner calls on the same day and both of them right.

   The first asked for it: *"exactly like this section where we select the customer and
   get a view I need this similarly for Customers impacted"*. It had run only on
   Analysis, several blocks below, so the summary listed thirty-five accounts and gave
   a reader no way to open one. The standalone call on Analysis went at the same time,
   so there is one call site and the two pages cannot drift. `key` prefixes the widget
   and every download, for the reason `render_geography()` carries one: **one piece of
   session state shared between two pages would have an account picked here picked
   again over there.**

   The second took it off the summary: *"it is not in the design pattern and is only
   causing confusion"*. **The objection is the shape, not the content**, and it is this
   file's own rule turned back on a block added under it. Every other section of that
   page is one chart, one collapsed table and one computed caption, read top to bottom;
   the account view is a selector, its own KPI row, a takeaway and three
   chart-and-table pairs -- a second page embedded in the sixth section.

   **The geography comparison that produced it does not actually hold, and that is the
   lesson.** That block's selector narrows the ONE chart and table it already draws;
   this one opens a whole view underneath. **A selector that filters a block fits the
   pattern; a selector that spawns a sub-page does not** -- check which of the two an
   ask is before reaching for the precedent.

   Executive Summary went `(10, 7)` to `(13, 10)` and back to `(10, 7)`, Analysis
   unmoved at `(12, 20)` throughout -- the matched pair doing its job in both
   directions.

   **Its total row does not add the columns up, and that is the fix for a real bug.** The
   rows deliberately double-count: accounts split on the slash, so an email naming two of
   them appears on both rows. Adding the columns gave **120 emails against a tracker of
   115**, 81 misses against 78, and 27 / 24 / 13 where the miss chart directly above said
   26 / 23 / 12 -- a table whose own total contradicted every other number on the page,
   which is the first thing a reader challenges. Exactly five emails name two accounts
   (three `Ford/GM`, one `Eaton/Ford`, one `Penske/Ford`), three of them misses.
   `customer_totals()` returns the distinct counts and `excel_bar_table(..., totals=...)`
   prints those, with a computed caption naming the overshoot so the gap is explained
   rather than noticed. The `% of Total` column keys on the tracker's own miss count too
   -- it was a share of the exploded 81, a base that appears nowhere else.

   **The general rule: a total row is a reconciliation, not a sum.** Where the rows
   double-count on purpose, the foot has to carry the figure the rest of the dashboard
   uses, and the caption has to say why they differ.
**Which events we are worst at** -- `miss_rate_by_event_type()` and `rate_bar()`, directly
above the event-type block and deliberately NOT in its grammar. That one ranks by miss
COUNT and answers "what do we see a lot of"; this one ranks by RATE and answers "what are
we worst at", which no page could say: Factory Fire is 12 of 19 and Bankruptcy 15 of 17,
so on a count ranking the worse category sits lower and reads as mid-table. The x axis is
a percentage and its title names whose, because two ranked bars of one population drawn
alike is the pair this page already removed once.

**The split is what makes it a decision rather than a league table.** Bankruptcy and Cyber
Attack sit within ten points of each other and are the opposite problem -- 14 of
Bankruptcy's 15 misses never entered the pipeline, which source and keyword work moves,
while 7 of Cyber Attack's 15 were seen by an analyst, which no source budget touches. **A
rate on its own would rank them together and point the money at the wrong one.** The three
segments are `_miss_parts()`, the same partition the eight cards and the nested rings use,
so a segment here cannot disagree with a card above it and the three always sum to that
type's miss count however the taxonomy grows.

**`RATE_PARTS` lives in `components` beside `MONTH_PARTS`, not in `metrics`.** It is the
rings' own three labels and three colours -- two steps of `BLUE_RAMP` and the People hue --
so the block teaches no new word and no new hue, only the rate. A segment colour is a
drawing decision; putting it in `metrics` would have had the module that computes a total
also choose how it looks.

**Every bar prints its own base on the end (`15 of 17`), and a type under `THIN_TYPE`
emails is ranked BELOW the solid ones rather than dropped.** Nothing is hidden -- all
twenty-eight draw -- but a 1-of-1 at 100% must not sit above Bankruptcy on the page a VP
opens, and a rate on four emails moves twenty-five points on one record. The bars say
`· few emails` beside the base. **This is not the silent `top=N` this file refuses**: the
rows are on screen with their denominators, which is the whole difference.

**A thin type with NO miss reads `· none missed`, never `· few emails`**, on the owner's
reading of 01-Dec-2026. The flag is a warning that one record would move the rate by a
fifth -- true of a thin type running at 60% and saying nothing about one running at zero.
`0 of 3 · few emails` reads as a figure the page could not establish, on a chart titled
which events we are worst at, when what it actually says is that we got all three right.
**A caveat on a clean row reads as missing data**, which is the same fault as a grey
residue slice nobody can act on: a reader cannot tell "we have no number" from "the
number is zero". Six event types are in that state today -- Earthquake 0 of 3,
Hurricane/Typhoon 0 of 3, Platform/Data Quality 0 of 2, and Leadership Transition,
Counterfeit and Price Fluctuation at 0 of 1.

`miss_rate_note()`'s tail counts **only the thin types that still carry the flag**, and
names the clean ones in a second clause. Counting all of them under a sentence about a
rate one record could move would have the caption describing a flag the chart no longer
draws -- the same mismatch as a chart whose segments add to one total under a caption
naming another. It writes `plural()`, not `type(s)`, which the first cut of that line got
wrong on a page this file has already ruled may not print `miss(es)`.

The x axis is pinned to 0-100% and never autoscaled: an axis that stops at the worst row
makes 88% look like the whole bar and hides how much room is left. `smoke_app.EXPECTED`
for the summary went `(10, 7)` to `(11, 8)` -- a matched pair. No audit registration was
needed: the table is `Event type` against `Misses`, which `expectations()` already computes
as `miss_types`, so the new table is checked by the expectation that was already there.

**Why an analyst missed is NOT on the dashboard, and the data does not yet support it.**
The question was asked and the forty-one People-rooted misses were read: the reasons are
in the prose and they recur -- judged the impact too narrow, skipped a check that exists,
treated it as already covered, cleared at pace, misapplied a published rule. **A keyword
scan over `RCA Details` and `Comments` is not a partition**: five records match more than
one pattern and fourteen match none, so deriving the category would file a quarter of the
book wrong and silently. Like `Country` and `Model Classification` before it, this is a
fact about the record that the tracker does not hold, so it is a **stored column decided
at triage**, not something the app can compute. Do not derive it.

7. **Complaints by event type** -- **one** chart and one table, and they now print the
   same columns. `event_type_flow()` and `flow_bar()`: a row per event type, split the
   way the month chart splits a month -- Product / Analyst / Process / Reported, but
   wrong / Inquiry, same five segments, same colours, same order, straight off
   `MONTH_PARTS`. A row's length is how much arrived and its colour is where it failed.
   Ranked by misses, so the event types we are worst at sit at the top rather than the
   ones we merely receive a lot of.

   **It replaced two near-identical ranked bars and the owner said the block confused
   them.** One charted every email by event type, the other the confirmed misses, side
   by side: the same twenty-odd labels down both axes, in two different orders, leaving
   the reader to join "nine misses" to "sixteen emails" themselves. That is the correct
   reaction to two rankings of one population drawn as though they were a comparison.
   `all_event_types()` and `missed_event_types()` went with them.

   It immediately showed something both old charts hid: **Extreme Weather is 3 analyst
   misses against 5 delivered-but-wrong**, a shape no ranking of either population alone
   could have said.

   **Every event type is drawn, and the head it replaced was a silent residue.** The
   first cut took `top=12` of twenty-six, which dropped **24 emails and 10 of the 86
   misses** with nothing on screen saying so -- `Other` in another costume, and worse,
   because a folded `Other` at least prints its own total. Eight of the fourteen hidden
   types carried a confirmed miss. The plot cap went 760px to 1180px to hold the list;
   at 760 the twenty-six rows squeezed to 24px and the labels collided. **A long ranked
   list is the honest shape** -- the alternative is the head that hid a tenth of the
   misses.

   **The table is `monthly_table(flow, label_col="Event type")`, the month block's own
   function.** It used to be `event_type_pairs()` printing `Complaints / Inquiries /
   Emails / Misses` under a chart split `Product / Analyst / Process / Wrong /
   Inquiry` -- a chart and the table beneath one heading saying two different things,
   which is the fault this file keeps recording in other words. One function now, so a
   reader who has learned the month table has learned this one, and the two cannot
   drift. `monthly_note(flow, unit="event type")` prints the same three-line nest.
   `event_type_pairs()` and `event_type_note()` are gone -- no caller left.

**Is it getting better is GONE from the Executive Summary, on the owner's call of
11-Nov-2026, and the whole control chart went with it** -- `render_trend`, `miss_trend`,
`trend_note`, `trend_line` and `_volume_caveat` are deleted rather than left
unreferenced, which is this file's standing rule when a block leaves a page.
`smoke_app.EXPECTED` for the summary went `(11, 8)` to `(10, 7)`: **a matched decrement
of one chart and one table, which is what proves the trend block left and nothing else
did.**

**What it was, and why it was right to remove rather than retune.** It was a p-chart of
the monthly miss rate with three-sigma control limits pooled across the year, so a point
inside its band read flat however different the percentage looked -- correct statistics,
and a reader asking for a more sensitive threshold was asking to be told about noise.
The defect was not the threshold. **Three sigma above a ~68% base rate lands past 100%
on a month of 4 to 19 emails, so the upper limit was pinned at the ceiling in nine
months of ten and no month could ever register as WORSE**, however badly it ran.
`_volume_caveat()` printed that under the picture every time it drew, computed so it
would correct itself if volumes ever grew. They cannot grow from anything the dashboard
does.

**A chart that needs a paragraph saying it can only fire one way is a chart that has
failed to be one.** The honest version of the caveat was the argument for deletion, and
it took three attempts at wording the chart for a VP to arrive there -- the legend was
rewritten to "Usual swing" and "Year average", the verdict was reduced to one sentence
beginning No change / Worse / Better, and nothing on screen ever said sigma. The reader
still had to be taught what a band was before the picture said anything.

**Nothing was lost, which is the test for removing a block.** The miss rate it plotted
rides above every bar of the month chart directly above where it sat, muted on a month
under `THIN_MONTH` emails so a 3-of-4 January is not compared with a 19-email month.
That is where a reader was reading it from before this chart existed, and it is where
they read it from now.

**The reasoning is kept because it binds anything that replaces it.** A trend indicator
on this data must read flat unless the month is genuinely outside the range, and it must
say out loud when its test is one-sided. Both halves, or neither.

**Nature of complaints is NOT on this page either**, and it left the same way the
deeper root cause did: the owner's call that it is the customer's own vocabulary and
belongs where a reader goes to look a figure up. `render_nature()` is now the last
block on **Analysis**, unchanged -- the same function, moved rather than rewritten, so
the two pages cannot have drifted. Two lines of its own prose did change, and only
because they pointed at furniture that is not on Analysis: it said "the miss count at
the top of the page" and "the {n} on the cards above", and there are no cards above it
there. It now says "the headline miss count" and "the {n} in this filter", which is
true on any page that ever renders it.

What it does, unchanged: the eight `REASON_CATEGORIES`, the same vocabulary the All
customer emails tab defines and lists the wordings behind. **The bar is stacked on the
miss split**, darker for the emails in that category that were a confirmed miss and
grey for the ones where the event did reach the customer, and a computed caption states
the arithmetic: `Event missed` carries 63 misses against 78 on the cards, and the other
15 sit in categories where the event *was* reported and something else went wrong. That
gap reads as an error every time somebody meets it, and it is not one -- the category is
what the customer wrote about, the flag is whether the event reached them in time.
Showing the split on the bar, and printing `63 + 15 = 78` under the table, is what stops
it being asked a third time.

**The deeper root cause is NOT on this page.** `render_deeper_root_cause()` was the
seventh section here and the owner moved it to the internal page, where it already
ran: Root cause calls the same function directly under this page's own root-cause
block, so nothing was lost and nothing was duplicated -- the summary simply stops at
the three root causes and their drivers, and the reader who wants every failure in the
taxonomy clicks through. What it does, unchanged:

**The deeper root cause** -- `root_frame()` and `grouped_bar()`: every failure in the
taxonomy on its own row, two bars each -- how many emails named it, and how many of
those were confirmed misses. Both numbers together is the point: `Review` is 22 emails
of which 19 were misses, `Process Clarification` is 13 of which 2 were, and a chart of
misses alone cannot say which failures we mostly get away with. It replaced two
sunbursts whose outer rings were unequal wedges where past the biggest four no label
would fit. Keyed on the failure, **not** on failure-and-owner: the same sub-type sits
under two owners on several rows and a y axis that repeats a label silently merges
them, so the owners are a column naming them with their counts -- as pills now, not
as a run of text. It groups on the **label**, not the tracker value, so the two
clubbed pairs are one row each and both their tracker values are listed on it.
**Nothing is folded into an `Other`**, however few emails carry it.

**`Alerting Gap` is a `Sub-type`, and it is not `Captured Late`.** The owner's definition:
a relevant article or feed *was* captured by the Product-controlled harvesting flow, but an
ingestion, database, portal, UI or workflow failure stopped it reaching analysts as a usable
item in time. It explicitly excludes a source or vendor that never captured it, a keyword
miss, wrong clustering, an analyst marking it Not Impactful, and a published item the
customer could not see. Four rows carry it: Bain Fire and Thales (Collins Aerospace), EAO-12
(Ford) and EAO-39 (Belden), all `Notification Visibility Monitoring`. **Three of the four
are misses.** EAO-39's TSMC row keeps the sub-type -- the gap was real, the article was
captured and never surfaced to analysts -- but Belden confirmed on 22-Sep-2026 that TSMC
is not mapped in their BOM, having mapped Taiwan Semiconductor Co., Ltd., a different
company in different commodities with a near-identical name. **No notification was owed
to Belden, so it is an inquiry and not a miss.** The defect stays recorded as what
happened; the customer-specific miss claim does not survive their own confirmation.
**EAO-39 covers two separate events on two rows** -- the TSMC capacity reduction and a
Murata MLCC product line discontinuation, People / `Review`, still a miss. Match on the
title, not the key.

**`("Product", "Captured Late")` must not share the `Alerting Gap` label**, and it briefly
did -- the label was invented here before the owner defined the category, so the Suntory row
would have been counted as an Alerting Gap on Root cause. `Captured Late` is "our first
usable capture came late"; `Alerting Gap` is "we had it and the analyst never saw it". The
elapsed hours do not decide it -- **the failure stage does**: Bain Fire and Sandy Fire are
hours apart and sit under different owners, because Bain never reached the portal and Sandy
reached an analyst who deprioritised it.

## The V1 cause taxonomy

Ten `Sub-type` values were added on the owner's call and seventeen rows migrated onto
them, in three commits on one branch: Definitions, then rows, then the app's maps. **That
order is not a style preference.** `validate.py`'s `enum_definitions` refuses a value in
use with no row on the Definitions sheet, so rows before definitions cannot be pushed;
and a row whose `(Root Cause, Sub-type)` pair is not in `DRIVERS` renders as
`Needs Review` on Root cause, so the middle state is visibly wrong by design and the
branch is not merged until the third commit closes it.

| Sub-type | What it means | Owner it sits under today |
| --- | --- | --- |
| `Published Late` | available to analysts in time, published or escalated materially late | People |
| `Methodology Weakness` | the workflow ran as designed and the guidance itself was deficient | Process |
| `Deliberate Rule` | the published rule applied, and the customer queried the rule | Process |
| `Platform Bug` | a confirmed defect that is none of the four specific Product ones | Product |
| `Mapping / Routing Defect` | wrong data, coordinates, tenant or entity linkage selected the wrong target | Product |
| `Supplier / Site Not Shared` | the site was never in the customer-provided data | Process |
| `Analyst Review Miss` | a person had it and closed, deprioritised or under-researched it | People |
| `Supplier Selection Miss` | the supplier was on file and left off the initial selection | People |
| `Clustering / Duplication Defect` | stories grouped, split or duplicated wrongly | Product |
| `Model Classification Defect` | an automated model assigned the wrong event, relevance or impact | Product |
| `Incorrect Geocode` | the site's stored coordinates do not match its address, so a correct geofence selected it | Product |

**`Incorrect Geocode` was added on 22-Oct-2026, and it is the worked example of adding
a value on ONE row.** The evidence was searched before it was added, not after: the text
of all 52 EAO tickets, and every one of the 70 pre-EAO rows. Incorrect geocoding appears
**once in the whole book** -- CSV row 104, EAO-35/EAO-36 -- and the four pre-EAO rows that
mention geofences or polygons are all analyst judgement or methodology questions, not
coordinates. Four tickets' worth of geo language, one actual geocode.

**One row was enough because the test is the owner of the fix, not the count.**
`Mapping / Routing Defect` held two rows that share no owner: CAN-3263 is cross-tenant
contamination, where a `site_shareable` record pointed at the HITACHI ENERGY demo org and
demo sites leaked into a production portal -- Platform's; and row 104 is a supplier site
carrying two sets of coordinates, one pinning it near Chandigarh -- **the Data team's**,
who own supplier geocoding. A VP reading one label could not tell which team to call.
That is the same argument that keeps `Review` split across two `MISS_BUCKETS`, and it does
not wait for a second instance.

**The old definition had to be narrowed in the same commit**, because it said "Covers
geocoding and address-to-coordinate mismatches" in terms -- so without that edit two
definitions would claim one failure, which is the ambiguity the split exists to remove.
There is no script to edit a Definitions row, so it was the direct zip-member patch:
two inline strings on sheet3 row 160, replaced in place, leaving the row, its styles,
`DefinitionsTable`'s ref and the sheet `dimension` untouched.

**The three commits are the order this file already prescribes, and the middle one is
visibly broken on purpose**: Definitions, then the row, then `DRIVERS` and
`PLAIN_SUBTYPE`. `export_definitions.py` prunes to terms in use, so after commit one the
term reports as pruned and `definitions.json` does not change -- which is correct, not a
failure. It appears at commit two, when a record carries it.

**`Standard Automation Focus` moved to `Entity & Supplier Resolution` on the owner's
call**, closing the loose end this paragraph used to name. `AI-Assisted Geofencing` was
the one thing on the record that worked: the polygon was drawn correctly and the
automated selection operated correctly on it. What was wrong was supplier data, which is
where CAN-3263 already sits and what the row's own `Automation Opportunity` proposes.

**`Missed_Flag` stays No**: the bulletin reached both customers and the complaint is
over-inclusion.

## `Improvement VS Bug`: a confirmed defect reads Bug

**The owner's ruling of 27-Oct-2026.** The field read `Improvement` on records whose own
RCA names a defect and a shipped fix, which is the field saying the opposite of what the
record establishes. Two rows moved:

* **CAN-3377** (Ford, the Credit Suisse alert missing from the News Dashboard). Fixed and
  verified on Azure staging on 28-Jul-2026.
* **CAN-3433** (Hitachi, the Disruption Agent returning Tier 1 only). Leading and trailing
  spaces in the values it matched on, stripped under TENAR-45367 and verified on stage.
  **This one was not on the list put to the owner and is the clearest `Bug` in the book**
  -- it carries a root cause, a fix ticket and a verification date. Moving the other
  rows and leaving it would have left the column wrong in the one place it is least
  arguable.

**EAO-56 was on that list and did NOT move, because its own RCA refuses it.** The
document says the reporting team assessed the storm correctly and created the right
WarRoom, and that an error of judgement about timing issued the Supplier Impact
Notification early; the row's own `Comments` record that the Platform Bug reading was
considered and rejected -- *"no software defect is involved"*. Writing `Bug` there would
make the row contradict the RCA that settles it, which is the TS-22695 fault exactly: a
field and the sentence under it arguing on the same record card. **The list it was on
was mine and it was wrong to put it there** -- it has no shipped fix and no defect.

**The test for this field: can you name the defect and what was changed?** CAN-3377 and
CAN-3433 can. CAN-3298 reads `Bug` already although its RCA records that no root cause
was ever documented -- which is the one genuinely arguable row, and it is left as the
owner has it.

**`Incorrect Geocode` is its own `WRONG_GROUPS` card, and folding it in once was the
error the owner caught.** It shipped inside `The supplier list was wrong`, a group that
also holds `Supplier Selection Miss` -- an analyst leaving a supplier off a WarRoom. So
the delivered-but-wrong popup printed a Product data defect under a label naming an
analyst action, and the owner's correction is the rule: **a wrong geocode is Product's
and every Product-side view has to say so.** It now reads `The coordinates were wrong /
A correct geofence picked the wrong site` -- naming the data, never an actor, the same
constraint every label carries where a sub-type spans owners. The supplier group drops
5 to 4 and the panel still reconciles to 17.

**It does NOT appear in the Product driver bars, and that is the partition working
rather than a gap.** `root_drivers()` counts confirmed misses only, because
`audit_pages.month_panel_problems()` asserts each owner's bars sum to that owner's card
and that card is the owner's miss count. Row 104 is `Missed_Flag = No`, so it is absent
there by construction. **Do not add non-misses to that chart to make a value visible** --
it would break the one arithmetic guarantee the root-cause tier carries. Under Product
it shows in the deeper root cause on Analysis, which prints Emails beside Misses and
carries the Product pill, and in the Root Cause x Sub-type heatmap.

**A documented root cause is not a delivered RCA, and the two fields say different
things.** EAO-49's cause is established -- the analyst did not research beyond Bangkok --
and the ticket is still Open with no RCA attached, so it is `Clarification Provided`, not
`RCA Shared`. The row left `Pending` only because the sub-type it needed did not exist;
the status followed the evidence, not the migration.

**`Methodology Weakness` is `Process`, not `Product`.** A deficient methodology is a
Process failure by definition however the model behaved under it, so EAO-13 moved owner
and routing with its sub-type. The same row carries the file's one worked example of
**superseding** an explanation rather than deleting it: its RCA had named the company's
absence from the supplier database as a ground for the Not Impactful call, that wording
had already gone to the customer, and supplier mapping was not in fact a dominant input
to the classification. Both `RCA Details` and `Comments` were rewritten together and both
end with an explicit supersession sentence. **Correcting one and leaving the other is the
failure mode here** -- the row then contradicts itself, and the stale half is the one a
reader meets first on the record card.

**New values do not retire old ones.** `Policy/Logic`, `Mapping` and `Prioritization` each
still carry a row that was deliberately not migrated for want of evidence, and
`Captured Late` now carries none yet stays defined: `DRIVERS` holds
`("People", "Captured Late")` against a future row, and the `Alerting Gap` definition
names `Captured Late` as the category it is not. A value with no rows costs nothing; a
value removed from under a definition that cites it costs a gate failure.

**`Event Identification` was retired on 18-Oct-2026, and the reason is the test for
retiring any value: it named no failure of its own.** The owner's definition was "the
product classified it incorrectly, or the analyst", and both halves were already taken --
the model's wrong call is `Model Classification Defect`, the analyst's is `Review`. Its
label, "Classified as not impactful, wrongly", therefore read as a second wording for
`Review` on every chart that drew the two side by side, which is how it was found: the
owner asked why two rows of one popup said the same thing.

**Reading the ten rows it held showed the same thing from the data end, and four of them
were not classification failures at all.** The record's own `Comments` carried the cause
even where `RCA Details` was blank:

| Row | Its own Comments | Now |
| --- | --- | --- |
| Ford, Stark Manufacturing closure | "Feed harvesting gap" | `Product` / `Keyword Update` |
| Ford, Highway 57 blockade | "source coverage + keyword gap identified" | `Product` / `Keyword Update` |
| Caterpillar, Isselguss fire (EAO-9) | "captured by feeds but incorrectly clustered" | `Product` / `Clustering / Duplication Defect` |
| Ford, Linamar facility fire | "human review missed company-facility validation" | `People` / `Review` |
| Ford, Snowstorm forecast | "moved to monitoring incorrectly" | `People` / `Review` |
| Ford, Mexico highway blockades | "AI correctly classified, but analyst assessed as localized" | `People` / `Review` |
| Ford, Canadian wildfire smoke (EAO-21) | analyst did not assess the event correctly | `People` / `Review` |
| Eaton, Schaeffler CO2 leak (EAO-4) | an analyst overlooked it | `People` / `Review`, routing moved |
| Caterpillar, Spain railway strike | event notified with no WarRoom attached | `People` / `WarRoom Creation` |
| Ford, Severe weather, Midwest | monitored correctly, escalated after the customer email | `People` / `Published Late` |

**Linamar is the one that was nearly filed as a Process miss, and the owner settled it
as People.** The analyst skipped the company-mapping check before marking the story Not
Impactful, which reads as a process failure -- but the process existed and worked; a
person did not follow it. `People` / `Review` with the process-adherence finding in
`Comments`, and **Process still carries zero confirmed misses**, which is what keeps the
Executive Summary at two root-cause cards.

**Severe weather, Midwest is the worked example of `Published Late` against `Review`.**
The guidance notifies thunderstorms and tornado warnings only on confirmed impact, and
while the event was at warning stage it was correctly held under monitoring -- so no
decision was wrong. What came late was the escalation once structural damage in Hardin
County and Kenton met the criteria, and the bulletin went out only after Ford wrote in.
`Review` would say we looked and declined; we did not. The Collins Aerospace Sandy Fire
row is the precedent, filed `Published Late` on the same shape. **The line between the
two is whether a decision went wrong or a clock did.**

`Model Classification Defect` took `Event Identification`'s place in both `MISS_BUCKETS`
rules and in `audit_pages.miss_buckets()`, rather than the Product rule losing a member:
that rule exists to say "the model misjudged a captured event", and it is now the only
Product-rooted value that means it.

**Three more rows left `Mapping` on 18-Oct-2026, and the common fault is the same one
that emptied `Event Identification`: a record's own `Comments` describe the symptom, and
`Mapping` is what a symptom of "nothing reached them" reads like.**

* **Ford, Eason & Co factory fire.** Its Comments read "Event not triggered due to
  company not mapped as Ford supplier", and it was filed `Product` / `Mapping` for
  years. The owner settles it as **the same failure as the ADM data breach row
  (EAO-51)**: the articles were captured, the classification models categorised them
  Not Impactful, and the human-in-the-loop review did not correct it. `Product` /
  `Model Classification Defect`, with a supersession sentence on the Comments. **Its
  `Automation Opportunity` and `Standard Automation Focus` still carry the mapping
  theory** ("not mapped" explanation template, `Entity & Supplier Resolution`) and were
  left as they are pending the owner's wording -- the Bombardier precedent says the
  remedy follows the cause, so this is an open loose end, not a settled row.
* **Harman, Murata cyber attack (CAN-3298).** 45 Murata sites met the impact criteria
  and impact-confirmation requests went to 41. The four omitted Tier 2 sites met the
  customer settings and the impact-region criteria, so **the targets were on file and
  the system did not send to them** -- an engineering shortfall, not a mapping gap.
  `Product` / `Platform Bug`, still a miss. **It reads `Bug` now** -- that was settled
  at some point after this note was written, and the note went on claiming
  `Improvement` until the owner's 27-Oct-2026 ruling sent somebody to look. **A
  "still reads X" sentence about a field is a sentence that goes stale the moment the
  field moves**, which is the same fault as a stale `Staged from Jira` preamble: check
  the column before quoting this file about it.
* **META, Samsung DRAM (EAO-15).** This one crosses owners, and it is the case for
  reading a normalization RCA sceptically. The RCA said the Samsung Electronics sites
  are normalized under Samsung and that normalization "was not applied during the
  impacted-site assessment" -- which reads as a platform defect, and it is not.
  **Samsung Electronics is also mapped as Samsung in the portal for this customer**, so
  the supplier was on file under a second name. The analyst checked Samsung Electronics
  and did not check Samsung, so the sites were never selected and no WarRoom was
  created. `People` / `Supplier Selection Miss`, routed to EventWatch Ops, `Missed_Flag`
  still Yes because nothing reached META. Both `RCA Details` and `Comments` were
  rewritten together with an explicit supersession sentence, per the EAO-13 rule.

**`Supplier Selection Miss` now carries its first miss.** The other two rows on it
(Caterpillar / Dana, META / Bangkok) are `Missed_Flag = No`, matching the original
People / `Mapping` precedent where the WarRoom was published and the supplier was left
off it. EAO-15 is the other shape: the supplier was left off and **no WarRoom was
created at all**, so nothing reached the customer. **Leaving a supplier off a published
WarRoom is not a miss; leaving one off so completely that no WarRoom exists is.**

**The Executive Summary's "Seen, but overlooked" card selects on the OWNER, not on a
bucket index.** It read `bucket(MISS_BUCKETS[2][0])`, which counted only the sub-types
that one rule happens to name, so a People miss whose sub-type moved out of that rule --
`Prioritization` becoming `Published Late`, `Review` becoming `Analyst Review Miss` --
silently left the summary while still counting as a miss on every other page. The card's
own words, "captured, but an analyst did not raise it", are true of every People-rooted
miss by definition, so `int((flag.eq("Yes") & root.eq("People")).sum())` is both the
honest reading and the one a sub-type added tomorrow cannot go stale against. **Do not
put this back on a bucket index.**

**`MISS_BUCKETS` and `audit_pages.miss_buckets()` name the same sub-types or the audit
fails.** `Analyst Review Miss` joined the analyst and model rules in both, in one commit.
The audit recomputes the buckets from the CSV independently, so a sub-type added to one
list and not the other does not drift quietly -- it fails, which is the point.

**Every pair in the tracker is mapped, and that was the last fix.**
`("Process", "Mapping")` -- the Ford Sandy Fire mapping clarification -- predates this
taxonomy and rendered as `Needs Review` for want of a label rather than for want of a
decision, which is the one thing `Needs Review` must never mean. It took a display
mapping (`Mapping Clarification`) and no change to the row. **Check this after any
migration**: a correctly classified row sitting in `Needs Review` turns a data-quality
signal into noise, and a reader who learns to ignore it will ignore the real one.

**`driver_of()` returns the dashboard's ONE cause vocabulary, and `DRIVERS` is now the
map that decides `Needs Review` rather than the map that supplies the words.** The month
panel put the fault beyond argument: its hover said `no monitored source`, `keywords
missed it`, `the analyst overlooked it`, and the driver bars two inches below said
`Source Miss`, `Keyword Miss`, `People / Analyst Miss` -- same failures, same records,
same panel, two sets of words. That is the fault this file already records for Ford
reading "Source Coverage" on one tab and the plain label on another, now inside a single
dialog. The bars read `short_cause()` and their meaning reads `CAUSE_WHY`, so the hover,
the bars, the card popups and the delivered-but-wrong pills all say a failure one way.

**The membership test stays and that is load-bearing.** `short_cause()` falls back to
`failure_label()`, which never returns empty, so an unmapped pair would take a
plausible-looking name instead of the data-quality signal it owes. `driver_of()`
therefore checks `DRIVERS` first and only then takes the wording from elsewhere.

**The grouping moves with the wording, which is the point of having one.**
`root_drivers()` groups on the term, so pairs sharing a `short_cause()` share a bar:
Product `Review` and `Model Classification Defect` club exactly as they did under
`Model Miss`, and `Published Late` / `Captured Late` / `Prioritization` now club where
`DRIVERS` split them -- the same clubbing `PLAIN_SUBTYPE` already applies to that trio.
Totals are untouched: the owner bars still sum to the owner card, which
`audit_pages.month_panel_problems()` asserts.

**`SHORT_CAUSE`, `SHORT_OWNED`, `CAUSE_WHY`, `RECORD_WHY`, `short_cause()` and
`record_why()` moved from `metrics` to `taxonomy` to make that possible**, and the move
is the import-graph rule applied rather than worked around: `driver_of()` lives in
`taxonomy`, `metrics` already imports `taxonomy`, and reading the vocabulary from
`metrics` would have closed the loop. **The symbol moved; no function-local import was
added.** They belong there on the merits too -- they are classification wordings, the
same kind of thing as `PLAIN_SUBTYPE` and `DRIVERS`.

**`audit_pages.py` reads `driver_of()`, never `DRIVERS` directly, and the first run
after this change is why that is written down.** It computed the map's raw terms, found
none of them on the page, and recorded **ten labels as "not rendered"** -- which this
audit treats as non-fatal. So the gate silently stopped checking ten labels and still
printed PASS: 65 reconciled became 55, and only the shape of that number said anything
was wrong. **A "not rendered" count that moves is a gate going blind, not a page getting
smaller** -- read it on every run. Pointing the audit at the accessor restored 65.
**The accessor is the contract; the map behind it is not.**

**`DRIVERS` is keyed on `(Root Cause, Sub-type)` -- never on the display wording.**
It gives each pair EventWatch's own name for the failure and the same thing in plain
English: the term is what the chart prints, the plain English rides on the hover and
fills a column of the table, so the page reads to a VP without costing an analyst the
word they file records under. `Source Coverage` is `Source Miss`, `Keyword Update` is
`Keyword Miss`, Product-rooted `Review` and `Relevancy` are both `Model Miss`,
People-rooted `Review` is `People / Analyst Miss`, and `Visibility` and `WarRoom
Creation` are both `WarRoom Issue` -- the tooltip for which says "missing, delayed,
duplicated, or not visible", which is why both belong to it.

**`WarRoom Creation` is mapped under People as well as Process**, and the Caterpillar
Spain row is why. Notifying an event and raising its WarRoom are two steps issued
together; there the event went out with no WarRoom attached and one was created only
after the customer wrote in. Only the Process-rooted pair had a mapping, so a correctly
classified record would have rendered as `Needs Review` -- the bucket that must only
ever mean "nobody decided".

**A pair that is not in the map counts as `Needs Review`, and never folds into `Other`.**
Talking an unmapped pair into the nearest plausible heading is how a taxonomy stops
meaning anything, and burying it in `Other` is how a mis-filed row stays mis-filed.
`Needs Review` is a data-quality signal, so it is always its own row.

**And a silent `top=N` is the same fault wearing a different hat.** `Other` at least
prints its own total; a head prints nothing and the reader cannot tell the list ended
early. Both have shipped here and both were removed in the same week -- the driver
charts' `Other`, and the event-type chart's top twelve of twenty-six, which hid 24
emails and 10 of the 86 misses. **Before capping a ranked chart, compute what the cap
drops** -- if it carries a miss, it carries the reader's question.

**It found three mis-filed rows on its first run.** All three were data faults rather
than gaps in the map -- the `Sub-type` did not describe what had failed -- and **all three
were settled by the tracker's owner, not by reading the record**. The first pass got every
one of them wrong, and how it went wrong is the lesson:

* **Bombardier / STELIA ransomware** (CSV row 52) is `Product` / `Source Coverage`.
  Its Comments read "STELIA is listed supplier but no WarRoom/notification created",
  which reads as a WarRoom that failed to fire on a correctly mapped supplier. The email
  thread says otherwise: *"the feed associated with that URL has not been received by our
  application."* **It never entered the portal at all** -- a source miss, not a WarRoom
  issue. A supplier being listed says nothing about whether the story arrived. Its
  `Automation Opportunity` read "Mapping validation" and its focus
  `Entity & Supplier Resolution` -- both of them the mapping theory the thread disproves,
  and both since corrected on the owner's instruction: the remedy is feed-receipt
  verification on a source URL raised in an escalation, and the focus is
  `Dynamic Source Discovery`, where the four other feed-not-ingested source misses
  already sit (CSV rows 16, 18, 20, 23). `RCA Details` was blank and now carries the
  thread's own finding -- the URL raised was the page URL, not the news source URL, and
  the feed behind it had not been received -- kept close to the wording rather than
  elaborated, per "Do not invent RCA narrative".
* **Sandisk / EAO-37** (CSV row 103) is `People` / `Review` -- an analyst overlooked it.
  Its own RCA says "delayed in reporting", which reads as a timing failure and was filed
  under `Captured Late`. The delay was the *symptom*; the analyst missing the story was
  the cause. **An RCA describing what the customer experienced is not an RCA naming the
  cause.**
* **HPE / SEC notification** (CSV row 24) is `Process` / `Process Clarification`. The
  news was not available in the public domain and a clarification went back. "Not
  captured/provided on time" reads as lateness and was filed under `Captured Late`.

**The pattern in all three: the symptom the record describes was mistaken for the cause,
and in each case the cause sat somewhere the tracker does not hold** -- an email thread,
or the owner's own knowledge. Where a row's fields do not settle it, the honest move is to
leave it in `Needs Review` and ask, not to reclassify it into something plausible. That is
what `Needs Review` is for, and these three are why it earns its place.

`DRIVERS` carries `("People", "Captured Late")` although no row uses it: the People
vocabulary has no word for lateness, so a future row on that pair would land in
`Needs Review` for want of a label rather than for want of a decision.

## The miss definition: delivery and timeliness

**This is the governing test and it supersedes the "did a bulletin reach the customer"
wording in the October rulings below.** Settled on 15-Oct-2026 after the six October
cases were re-read against each other and found to disagree.

> **Did an EventWatch notification reach THIS customer, and reach them in time to act?**
> Reached them in time -> **not a miss**. The complaint is about scope, supplier
> selection, WarRoom handling, duplication, accuracy or visibility.
> Reached them late, or not at all -> **miss**.

Three clauses do the work, and each exists because a row broke without it.

**"THIS customer", not "published".** Published to the world and invisible to one
account is not reached. TS-22695 is the proof: the Uber Freight bulletin went out on
13-Aug-2026 and incorrect industry selection kept it off the Red Cross portal, so for
them nothing arrived. The October ruling read "published" as "delivered" and filed it
`Missed_Flag` No; it is a miss. **Any ruling that turns on "a bulletin was published"
is resting on an assumption the tracker does not record** -- there is no field holding
what appeared on a customer portal on a given day, and that gap decides the hard rows.

**"In time to act", not "eventually".** Customer awareness through news, suppliers,
internal operations or public reports does not remove a miss; the obligation is timely
EventWatch notification. Without this clause the twelve `Reported late` rows -- 18 hours
to 25 days, Collins Aerospace carrying four of them -- all stop being misses, and
`Published Late` becomes a sub-type that can never hold one. In every one of the twelve
the customer learned of the event from their own channels and then asked us why we had
not told them. **Reported Late is a valid miss category.**

**A notification has to be owed.** It is owed where the affected supplier or site is
mapped from customer-provided data, **or where another detection path should have carried
the event** -- reporting is not driven solely by supplier mapping, which is the Eaton
Axios npm precedent, where a product connection made a record a miss although the
supplier mapping did not. Where neither holds, non-delivery is not a miss: Belden
confirmed TSMC was not in their BOM (EAO-39, below) and NVR had never shared the Kinston
site, so nothing was owed to either.

**Timing of the correction is not the test and was tried as one.** "We only notified or
corrected it after the customer emailed" classifies Spain, EAO-6 and EAO-49 as misses,
and all three are records where the customer already had the bulletin and complained
about its contents. Do not reach for it.

**Three populations, and they partition the tracker:**

| | |
| --- | --- |
| **Miss** | not delivered, or delivered too late |
| **Process Issue** | delivered in time; supplier selection, impacted entities, geofence, scope, WarRoom decision, duplication or impact assessment was wrong afterwards |
| **Inquiry** | clarification, configuration, policy explanation or informational request |

`Root Cause` and `Missed_Flag` are **independent axes**. A Product defect that did not
stop delivery is a Process Issue with a Product root cause -- CAN-3242 is one, where a
query timeout kept a delivered notification off the supplier portal. **The owner's
reading of that row, 27-Oct-2026: it is a Product issue because the analyst did report
the event and a platform query timeout is what stopped it being seen.** The root cause
already said Product; what the record had not said in plain words was that the analyst
was not at fault, which is what its reason line now carries. "Product Miss" means
Product root cause **and** `Missed_Flag = Yes`, not Product fault alone.

**Baseline on 18-Oct-2026**, and every figure below reconciles:

```
127 emails     = 103 complaints + 24 inquiries
103 complaints = 86 confirmed misses + 17 process issues
 86 misses     = 51 Product + 35 Analyst
Product 51 = source 24 + keyword 18 + model classification 4
           + alerting gap 3 + platform bug 1 + clustering 1
Analyst 35 = analyst miss 28 + published late 4
           + supplier selection 1 + industry selection 1 + tagging 1
```

**Counts written into prose elsewhere in this file are historical snapshots.** 78 misses,
115 emails, 97 complaints and 17 or 20 non-miss complaints all appear below and all
predate this baseline; they are kept where they explain why a thing was built, and are
not a second source of truth. The four gates are.

## The October rulings: what counts as a miss

Six cases were settled by the owner against one test: **did a bulletin reach the
customer.** If it did, the record is a publishing-quality complaint and `Missed_Flag`
is **No**, however wrong the bulletin was. If it did not, it is a miss, and the
sub-type names where delivery stopped. **That wording is superseded by the section
above** -- it says nothing about whether delivery reached *this* customer, and nothing
about lateness. Five of the six rulings survive the correction unchanged; the sixth
is marked below.

| Case | Now | `Missed_Flag` | Why |
| --- | --- | --- | --- |
| Spain railway strike (Caterpillar, 20-Feb) | `People` / `WarRoom Creation` | **No** | the event was notified with no WarRoom attached; one was created after the customer wrote in. Sub-type corrected 18-Oct; the flag is unchanged |
| LPG/LNG shortage (Caterpillar, 18-Mar) | `Product` / `Model Classification Defect` | Yes | the model classified the captured event Not Impactful; review did not correct it |
| HPE SEC notification (25-Mar) | `Process` / `Process Clarification`, **Inquiry** | **No** | the news was not in the public domain, so there was nothing to report |
| EAO-13 FXI foam fire (Ford) | ~~`Product` / `Model Classification Defect`~~ **`Product` / `Source Coverage`** | Yes | **superseded 22-Oct-2026.** The owner settled the EAO-13 against EAO-25 contradiction in favour of EAO-25's RCA: the sources were not in the vendor's network and the articles were never captured |
| EAO-15 Samsung DRAM (META) | ~~`Product` / `Mapping / Routing Defect`~~ **`People` / `Supplier Selection Miss`** | Yes | **superseded 18-Oct.** The supplier was on file under two names and the analyst checked only one. See below |
| Uber Freight (Red Cross, TS-22695) | `People` / `Industry selection` | ~~No~~ **Yes** | **superseded 15-Oct.** Published on 13-Aug, but incorrect industry selection kept it off the Red Cross portal and a customer-specific treatment existed only after they chased it. Nothing reached them. The ownership was right; the flag read "published" as "delivered" |

**The discriminator that now does the most work is who made the Not Impactful call.**
A model that misjudges a captured event is `Product` / `Model Classification Defect`; a
person who does is `People` / `Review`. The tickets answer this where anyone asked.
EAO-1 is explicit -- *"incorrectly classified as Not Impactful by the analyst"* -- and so
stays `People` / `Review`. EAO-23 is the opposite: Ankit Gupta states *"the AI initially
classified the news as not impactful"*, which makes it a model defect by this rule. **It
was left as `People` / `Review` on the owner's instruction**, along with EAO-33 and
EAO-25; they are known and not in scope. Do not "fix" them.

**Process now carries zero confirmed misses.** All four moved: two to Product, one to
People, one off the miss flag entirely. The Executive Summary and Root cause therefore
draw **two** root-cause cards and one fewer driver chart, and `smoke_app.EXPECTED` was
lowered to match -- which is only legitimate because the missing chart is a real absence
in the data. **Check that before lowering a minimum again**; otherwise it is a gate being
filed down to pass.

`Methodology Weakness` carries no rows. It stays defined, for the same reason
`Captured Late` does. `WarRoom Creation` carried none until the Spain row moved onto it.

**EAO-25's three rows carried ONE shared RCA sentence, and it was wrong on two of
them.** All three read "Source articles for the Laredo World Trade Bridge closure, the
Nemak Monterrey fire and the FXI Cuautitlan fire were not captured on the portal ...
no RCA has been issued yet" -- written on 04-Aug-2026 while Engineering still had the
ticket, and never revisited. Ankit Gupta settled all three on 21-Aug: **Laredo was a
keyword miss** ("it has been added and we were able to capture now"), **FXI was a vendor
source miss**, and **Nemak was captured** -- Sagar Date traced it to the existing
`factory_fire_mx_nuevo_leon_santa_catarina` cluster, attached as an update and later
marked Not Impactful by an analyst. The three `Sub-type`s were already right; it was the
RCA text that said the opposite of two of them, under a status of `RCA Shared` that the
same sentence denied. Each row carries its own cause now, with a supersession sentence
per the EAO-13 rule.

**The FXI Cuautitlan fire sits on two Ford-facing rows with two opposite causes, and
that is named on the record rather than left to be found on a call.** CSV row 74 is
EAO-13 (`Model Classification Defect`: captured, then misjudged by the model) and row 95
is EAO-25 (`Source Coverage`: not captured by the vendor). **Two rows is correct** -- a
row is a customer email and these are two emails -- but the causes contradict, this file
has recorded the contradiction as unresolved since the October rulings, and nothing on
the records said so. Row 95's `Comments` now names it. **Settling it is the owner's
call**, and nothing here should reclassify either row to make the pair look tidy.

**Five RCAs were read into the tracker on 22-Oct-2026 from the documents themselves**,
pasted in by the owner because the PDFs are not readable from here. EAO-14, EAO-21,
EAO-23, EAO-26 and EAO-48 now carry their own stated cause instead of a note saying a
document existed. Four of the five confirmed the row as filed and the owner ruled on two
of them in terms -- **"in simple words, analyst missed it, do not put it on product"**
(EAO-21) and **"analyst overlooked it"** (EAO-23) -- which is the `People` / `Review`
definition and is now quoted on those rows.

**EAO-26 was the one that moved, and the RCA refutes the filing in its own first clause.**
It was `Product` / `Source Coverage`, and the document says *"the July 24 article was
successfully captured when it became available"* -- so coverage is not what failed. The
cause it does name is the assessment: the affected Sasol facility was not mapped in the
Resilinc database, no mapped supplier sites were in the immediate vicinity, and the first
article reported an incident three days old, which together produced a Not Impactful
call. That is the Product reading of `Mapping` word for word -- the supplier is not in
the customer's mapped supply chain, so there was nothing for the event to match against.
`Standard Automation Focus` and `Automation Opportunity` followed the cause off
`Dynamic Source Discovery` to `Entity & Supplier Resolution`, per the Bombardier
precedent that the remedy follows the cause.

**`Missed_Flag` was left at Yes, and that is a live question rather than a settled one.**
The NVR Kinston precedent says a notification is not owed where the site was never shared
with Resilinc, and on that reading an unmapped Sasol facility is not a miss. What
separates them is that NVR asked a question and Ford asserted a failure, which is the
test the owner set. Moving the flag would take a miss off Ford's count, so it waits for
the owner rather than being decided by a re-check. **No headline figure moved**: the
change is inside Product, 86 / 51 / 35 are unchanged, and the miss-bucket chart shifts
one email from the source bucket to the mapping tail.

**Where a cause was already on the row but in the wrong field, it was lifted into
`RCA Details`.** EAO-4, EAO-9, EAO-10 and TS-22695 each carried the finding in
`Comments` while `RCA Details` held only a note saying a PDF existed, so the record card
answered "why did this happen" with "a document was attached". One ticketed row is left
with no cause in that field -- **EAO-55**, deliberately, because its RCA is an attachment
nobody here can read and the row says so rather than paraphrasing a document.

**TS-22695's `Comments` still asserted the ruling the October section records as
superseded** -- "this is a publishing-quality complaint, not a missed bulletin, so
Missed_Flag is No" -- against a row flagged Yes since 15-Oct. **A superseded ruling left
in the prose is worse than no note**: the record card shows the field and the sentence
together, so the row argued with itself. Rewritten to the delivery test it was
superseded by.

**EAO-35 was closed by the owner on 22-Oct-2026 with the Data team's answer never
received.** The row had carried an open loose end since 13-Oct -- what the source of the
Pune site's coordinates was, asked then and chased on the 19th. The owner's call: the
Data team acknowledged the geocode issue, nothing further is coming, so the row settles
on the finding it already holds. `Resolution Date` is EAO-36's own `resolutiondate` of
22-Oct-2026, which is also the day the owner closed it -- **the one time a merged
incident takes a date with a key unresolved**, and it is the owner's instruction rather
than the re-check's rule. The DO team's correction of the SMI AMTEK coordinates stays
recorded as unconfirmed, because it is.

**EAO-25's three RCAs arrived on 22-Oct-2026 and one of them moved a row across
owners.** The ticket covers three events and carries three separate RCA documents, which
is why one shared sentence was never going to be right for all of them.

* **Laredo World Trade Bridge** -- a keyword gap in the feed harvesting algorithm; the
  articles were never captured, so the event never entered AI classification or human
  review. Confirms `Product` / `Keyword Update`.
* **FXI de Cuautitlan** -- "an upstream source coverage gap, rather than an AI
  classification or human review error"; the sources were not in the vendor's monitoring
  network. Confirms `Product` / `Source Coverage`.
* **Nemak Santa Catarina** -- the pipeline captured the articles, the AI models attached
  them to an existing cluster instead of identifying a distinct incident, and the
  reporting team accepted that at review and marked the feeds Not Impactful. The RCA
  names the root cause as "a combination of incorrect AI event clustering and
  insufficient validation during human review". **Moved from `People` / `Review` to
  `Product` / `Clustering / Duplication Defect`**, with routing and focus following.

**The Nemak move is the EAO-9 precedent applied, not a new judgement.** Caterpillar's
Isselguss row is the same shape -- captured, wrongly clustered with an unrelated fire,
the analyst did not catch it -- and the owner settled that on 18-Oct as a Product
clustering defect rather than an analyst failure. **Where an RCA names two failures, the
row carries the one the failure originated in**, which is this file's existing rule that
a record carries the failure that stopped delivery and not every failure in the
incident. It is the first time a headline figure moved on an RCA rather than on a
ruling: Product misses 51 to 52, People 35 to 34, total still 86.

**And the FXI contradiction is now in two RCA documents, both sent to Ford.** EAO-25's
says the sources were not in the vendor's network and the articles were never captured;
EAO-13's says EventWatch captured multiple public reports and the models misjudged them.
**This is no longer a tracker inconsistency that a reader might notice -- it is two
customer-facing documents about one fire that say opposite things.** Row 95 names it.
Settling it is the owner's, and whichever way it goes one of the two RCAs was wrong when
it was sent.

**The owner settled five rulings on 22-Oct-2026, four of them off the RCA documents
themselves.**

**The FXI contradiction is resolved in favour of EAO-25.** Two RCAs went to Ford about
one Cuautitlan fire: EAO-13's said EventWatch captured multiple public reports and the
models misjudged them under a methodology Resilinc accepted as deficient; EAO-25's said
the sources were not in the news vendor's monitoring network, so nothing was captured and
nothing reached AI classification or review. The owner's ruling is EAO-25's. **EAO-13's
row moved from `Model Classification Defect` to `Source Coverage`**, with focus and remedy
following the cause, and both rows carry the supersession. The earlier ruling recorded in
the October table -- that EAO-13's account was the one to follow -- is reversed. **One of
the two documents was wrong when it was sent, and the tracker now says which.**

**EAO-17 (Micron) is `People` / `Review`.** Its RCA: "the root cause occurred during the
analyst review stage, where the litigation was mistakenly assessed as Not Impactful ...
despite meeting the EventWatch reporting criteria for significant legal developments
involving a monitored supplier." It was filed `Product` / `Source Coverage`, which says
the story never arrived.

**EAO-55 (Irving Oil) is `People` / `Review`.** Its RCA is the clearest statement in the
book of the reportability test: the algorithms captured the articles and the models
"correctly identified the feeds as Event and routed them for further review", and the
reporting team then treated the absence of customer-specific supplier mapping as grounds
to call the acquisition Not Impactful. Under the M&A guidelines an industry-relevant
transaction involving unmapped companies may still publish as an informational alert
even where no customer WarRoom is required. **Absence of supplier mapping is not absence
of reportability**, and that is now on the record with its preventive measures.

**EAO-26 (Ford, Sasol) takes the NVR Kinston rule in full.** `Process` /
`Supplier / Site Not Shared`, **Inquiry**, `Missed_Flag` **No**, Severity Low, routed to
EventWatch Ops -- the facility was never in the customer-provided data, so no
notification was owed, and the remedy is how site data is gathered from the customer
rather than a platform change. This supersedes both its original `Source Coverage` filing
and the `Product` / `Mapping` reading taken earlier the same day.

**A contradicting article can still be owed, and EAO-54's third row is the case.** The
04-May DigiTimes report says GaAs and InP supply *still meets* production demand, which
reads as the counterpoint to the shortage the other two rows describe -- so the obvious
reading is that it was never something we owed Belden, and a miss filed against it is a
miss invented against ourselves. The owner's ruling on 22-Oct-2026 is that **all three
articles were owed**: the supply-adequacy report is part of the picture Belden was owed
on GaAs and InP availability, not material outside scope. **The owed test is about the
customer's exposure to the subject, not about whether an article agrees with the others**
-- an assessment that the risk is lower is still the assessment they were owed.

**EAO-54 closed on the owner's call of 27-Oct-2026**: the PM has addressed the
investigation and one shared RCA is being issued across all three events, so the three
rows move from `Clarification Provided` to `RCA Shared` on the standing rule that
attaching the RCA completes the record. **`Resolution Date` stays blank on all three**
-- the ticket is still at `Sent to PM` and carries no `resolutiondate`, and a guessed
one is worse than none. The two open questions the rows carried go with them: the
gallium row stays `Keyword Update` rather than taking the FT Mercati source miss as its
cause, and the two DigiTimes rows settle on the evidence that exists rather than waiting
for capture evidence the vendor's 100-day retention cannot produce.

**EAO-56's Nonconformity and EAO-35's SMI AMTEK coordinate correction are closed on the
same call, and the rule behind it is worth keeping**: *once the RCA is shared, the
record ends.* The NC runs in the quality system and the coordinate correction sits with
the DO team; neither is a loose end the tracker carries, and recording them as open on a
settled row is the same fault as a stale `Staged from Jira` preamble -- a marker saying
"unfinished" on something a human has finished.

**EAO-54 (Belden) is three rows, not two.** The ticket carries three reportable events
and the third -- DigiTimes of 04-May-2026, WIN Semiconductors saying GaAs and InP supply
still meets production demand -- had no row. It is the supply-adequacy counterpoint in
the same thread and one of the five URLs put to Engineering. All three stay `Pending`:
EAO-54 is at Sent to PM with one comment and no reply, so nothing automatic will settle
them. **A ticket covering several distinct events gets a row each, as EAO-39 already
does** -- the "a row is a customer email" rule governs one event reported twice, not one
email reporting several events.

**Baseline on 22-Oct-2026**, replacing the 18-Oct figures above:

```
128 emails     = 103 complaints + 25 inquiries
103 complaints =  86 confirmed misses + 17 process issues
 86 misses     =  50 Product + 36 Analyst
```

**Two things could not be verified and were not guessed.** Jira attachments are not
readable from here -- the content endpoint returns 403, no credential is available to the
shell, and the MCP exposes no download tool -- so where an RCA lives only in an attached
document, the ticket's comments are the whole of the evidence -- EAO-10, EAO-14 and
EAO-34 are all in that position, and none of them was edited on the strength of a
document nobody here can open. **And EAO-13 and
EAO-25 gave contradictory accounts of the same FXI Cuautitlan fire**: EAO-13's RCA says
EventWatch captured the reports and the model misjudged them, while EAO-25's engineering
comment and its own RCA say the sources were not in the vendor's network and nothing was
captured. **Settled on 22-Oct-2026 in favour of EAO-25**, and EAO-13's row moved to
`Source Coverage` to match -- see the rulings above. It stood unresolved for weeks with
the owner's earlier ruling pointing the other way, which is why it is kept here: **two
RCAs on one incident can disagree, both can reach the customer, and nothing in the
tracker will tell you unless somebody reads them side by side.**

**EAO-56 is the worked example of an RCA reversing a staged reading in one step**, and
the owner settled it on 27-Oct-2026 from the document: **analyst error, not an inquiry.**
The RCA is unambiguous and it exonerates two things the staging reading suspected. The
reporting team assessed the storm's intensification correctly and the WarRoom was right.
The guidelines are sound and say exactly what Collins said they say: a customer impact
notification may go when the forecast path is known, while a Supplier Impact Confirmation
request waits for landfall. **What failed was the judgement about timing** -- the request
went out on 07-Oct against a landfall of the 9th -- and an internal Nonconformity was
raised to document it.

So the row moved on five fields at once: `Inquiry` to **Complaint** (a named guideline
was broken, which is the complaint test), `Process` to **People**, `Process Clarification`
to **`Policy/Logic`**, the `Reason` from a clarification wording to **`Incorrect Action`**,
and routing to EventWatch Ops. `Missed_Flag` stays **No**: the WarRoom was created and
the notification reached Collins. It went early, not missing.

**The `Reason` had to move with the `Issue Type`, and that is the trap.**
`WarRoom Timing/Trigger Criteria Clarification` folds to `Question about coverage`, which
this file records as holding inquiries only -- "a record in it that turned out to be a
failure belongs somewhere else". Flipping the row to a complaint and leaving the wording
would have put the first complaint into that category and quietly falsified the line
above. `Incorrect Action` folds to `Classified wrongly` and is what the RCA establishes.

**`Policy/Logic` is the SECOND sub-type whose meaning turns on its owner**, and it needed
`OWNED_SUBTYPE` for the same reason `Mapping` did. Under Product it is the rule being
wrong, which is what `PLAIN_SUBTYPE` says and what the Ford Trinseo row means. Under
People the rule was right and a person did not follow it, so the Product wording --
"our scoring or rules got it wrong" -- would **blame the guideline this RCA exonerates**.
It reads `The wrong action was taken on the event` under People now, which is what
`DRIVERS` already said for that pair.

**It also took its own `WRONG_GROUPS` card rather than being folded into the nearest
one.** `Wrong sites called impacted` (then `Wrong impact call`) was the tempting home
and is false: the impact call was correct. The group is `Wrong action taken / The action did not follow the guideline's own
trigger`, worded generally because `Policy/Logic` is general. The delivered-but-wrong
block goes nine groups to ten and 17 records to 18.

**Baseline on 27-Oct-2026:**

```
129 emails     = 104 complaints + 25 inquiries
104 complaints =  86 confirmed misses + 18 process issues
 86 misses     =  50 Product + 36 Analyst
```

**EAO-57 is the worked example of a miss on an event already under coverage**, and the
first row filed where the failure is "we had been reporting this for thirteen months
and read the new development as more of the same". Ford asked on 27-Oct-2026 why the
First Brands Group court-ordered liquidation and the US Government's $286M tariff claim
were not broadcast. **It was not a capture failure in any form.** EventWatch had covered
the bankruptcy continuously since September 2025 across **eighteen** published updates,
the last being the sale of legacy brands to Premium Guard on 23-Apr-2026, and the new
articles were captured and did reach review. The RCA names the cause in terms: *"the
reporting team incorrectly assessed the newly captured articles as previously reported
... a lapse in applying the existing review process to distinguish previously reported
information from new material developments."* `People` / `Review`, `Missed_Flag` Yes,
settled by the owner on 02-Nov-2026.

**The staging default went 0 for 1 here and the reason is worth keeping: the default
only ever chooses between the two CAPTURE buckets.** The row was staged
`Product` / `Keyword Update` under the bankruptcy rule, and the one question that rule
turns on -- was the carrying outlet monitored -- **could not have reached the right
answer**, because both of its answers are wrong when the article was captured AND
surfaced AND read by a person. **Before reaching for either capture bucket, ask whether
the event was already under coverage**: eighteen prior updates on the same event is the
signal, and it is visible on the ticket before any investigation reports.

**Two product-side readings were put to the owner and neither is what the row carries.**
Nitin Rindhe noted that the feed *"appeared as separate instead of under Suggested
Updated Stories"*, which reads as `Clustering / Duplication Defect`, and Ankit Gupta
proposed a **What's New** panel so the model tells an analyst why it judges a feed an
update and what it adds against the published article. Aashray Thakkar kept that out of
the customer-facing RCA because **it is not built**. Both sit in the row's own
`Comments` rather than in its fields, per the rule that a record carries the failure
that stopped delivery and not every failure in the incident -- and the RCA, which is
what went to Ford, names the review lapse.

**The Nemak precedent points the other way and does not govern.** There the RCA itself
named *"a combination of incorrect AI event clustering and insufficient validation
during human review"*, so the clustering half was in the customer-facing document; here
the clustering observation is a Jira comment and the RCA names only the review lapse.
**What the RCA says is what the row is filed under**, because the alternative is a
tracker that contradicts a document already sent to the customer -- the EAO-13 against
EAO-25 fault.

**Baseline on 02-Nov-2026:**

```
130 emails     = 105 complaints + 25 inquiries
105 complaints =  87 confirmed misses + 18 process issues
 87 misses     =  50 Product + 37 Analyst
```

**Four of the six November tickets were settled on 05-Nov-2026, and two were deliberately
left out of the tracker.** EAO-59 and EAO-63 are both `People` / `Review`: in each case the
feeds were captured and classified correctly as Events, and a person then moved them to Not
Impactful. EAO-60 and EAO-62 are both **inquiries where nothing was owed** -- the Brotli
vulnerability because the Threshold and Guidelines create a WarRoom for a confirmed cyber
attack and not for a vulnerability disclosure, and the Hartwell fire because the source
declaring the company name was not an authentic news source.

**EAO-58 (Ford, Ukraine-Romania-Turkey corridors) and EAO-61 (Hitachi, GE Vernova) went in
as `Pending` on the owner's instruction, and the attempt to leave their `Sub-type` BLANK
failed the gate.** Both are confirmed non-delivery, so `Missed_Flag` is Yes on the
evidence, and both have an owner that does not depend on the open question: EAO-58 is
`Product` because every candidate sub-type under investigation -- Source Coverage, Keyword
Update, Model Classification Defect -- is Product-rooted, and EAO-61 is `People` because
the model classified the feeds Event and the decision not to publish was taken at review.

**A blank `Sub-type` is not the way to say "nobody has decided".** It reads as `Needs
Review` on Analysis, which is the right words, but `audit_pages.month_panel_problems()`
fails on it five ways: the owner cards double-count, Product and People both disagree with
the recomputation, and `bulletin_errors()` picks up an empty group that prints no reason.
**Tried, measured, reverted** -- the rows carry their best-evidenced sub-type instead, with
`Comments` opening `STAGED CLASSIFICATION pending <who>` and naming what would move it.
That is the daily Routine's own convention applied by hand, and `update_row.py` carries the
answer back when Engineering reports.

**The general rule this settles: an unruled miss gets a staged classification and a
`Pending` status, not a hole.** The tracker has no representation for "miss with no cause",
and inventing one by leaving a field empty breaks the arithmetic three levels down.

**The Not Impactful export is the instrument that settled these, and the lesson is about
searching it, not about the data.** EAO-58 was reported twice as "nothing captured" before
the right pattern found it: the exact article (forestbrief.com) and the Porubne-Siret
crossing were genuinely absent, while the Kapikule-Kapitan-Andreevo chokepoint was captured
five times by name over nine days and classified Non-Event four of those five -- one of
those summaries stating in terms that the blockades were "disrupting automotive supply
chains". **Searching that log for the headline's words finds the headline; searching it for
the event finds the event.** Pattern the event.

**Baseline on 05-Nov-2026:**

```
136 emails     = 109 complaints + 27 inquiries
109 complaints =  91 confirmed misses + 18 process issues
 91 misses     =  51 Product + 40 Analyst
```

**`smoke_app.EXPECTED` for All customer emails moved TWICE on 05-Nov-2026, and the
oscillation is the honest behaviour rather than a gate being nudged.** It went 5 to 6 when
EAO-59 landed `Pending` -- the predicted return this file recorded on 26-Oct -- and back to
6 to 5 hours later when the RCA was shared and the tracker returned to zero `Pending` rows.
**That number is a property of the data on the day, not of the page**: the sixth table is
"Under investigation", which renders only while some row is `Pending`. Check the Pending
count and move the minimum to match. Do not read a lowering as a gate filed down, and do
not read a raising as a new block.

`Pending` leaves `definitions.json` with it. `export_definitions.py` prunes to terms in
use, so the term appears when a row carries it and prunes again when none does, and
`validate.py`'s `definitions_export` fails in between. **Re-run the export on both edges of
that transition**, not just the one that adds the value.

**The Dashboard sheet carried two stray duplicate rows, and November is what exposed them.**
`<row r="60">` and `<row r="61">` each appeared **twice** in `xl/worksheets/sheet2.xml`: once
real, carrying the month serial and the `COUNTIFS` formulas, and once as a pure block of
empty `s="3"` cells. The stray shadowed the real row for any reader that takes the last
occurrence, so `validate.py`'s `month_coverage` failed the moment the tracker gained a
November record -- and Excel would have drawn November and December blank for the same
reason. The duplicates predate this change; they were invisible while those two months held
no records. Removed by direct zip-member patch, asserting first that the row being deleted
carried no `<f>` and matched a pure-empty-cells pattern. **Check for duplicate `<row r=>`
elements before concluding a month is missing from a block it visibly contains.**

**Jira attachments cannot be read from here, and this is what was actually tried.** The
connector returns attachment *metadata* -- `getJiraIssue` with `fields=["attachment"]`
gives the filename, size, author, mime type and a content URL. Fetching that URL from the
shell returns **403 `You do not have permission to view attachment with id: ...`**,
because the request goes out unauthenticated: there is no Atlassian credential in this
environment and the connector's session does not extend to a plain HTTP GET. The MCP
exposes eighteen Atlassian tools -- issue CRUD, comments, worklogs, transitions, search,
links, metadata -- and **none of them reads an attachment's contents**. So an RCA that
lives only in a `.docx` reaches the tracker one way: somebody pastes it. That is how
EAO-14, 21, 23, 26, 48, 25, 53, 55 and now 56 got their causes, and it is worth asking
for rather than working around.

## The definitions, settled against the original tracker

**When a classification is in doubt, read the 80 rows the humans filed before any of
this existed** -- `git show a497a0d:customer_tracker.csv` (cp1252, not utf-8). That is
the authority, not the taxonomy derived here afterwards, and the owner said so in terms.
It settles the three cases that keep recurring:

**"Analyst overlooked" has a precise meaning, and it is the test for `People` / `Review`.**
The owner's definition: *the news came on the portal, but the analyst did not look at it
carefully and moved it to Not Impactful.* Three things have to be true, and each one
rules out a neighbouring sub-type:

| | and so it is not |
| --- | --- |
| the story **was ingested** -- a monitored source carried it | `Source Coverage` |
| it **reached the analyst portal**, so it was retrievable and visible | `Keyword Update`, `Visibility` |
| **a human had it in front of them** and closed it as Not Impactful | `Product` / `Review`, which is the model making that call |

The failure is the quality of the look, not the reach of the system. That is why
"the customer says we missed it" never settles the file on its own: a miss whose story
never arrived and a miss whose story arrived and was waved through are the same event to
the customer and two different problems to us, with two different owners.

**`People` / `Review` -- we had the story, a human reviewed it, and the human did not
raise it.** The original rows say it outright: *"analyst classified event as Not
Impactful"* (Eaton, row 57), *"Event was captured successfully but incorrectly assessed
as Not Impactful"* (Western Digital, 63), *"Human-in-the-loop review did not escalate the
event"* (Ford/EAO-23, 70), *"human review incorrectly marked"* (Merck, 80 and 81). Of the
fifteen original `People`/`Review` rows, thirteen carry `Missed_Flag = Yes` -- because
nothing reached the customer. **This is the analyst miss, and it is not a source gap.**
An event we captured and then declined to publish has nothing to do with coverage, so
`Product`/`Source Coverage` is the wrong file for it however the customer worded the
complaint.

**`People` / `Mapping` -- the event WAS published; the supplier was left off the
WarRoom.** One original row, and it is the template: Caterpillar, *"Dana Holding
Corporation was not included in impacted supplier selection during initial WarRoom"*,
`Missed_Flag = No`. The humans' own call was **No**, because the customer did receive the
event -- what they did not receive was their own supplier on it. EAO-49 is the same
shape and carries the same flag.

**`Product` / `Source Coverage` -- the story never arrived.** Nothing to review, nothing
to publish, because no monitored source carried it.

**So `Missed_Flag` tracks delivery of the event, not the quality of what was delivered.**
Yes when the event did not reach the customer at all or in time; No when it reached them
and something about its scope, tagging or supplier list was wrong. That is why two
records both rooted in an analyst error -- EAO-48 and EAO-49 -- carry different flags.

Applied on the owner's instruction:

* **EAO-48** (Ford, South Africa port and corridor congestion) was `Product` /
  `Source Coverage` with a regional-monitoring remedy. It is an **analyst miss**: we had
  it and overlooked it. Now `People` / `Review`, routed to EventWatch Ops, focus
  `WarRoom & Decision Validation`, remedy rewritten to a Not-Impactful decision check.
  `Missed_Flag` stays `Yes` -- nothing reached Ford.
* **EAO-49** (META, Delta Electronics site missing from the initial WarRoom) needed no
  change. `People` / `Mapping`, `Missed_Flag = No`, matching the Caterpillar precedent
  exactly. **It is not a missed event**: the WarRoom was published, the supplier was not
  on it.
* **EAO-50** (Ford, planned strike at AGC Display Glass, Taiwan) is the clearest case of
  the pattern: monitoring picked up the 30-Sep report and editorial review classified it
  `Not Impactful`, so no alert and no WarRoom were published. `People` / `Review`,
  `Missed_Flag = Yes`. The ticket asked EventWatch to confirm whether an analyst or
  automated logic made that call, and **the owner confirmed an analyst**: the story
  reached the portal and was moved to Not Impactful without a careful assessment. The
  row stands; had it been automated logic it would be `Product` / `Review`.

## The vocabulary, and the two rules that hold it together

**`PLAIN_SUBTYPE` and `OWNED_SUBTYPE` are DERIVED from `SHORT_CAUSE` and
`SHORT_OWNED`, sentence-cased, and that is what finally makes one vocabulary stick.**
The two maps said the same failures in different words -- "Source not in our vendor or
monitoring network" against "no monitored source", "Keyword Miss" against "keywords
missed it" -- so after the month panel was unified a reader moving to Analysis met a
**third** wording for a failure they had already learned twice. Keeping two maps in step
by hand is the discipline that had already failed twice. **Deriving one from the other
makes the drift impossible rather than merely forbidden**, which is the only kind of
rule this file should be writing by now.

Sentence case is not a second wording: a label at the head of a row is capitalised and
the same words inside a bullet are not. `No monitored source` on Analysis, `no monitored
source` in the hover, one vocabulary.

**Three sub-types had a plain label and no short one** -- `Policy/Logic`,
`Methodology Weakness`, `Supplier / Site Not Shared` -- and deriving without them would
have dropped three labels silently. Check that set before deriving a map from another.

**`MISS_BUCKETS`' four labels are derived too, and this file used to CLAIM two of them
already were.** It said "the first two take their wording from `PLAIN_SUBTYPE` rather
than repeating it"; they were literal strings, so the buckets went on printing the old
wording after that map changed -- a fourth telling of failures the hover, the bars and
the tables now name one way. **A claim in a comment is not a mechanism**, and this is the
same shape as `REASON_ALIASES` being documented as live while nothing called it. All
four are computed now, so the claim is true because it cannot be false. The analyst and
model buckets read `failure_label("People", "Review")` and `failure_label("Product",
"Review")`, which keeps the one thing that was right about them: they may name an actor,
because the owner is part of the rule that selects their rows.

`audit_pages.miss_buckets()` derives the same four the same way. It hardcoded the
analyst and model names, which is how an audit comes to recompute a bucket under a name
the app has stopped using and then call the app wrong.

The wording below is the register these labels were written in before the derivation;
the meanings are unchanged and the words are now the short ones, sentence-cased.
`PLAIN_SUBTYPE` was rewritten wholesale on the owner's wording. `Source Coverage` is
**Source not in our vendor or monitoring network**, `Keyword Update` is **Keyword Miss**,
`Review` is **We saw it and chose not to report it** -- the second pass at that label,
because "Seen at review, and not raised" never said what review *is*, and the sub-type
sits under both People (an analyst) and Product (the model). Describing the **decision**
is the one thing true of both. `Mapping` is owner-aware and explained below,
`Visibility` is **Published, but not visible to the customer**, `Process Clarification`
is **We had to clarify the reporting guidelines**, `WarRoom Creation` is **WarRoom
Missed**, `Relevancy` is **Judged not relevant to this customer**.

**Two pairs deliberately share a label**, which is what the owner meant by clubbing them:
`Prioritization` and `Captured Late` are both **Captured, but notified late**; `Tagging`
and `Industry selection` are both **Incorrect industry selection**. Both tracker values
survive and ride together in the `Tracker value` column ("Prioritization · Captured
Late"). The cost is stated plainly because it is real: a ranking judgement and a pipeline
delay are now one row, so the dashboard can no longer separate "we deprioritised it" from
"we were slow". The owner asked for the customer-visible outcome, and that is what the
label now says.

Everything that aggregates on a label has to **sum into it, never key on the sub-type**,
or the second value of a pair silently overwrites the first. Three places do this and all
three were changed together: `root_frame()` groups on the label, `account_failures()`
groups on the label, and `audit_pages.miss_buckets()` uses `+=`. Written the obvious
way, `Incorrect industry selection` read 1 where the tracker holds 2.

**`Mapping` is the one sub-type whose meaning changes with its owner, and the three
meanings are different failures rather than variants.** The owner settled this:

| Owner | What actually happened | Label |
| --- | --- | --- |
| Product | the supplier is not in the customer's mapped supply chain at all -- they never shared the company with Resilinc, so there was nothing for the event to match against | The supplier was never shared with us |
| People | the supplier **was** mapped, and an analyst left it off the WarRoom or its geofence when the WarRoom was built | A supplier was left off the WarRoom |
| Process | neither: the customer asked why the mapping behaved as it did, and a clarification went back | They asked about mapping |

**People/`Mapping` and `Supplier Selection Miss` share that wording on purpose**, so they
share a bar. `DRIVERS` already clubbed both under `Supplier Selection`; they are one
failure under two sub-types, and giving them two labels would have split a bar that
should stay whole.

**The three owner counts were 6 / 2 / 3 when this was written and the tracker now holds
one Product row and one Process row.** `Mapping` has been the collecting bucket for
every miss whose symptom is "nothing reached them", and the V1 taxonomy has been taking
its rows back one evidenced ruling at a time -- People's two to `Supplier Selection
Miss`, and on 18-Oct Eason to `Model Classification Defect` and Murata to `Platform
Bug`. **The owner-aware labels stay regardless of the counts**: `OWNED_SUBTYPE` must go
on handling all three, because the next row filed under `Mapping` will be filed under it
for the same reason, and `failure_label()` is what stops the Product wording appearing
over a People row.

**A customer-side data gap is not automatically `Product`, and the NVR row is why.**
NVR, 09-Oct-2026: their MasterBrand Kinston site was never shared with Resilinc, so the
Kinston layoff bulletin published with no WarRoom for them. The Product wording -- "the
supplier is not in the customer's mapped supply chain at all" -- describes that exactly,
and it was filed `Product` / `Mapping` as a Complaint. **The owner reversed both.** It is
`Process` / `Mapping` and an **Inquiry**: nothing in the platform and nothing an analyst
did failed, the customer is only asking why no WarRoom appeared, and the remedy the owner
named is **our process for gathering site data from the customer**, not a platform change.

So the discriminator between the Product and Process rows of this table is **not** whose
data was missing -- it can be the customer's in both. It is whether the customer asserted
a failure or asked a question, and whether the fix lands on the platform or on how we
collect their data. Where it is a question and the fix is a process, `Routed To` follows
`Root Cause` to EventWatch Ops and `Severity` goes `Low`, matching the two
`Process` / `Mapping` inquiries already on file.

**And a source-coverage question asked alongside is not an allegation of a miss.** NVR
also asked whether four named outlets are in the monitoring network. EventWatch had
already published a bulletin on the event, so monitoring plainly carried it -- the ask is
coverage *validation*, and reading it as evidence of a gap would have manufactured a
second failure out of a customer's reasonable question.

`PLAIN_SUBTYPE` is keyed on the sub-type alone and printed the Product wording over all
three, which **blamed the customer for a supplier they had mapped** on Caterpillar EAO-6
and META EAO-49. `OWNED_SUBTYPE` overrides it where the owner is known and
`failure_label(root, subtype)` is the one accessor; `labels_for(frame)` applies it row by
row. Every block that knows the owner goes through it -- the sidebar filter, the record
grid, the miss-bucket tail, the heatmap, `owner_accounts`, `owner_insight`,
`account_failures`, `root_frame` and `name_subtypes(..., root=)`. `DRIVERS` already had
this right (`Supplier Impact / Mapping` against `Supplier Selection`); only the sub-type
label lagged.

**`audit_pages.miss_buckets()` keys on the pair too**, not the sub-type alone. No missed
record carries People/Mapping today, which is exactly why an owner-blind lookup there
would have filed the first one that did under the Product wording and disagreed with the
app silently.

**Do not look for a single wording that covers two owners.** Where the owner changes what
happened, the answer is two rows, not a vaguer label -- the same argument that keeps
`Review` split across two `MISS_BUCKETS`.

**No label names an actor where the tracker puts that sub-type under more than one
owner.** `Review` is 26 People and 2 Product, `Mapping` sits under all three, and
`Relevancy`'s single record is Product -- so "an analyst classified this"
is a false statement on every Product row. The owner asked for analyst-named wording and
it was not taken literally for that reason; the actor is carried instead by the Owner
column and by the two `MISS_BUCKETS` rules that select on owner, which are the only two
labels on the page allowed to say "analyst" or "model" because the owner is part of the
rule that picks their rows.

**The vocabulary is now on every tab, not just the Executive Summary.**
`name_subtypes()` puts the label beside a tracker Sub-type on Root cause's drill-downs,
`subtype_matrix()` labels the heatmap's rows with it, and `owner_accounts()` and
`account_failures()` print it on the Root cause and Top customer complaints tabs. Ford read
"Source Coverage" on Top customer complaints and "Source not in our vendor or monitoring network" on
the Executive Summary -- two vocabularies for one failure on two tabs a reader moves
between.

**`PLAIN_SUBTYPE` still translates the taxonomy for the tables, and does not replace it.**
`Sub-type` is the vocabulary of the people who file the records, and on a leadership page
it says nothing -- `Review`, the largest People bucket, is the vaguest word in the file.
The tracker keeps its own wording because that is the record; only the label is
translated, and the tracker value travels beside it in the table so an analyst can tie
any row back to a field. `plain()` falls back to the value itself, so a term added
tomorrow appears as itself rather than vanishing. `Review` reads "Reviewed, and not
raised" rather than naming the analyst, because it sits under **both** People and Product
and a label naming the analyst is wrong on the Product rows.

**No RCA figure appears on this page**, for the reason set out under "No RCA figure is
published anywhere" above -- and it is gone from every other page too, so the dashboard
does not contradict itself.

**Three tabs were renamed** on the owner's call: `SOURCE 01 · Monthly trend` is
**Monthly trend**, `SOURCE 04 · Root cause` is **Root cause**, `SOURCE 05 · Top
customers` is **Top customer complaints**. The `SOURCE nn` prefixes were a map of the
Excel workbook's chart sources, which is a thing no reader of this dashboard has ever
needed. The names are the key in `PAGES`, `PAGE_KICKERS`, `DESCRIPTIONS`, `NAV_GROUPS`,
`smoke_app.EXPECTED` and `audit_pages.expectations()`, so a rename touches all six --
grep the old string across `app.py` and `scripts/` rather than editing `PAGES` alone.

**The sidebar is `--bg`, and the nav accent is per group.** The sidebar was `#171b22`
against a `#0f1115` page -- two greys four points apart, which reads as a mistake rather
than a separation; the 1px `--line` border is the split. `NAV_GROUPS` gives the twelve
pages four colours by the job they do, not twelve hues: repeating a hue across unrelated
pages claims a kinship that is not there, and twelve is confetti. The index is derived
from `PAGES`, so reordering or renaming a page cannot leave a rule pointing at the wrong
row, and each option reads its colour from a `--nav` custom property the generated CSS
sets -- the hover and selected rules no longer hardcode `--blue`. Verify
`div[role="radiogroup"]>label:nth-of-type(N)` against the live DOM after a Streamlit
upgrade, along with the two selectors named further down.

**`REASON_ALIASES` / `normalise_reason()` are gone, and they were already dead.** They
folded the `Reason` wordings onto one `Missed Event` label for the Nature-of-complaints
table -- and that table has been built from `REASON_CATEGORIES` / `reason_category()` for
some time, so the pair sat in the file as a second, unreachable implementation of the
same fold. This file documented them as live, which is how a dead code path survives a
reading: **the prose said it ran, and nobody checked whether anything called it.** A
repository-wide search found the definition and no call site. Deleted with the refactor.
`PICKLISTS` went the same way, for the same reason.

`missed_verdict()` answers the miss-rate question in a sentence above the trend chart,
because a grid of nine monthly percentages does not answer "are we getting better" and
nobody was reading one out of it: the last three months' pooled miss rate against the
three before, on **counts, not the mean of monthly percentages** -- a month with 4 emails
must not weigh the same as one with 18. A move under 5 points reads as "Not improving"
rather than being dressed up as a trend, and a thin latest month is flagged so nobody
leans on a point that will move, and `plural()` writes that flag -- the first email of a
new month made it read "has only 1 emails so far" on the Executive Summary, which is
exactly when a reader is most likely to see it. At 117 emails over ten months the answer
is 64% against 68%, a 4.4-point move the rule calls noise rather than dressing up as a
trend; the windows moved to Aug-Oct the moment October opened with one record, which is
the flag earning its place. It is not on the Executive Summary at all any more -- it
opened that page once, moved to Monthly trend, and was deleted with it. **The
replacement is the arrow, and the rule it must follow is the one this function got
right**: nine of the ten months sit inside three-sigma control limits on their own
monthly counts, so an indicator that moves every month is reporting noise. The arrow
reads flat unless the month is genuinely outside the range, and a reader asking for a
more sensitive threshold is asking for the chart this paragraph rejected.

**The per-owner drill-downs are three tables stacked full width, not two squeezed into
`st.columns(2)`.** Side by side, a `count_table` with six numeric columns and a wrapped
meaning column had about forty characters of width each: every header wrapped to three
lines and the meaning column was unreadable, which is the opposite of what a drill-down
is for. `render_owner_drilldown()` gives each owner a computed sentence
(`owner_insight()`) and then three tables that answer three different questions --
**what failed** (the taxonomy, with the plain label beside the tracker value), **what the
customer called it** (their own wording, folded onto the categories), and **which
accounts carry it** (`owner_accounts()`).

That last one replaces a `long_pair_table(root_df, "Customer", "Reason")` dump: one row
per customer-and-wording pair, forty wordings against thirty-three accounts, long and
unranked and saying nothing the two tables above it had not. The question a drill-down
exists for is *whose problem is this*, and that needs the account's own base beside the
count -- 26 Product failures at Ford is a different fact from 2 at an account that only
ever sent 2 emails, which is why `Share of their emails` is a column. It carries **no
Total row**: an email naming two accounts is counted for both, so the column would add
to more than the tracker holds, and the rule here is that a total is a reconciliation or
it is absent.

"Which failures are growing" (the `subtype_drift` dumbbell) was removed on the owner's
call, with `subtype_drift()` and `dumbbell()`.

`Sub-type` sits beneath `Root Cause` in the taxonomy and was charted nowhere until
Root cause gained a heatmap of the two together, with a customer selector above it. The
selector narrows that block only -- the drill-downs below keep following the sidebar --
because the question the page exists to answer is "for Ford, how many were a source
miss", and answering it should not depend on knowing the sidebar has a filter at all. The shape is the point: `Review` is 18
People and 0 Process, `Source Coverage` is 20 Product and 0 anything else -- two
sub-types tied at 20 records that are entirely different failures with different owners.
Sixteen sub-types is far past the 7-8 ceiling where categorical colour stays readable,
which is why it is a single-hue heatmap and not sixteen coloured bars.

**A grey is chrome OR a category, never both** -- `--slate` / `CAT_SLATE` `#8a94a8`
exists to hold that line. The opposite shipped and a reader named it: `--line2` was the
fill for `Reported, but wrong` -- a real category, 17 emails -- **and** the colour of
every table border, header rule and scrollbar thumb on the dashboard. A category wearing
the border colour reads as furniture. `--muted` was worse, carrying three unrelated
jobs: all secondary text, "an owner we could not identify", and a fallback fill for
anything unmapped. It keeps the first two; `UNKNOWN_OWNER` names the second so the third
cannot creep back.

`CAT_SLATE` is 5.4:1 against `--panel`, so it reads as a deliberate fill rather than a
rule, and 2.3:1 clear of `--line2`, so the two can never be confused. It is the ONLY
grey that is a category and it appears nowhere as chrome.

**`Reported, but wrong` is owner-neutral because the data says so, not for tidiness.**
It was proposed here as an analyst issue. Those 17 emails are **9 Product, 7 People and
1 Process** -- painting them `--red` would print "analyst" over nine Product-rooted
records. **Any segment spanning every owner has to take a colour that names none of
them.** Check the split before giving a mixed category an owner hue.

**Every chart draws from the app's own CSS tokens.** `RED_BLUE` is `--red`/`--blue`
and `BLUE_RAMP` grades `--panel` up to `--blue`; no chart introduces a hue of its own.
This was briefly not true -- the first cut of these three used darker, individually
better-validated steps, and the pages read as a different product. One palette across
the dashboard beats a locally optimal one, and a new view is never the place to
introduce a new colour.

Within that constraint the pair that carries meaning is still checked with
`scripts/validate_palette.js` (bundled `dataviz` skill) against the `#1b1f26` surface:
`--red` against `--blue` scores CVD dE 17.0 protan and 21.1 to normal vision, clear of
the dE 8 floor, and `BLUE_RAMP` is monotonic in luminance. What is deliberately never
used is the obvious red/green for rising and falling, which collapses to **dE 3.6 under
deuteranopia**; direction carries a signed label as well, so it never rests on colour
alone. In-bar labels wear `--panel` rather than `--ink`: white on `--red` is 2.2:1,
dark is 6.9:1, and the label sits on the fill rather than the surface.

Three forms beyond the bar charts, each chosen for its job rather than for variety:
a **heatmap** for the Root Cause x Sub-type grid, and **proportion bars** for ratios such as each
account's confirmed-miss share -- ratios on a shared 100% baseline, where a two-slice
pie is the classic wrong answer. Both layout faults found by screenshotting them are
worth remembering: a delta label anchored to the end dot printed across its own
connector on every falling row, and proportion bars sorted by raw count do not rank by
rate no matter what the caption claims.

`audit_pages.py` covers what `smoke_app.py` cannot: whether the numbers are *right*.
It scrapes every `excel-table` off every page and reconciles each label against counts
computed independently from the CSV. A page bound to a stale frame, a filter quietly
dropping rows, or a chart truncating a category all look identical to `smoke_app.py`;
this names the label and both numbers. It found the app showing Ford as 41, 37 and 32
on three pages at once.

**It settles, then polls, for the same reason `smoke_app.py` does -- and it did
neither until the tab cut exposed how badly that mattered.** `scrape()` waited a flat
2200ms after each click and read whatever existed. On the light pages that was always
everything, which is why it looked fine for months. On the heaviest it was not. Six
consecutive scrapes of Analysis, against one running app, returned **7, 8, 6, 3, 12 and
11** tables against the **17** it owes -- never once all of them -- and the audit printed
PASS every time. **The gate was reconciling between a fifth and two-thirds of that page
and being quoted as though it had checked the page.**

The fix is `smoke_app.py`'s: settle for the body swap, then poll until the count both
**meets what the page owes** and has **stopped changing** for three consecutive reads.
Neither condition alone is enough -- a render that pauses mid-way reads as stable, and a
page can pass its minimum while still drawing. `owed_tables()` takes the target from
`smoke_app.EXPECTED` rather than a second list here that would drift.

**A page that never gets there is returned as a problem, not swallowed.** The entire
failure above was silence, so a timeout that printed nothing would reproduce it. Each
page now also prints `N table(s) read`, which makes a shortfall visible rather than
something to be inferred from a moving total.

Measured after: **17, 17, 17, 17, 17, 17**, and the Total rows checked went from a
wobbling 16-18 to a steady 22. Every figure in the newly-read tables was already
correct -- the numbers were right, the checking was not.

**It also checks every Total row** (`total_row_problems`), because a foot that disagrees
with its own column is arithmetic nobody sees, and a foot that disagrees with the tracker
is worse -- a reader trusts the foot over the rows. Both have shipped here. Each rendered
Total is compared against the sum of the column above it, except for the columns in
`reconciled_totals()`: Customers impacted double-counts on purpose, so its foot is
checked against the CSV instead. The check paid for itself on the run that introduced it,
naming three bucket columns still adding to 27 / 24 / 13 where the chart above them said
26 / 23 / 12. Columns whose foot is a formatted string -- a share, a blank -- carry no
plain integer and are skipped. 22 feet across 3 pages today.

**The reconciled figures belong to a TABLE, not a page.** `reconciled_totals()` is keyed
by page, and `total_row_problems()` applied it to every Total row on that page -- which
was harmless while Customers impacted was the only table there with a foot. The first run
after Top customer complaints gained per-account tables failed with "Total row shows 44
for EMAILS, the tracker says 115": 44 is Ford's own total and perfectly correct. A table
is the double-counting one only if it carries a **miss-bucket column**, which is the
signature of Customers impacted and of nothing else, so that is the guard.

**A shared renderer needs a shared registration.** The first run after Top customer complaints started
calling the Executive Summary's own `render_customers()` failed here with the same
120-against-115 this check was written for: the table reconciles its own total, but
`reconciled_totals()` named only the Executive Summary. Both pages are registered now.
When a page starts rendering another page's block, check this map.

`miss_buckets()` in that script is the one recomputation of the miss buckets, used by
both the label check and the Total-row reconciliation, so the two cannot drift apart.

Every page counts **all records — complaints and inquiries together** — and every count
table carries explicit `Complaints`, `Inquiries`, **`Misses`** and **`Reported timely`**
columns beside the total, with the charts stacked to match.

**`Reported timely` is the remainder, named.** Every row of every count table read "25
emails, 24 misses" and left the reader to work out what the 25th was -- which is exactly
the question that got asked of `Source Coverage`, and there is no answer on the row.
Now **Records = Misses + Reported timely** on every row of every table, nothing
unaccounted for, and the caption says so in one line instead of a paragraph. It also
answers `Reported late` (12 emails, 11 misses): the twelfth was reported before the
customer wrote in. `Misses` is built in `count_table()` itself
rather than on each page, which is how one edit put it on every tab at once: a count
column alone does not say whether those emails were a failure, and `Process
Clarification` at 12 emails beside `Review` at 23 ranks the wrong way round until you
see that 1 of the first were misses and 20 of the second. It is a clean partition of
`Records`, so the Total row adds up and `audit_pages.py` reconciles it like any other
column. `excel_bar_table`'s default `extras` is `("Complaints", "Inquiries", "Misses")`
for the same reason. The Excel Dashboard still counts complaints only, so its Top
Customers figures differ from the app on two axes; Top customer complaints shows the workbook's basis
in its own table so the two reconcile.

The sidebar navigation is a list with a left accent bar, not twelve radio buttons.
It is still `st.radio` underneath -- that is what carries the selection -- but the dot is
hidden and the pill boxes are gone, because a column of bordered boxes stacked in a narrow
column read as compressed and the dot duplicates what the highlight already says. Two
selectors matter and neither uses Streamlit's hashed emotion classes, which are rewritten
between releases: `label[data-testid="stRadioOption"][data-selected="true"]` carries the
active state, and `div:has(+[data-testid="stMarkdownContainer"])` matches the radio circle
by its position before the label text. Check both against the live DOM after a Streamlit
upgrade; a silently failing selector here brings the dots back or loses the highlight.

**`Reason` holds forty distinct strings for about seven real things**, and every page
used to inherit that: "Missed Event", "Missed insolvency alert" and "WarRoom should have
been created but was not" are one category written three ways, so no chart of `Reason`
could rank anything. `REASON_CATEGORIES` / `reason_category()` / `with_reason_category()`
fold them onto **seven** reusable categories -- Event missed 63, Classified wrongly 14,
Question about coverage 14, Reported late 12, Supplier not included 7, Published but not
visible 4, Duplicate published 2 -- and that wording is what every tab shows, with
`CATEGORY_MEANING` giving each one a sentence that says what happened rather than
naming a field. The Executive Summary's table carries that sentence too, so the two
tabs explain a category the same way.

Two changes were made on the owner's instruction. `Supplier not linked` is now
**`Supplier not included`** -- the supplier was left off the WarRoom, which is a thing
somebody did, where "not linked" reads like a data-model state.

**`Supplier not included` (a `Reason` category) and `Supplier was not mapped by the
customer` (a `Sub-type` label) are different fields saying different things, and
confusing them is a mistake that has already been made here.** The category is what the
customer wrote about; the sub-type label is what the investigation found. An email can be
`Supplier not included` and turn out to be a customer mapping gap, or an analyst
omission -- the Root Cause is what separates them, which is why `Mapping` carries three
owner-aware labels above. And **`Hidden by the
customer's own filter` was folded into `Published but not visible`**, reversing the
call recorded below. The owner's framing is that the bucket means "we reported it
correctly and it never reached their portal", and on that definition it does not matter
whether the industry tag, a fault, or their own source preference is what hid it. **The
cost is real and is written into the meaning text**: the bucket now mixes our settings
with theirs, so it can no longer be read as a pure measure of our failure. **`Question about coverage` now holds 14 inquiries, no
complaints and no misses**, which is the shape it should have: it is the category for
asking how something works, so a record in it that turned out to be a failure belongs
somewhere else.

**The category and `Missed_Flag` measure different things, and the gap needs saying out
loud.** 78 emails are confirmed misses but only 63 sit under `Event missed`: the category
is what the customer complained about, the flag is whether the event reached them in
time. An event reported eleven days late *was* reported, so it is not `Event missed` --
but it did not reach them in time, so it is a miss. The other 15 are 11 reported late,
2 supplier not linked, 1 classified wrongly, 1 published but not visible, and a caption
under the table spells that out rather than leaving a reader to subtract.

**`validate.py`'s `stale_status` warns when a row's own prose says it is still pending
and its status field says otherwise.** The free-text columns carry sentences written
when the row was last touched; the daily re-check moves `Short Term Fix Status` when the
ticket settles and **rewrites nothing beside it**, so the row asserts one thing in a
field and the opposite in the paragraph under it. EAO-40 ended its RCA with "so the
record stays Pending" against `RCA Shared` and a resolution date of 05-Oct-2026, and
EAO-50 said "the ticket is still open" about a ticket closed on the 14th -- both
Ford-facing, both on the record card where a reader meets the field and the text
together.

**It matches only sentences about the ROW, never about the ticket**, and that narrowing
is the rule earning its place rather than being filed down. "The Jira ticket is still
open" is true on EAO-53 while `RCA Shared` is also true, by the owner's rule that an RCA
shared ends the job: the row holds no ticket state for this rule to compare that
sentence against, so firing there would be the rule reporting on something it cannot
see. A warning, not a failure, because the match is on wording -- read the hit before
rewriting it.

**`validate.py`'s `issue_type` warns when a confirmed miss is logged as an inquiry.**
A record flagged `Missed_Flag = Yes` is one we failed on, so it cannot also be one where
nothing went wrong. Eight records disagreed at one point: the five coverage questions
logged as complaints where no fault was found, and three inquiries that were confirmed
misses -- Ford's unmapped Eason & Co supplier, EAO-15's WarRoom that qualified and was
never created, and EAO-41's bankruptcy keyword gap, fixed by adding keywords. All eight
were settled by reading what the row says was *done*. A warning rather than a failure,
because the daily Routine stages a row before anyone triages it and a staged inquiry that
later proves a miss is a normal waypoint.

**All customer emails sits second in `PAGES`, right under Executive Summary**, because it
defines the vocabulary every other tab uses: a reader who stops on a category name finds
its meaning one click away rather than at the bottom of a list of twelve.

**Numbers in prose are computed, never typed.** The "forty different wordings for eight
real things" line reads both figures off the frame on screen. A prose figure that has to
be remembered is a prose figure that goes stale, which is the fault this tab exists to
fix. `DISPLAY_NAMES` does the same job for `Missed_Flag`, the one column whose tracker
name still reads as a database field; the rest are already English and renaming them
would only make the grid disagree with the CSV downloaded from the same page.

**Complaint or inquiry is settled by what went back to the customer.** An explanation
means inquiry; a bulletin, a correction or an admitted fault means complaint. It is not
about how the customer phrased it -- that rule was tried first and produced the wrong
answer five times over. All five coverage questions logged as complaints were
`Clarification Provided` with no fault found (Roche: the WarRoom was already published
and delivery verified; Hitachi: polygon methodology explained; EAO-24: no public source
existed to report from; EAO-29: a deliberate internal convention, not a defect) and are
inquiries. The Eaton Axios npm record went the other way: it was closed as not relevant
on supplier mapping and the absence of operational disruption, and that judgement was
wrong -- Eaton has a **product** connection to the compromised package -- so it is a
complaint and a miss, and `Event missed` rather than `Classified wrongly`: the customer
never received it, which is what that category means. People / `Review` carries the
cause -- the event was seen and judged, not missed by coverage.

**Two more went the inquiry way on 15-Oct-2026, and the ground matters as much as the
answer.**

* **UVM Health Network** (Stryker, 16-Mar) is an **Inquiry**. The WarRoom was published,
  linked and visible; the customer's own profile preference excluded Resilinc as a
  source, and what went back was advice to change a setting -- no bulletin, no
  correction, no fault admitted. **It is settled on the discharge test and the NVR
  precedent, NOT on "no EventWatch fault existed".** That ground was already rejected
  for Roche, EAO-24 and EAO-29, three complaints where the finding was explicitly no
  fault on our side; record it as the reason here and those three have to move too. The
  row's own `Automation Opportunity` still proposes defaulting Resilinc into the WarRoom
  view, so an owed product improvement now sits in the inquiry bucket -- it needs a home
  that does not depend on the classification. **UVM has a second email of the same
  date** (Intuitive Surgical phishing breach, Product / `Source Coverage`), which is a
  miss and untouched. Match on the title, not the customer and date.
* **Trinseo** (Ford, 05-May, SIC not triggered) is an **Inquiry**. A bulletin was
  published on the missed interest payments and Ford received it; no Supplier Impact
  Confirmation fired, and Ford asked whether SIC can be enabled for financial-risk
  events. **Supplier impact requests are deliberately not sent for these events, because
  the responses have consistently come back No Impact.** That rule was communicated and
  the customer did not question it. The test is **which rule was broken**, and none was
  -- the same reasoning that keeps the META NVIDIA Shield TV Pro row an Inquiry and an
  `Improvement` rather than a `Bug`. The remedy is the SIC trigger logic review carried
  in `Automation Opportunity`, which is an enhancement, not a defect.

**"An admitted fault" means a defect against our own stated guidance -- not agreeing
that a better treatment exists.** The two rules above and below looked contradictory
(one says an admitted fault makes it a complaint, the other says the customer's framing
decides), and the owner's answer dissolves it: **where the guidance was silent, agreeing
to a better treatment is a process enhancement, not a fault.**

META / NVIDIA Shield TV Pro (09-Oct-2026) is the case. Rick Freeman asked why a WarRoom
was raised when META does not buy Shield TV, EventWatch agreed a bulletin fits that
scenario, and the first draft of the row wrote that up as an admitted fault -- which
would have made it a complaint. It is not. **The WarRoom met the threshold the guidance
actually set**: NVIDIA is a mapped partner, and the Price Fluctuation guidance calls for
a WarRoom when a mapped supplier is directly involved. What the scenario exposed is that
the threshold tested supplier mapping and never tested whether the affected product is
one the customer buys. Nobody broke a rule; the rule had a gap. So the row stays an
**Inquiry**, `Improvement` rather than `Bug`, `Process` / `Process Clarification`,
`Missed_Flag` No -- and the remedy is the new threshold, carried in
`Automation Opportunity`.

**The test, before writing "we agreed we were wrong" into an `RCA Details`: which rule
was broken?** If you cannot name one, it is an enhancement, and saying otherwise
manufactures a fault out of a team improving its own guidance.

`inquiry_table()` gives inquiries their own table, because a column that counts
complaints and inquiries side by side hides what was actually asked and what went back.
Every table that footers a calculation carries a **Total row** (`styled_table(...,
total_row=True)`), built inside the table function rather than by a generic helper --
two of the columns are formatted strings and `"62 (100%)"` cannot be summed after the
fact, only before.

**`Pending` means the investigation is open, not that the paperwork is.** Four records
sat on the under-investigation list with finished RCAs in their own `RCA Details`. That
example has since turned over -- EAO-48's RCA went to the customer on 05-Oct-2026 and the
ticket closed on the 7th, so it is `RCA Shared` now and the daily re-check is what moved
it. When an investigation closes,
move `Short Term Fix Status` off `Pending` -- `RCA Shared` where an RCA went out, `Fixed`
where a corrective action was taken -- and leave `Resolution Date` blank unless a real
date exists, since a guessed one is worse than none.

**"We reported it" beats "they said we missed it" -- but only about the CAUSE.** EAO-47
was logged as a source miss because Western Digital said no Nidec event existed. The
investigation found otherwise: the event had been captured and created, and the analyst
classified it `Not Impactful` without checking whether Nidec is a mapped partner of
theirs, so it never reached them. That settles the cause -- People / `Review`, not
coverage -- and the principle holds: **a customer asserting a miss is not evidence of
one**, the investigation is.

**It was then filed as an inquiry with `Missed_Flag` No, and that was wrong.** The
reasoning recorded here was "the failure is the impact classification, not coverage",
which answers *what* failed and not *whether anything reached the customer*. Nothing did.
An analyst making an impact determination about Western Digital presupposes the
relationship, so a notification was owed; and the ticket title is "No EventWatch Event
Created", which is an asserted absence rather than a question. Corrected 15-Oct-2026 to
**Complaint, People / `Review`, `Missed_Flag` Yes**. **The lesson is the one the delivery
test exists for: establishing the cause does not settle the flag.**

**`Hidden by the customer's own filter` was one email and existed on purpose -- until
the owner folded it in, above. The original reasoning, for whoever wants to unfold it:**
UVM Health
Network's WarRoom was published, linked and visible; their own profile preference
excluded Resilinc as a source. Inside `Published but not visible` -- a category named for
our failures -- one of four being a customer-side setting overstated it by a quarter.

**A complaint is one where the customer asserted we failed; an inquiry is one where they
asked how something works.** It is about how they framed it, not about what the
investigation found: Roche, EAO-24 and EAO-29 are all complaints where the finding was no
failure on our side. `Missed_Flag` carries the outcome and is the field every miss number
keys on, so reclassifying an email between complaint and inquiry never moves the miss
count.

**Read `RCA Details` before `Comments` on any row that looks like an admission.**
`Comments` opens with the customer's accusation -- "No proactive alert was generated for
the July 21 fire" -- while `RCA Details` carries the finding: "No public source existed
to report from." EAO-24 and EAO-29 were both summarised here as admitted failures on the
strength of their `Comments` alone, and both RCAs say the opposite. EAO-12 was the same
mistake. The first comment states the suspicion; the answer arrives later.

It is **derived, not stored**. `Reason` keeps the customer's own words because that
wording is the record of what they wrote, and a category is a reading of it; storing it
would mean a 27th column, a rewritten Data sheet, a wider `ComplaintTracker` ref and
three scripts changed, for something the app computes in a millisecond.
`validate.py`'s **`reason_categories`** imports the map from `app.py` -- one copy, so it
cannot drift -- and **fails** if a tracker `Reason` is missing from it, since the
alternative is a new wording falling silently into `Uncategorised`, which is exactly how
forty values accumulated.

`category_table()` renders the fold as one row per category with **`Their exact wordings`
listing every `Reason` folded into it, each with its own count** -- "Missed Event (44) ·
Missed insolvency alert (4) · ..." -- so a reader can check the fold instead of trusting
it. Only wordings present in the current filter are listed, so the column narrows with
the date range. `audit_pages.py` recomputes all eight counts from the CSV using `app.py`'s
own map, so the table and the data cannot disagree.

Three layout facts that cost a round each and are not obvious:
`styled_table` puts a column's classes on the **`th` as well as the `td`**, so a width
rule naming only `td` leaves `.excel-table.wide th.wrap`'s 280px minimum sizing the
column -- three columns all measured exactly 280px until the `th` was named too.
`.wrap` does three things at once (wrap, cap at five lines, scroll shadow) and a short
cell wants only the first: on a one- or two-line cell the shadow's cover layers are
shorter than the shadows they hide, so a band shows on a cell with nothing to scroll --
`wrapcol` wraps without the cap or the shadow, and the category name uses it.
A **wrapped column holding one label rather than a sentence wants `tight`**: the
`wide roomy` wrap floor is 340px, and two such columns at 340 pushed the owner-accounts
table 350px past its panel -- wider than the nowrap version the wrap was added to fix.
`tight` is 150-190px. Shortening a header ("All their emails" to "Their total") bought
the last 46px; fighting the CSS for it would not have.
And measure the table against its panel (`table.getBoundingClientRect().width` against
`.table-wrap` `clientWidth`) rather than eyeballing a screenshot crop: a fixed-width crop
cannot tell a table that overflows from one the crop simply cut.

## What the model decided first

**`Model Classification` is the 28th column, added 11-Nov-2026** after the director
asked how many stories the portal itself classified Not Impactful. It holds `Event`,
`Non-Event` or blank, and it records the AUTOMATED models' first call and nothing else.

**It is a SECOND AXIS beside `Root Cause`, not a rival to it.** `Root Cause` holds one
value and this file's standing rule is that a record carries the failure that STOPPED
delivery -- so a miss the model called wrong and a person then missed too is filed as an
analyst miss, and the model's half is invisible. That is exactly the case the director
was asking about, and this column is the only place it is countable. **Two rows are in
it today** (EAO-21 and EAO-23), both `People` / `Review` on the owner's own instruction,
both carrying `Non-Event`. Nothing about the backfill moved a `Root Cause`.

**It is STORED, not derived, and the regex that proved it is worth keeping.** Mining
`RCA Details` and `Comments` for the model's call was tried first over the 35 rows whose
prose mentions a Not Impactful or Non-Event decision. It put **10 of the 35 in
"unclear"**, missed two that say it plainly (EAO-58, the LPG row), and scored a
**NEGATION** as a hit -- EAO-37's *"Not a coverage gap and not a Not Impactful call"*.
A column a regex reads wrong three ways is a column that has to be written down.

**The backfill is 28 rows of the 35, and the other 7 stay blank on purpose.** They
mention such a call without saying WHO made it -- row 46, EAO-12, EAO-13, EAO-14,
EAO-26, EAO-25's FXI row and EAO-37 -- and reading an actor into them is the inference
this column exists to replace. **A blank means nobody wrote it down. It is never
evidence that the model was right**, and `model_note()` says so in those words.

**The caption leads with the DENOMINATOR and that is what makes the block publishable.**
26 of 92 misses carry a recorded model call; printing "the model called 6 of them wrong"
against a headline of 92 reads as a 7% share when the honest statement is that two
thirds of the book has no record either way. That is the fault the three disagreeing RCA
fields were removed for, and one field instead of three does not change it.

**The block is on the Executive Summary, under the root causes**, one chart and one
table in `flow_bar()`'s grammar, scoped to confirmed misses for the same reason the
geography block is: the question is which misses the model's own call started, and a
complaint where the bulletin reached the customer did not start anywhere.

**The `Not recorded` bar is GONE, on the owner's call of 12-Nov-2026** -- *"this not
recorded is also not the correct option ... we must clearly show the 2 breakdowns"* --
and it is right on the chart's own terms as well. At **66 against 6 and 20** that bar
set the x scale, so the two rows the block exists to show were squeezed into the first
third of the panel and the longest bar on screen was the one saying nothing had been
written down. `MODEL_ROWS` is the two RECORDED calls now.

**A blank has TWO meanings and the caption now says which, on the owner's ruling of
12-Nov-2026**: *"source and keyword gaps are the entry stage gaps where the event did
not enter the pipeline."* `ENTRY_STAGE` in `taxonomy.py` is those two sub-types, and
`model_note()` splits the blanks on it -- **40 of the 66 are entry-stage**, where no
first call was ever made, against **26 captured** where one was made and nobody wrote it
down. Four records say it in their own RCA text ("never proceeded to AI classification
or human-in-the-loop review", EAO-13; "not an AI classification or human review error",
EAO-25).

**The caption said the opposite and was false on 40 rows.** It read *"a blank is nobody
writing it down rather than the model getting it right"* -- true of the 26, and wrong
about every source and keyword gap in the book, where there is no call to record. That
sentence sat under the chart a VP reads.

**It is NOT a third bar**, and that is the same ruling's other half: *"we need the split
as event vs non event only"*. The chart stays at two rows; the distinction lives in the
caption. **A correction to what a figure MEANS does not have to become a mark on the
chart** -- and here the owner had already removed the one bar that tried.

**The worklist is 27 rows, not 26.** The Ford Murata delayed-alert row of 31-Mar-2026
(no key) is filed `Source Coverage` and its own `Comments` read "Initial source blocked
+ misclassification" -- a blocked source is entry-stage and a misclassification is not,
so the row is on both sides of the line and the owner added it to the list. **A record
naming two failures in one clause is a record this split cannot sort by `Sub-type`
alone.**

**The 27 came back ALL `Event`, on 12-Nov-2026, and that is a finding rather than a
backfill.** The owner worked the worklist against the portal and every one of the 27
captured misses was classified `Event` by the model and failed afterwards. The recorded
split is **6 wrong against 47 right of 53**, and the unrecorded population is **zero** --
92 = 53 recorded + 39 entry-stage. `model_note()` therefore drops its third clause at
zero rather than printing "the remaining 0 were captured and nobody wrote the call
down": **a sentence naming an empty population is a figure a reader goes looking for.**

**It also exposed three rows that say two things at once, and `model_entry_stage` is
the rule that now catches them.** `Source Coverage` and `Keyword Update` mean nothing
entered the pipeline, so a recorded model call on such a row asserts both that the
article arrived and was classified AND that it never arrived. Three confirmed misses
were in that state -- the Ford row of 31-Mar-2026 the owner added as #27, whose own
`Comments` read "Initial source blocked + misclassification", and **two GM rows of
03-Aug-2026 that had carried `Event` since the original backfill**. Nothing on the
dashboard said so: the model chart counts the call, the miss-bucket chart counts the
sub-type, and each is right about its own column.

**The owner settled all three on 12-Nov-2026: clear the CALL, keep the sub-type.**
*"Fix the three rows, keep the current understanding. Don't change them."* So
`Model Classification` goes back to blank on all three and `Sub-type`, `Root Cause` and
`Missed_Flag` are untouched. **The established field wins over the newer one** -- the
sub-type on those rows carries rulings, routing and a miss bucket, and the model call
was read into the row rather than looked up. It costs the Ford 31-Mar row the `Event`
the owner had answered for it on the worklist, which is the owner's own call to make and
is reversible in one edit if the portal says the article was captured after all.

**53 recorded went to 50, and 39 entry-stage to 42** -- the three moved across the line
rather than leaving the book. `6 wrong + 44 right = 50`, and `50 + 42 = 92` still.

**Then the owner asked for the three to be CORRECTED and shown, and only ONE of them
could be.** *"Follow the rules we established earlier and then correct the three rows and
show them on the dashboard."* Correcting means moving the `Sub-type` off the entry-stage
value, because a recorded model call and "nothing entered the pipeline" cannot both be
true. **Reading the three records first is what stopped two of them being corrected into
a cause nobody established.**

**Ford, 31-Mar-2026 -- corrected, and every field on the row already agreed.** Its own
`Comments` read "Initial source blocked + misclassification" and its `Reason` reads
"Delayed alert / WarRoom created late" against a 25-day delay and `Short Term Fix
Status = Fixed`. `DRIVERS[("Product", "Captured Late")]` is *"our first usable capture of
the story came late"*, which is that sentence word for word: the first source was
blocked, the story was captured later, and the alert followed 25 days on. `Source
Coverage` says the story never arrived, and it did. Now `Product` / `Captured Late`,
`Model Classification` `Event`, `Missed_Flag` still **Yes** -- reported late is a miss,
which is the clause the delivery test exists for.

**It is the FIRST row `Captured Late` has ever carried**, so `export_definitions.py` had
to run after it: the term was pruned while no record used it and appears now. That is
both edges of the transition this file already prescribes, and `definitions_export` fails
in between.

**The two GM rows of 03-Aug-2026 were NOT corrected, and their own `Comments` say why.**
Both carry `RCA Details` describing a clustering defect, and both rows **say in their own
text that the RCA belongs to the Nemak article on the same ticket and not to their
event** -- the EAO-25 shared-sentence fault, recurring on two more rows. So the field a
correction would read from is known to be about a different event.

What each record actually says points somewhere else again, and both are `Missed_Flag`
questions rather than sub-type ones:

* **UTAS-Nova fire (China).** EventWatch searched English and Chinese sources on
  04-Aug-2026 and **found no article confirming the fire**. If nothing was ever found,
  no model classified anything, so `Event` on that row cannot be right either -- and
  "no public source existed to report from" is the **HPE SEC precedent**, which is
  `Process` / `Process Clarification` and not a miss.
* **Chicago Heights tornado.** A WarRoom **was** published on 27-Jul-2026 and Trialco's
  site sits inside its geofence. Under the governing test a notification reached GM in
  time, so the row is at most a scope complaint.

**Both would take a miss off GM's count, which this file already says waits for the
owner** -- the EAO-26 rule, word for word. They keep their blank model call, so
`model_entry_stage` stays quiet and nothing on the dashboard asserts a call that the
record contradicts.

**51 recorded, 41 entry-stage. `6 wrong + 45 right = 51`, and `51 + 41 = 92`.**

**The owner settled both GM rows on 12-Nov-2026, and neither is a miss.**

* **UTAS-Nova fire** -- *"not available on the public domain if no article was
  available"*. Nothing can be reported from a source that does not exist, so this is the
  **HPE SEC precedent** in full: `Process` / `Process Clarification`, **Inquiry**,
  `Missed_Flag` **No**, routing following the Root Cause to EventWatch Ops, focus
  `Other Control Automation`. `Short Term Fix Status` goes `RCA Shared` to
  `Clarification Provided`, because what went back was a search result and a monitoring
  story. **The model call stays blank and that is now correct by construction** -- the
  row leaves the miss book, and the model block draws confirmed misses only.
* **Chicago Heights tornado** -- *"an analyst error if the wrong site was included in the
  WarRoom"*. The bulletin reached GM on 27-Jul-2026, so nothing was missed; what the
  record carries is Trialco's site being inside the published geofence with no reported
  damage. `People` / `Review`, `Missed_Flag` **No**, which lands it in
  `Wrong sites called impacted` beside the **Winter Storm Fern geofencing** row, the same
  shape under the same owner. **It is an over-inclusion, so the label still holds** --
  this file warns that the day an UNDER-call lands in that group the label is a lie and
  the group needs splitting, and this is not that day.

**Both rows had their `RCA Details` REWRITTEN, which is the point rather than tidying.**
Each carried the Nemak clustering text, and each row's own `Comments` already said that
text belonged to a different event on the same ticket. Correcting the fields and leaving
the borrowed RCA would have left the record contradicting itself on the card -- the
EAO-13 rule -- and the stale half is the one a reader meets first. Both now carry their
own finding, taken from their own `Comments` rather than written here, and both end with
an explicit supersession sentence.

**Baseline on 12-Nov-2026:**

```
139 emails     = 110 complaints + 29 inquiries
110 complaints =  90 confirmed misses + 20 process issues
 90 misses     =  50 Product + 40 Analyst + 0 Process
```

Model classification over those 90: **51 recorded (6 wrong, 45 right) + 39 entry-stage**.
The delivered-but-wrong block goes 19 records to 20, and `Wrong sites called impacted` is
now its largest group at four.

**EAO-67 is `People` / `Supplier Selection Miss`, not `People` / `Review`, on the owner's
correction of 26-Nov-2026**: *the analyst notified the event but erred to identify the
impacted supplier and the WarRoom was not created.* It had been filed `Review`, which is
this file's own definition of a look not taken -- and the analyst here did look, published
the event, and then picked the wrong supplier. The ticket corroborates it: it asks why the
alert **and its associated WarRoom** were not published, and requests supplier-mapping
validation.

**It is the EAO-15 shape exactly, so `Missed_Flag` stays Yes.** Leaving a supplier off a
*published* WarRoom is not a miss; leaving one off so completely that **no WarRoom exists**
is, because nothing reached the customer. `Reason` moved to `Missed WarRoom`,
`Standard Automation Focus` to `Entity & Supplier Resolution`, and `Automation Opportunity`
to supplier-site validation at WarRoom creation -- the Bombardier rule that the remedy
follows the cause. `RCA Details` and `Comments` were rewritten **together** with an explicit
supersession sentence, per EAO-13.

**The failure that produced it is worth more than the row.** `Review` is the label a
People-rooted miss falls into when nobody asks WHICH step the analyst got wrong, and this
file already carries the same warning about `Mapping` collecting every "nothing reached
them". **Before filing `Review`, check whether the event was published at all** -- if it
was, the analyst looked, and the miss is in what they did next.

**Baseline on 26-Nov-2026:**

```
153 emails     = 122 complaints + 31 inquiries
122 complaints =  99 confirmed misses + 23 process issues
 99 misses     =  58 Product + 41 Analyst + 0 Process
```

**EAO-65 is the worked example of a row answered on the WRONG YEAR, and it sat as an
Inquiry for seventeen days because of it.** Ford wrote on 09-Nov-2026 that the Mexican
farmer protests were never published, citing an Everstream write-up of protests that
began 26-Oct-**2025**. EventWatch had published those seven times -- a bulletin on
16-Oct-2025, a WarRoom on the 28th and five updates through 02-Nov-2025 -- so the row
was filed `Process` / `Process Clarification`, **Inquiry**, `Missed_Flag` **No**, and
every word of that answer was true. On 18-Nov the customer supplied their reference
URL and it is a UnoTV report on a national blockade of 25 highways in October
**2026**. **A publication history that answers the question is not evidence that it
answered the right question** -- check which event the customer is describing before
reading a bulletin list as a refutation.

**The RCA settles it and the owner applied it on 26-Nov-2026**: *the feed algorithms
captured relevant reports, the AI classification models incorrectly categorized the
planned blockades as Not Impactful, and that decision was not corrected during
human-in-the-loop review.* So `Product` / `Model Classification Defect`, **Complaint**,
`Missed_Flag` **Yes**, `Model Classification` **Non-Event**, routing and focus following
the cause to `Product & Platform` and `Classification & Impact Validation`, which is
what the other three rows on that sub-type already carry.

**Review also failed here and the row is NOT filed under it**, which is the Eason & Co
and EAO-51 precedent word for word: a record carries the failure that STOPPED delivery,
and the model's call was the first error. `RCA Details` and `Comments` were rewritten
together with an explicit supersession sentence, per EAO-13.

**The cause came from the owner pasting the RCA, and that is the only way it could
have.** The document is a Jira attachment, which this environment cannot read, and the
row had carried the right answer as a *guess* in its own `Comments` for days -- "an RCA
is written where something failed, so this row is likely to move to a Complaint" --
while staying filed as an Inquiry. **A likely reading left in the prose is not a
classification**, and a row that argues with its own fields is the state this file
refuses; the honest move was to leave it and ask, and the ask is what closed it.

**EAO-77 is staged with TWO open questions rather than one**, which is the shape the
`Pending` convention exists for and is worth naming because the usual staged row has
only one. Ford raised the Gauteng flooding of 25-Nov-2026 on the 26th; the ticket is
Open with no comments. The cause is open in the ordinary way -- staged `Product` /
`Keyword Update` because The Citizen is a mainstream outlet and EAO-48 shows South
African sources are monitored, so a source gap is the less likely capture bucket, and
the carrying-outlet question settles it. **But whether anything was OWED is open too**:
Ford's own ticket records that no manufacturing or supplier shutdown is confirmed in
the source they cite, and the severe-weather guidance notifies on confirmed impact,
which is the ground the Midwest row turned on. `Missed_Flag` is staged **Yes** on the
asserted non-delivery and moves to No if the owed question is answered that way. Both
are named in `Comments`, because nothing automatic will settle either.

**`smoke_app.EXPECTED` for All customer emails went 5 to 6 with it**, for the third
time, and `definitions.json` regained `Pending` on the same commit -- both edges of the
transition this file already prescribes. That number is a property of the data on the
day: the sixth table is "Under investigation", and EAO-77 is the row that draws it.

**Baseline on 26-Nov-2026, after both:**

```
154 emails     = 124 complaints + 30 inquiries
124 complaints = 101 confirmed misses + 23 process issues
101 misses     =  60 Product + 41 Analyst + 0 Process
```

**When a ticket establishes the capture bucket, APPLY IT, on the owner's instruction of
30-Nov-2026.** `Source Coverage` and `Keyword Update` are a staging guess until somebody
asks whether the carrying outlet is monitored; the moment the answer comes back the row
moves, and it does not wait for a ruling. The owner's words when EAO-74 was held and
proposed instead: *even it was a keyword miss earlier and changed to Source gap, we must
change it immediately to source gap, vendor issue and product miss.* **A source gap means
the news vendor is where the fix sits and the row is still a Product miss** -- those three
go together and none of them is a judgement call once the evidence exists. The
hold-and-propose rule is for `Root Cause`, `Missed_Flag` and `Issue Type` where the record
does not settle it, not for a sub-type an engineer has just answered in terms.

**EAO-74 is the worked example.** Nitin Rindhe put the three carrying outlets to Ankit
Gupta on 25-Nov-2026 and he answered on the 26th: *"The sources do not seem to be part of
the vendor network. I have raised the request with them to include it."* That is the
EAO-53 wording, and the row moved to `Product` / `Source Coverage` with the remedy
following to feed-receipt verification.

**And keep the methodology off the record.** The first cut of that row's `Comments`
carried a tally of how often the staging default had been right and a note that it had
been used outside its documented scope. **A record card is read on a customer call** --
it answers what happened to this customer and what is still owed, not how the
classification was arrived at. The owner's reading was that it complicated a settled row.
Precedent citations, field-by-field accounts of what moved and scores for this file's own
rules belong here, not in a tracker cell.

**EAO-73's port-strike row is the same instruction on a platform finding.** It was filed
`People` / `WarRoom Creation`, `Missed_Flag` **No**, on Customer Support's own check that
the event published as EventWatch news only with no WarRoom for any customer. Both halves
were wrong: a WarRoom was created on 19-Nov-2026 at 05:36 PST with the bulletin, and
Sagar Date established that **CAN-3553** stopped the creation step for LUTRON ELECTRONICS,
BOMBARDIER and INTERNATIONAL MOTORS, whose WarRooms the re-trigger mechanism created on
the 25th. `Product` / `Platform Bug` on the CAN-3298 precedent, `Improvement VS Bug`
**Bug**, `Reason` off `Missed WarRoom` to `Delayed WarRoom`, and the title off
"No WarRoom Created", which the record's own evidence contradicts.

**`Missed_Flag` is Yes under the delivery test, and this is the first row whose flag moved
on a PLATFORM finding** -- every earlier move turned on whether a notification was owed or
on which actor decided; here the obligation and the decision were never in question and
delivery ran six days behind the bulletin.

**A finding on one row of a multi-event ticket is not a finding on its siblings.** EAO-73
takes a row each for two events, and CAN-3553 was established for the Los Angeles and Long
Beach WarRoom only. The FAA ground stop row keeps `People` / `WarRoom Creation` and
`Missed_Flag` No, and its own question -- why no WarRoom was created for that event for any
customer -- is still open. Its RCA exists (attached 26-Nov, with Nikhil Jain from the 27th)
and **has not been shared**, so the status stays `Clarification Provided` and no cause from
it is carried: it is a Jira attachment and unreadable from here.

**Two accounts are missing from the book by construction and that is correct.** BOMBARDIER
and INTERNATIONAL MOTORS were hit by CAN-3553 on the same event and neither wrote in, so
neither has a row -- a row is a customer email. The cost is that the tracker understates
that defect's reach by two accounts, and it is named on the row.

**EAO-75 is the case no evidence can ever settle.** Ankit Gupta reported on 24-Nov-2026
that the articles are about 1.5 years old against a vendor retention window of 100 days,
so why the feeds were not captured cannot be established by anyone. Its `Keyword Update`
stands as a default that is permanently untestable, and the row says so rather than
implying the classification was investigated. **That is the one shape where a staged
bucket is the final answer**; everywhere else the question has an answer and it is usually
a day away.

**Baseline on 30-Nov-2026:**

```
154 emails     = 124 complaints + 30 inquiries
124 complaints = 102 confirmed misses + 22 process issues
102 misses     =  61 Product + 41 Analyst + 0 Process
```

**EAO-78 is the staging default working exactly as the 30-Nov rule describes, inside
one day.** Ford raised the Tugcelik Aluminyum concordat on 01-Dec-2026 and the row was
proposed `Product` / `Keyword Update` under the insolvency default, with the carrying
outlet named as the open question in its own `Comments`. Nitin Rindhe put the three
Turkish outlets to Ankit Gupta on the 2nd and he answered the same day: *"This seems to
be a source miss. I have raised the request with the vendor to include it."* So the row
was appended as `Product` / `Source Coverage` and never carried the keyword reading at
all -- the default was a proposal that the evidence overtook before it was written down.

**Asking the question is what makes the default cheap.** The guess costs nothing when
somebody puts the outlets to engineering the next morning; it costs a correction round
when nobody does, which is the EAO-54 history this rule was written out of. The vendor
has not confirmed adding the three outlets, and that is named on the row rather than
left to be noticed -- the row is `Pending`, so the daily re-check still carries it.

**The staging default's record is now five right and three wrong**: EAO-41, EAO-42,
EAO-52 and both EAO-54 rows, against EAO-53, the BorgWarner / Tecmaplast insolvency and
EAO-78. It is still a good default and the trend is worth reading rather than smoothing
over: **all three exceptions are source gaps, and all three were caught by somebody
asking whether the carrying outlet is monitored.** That question, not the default, is
what settles these rows.

**Ford's November now reads five complaints and five misses** -- EAO-58, EAO-65,
EAO-67, EAO-76 and EAO-77 -- which is the figure Ford quoted when they said the
dashboard showed four. Two separate causes produced that gap and only one was a sync
lag: EAO-77 had been opened six hours after the daily Routine ran, and **EAO-65 was in
the tracker all along, filed as an Inquiry on the wrong year's evidence.** A customer's
own count is worth reconciling record by record rather than against the headline.

**The lesson: "correct the three rows" is an instruction about an END STATE, not a
licence to write a cause.** One row's own fields settled it in four places; two rows
carry an RCA they themselves disown. Correcting those two would have put an invented
cause on the dashboard under the owner's own instruction, which is the worst place for
one to hide.

**The rule's PASS branch was DEAD CODE and crashed the first time anything reached it.**
It called `rep.ok(...)`, which does not exist -- `Report` has `fail`, `warn` and `note`.
Nothing caught it: the rule fired on the real data from the day it landed, so the live
gate always took the warning branch, and `selftest.py` only ever runs the BROKEN path by
construction. `validate.py` raised `AttributeError` the moment the three rows were
fixed, which is the one run that reaches the other branch. **When a new rule's pass path
is unreachable on the live data, run it against a frame where it passes before
committing** -- a branch no gate has executed is a branch nobody should trust, which is
the same lesson as the two silent no-op checks this file already records, arriving from
the other side.

**A warning, not a failure, because which field is wrong is a judgement** -- the
`cause_agreement` standard. If the model really classified it, the sub-type is wrong and
the row is a capture-stage failure; if the feed never arrived, the call was read into the
row and belongs back at blank. The rule **imports `ENTRY_STAGE`** rather than restating
it, the way `reason_categories` and `country_iso` import their maps, so it cannot drift
from the caption that splits the blanks on the same set. `selftest.py` BUILDS its fixture
from any confirmed miss rather than hunting for one of the three, so the tracker fixing
its own rows cannot retire the case.

**The denominator did NOT go with it, and must not.** This is the distinction the whole
block rests on: the owner removed a *bar*, not the *base*. `model_note()` still opens
"26 of 92 confirmed misses carry a record of what the model decided", and the chart's
title now names its own population -- *the model's own first call, on the 26 confirmed
misses where it was recorded*, computed from the frame rather than typed. A chart of 26
under a page headlined 92 reads as the whole book unless the base is said out loud,
which is this file's standing fault in other words: **a chart whose segments add to one
total under a caption naming another.** Removing the bar and the denominator together
would have made this block unpublishable; removing only the bar is what was asked.

**`audit_pages.py` asserts the partition with the blanks counted SEPARATELY.** It read
`sum(model_call.values()) == len(missed)`, which held only while the blank row was one
of the three; with two rendered rows that assert would fail on honest data. It is
`sum(...) + blank_calls == len(missed)` now -- the proof that the two rows plus the
unrecorded remainder account for every miss, kept as a check rather than lost with the
row. Executive Summary went **94 reconciled labels to 93 with "not rendered" unmoved at
zero**: a lone decrement, which is what proves the label left the registration and the
gate did not go blind.

**`audit_pages.expectations()` imports `MODEL_ROWS` rather than restating its labels**,
so a row renamed in `metrics` and not in the audit fails rather than quietly ceasing to
be checked -- the same contract `driver_of()` carries. Executive Summary went 91
reconciled labels to 94 with "not rendered" unmoved. Proved by seeding the Non-Event
count one short and watching it fail.

**It is MANDATORY at triage from 11-Nov-2026, and "mandatory" means STATED rather
than non-empty.** The column's whole value rests on a blank meaning *nobody wrote this
down* rather than *the model was right*, so a rule demanding a value would force a guess
on the rows where the ticket does not say -- which is the inference the column was made
stored to replace. The regex that preceded it put 10 of 35 rows in "unclear"; a
required non-empty field would have written those ten down as facts.

So the gate is in two halves. **`append_row.py` refuses a payload that OMITS the key**,
and refuses a value outside `("Event", "Non-Event", "")` -- no third word for unknown,
because that is what `""` is for and a new value would need a Definitions row as well.
An empty string is a real answer that somebody has to give deliberately.
**`validate.py`'s `model_classification` warns** on any record dated on or after
`MODEL_CUTOFF` that is still blank, naming the CSV rows so it reads as a worklist rather
than a count, and fails outright on a value that is neither call. It catches the row that
reached the tracker some other way, or one staged blank while its ticket was open and
never revisited once it answered.

**An ENTRY_STAGE row is NOT asked, on the owner's ruling of 25-Nov-2026: "for not
captured there would be no model classification".** `Source Coverage` and `Keyword
Update` mean nothing entered the pipeline, so no model ever made a first call and the
blank is correct **by construction** rather than unanswered. Warning on one asks a
question that has no answer and can never be cleared, so the worklist grows with every
source gap and a reader learns to ignore the rule -- **eight of the thirteen rows it
named were in exactly that state**, and the warning now reads 5. The rule **imports
`ENTRY_STAGE`** rather than restating it, so the two halves cannot disagree:
`model_entry_stage` fires when such a row DOES carry a call, and this one stops asking
such a row for one. `selftest.py`'s fixture had to learn the same thing -- it takes the
first row whose column count matches, which is as likely as any to be entry-stage, and
would then have stopped testing anything silently. **Narrowing a rule means re-reading
the fixture that proves it.**

**The cutoff is the design, not a softening.** 111 of the 139 rows predate the column and
most will never be settled -- their tickets are closed and the portal's own log does not
reach back -- so a failure-level rule would either block every commit or demand a
backfill by guesswork. The rule asks the question only of rows raised once somebody could
be asked it. `selftest.py` builds its fixture rather than hunting for one: it re-dates an
existing record past the cutoff and clears the column, because **a fixture that depends
on the tracker already holding such a row is a fixture the tracker can retire**, which is
how `resolution_dates` came to raise "no Pending row to break".

**Adding a 28th column has no script, and the patch that does it ate six rows first.**
`append_row.py` adds a RECORD; a COLUMN is the same direct zip-member patch `Country`
took. The insert walks `<c r="AA(\d+)"...>` and appends the new cell after it, and
written `(?:/>|>.*?</c>)` the `[^>]*` before the alternation had already swallowed the
`/` of a **self-closing** cell -- so the second branch took over and ran on to the NEXT
cell's `</c>`, which for the last column means the next ROW. The six records with an
empty `Country` are exactly the self-closing ones, and all six had their new cell
inserted one row down. **`validate.py`'s `parity` caught it**, which is the full-width
check earning its keep: the CSV and the sheet disagreed on one row and nothing else
would have said so. The form that works is `(?:[^>]*/>|[^>]*>.*?</c>)`, which anchors
the self-closing branch on `/>`.

**And the same patch added a BOM the tracker has never carried.** Reading with
`utf-8-sig` strips it and writing `"\ufeff" + text` puts it back, so a file that had no
BOM gained one and every script reading it with plain `utf-8` saw a first column named
`\ufeffMonth`. Check the first bytes against `git show HEAD:customer_tracker.csv`, not
against what the reader hands you.

## Where the events were

**The country block is on BOTH the Executive Summary and Analysis**, drawn by one
`render_geography()` with a different widget key on each -- one piece of session state
shared between two pages would have an account picked here picked again over there. On
the summary it sits directly under Customers impacted: who it hit, then where. Its
labels are registered in `audit_pages.expectations()` for both pages, the way Customers
impacted already is, because a shared renderer means shared expectations.
The owner's question for it, in their own words, is **which keywords or region news we
are missing** -- so it is a cut of the miss book by geography, not a decoration.

**Its selectors are NOT a second global filter, and the distinction is the whole point.**
The sidebar `Customer` narrows every page at once, which is right for building a
customer deck and wrong here: the owner asked to move between accounts and between
measures while the rest of the page holds still. The precedent was already on this page
twice -- the sub-type heatmap and the account view each carry a selector that narrows one
block. The sidebar filter still applies first, so narrowing the sidebar to Ford and this
block to GM gives the intersection, which is empty and says so.

**The measure selectbox is GONE, and the stacked bar is why.** The first cut carried a
"colour the map by" control with four options -- all emails, confirmed misses, Product
misses, Analyst misses -- which made a reader click four times to see one split. The bar
draws all of them at once as segments, so the toggle was hiding information rather than
revealing it. The owner split is read exactly as `monthly_breakdown()` reads it
(`_miss_parts()` for the flag, `Root Cause` for the owner), so a country here cannot
disagree with the month chart or the eight cards above it.

**`Country` holds where the EVENT happened**, never the supplier's headquarters and never
the customer's. Three conventions, all the owner's rulings of 05-Nov-2026:

* **A border or corridor event names every country it closed.** EAO-58 is
  `Ukraine/Romania/Turkiye`; the Laredo World Trade Bridge is `United States/Mexico`.
  The separator is the slash `Customer` already uses.
* **An acquisition takes the AFFECTED company's home country, not the acquirer's.**
  EAO-61 is GE Vernova buying Trench Group; the supplier Hitachi is exposed to is Trench
  Group, headquartered in Berlin, so the row reads `Germany`.
* **An event with no geography reads `Global`.** The Axios npm compromise, a commodity
  or market outlook, a policy clarification, a portal defect. Eleven rows. They are not
  missing a country, so a blank would read as an unfilled cell rather than as the answer.
  `Global` is a row in the table and is drawn nowhere on the map.

**ONE row is genuinely blank, and five were before the mailbox was searched for them.**
The first pass recorded six as "not recoverable from the record", which was true of the
record and false of the evidence: the mailbox reaches back to **04-Feb-2026**, and four
of the six are threads in it where our own people name the place in the subject line or
the first paragraph -- TECH POWER ELECTRONICS at Courlaoux 39570 before the Commercial
Court of Lons-le-Saunier (France), *"Eason & Co ... a Thailand-based paint manufacturer"*
(Thailand), *"DRUTEC, a German zinc die-casting supplier ... Local Court of Bielefeld"*
(Germany), and truck drivers from Serbia and Bosnia and Herzegovina blockading the
Schengen crossings (both, per the corridor rule). **"Not in the record" is not the same
claim as "not establishable", and only the second one justifies a blank.** Ford's
21-Jan-2026 Stark Manufacturing closure is the one that survives it: it predates the
mailbox horizon, so it stays blank rather than guessed.

The caption prints the coverage rather than quietly dividing by the miss count: *a blank
is "nobody has established this"; `Global` is "there is nothing to establish".*

**`Global` is not the problem the first cut took it for, because the block is scoped to
confirmed misses.** Eleven rows carry it and **ten of them are inquiries or
delivered-but-wrong complaints**, which this block does not draw. The one that does is
Eaton's Axios npm package compromise, a poisoned package with no event location at all --
which is exactly what the value means. The proposal to split those eleven rows was
answering a question the miss scope had already answered; do not reopen it without
checking how many of the rows in question are misses.

**This is the SECOND table whose rows cannot add to its own foot, and it misses in both
directions at once.** Corridor events sit on every country's row, so the rows overshoot;
records with no country sit on no row, so they also undershoot. On the first run after it
landed, Emails read 139 against a tracker of 136 **while Inquiries read 26 against 27, in
the same table**. `country_totals()` returns the distinct counts and the overshoot, and
`country_note()` says both directions out loud -- the Customers impacted rule applied to a
second column, with a wrinkle that one did not have.

**`country_note()` leads with the DISTINCT figure, and that is a correction.** Its first
draft opened *"Confirmed misses: 95 across 28 countries"* against a tracker holding 91,
because it summed the column. A caption whose own headline disagrees with the cards is
the fault this file keeps recording, and it would have sat directly under the chart a VP
reads.

**`COUNTRY_ISO` is explicit and `validate.py`'s `country_iso` rule is what keeps it
complete.** `px.choropleth(locationmode="country names")` matches by name and drops a
name it does not recognise **silently** -- no exception, no warning, just a country
missing from the map while its row sits in the table below saying otherwise. Three layers
guard it: the rule blocks a tracker value with no code, `country_map()` **returns** anything
that still fails to resolve instead of swallowing it, and `render_geography()` prints that
as a warning. `selftest.py`'s fixture is the realistic fault -- `Turkey` for `Turkiye`,
a perfectly reasonable spelling with no code.

**`audit_pages.py` reconciles every country label and the foot**, which took two
additions: `country_reconciled()` for the Total row (the bucket-column signature does not
match this table, so it is keyed on a first column headed `COUNTRY`) and the per-country
counts in `expectations()`. Analysis went 52 labels to 81 with "not rendered" unmoved at
3 -- which is what that number is for. Proved by seeding Japan one short and watching it
fail, then reverting.

**The population is CONFIRMED MISSES, not emails, on the owner's call of 11-Nov-2026:
the block is "only for analyst and product miss".** Three things that were drawn here
are gone with it -- `Reported, but wrong`, inquiries, and the email base. That is the
instruction read as a whole: the first sentence scopes it to the two miss owners, and
the second, *"let us not create for analyst errors"*, rules out the delivered-but-wrong
complaints, which is exactly where an analyst error on a bulletin that DID reach the
customer sits.

It also sharpens what the block is for. The question it exists to answer is which
regions' news we are missing, and a bulletin that went out with the wrong supplier list
is not a regional coverage signal at all -- it says nothing about whether the story
arrived from that country. **A country with emails and no confirmed miss is no longer
drawn**, which took the table from 29 rows to 26 and the audit from 94 reconciled labels
to 91 with "not rendered" unmoved at 3 -- the matched-pair check working, not a gate
going blind.

`flow_bar()` gained `scale_col` for it: the bar's in-label floor is measured against
`Complaints` on the month and event-type charts, and this frame has no such column.

**It is TWO views STACKED, and side by side was the fault the owner named as
congested.** `st.columns(2)` gave each about 560px, and neither view was at the size its
own content needs: the world map letterboxed into a strip across the middle of its
panel, and twenty-five country rows crushed into a half-width axis. **They are not a
comparison** -- the map answers WHERE and WHOSE, the bar answers HOW MANY, and a reader
consults them one after the other -- so pairing them bought nothing and cost both. Full
width each, in that reading order. `flow_bar()`'s `top` override went with the change:
it existed only because a horizontal legend wraps in a narrow column.

**The world window is cropped to WHERE EVENTS HAPPEN, and that crop is what makes the
map fill its block.** Plotly fits a lat/lon window into the panel preserving aspect, so
a window wider than the panel letterboxes. The old `(-165, 180)` spans 345 degrees of
longitude against 118 of latitude, nearly 3:1 -- and **two thirds of that longitude was
empty Pacific**, because the tracker's westernmost event is in Mexico and its
easternmost in Japan. The ocean either side of the dateline carried nothing and was paid
for in map height, which is the only dimension a reader judges a country's shape in.
`World` is `((-38, 70), (-128, 148))` now and `geo_height()` derives each window's panel
height from its own aspect, so a window edited in `GEO_WINDOWS` cannot leave a height
tuned for the old one behind it. Measured after: the drawn land box is **1040 x 499 in a
1040 x 548 drawable panel**, against a strip with dead bands above and below it before.
**Do not widen a window to "show more of the world".**

The map says WHERE and WHOSE -- a country filled in `ROOT_COLOURS` tells a reader at a glance that
Mexico is Product's problem and Japan is EventWatch Ops'. The bar beside it is
`flow_bar()`, the event-type chart's own function, so the magnitudes arrive in the
grammar a reader has already learned twice. `country_flow()` is `event_type_flow()`'s
frame with `Country` in place of `Event type`, which is why the bar needed no new code.

**The map is filled by OWNER, not shaded by count, and the first cut was rejected for
shading.** It was a `BLUE_RAMP` choropleth keyed on the number, and the owner's
objection was right on this file's own rule: *colour carries one thing and nothing else
-- who fixes it*, and *nothing is shaded by its own size*. A ramp keyed on the count
spends the only free channel restating a number the label and the bar both already
print, and it makes the map speak a palette that appears nowhere else on the dashboard.
One `go.Choropleth` trace per owner rather than one with a colour axis, because that is
what gives the legend the owner's own name -- the old version's only key was a colour
bar reading 10 to 40, which named nobody. A country with emails and no miss takes
`CAT_SLATE` under `UNKNOWN_OWNER`: "nothing failed here" is a real state and must never
wear an owner hue.

**`country_insight()` is what makes it an instrument rather than an atlas**, and it is
the answer to the question the block was asked for. A region whose misses are
`Source Coverage` or `Keyword Update` never had the story -- a monitoring-network or
language gap, which source expansion moves. A region whose misses are People-rooted did
have the story, and no amount of source coverage touches it. The two call for opposite
spending and a map of volume cannot tell them apart. It reads today: *the story never
arrived in Germany (6 of 9), Mexico (5 of 7), China (4 of 6); we had the story in the
United States (18 of 25), Japan (6 of 7), Taiwan (4 of 6).*

**The table carries every missed event's own title**, in a `What we missed there`
column of bullets -- the device `category_table()` uses for the wordings behind a reason
category, and for the same reason: it turns "Germany 9" from something a reader has to
trust into something they can check. The hover prints the first `TITLES_ON_HOVER` and
says how many more. The titles are the record's own `Event/Bulletin Title`, never a
summary written here.

**Labels are placed where one FITS, biggest first, and what will not fit is REPORTED.**
The owner sent a screenshot of the world view with Austria, Czechia, Croatia, Bosnia,
Serbia and Switzerland printing their counts through one another -- **and that was with
the counts ALONE**, the names having already been dropped at this zoom for the same
reason. Shrinking the font does not fix a collision; it makes an unreadable label
smaller. `country_map()` now projects each anchor into panel fractions, walks the
countries in descending miss order, and keeps a label only where its box clears every
box already placed, so the biggest numbers always survive. 22 of 25 place today;
`render_geography()` prints the three that do not (Serbia, Croatia, Czech Republic) in a
caption beside a pointer to the region zoom.

**Naming the omission is what separates it from the silent `top=N` this file refuses
everywhere else.** The names are on screen, the zoom is one control away, and every one
of them is a full-size row on the bar directly below the map. `LABEL_BOX_W` and
`LABEL_BOX_H` are measured off the rendered panel, not derived.

**An INSET of Europe was built first and reverted, and the reason is worth more than the
code was.** The plan was a second, enlarged Europe map in the corner of the panel the
world window leaves empty -- which is what an atlas does and would have hidden nothing.
The corner is not empty. It was empty in the screenshot taken *before* the longitude was
cropped to where events actually happen; once `World` became `(-128, 148)` the
south-east corner holds India, Thailand and Indonesia, and the inset covered Asia. The
main map was displaced as well. **Measure the corner before putting anything in it**,
and treat a screenshot of the previous layout as evidence about the previous layout
only -- which is the same lesson as the unified-hover probe, in a different costume.

**`GEO_WINDOWS` exists to solve a LABEL problem, not to be a feature.** Screenshotted at
world scale with every missed country named, Austria, Czechia, Croatia, Bosnia and
Switzerland print on top of one another -- five countries as one illegible smear, in the
region carrying the second-largest block of misses. Shrinking the font does not fix a
collision and labelling only the big ones is the silent `top=N` this file refuses. The
rule is cartographic: **names where there is room, numbers where there is not.** At
world scale every missed country carries its count and the names live on the bar beside
it at the same eye level; pick a region and the map fills the panel with that window,
where every name fits.

**It is a lat/lon WINDOW and not plotly's `scope`, which is a correction a screenshot
forced.** `scope="europe"` drew a conic projection whose clip rendered as a dark
triangle with Europe a thumbnail inside it -- and worse, `scope` does not touch the
`scattergeo` label trace at all, so China, India and South Africa went on printing their
names over the empty corners of a map of Europe. The window keeps the natural earth
projection the world view uses, and `country_map()` filters the labels to it rather than
trusting plotly to clip them.

**`COUNTRY_LATLON` is a second map that `validate.py` checks beside `COUNTRY_ISO`**,
because plotly draws a filled country from its ISO code and has no text of its own: the
names ride on a `scattergeo` trace that needs a point to sit on. They are the anchors a
printed atlas puts a country's name on, not true area centroids -- Canada's centroid is
in the empty north. A country with a code and no anchor fills on the map with no label,
which is the same silent half-failure as one that does not draw at all.

**`flow_bar()`'s title and legend were drawn in the SAME margin and overlapped on every
caller, not only the narrow one.** The note that used to sit here said `top` existed
because a horizontal legend wraps in a narrow column -- that was the case it was found
in, not the case it was limited to. The title sat at paper y 0.985 and the legend's foot
at 1.02, so on a tall chart the two occupied one strip and the legend printed straight
through the title; the owner's screenshot of the twenty-six-country bar shows it. They
are stacked now rather than tuned apart: the title is anchored to the **container**, so
it rides at the top of the figure whatever the plot height, the legend keeps its paper
anchor just above the plot, and a 92px margin holds both. **A fix recorded as applying
to one caller is a fix nobody re-checks on the others.**

**Every row prints its own total on the end, because the in-bar labels do not.** The
in-bar floor hides a segment's number once it is under about a twenty-second of the
longest bar, which is right on its own terms -- plotly clips a digit rather than dropping
it, and a clipped `1` reads as a stray mark. The cost stayed invisible until this chart
drew twenty-six countries against a longest bar of 26: **ten rows showed no number
anywhere**, so Austria at 1 and Croatia at 2 were a few pixels apart and unreadable, and
the short rows a reader most wants to check were exactly the ones the chart refused to
label. The outside total is not the in-bar figures again -- on the United States it is
the 26 a reader otherwise gets by adding 10 and 16. The text carries a leading space,
because without it Germany reads "8 2 10" as "810".

**Four more render faults were found by SCREENSHOTTING, not by reasoning:**

1. **A sequential ramp cannot start on the surface colour.** `BLUE_RAMP` opens on
   `--panel` (`#1b1f26`), which is exactly the land colour of a country with no emails --
   so Germany at 10 and China at 6 drew within a couple of points of a country nobody has
   ever complained about. That version is gone with the owner fill above, and the lesson
   stands for the next sequential chart drawn on a dark surface.
2. **`projection_rotation_lon=0`.** Plotly's default put the dateline in the middle, so
   Europe -- ten of the countries on this map -- was squashed against the left edge while
   the United States sat against the right and the Atlantic was cut in half.
3. **`lataxis_range=[-45, 78]`.** The tracker holds no event below Johannesburg or above
   Sweden, and the uncropped projection spent a third of a 520px panel on the Southern
   Ocean and Antarctica.
4. **`showocean` in `#12151a`.** Plotly's default ocean blue sits a few points from
   `--blue`, so the sea read as the darkest bucket of the scale.

**The one cost, stated rather than papered over:** Austria, Czechia and Switzerland are
a few pixels each at world scale, so a reader who wants them has to zoom. That is what
`GEO_WINDOWS` is for, and the bar beside the map lists every country at full size
whatever the map is showing. **Do not add a `top=N` to the bar to shorten it** -- every
country is on it on purpose, which is the same rule the event-type chart carries.

**Region is NOT a second column.** It is a country-to-region map in `taxonomy.py` the day
a region view is wanted, which costs no schema change and cannot drift from the country
beside it.

## Which kinds of event never arrived

**`entry_stage_by_event_type()` splits the two entry-stage gaps BY EVENT TYPE, and it
sits in the country section because it answers the other half of the same question.**
`country_insight()` already says which *regions* never had the story; this says which
*kinds of event*. Both exist for one decision -- a vendor network to widen is not an
algorithm to teach -- and `Source Coverage` against `Keyword Update` is exactly the pair
Product has to separate before spending.

**It is genuinely absent elsewhere, which was checked before it was built.**
`miss_rate_by_event_type()` on the Executive Summary draws `Never reached us` as ONE
segment, which is right for its own question (what are we worst at) and fuses the two
gaps. The miss-bucket chart splits them and carries no event type. The heatmap on
Analysis crosses `Sub-type` with `Root Cause`, not with the event.

**Every event type with ANY entry-stage miss is on it, all fourteen, and the ranking is
why that matters.** Ranked by source gap alone -- the obvious cut, and the one I showed
in chat first -- **seven types drop off the bottom**: Supply Shortage at 4 keyword
misses, Regulatory Change at 3, and five more at 1, every one of them zero source. That
is the silent `top=N` this file refuses, wearing a sort order instead of a cap. It ranks
on `Never reached us` and lists every type that has one.

**The picture is a DUMBBELL, and THREE forms were built before it -- a bar, a scatter
and a heatmap -- each refused for a different reason.** The owner's ask on 06-Dec-2026
was "not a bar chart", then "no, I do not want a heatmap"; what the two rejections
leave is the form that answers this block's own question best, which is worth recording
because the sequence looks like trial and error and each step actually removed one.

**A BAR was wrong before the ask.** The section already carries the country flow, and a
reader arrives from the event-type and month charts; a third ranked bar would be the
same shape saying a third thing, which is the pair this page removed once already.

**A SCATTER was the first candidate and the data refuses it.** Source gap against
keyword gap on two axes is the natural picture of "which of the two do I buy", and these
are small integers: **five event types sit on (0, 1) and two more share (1, 1)**. Seven
of fourteen would have been one smear -- the label collision already recorded against the
world map -- and jittering them apart invents precision the counts do not have.

**A HEATMAP shipped for one commit and its defect is the general one about ramps.** It
survived the collisions, but a ramp is set by its largest cell: **Bankruptcy at 12
flattened every value from 1 to 5 into near-identical darks**, so the colour channel
carried exactly one fact and the other twenty-seven cells were read off their printed
numbers. That is a grid of figures wearing a chart's clothes. **A sequential ramp over
a range with one dominant value encodes the dominance and nothing else** -- and a log or
rank scale to spread them would make 1 and 12 look comparable on the one picture built
to say they are not.

**What the dumbbell does that none of the three did: the GAP is the finding.** The dot
further right names the gap to spend against, and the distance between the two is how
lopsided that choice is -- Supply Shortage's 0-to-4 is a long line and Legal Action's
1-and-1 is a point, which is the whole decision at a glance. A bar pair makes a reader
compare two lengths from a shared origin instead. And each type owns a ROW, so the ties
that killed the scatter are two marks on one line with nothing hidden.

**It introduces no new hue.** The two gap colours are the miss-bucket chart's own
(`Source Coverage` is `BLUE_RAMP[4]`, `Keyword Update` the step below). They are read
from `styles` rather than from `MISS_BUCKETS`, **which is the import-graph rule applied
rather than worked around**: `MISS_BUCKETS` lives in `metrics`, `metrics` imports
`components`, and reaching back for it would close the one loop this package does not
have. `RATE_PARTS` already sits in `components` for the same reason -- a segment colour
is a DRAWING decision.

**The keyword marker is HOLLOW, and a screenshot is what forced it.** Two steps of one
ramp read as two distinct bars on the miss-bucket chart and as **one colour at 10px**:
the legend swatches were barely distinguishable, so marker SIZE was carrying the whole
encoding and a reader meeting the chart cold had nothing to learn it from. An outline is
a shape rather than a hue, so it costs the one-palette rule nothing -- and it nests
exactly on a tie, the small ring sitting inside the large disc with both values legible
at one point. Five rows need that today.

**Every row prints both counts at its right edge** (`12 source · 3 keyword`), which is
`flow_bar()`'s outside total applied to the same problem for the same reason: a 0 and a
1 are about eight percent of this axis apart, so labels beside the dots would collide on
exactly the rows a reader most wants to check. The words name which mark is which, so
the row reads without the legend.

**The axis is padded for those labels and its TICKS are capped at the data.** Left to
plotly the scale printed 14 and 16 under a chart whose largest value is 12, which reads
as room the data could occupy -- a reader judging Bankruptcy against an axis that goes
further than anything ever has.

**`gap_dumbbell()` draws the figure and returns it, which is `heatmap()`'s contract and
not an accident.** Every chart function in `components` renders itself and hands the
figure back for `downloads()` to attach. The first cut returned without drawing, and
**`smoke_app` failed with both pages one chart short** -- which is exactly what those
minimums are for, and the one fault in this block that no amount of reading the diff
would have caught.

**`smoke_app.EXPECTED` moved as TWO matched pairs, in two commits.** Tables 8 to 9 on
the Executive Summary and 20 to 21 on Analysis when the table landed; charts 11 to 12
and 12 to 13 when the picture did. It is ONE renderer on two pages, so a lone increment
would mean the block reached one page only -- for a shared renderer that is a bug, not a
design. The audit's reconciled counts and its "not rendered" of 3 are unmoved by the
chart, which is correct: a dumbbell draws no `excel-table`, so there is nothing new to
reconcile.

**The filters name the things the pages name, and nothing else.** `Severity`,
`Short Term Fix Status` and `RCA Requested` filtered on fields no page shows any more --
a control that narrows a population by something invisible leaves a reader unable to
explain their own numbers. `Routed To` is derived from `Root Cause` on every row, so it
was one filter twice under two names. `Standard Automation Focus` is how the Dynamic
Source Discovery page selects itself, not a cut a reader makes. And the raw `Reason`
dropdown offered forty wordings for seven real things, so nobody could use it.

**A filter's options come from the WHOLE frame, never from the frame the filters above
it have already narrowed.** Reading them off the running `out` made the lists cascade,
and a cascading list throws away a selection the reader has already made: choose
`Event type = Factory Fire`, then choose a Customer with no fire, and Factory Fire is no
longer among the options, so Streamlit drops it from the widget without a word. The chip
vanishes, the narrowing stops applying, and the click reads as "nothing happened" -- which
is the whole of the "filters and tabs were not working with a click, I had to constantly
refresh the tab" symptom. It was not subtle: choosing one account took the Event type list
from **26 options to 1**, so 25 of 26 possible prior picks would have been discarded.

The cost of a stable list is real and is accepted: a reader can now choose a combination
that matches nothing. `filter_note()` already prints the surviving count at the top of
every page, so an empty page reads as a filter choice rather than a broken dashboard --
which is exactly the job that line was written for. **Do not re-cascade the options to
avoid empty results.**

The expander's `(N active)` label is counted off session state before the widgets render,
and that is only accurate because the options are stable. While they cascaded, a selection
could be dropped during the render while session state still held it, so the label read
"1 active" over a filter that was no longer filtering anything.

**The sidebar is THREE column filters now, on the owner's call of 05-Nov-2026:
`Customer`, `Event type`, `What went wrong`.** Seven was still past the point where a
reader scans a column, and the page list sat below them. The test applied to each one
was **does filtering on it leave the page readable**, and three failed it outright --
the three a reader would most expect to find:

* **`Confirmed miss` went, and that reverses the decision recorded below.** It was added
  because the field every headline number keys on had no filter at all. In use it breaks
  the headline: filter it to Yes and the eight cards read 91 emails = 91 complaints = 91
  misses + 0, both nested rings collapse to single slices, and the funnel the whole page
  is built on stops reconciling. The cut it was wanted for lives on the country block's
  own measure control, where it narrows one block instead of the book.
* **`Complaint or inquiry`** is the same fault, smaller: the cards already print this
  split, so filtering on it zeroes one side of every equation on the page.
* **`Who fixes it`** is three values, and the root-cause tier is already split by owner.
  Filtering to Product leaves one card where there were two.

`What they wrote about` went for a different reason: seven categories that exactly one
block reads (Nature of complaints, on Analysis). Not a cut worth a permanent control.
**`Country` is deliberately not here either** -- it is the one cut worth a control of its
own, beside the map it narrows.

What replaced them: the two **derived** vocabularies the pages are written in --
`What they wrote about` (the reason category) and `What went wrong` (the plain
sub-type) -- plus **`Confirmed miss`**, the field every headline number on the dashboard
keys on and which had no filter at all. `FILTERS` is `(label, kind, column)` and
`filter_values()` returns the options and the series to match against together, so a
derived filter cannot offer a label it then fails to match.

**The column filters and the search box sit in a collapsed `st.sidebar.expander`**,
labelled with how many are active so a narrowed view cannot hide behind a shut control.
They were always open, which made the sidebar taller than any screen -- the page list
scrolled out of sight below them and reaching a tab meant scrolling past ten dropdowns
nobody was using. The **date range stays outside it**, because it is the one control
touched on every visit, and Streamlit's own sidebar collapse (the arrow at its top) is
what widens the page for reading a table.

**A complaint is not automatically a miss**, and that gap is the first thing a reader
asks about: 18 of the 97 complaints are ones where the event *was* reported and the
failure, if any, was something else -- wrong classification, published twice, not
visible, the supplier left off the WarRoom, late. The KPI
row states it (`Complaints, not a miss  18 of 97`) and a table below breaks it down,
rather than leaving a reader to subtract. All 78 confirmed misses are now complaints and
no inquiry is one, which `validate.py`'s `issue_type` keeps true.

`% of these` rather than `% of emails`: the column is a share of whatever frame the table
was built from -- all 115 in one place, the 17 non-miss complaints in the other -- and
"% of emails" reads as a share of the whole tracker in both.

**Vocabulary: a row is a "customer email", not a "record".** `filter_note()` and the
count tables say so, and every KPI card prints the base inside the number (`78 of 116`,
not a bare `68%`), because a bare percentage beside a bare count is what made two
different denominators on one screen unreadable. `Inquiry` is the value in `Issue Type`,
so the app says "inquiries" -- not "questions", which invents a second word for one value.

**`add_section()` writes raw HTML, so backticks in its text render as literal backticks.**
Write the prose without them.

**And write tracker prose without question marks.** `validate.py`'s `mojibake` rule
**fails** on `[A-Za-z0-9]\?[ ,"]` -- a `?` at the end of a word, which is what a decayed
accent leaves behind (`caf?` plus a space). A real question mark ending a sentence is the
same shape, so the NVR row's two quoted customer asks failed the gate
(`'reated for the Kinston facility? NVR receiv'`). The rule's own docstring claims "a
genuine question mark attaches to the word before it, so neither shape is ordinary
punctuation", and **that claim is false** -- it held only because no prose in the tracker
had carried a question until then.

**The prose was rewritten, not the rule.** `caf? ` and `facility? ` cannot be told apart
by regex, so narrowing the pattern would weaken a failure-level corruption detector to
admit one row, which is the same move as skipping a test to get green. Phrase a customer's
question as a statement -- "ASK 1, why no WarRoom was created for the Kinston facility" --
and nothing is lost. If quoted questions ever need to survive verbatim, that is a
deliberate change to the rule with a `selftest.py` case proving the real shapes still
fire, not a quiet loosening.

The All customer emails table serves two readers without a second page. Someone reading
the tracker wants a grid they can scan; someone exporting a slice wants every field.
A `Show all fields` checkbox switches between the eighteen reading columns
(`TRACKER_COLUMNS`) and everything except `Month_Sort`, which is an internal sort key no
reader needs. `styled_table(variant="wide grid")` lets the table size to its content and scroll sideways
rather than be squeezed to `width:100%`, which is what turned every multi-word cell into
two and three lines, and `wrap=WRAP_COLUMNS` lets the free-text columns wrap inside a
bounded 320-600px width while every other column stays on one line.

`grid` is the restyle on top of `wide`, and it is **this page only** -- every other tab
keeps the bordered Excel look. A full box grid, centred text and zebra fills read
as a spreadsheet export rather than a table meant to be read, and they read worst exactly
here: rows are of very unequal height (a seven-line `Comments` cell beside a one-line
neighbour), so the vertical rules draw ragged columns and the alternating fills emphasise
the raggedness. Hairline row separators and a hover band carry the row instead, cells
align **top** so a short value sits beside the first line of a long one rather than
floating in the middle of it, and **the first column is sticky** so the month stays on
screen through twenty-six columns of sideways scroll. `styles=GRID_STYLES` gives dates
tabular figures so they line up down the column and the Jira key a monospace face.
A `td:empty:after` em-dash placeholder was tried and removed: it renders as tofu wherever
the monospace fallback lacks U+2014, which was the column it was meant to mark, and a
blank cell in a borderless grid already reads as absence.

**A wrapped cell is capped at five lines and scrolls in place.** Nothing is cut -- the
whole value is still there -- but one 350-character `Comments` no longer sets the height
of a row whose every other cell is one line: the tallest row went 160px to 123px against
a 62px median, and only 26 of 345 wrapped cells overflow at all, so the intervention is
surgical. The scroll is left to **chain** (no `overscroll-behavior:contain`), so reaching
the bottom of a cell carries on scrolling the page instead of trapping the wheel.

Two things about the affordance, both found by measuring rather than assuming. Setting
`scrollbar-width` makes Chromium use the standard scrollbar and **ignore every
`::-webkit-scrollbar` rule**, so the styled bar never painted; and even without it this
Chromium paints overlay scrollbars that take no layout width (`offsetWidth - clientWidth`
is 0) and do not render in a screenshot. A scrollbar is therefore not a cue that can be
relied on here. The cue is the **scroll-shadow** technique instead: two cover layers in
the cell's own background colour attached `local` so they scroll away with the text, and
two shadow layers attached `scroll` so they stay pinned to the edges -- the shadow shows
only while there is more text past that edge, and it always paints because it is a
background, not a widget. The cover colour is `--cell-bg`, redefined on the hover row so
the covers do not mismatch the surface under them. Those columns were
briefly truncated with an ellipsis instead, on the reasoning that the full text sat one
click away in the record card. It does, but **68 of 114 `Comments` run past 110
characters**, so nearly every row showed a sentence that stopped mid-thought and the
column a reader most wants to read was the one least readable. Wrapping costs row height;
that is the honest price of showing the whole value. A record picker below the grid still
opens any one record as a `variant="record"` card.

**The grid's own download sits under the grid**, which is what every other table on this
page already did. Its button used to live in an `Export` section at the foot, a hundred
lines and five sections below the table it belonged to, past the record picker -- so a
reader looking at the records could not find it and reported the first table as not
downloadable. **A control for a table belongs beside that table**; a section called
Export is where a reader looks for something else, and distance from the thing is what
made a working button invisible. It calls `downloads(view, ...)`, the frame the grid is
built from, so the sidebar filters, the date range and the `Show all fields` checkbox
all apply to the file.

**`Download visible columns` went with it, because it produced the same bytes.** It
exported the same `view` under a second filename, and two buttons for one download is
something a reader has to reconcile. The surviving `Export` button is the one that is
genuinely different: every field whatever the checkbox is set to, including the
`Month_Sort` key the grid never shows. **The filename is unchanged**
(`customer_tracker_visible.csv`), so a saved file or a script that reads one does not
break on the move.

**Both downloads on this page rename through `DISPLAY_NAMES`, so the CSV header is what
the screen said**, on the owner's instruction of 30-Nov-2026. It shipped the other way
for one commit -- the grid printed `Confirmed miss` and the file said `Missed_Flag` --
on the reading that a download should carry the tracker's own column names. **The reader
downloading a table is downloading the thing in front of them**, and a header they have
to translate back is the same fault as a label that needs a hover. One column is
affected, and the record card already named it `Confirmed miss`, so the page now says it
three times the same way instead of twice. Filtering
stays in the sidebar on purpose, so what this page shows is always the same population as
every other tab.

The entry form at the foot of **All customer emails** (`dashboard/staging.py`) writes
into `st.session_state`, and
`apply_staged()` appends those rows to the frame **before** `sidebar_filters()`. Every
page derives from that one frame, so an entry added there is counted immediately on all
seven -- Executive Summary's total goes 103 to 104, Top customer complaints's Ford tally 37 to 38.
The form's pickers are built from the tracker's own distinct values, so a staged row can
only carry terms the Definitions sheet already defines, and `derive_row()` fills Month,
Reporting Month, Month_Sort, Number of Customers and Routed To -- a staged row pasted
into the tracker passes `validate.py` unedited. Staging is **per browser session and not
persisted**: Streamlit Cloud's filesystem is ephemeral and `app.py` makes no network
calls, so the entry lives until the tab is closed. The "Download tracker CSV including
staged entries" button is the path to making it permanent. Durable in-app writes would
need a GitHub token or a database, and neither exists here.

`smoke_app.py` covers what `validate.py` cannot: the app itself. It starts Streamlit
against the local CSV, clicks every page, and fails on Streamlit exceptions, in-app
error text, or a page rendering fewer charts/tables than it should.

**It settles, then polls -- and both halves are load-bearing.** It used to sleep a fixed
1800ms after each click and count whatever existed. At 119 rows that window stopped being
enough for the heaviest page: Root cause reported 11 tables of 12 on every run,
reproducibly, while a 9-second wait showed all twelve present. A gate that fails because
the data grew is a gate that gets ignored, so the count is now polled to a 12s deadline
and returns the moment the page owes nothing -- the whole run still takes about 16s.
**Removing the settle wait in favour of polling alone was worse and shipped for one run:**
Streamlit swaps the page body a beat after the click, so an immediate poll reads the
*previous* page's DOM and exits satisfied. Every page then passed against its
predecessor's counts -- Monthly trend printed the Executive Summary's 10 charts and 7
tables -- which is a green gate measuring the wrong page. Settle first, then poll. Run against the
commit before the `chart()` argument fix it flags 8 pages with "required fields are
missing" and zero charts — the bug that previously only a screenshot caught. Prefer
it over screenshots; it costs a fraction of the tokens.

**Charts pass `width="stretch"`, never `use_container_width`.** Streamlit removed that
argument after 2025-12-31, and Streamlit Cloud resolves whatever `requirements.txt`
allows, so a loose pin gets the newest release and every one of the twelve
`st.plotly_chart` calls raises on it -- the deployed app stops loading while the local
one, on an older wheel, is fine. `requirements.txt` therefore pins `streamlit>=1.63`,
which is the floor that has `width`. `smoke_app.py` catches this, but only if it runs
against the same Streamlit version Cloud resolves; a local run on a pinned-back
environment will not see it.

## Python's job vs. the model's job

Deterministic work belongs in a script; it is cheaper, repeatable, and reviewable.

| Do in Python | Needs a model |
| --- | --- |
| Fetch and condense Jira; diff keys against the tracker | Deciding which customer a prose ticket body is about — Micron, Honeywell, GM and Liberty Blume were each named only in body text, never in a field |
| Every integrity check in `validate.py` | Matching a ticket to a row when the strings differ ("Dana Holding Corporation" vs "Dana Incorporated"; "Event title change request" → the Isselguss naming clarification) |
| Structural workbook audits (table refs, chart ranges, `cm=` markers) | Judging whether two rows are one complaint from two customers or two independent misses |
| Mechanical, idempotent edits (append rows, extend a chart range) | Classifying a new row's Root Cause / Reason / Severity / Automation Focus |

On that last row: the workbook computes those fields by formula, but ~20 of the
original 80 rows disagree with a literal recomputation of their own formula. The
humans override it. Treat the formula as a draft, not the rule, and match the
thematic precedent of comparable rows instead.

## Token traps specific to this repo

- **Jira through a conversational tool costs ~2600 chars/ticket where ~110 are
  useful** — self links, four avatar URLs per user, statusCategory objects. One
  `getVisibleJiraProjects` call returned 316KB and blew the context window. Prefer
  `scripts/jira_sync.py`. If you must use the MCP tools, pass `fields`, use one paged
  JQL search rather than per-issue calls, and never list all projects.
- **Read the module, not the application.** `app.py` is 61 lines and holds no logic;
  the code is under `dashboard/`, largest first: `metrics.py` ~1000, `sections.py` and
  `components.py` ~550 each, `taxonomy.py` ~470. Grep for the symbol, then read that
  one file. This line used to claim `app.py` was ~480 lines when it was 3,389 -- a
  seven-fold understatement in the one note written to stop a reader loading it whole.
- **Screenshots cost real tokens.** Run `scripts/smoke_app.py` first — it catches
  exceptions and empty charts from the DOM for ~1K tokens, where screenshotting all
  14 pages costs ~25K. Reserve screenshots for judging *appearance* (layout, colour,
  spacing) on pages you actually changed.

## Editing the workbook: do not use openpyxl load/save

`openpyxl.load_workbook(...)` then `.save()` on this file **silently destroys** the
Dashboard's dynamic arrays: it drops `xl/metadata.xml` and the `cm=` attributes that
make the `LET`/`UNIQUE`/`FILTER`/`SORTBY`/`TAKE` formulas in `Dashboard!A64`, `B64`,
`C64` and `I64` spill, and it strips chart style sidecars. It also converts shared
strings to inline strings, so you cannot swap one sheet's XML back in isolation.

Edit the zip members directly instead — unzip, patch `xl/worksheets/sheetN.xml` or
`xl/charts/chartN.xml` as text, rezip — then run `scripts/validate.py`. Sheet order:
`sheet1` Data, `sheet2` Dashboard, `sheet3` Definitions, `sheet4` Management Readout.

If a resave already happened, restore the four `cm="1"` attributes and
`xl/metadata.xml` from git history and re-register the part in `[Content_Types].xml`.

## Dashboard structure worth knowing

- Source tables sit under row 46. **The four bands share rows**: row 53 carries April's
  month serial in column A, the Root Cause Total in E, a Fix Status value in I and a
  Severity value in M. Inserting a row to grow one block therefore rewrites cells
  belonging to the others — an attempt at automating that replaced May's month serial
  with a duplicate of April's. Grow a block by writing its own two columns, never by
  cloning a row.
- The monthly trend block is pre-extended to all twelve months of 2026 (rows 50-61,
  Total at 62), so October, November and December land in rows that already exist and
  `chart1` already covers. Nothing needs doing when the month rolls over.
- Fixed enumerations (Root Cause, Fix Status, Severity, Automation Focus) are still
  hand-listed and still go stale when a new value appears; `validate.py`'s
  `enum_coverage` reports it and the row is added by hand. A new value costs **two**
  hand-edits, not one: the Dashboard's enum block (`enum_coverage`) and a row on the
  Definitions sheet (`enum_definitions`). Definitions rows append at the bottom, out
  of section order -- rows 138-150 already do -- so nothing shifts; extend
  `DefinitionsTable`'s `ref` and the sheet `dimension` to the new last row.
- Top Customers (`A64`) and Event Type workload (`I64`) are dynamic arrays; they
  resize themselves and need no maintenance.
- Charts bind to those source tables by fixed range (`chart1` monthly trend,
  `chart2` fix status, …), so extending a table means extending the chart's `<f>`
  range and its cached points too. Charts are not row-anchored in `drawing1.xml`, so
  shifting source rows does not move them on screen.
- Shifting rows also means rewriting A1-style references **inside** formulas
  (`ANCHORARRAY(A64)`, `SUM(F64:F72)`) and the `ref=` on each `<f t="array">`, plus
  `mergeCell`, `conditionalFormatting sqref` and the frozen `pane`. Renumbering only
  the `<c r="...">` attributes leaves the sheet loading but computing nonsense.

## Conventions

- **`Country` is the 27th column, added 02-Nov-2026 on the owner's call, and it is
  EMPTY until the backfill is approved.** It holds **where the event happened** -- never
  the supplier's headquarters and never the customer's -- so the miss book can be read
  by geography. The question it exists to answer is which regions we miss most, and
  whether a regional pattern is a language or source-network gap rather than a volume
  effect.

  **It is a stored column rather than a derived one, which is the opposite of the call
  made for the reason category**, and the difference is the test: a reason category is a
  *reading* of what the customer wrote, so the app can compute it; a country is a **fact
  about the event** that the tracker does not otherwise hold. Parsing it out of
  `Event/Bulletin Title` and `Comments` was the alternative and it was refused -- the
  titles name a place on some rows and the supplier's name on others, and a map built on
  a regex would point Product at the wrong region with nothing on screen to say so.
  **A wrong map is worse than no map.**

  **Region is NOT a second column.** It is a map from country to region in `taxonomy.py`
  the day a region view is wanted, which costs no schema change and cannot drift from
  the country beside it.

  Adding it cost what this file already quotes for a 27th column: a CSV column, a column
  on the Data sheet with its own style on all 130 rows, `ComplaintTracker`'s ref and the
  sheet `dimension` from `Z` to `AA`, a 27th `tableColumn`, and a Definitions row. The
  three row scripts needed **no** change -- they read the sheet's own header for column
  order, which is exactly why they are written that way. The Definitions row is section
  **`Field definition`**, which is what keeps `enum_definitions` out of it: a value
  taxonomy would demand a Definitions row per country, and this is free text.
- **EAO-2, EAO-3 and EAO-30 are not missing, and the daily gap check will flag them
  forever unless somebody reads this.** All three are MOVED keys that now resolve to a
  `TS-` issue: EAO-30 is `TS-22695`, the Red Cross / Uber Freight portal-visibility row
  already in the tracker under that key and naming EAO-30 in its own `Comments`; EAO-2
  and EAO-3 are `TS-22656` and `TS-22657`, two tickets literally titled **Test** and
  **Test2**, created four minutes apart in June by somebody trying the project out. They
  carry no customer and no event and must never become rows. **A gap in the EAO numbering
  is not evidence of a missing record** -- query the key before staging anything, because
  Jira resolves a moved key silently and returns the issue under its new name.
- Multi-customer rows use a slash: `Ford/GM`, `Penske/Ford`, `Eaton/Ford`, with `Number of
  Customers` set. One incident reported by two customers is **one row**, not two.
  A merged incident may also carry slash-separated Jira keys (`EAO-35/EAO-36`).
- **The app counts customers one way throughout: split on the slash.**
  `customer_exposure()` does it for the Executive Summary and Top customer complaints, and
  `customer_names()` / `names_match()` do it for the sidebar filter and the Root cause
  selector. It was not always so: the sidebar matched the whole cell, so filtering to
  Ford returned 37 records where the Executive Summary counted 42 -- the five
  `Ford/GM`, `Eaton/Ford` and `Penske/Ford` rows silently vanished, all of them
  complaints, which is why the complaint count moved but the inquiry count did not. The
  dropdown also listed those three combined strings as if they were companies, and left
  Penske unselectable because its only record is the `Penske/Ford` row. Selecting two
  accounts that share a row returns it once, not twice.
- **The workbook still counts customers the other way, and that is the remaining
  divergence.** Excel's `COUNTIFS` matches the whole string, so `Eaton/Ford` is its own
  category there and Ford reads 37. Top customer complaints shows the exact-match table too, labelled,
  so the two reconcile. Making Excel agree means rewriting `Dashboard!A64`, `B64` and the
  `B74` "Other customers" formula to be token-aware -- not done.
- `Jira Key` links to the `EAO` project (EventWatch_AI_Ops); older strays live in
  DATA/TS/BI/TENAR. **A record with no key is not necessarily pre-EAO**: the Eberhard AG
  / Infineon miss of 14-Aug-2026 has none because it was raised at a weekly sync and
  answered by Product Management with no ticket ever opened. `jira_sync.py` will never
  see it, so the daily Routine cannot find it; a row like that is added by hand with
  `append_row.py`, since it appends out of date order.
- **A key can arrive weeks after the row, and the answer is `update_row.py`, never a
  second row.** The ADM / General Mills miss of 16-Sep-2026 was the other no-key example
  here until **EAO-51** was opened for it on 08-Oct, three weeks after the CSM raised it
  by email. One incident is one row: the key went onto the existing row and the sentence
  claiming no ticket existed was corrected on it. The daily Routine diffs keys against
  the tracker, so a ticket opened late for an incident already recorded **looks exactly
  like a new one** -- before appending anything, check whether the tracker already holds
  that incident under a blank key.
- **Re-sort a back-dated append with `sort_tracker.py --all`, never with the month's own
  name.** `sort_tracker.py` sorts the chosen records **among the positions they already
  occupy**, which is what makes naming two months safe -- and is exactly what breaks
  here: the appended row's position is the end of the file, so `sort_tracker.py Aug`
  sorted the eighteen August records across positions 83-99 **and 119**, and put
  31-Aug at 119, after every September and October row. `validate.py`'s `row_order`
  caught it (`row 119: 2026-10-01 followed by 2026-08-31`) and `--all` fixed it in one
  run. Naming the month is right only when that month is the last one in the file,
  which is why the General Mills row never showed this.
- **NEVER invent an `Event type`. The twenty-four in the tracker are the portal's own
  selection list**, and customers and the ELT already read those names. `Event type` is
  not a taxonomy derived here, unlike `Sub-type` and the plain labels: it mirrors a
  fixed dropdown, so a value added to the tracker is a word nobody outside this file
  recognises and a category no portal selection can ever produce again.
  **`Power Outage` covers every grid and utility cut -- power, water, internet** -- and
  that is why its definition reads "grid and utility failures" rather than naming
  electricity.

  This is written as a rule because it was broken. A municipal water disruption at
  General Mills' Carlisle mill (EAO-52) was filed under a newly invented
  `Utility Disruption`, and `Power Outage` was then *narrowed to electricity* to make
  room for it -- which inverted the one row that already said where water cuts go. The
  owner's correction: water and internet cuts are notified under `Power Outage`, there is
  no `Utility Disruption`, and the portal offers no such option. The row was moved back,
  the invented Definitions row removed, and `Power Outage` restored and widened to name
  water and internet outright so the next reader cannot repeat it.

  The reasoning that produced it is the trap: no existing value looked like an exact fit,
  so a new one felt tidier than a slightly loose one. **A slightly loose fit inside a
  vocabulary everyone shares beats an exact fit nobody else uses.** When no `Event type`
  seems right, ask -- do not add one.

  **`Price Fluctuation` is the case where asking got a yes**, and it is the shape the
  rule is actually for. A META inquiry of 09-Oct-2026 (Rick Freeman, Expert Services)
  carried an NVIDIA Shield TV Pro price increase that the *portal itself* had classified
  `Price Fluctuation` -- so the evidence was not "no existing value fits", it was the
  bulletin's own category. It was put to the owner, confirmed as a real portal selection,
  and added as the twenty-fifth value. The distinction from `Utility Disruption` is the
  whole rule: there the portal offered no such option, here it does. **The test is
  whether the portal has it, never whether the tracker has it** -- the tracker only ever
  shows the values that have happened to come up.
- Removing a Definitions row is `add_definition.py` in reverse and has no script: drop
  the `<row>` from sheet3, then shrink **both** `DefinitionsTable`'s `ref` and the sheet
  `dimension`, or the workbook opens with the table claiming a row that is not there.
  A row appended at the bottom is the easy case, since nothing below it needs
  renumbering. Patch the Power Outage text **before** deleting, not after: its note
  named the invented type, so a "nothing mentions it any more" assertion fires on the
  surviving row and refuses the write -- which is the assertion doing its job.
  `export_definitions.py` after, then `validate.py`.
- `Short Term Fix Status` is `Fixed` / `RCA Shared` / `Clarification Provided`, plus
  `Pending` for tickets still open in Jira. Adding a new value means adding it to the
  Dashboard's Fix Status table too.

  **`Pending` is about whether an answer has gone back, not about whether a ticket
  exists.** This was written here one commit earlier as "`Pending` requires a Jira key",
  generalised from a single row, and **the next record disproved it**: Suntory Spirits of
  09-Oct-2026 is email-only, has no ticket, is genuinely under investigation and is
  `Pending` on the owner's instruction. The corrected rule:

  * **Do not leave a row `Pending` once the customer-facing answer has gone back.** The
    NVR row of 09-Oct-2026 was `Pending` while a clarification had already been sent on
    its first ask and only an internal source check remained. It is
    `Clarification Provided`, and the loose end is named in `Comments`, where a human
    reads it.
  * **A `Pending` row with no key still needs a human to carry it.** The daily re-check
    finds its work by scanning `Pending` rows and pulling each one's ticket, so a blank
    key means nothing automatic will ever move it. Say so in the row's own `Comments`
    rather than relying on somebody noticing.
- The app has **no live Jira or Outlook lookup**. Both pages were removed: the tracker's
  earlier months predate the EAO project, so a per-row lookup was empty for most records
  and the credential-gated "not configured" placeholder was all most viewers ever saw.
  Jira reconciliation lives in `scripts/jira_sync.py` and in the Atlassian MCP connector,
  which works for a model in-session and does nothing for the deployed app. Do not
  reintroduce `requests` or a network call into `app.py`.
- `Routed To` says which team a record is directed to, derived from `Root Cause`:
  People/Process go to `EventWatch Ops - Nitin Rindhe`, Product goes to
  `Product & Platform`. EventWatch Ops still owns the customer-facing RCA on
  Product-routed records — routing is who investigates, not who replies. It is a
  derived default; a human override is expected and nothing recomputes it.
- `RCA Details` holds the root cause summary from the linked ticket. Most RCAs went out
  as PDF attachments whose text is not in Jira, so those entries say so rather than
  paraphrasing a document nobody can read back. Do not invent RCA narrative.
- `definitions.json` is generated from the workbook's
  Definitions sheet by `scripts/export_definitions.py` and **pruned to terms in use**
  (a field definition survives if the tracker has that column, a taxonomy value if some
  record carries it, an operational term if it appears in the tracker's own text). Edit
  the sheet, re-run the script; never edit the JSON. `validate.py`'s
  `definitions_export` rebuilds it in memory and fails if what is committed is stale.
  It is a committed file rather than a runtime read of the workbook because the
  CSV-only deploy path has no workbook, and a JSON that ships with the app cannot fail
  to load. It replaced a hardcoded dict that had drifted badly -- no Event type or
  Sub-type section at all, and a `Confidence` term the tracker never had.

**Baseline on 03-Dec-2026, after EAO-78:**

```
155 emails     = 125 complaints + 30 inquiries
125 complaints = 103 confirmed misses + 22 process issues
103 misses     =  62 Product + 41 Analyst + 0 Process
```

**December is the first month to draw a panel, so `audit_pages.py`'s month dialogs went
10 to 12 over two weeks and neither step is a gate moving.** That count is the number of
months the tracker holds records for; it rises the first time a month gains a row and
nothing else makes it move. Read it the way the `Under investigation` table is read --
a property of the data on the day, not of the page.

**EAO-79 and EAO-80 were staged on 06-Dec-2026, and EAO-81 was held.** All three arrived
with an RCA already attached to the ticket and **not one of those documents is readable
from here** -- the 403 this file already records. So two rows went in carrying their
best-evidenced classification and the open question in their own `Comments`, and the
third waited on the owner.

* **EAO-79** (Western Digital, cargo warehouse congestion at Bangkok Suvarnabhumi, BFS
  facility) is `Process` / `Process Clarification`, **Inquiry**, `Missed_Flag` **No**,
  `Port Disruption`. The customer asked what exists rather than asserting a failure,
  which is the inquiry test, and Customer Support found no alert and no WarRoom. **The
  `Event type` follows the Kandla Port row** -- cargo congestion at a port of entry,
  which an air cargo terminal is; the three `Transport Disruption` rows are all the FAA
  ground stop, an air-traffic event rather than a freight terminal.
* **EAO-80** (Ford, acrylonitrile plant shutdowns and reduced production in China) is
  `Product` / `Keyword Update`, **Complaint**, `Missed_Flag` **Yes**, `Supply Shortage`
  -- the same `Event type` the TSMC capacity, Murata discontinuation and gallium export
  rows carry. Jilin Petrochemical is linked to Ford through PETROCHINA JILIN PE under an
  active Tier 1, which is what makes a notification arguably owed, against no confirmed
  production impact and a *scheduled* shutdown.

**The staging default was used outside its documented scope on EAO-80, and that is
named rather than hidden.** It is written for bankruptcy, insolvency and utility misses;
this is a chemical-plant maintenance event carried by **ChemAnalyst, a niche trade
publication** rather than a mainstream outlet, which makes a source gap materially more
plausible here than on a row like EAO-77. The carrying-outlet question still decides it.

**`validate.py` now warns on EAO-79 and that warning is the rule working.** Its
`Sub-type` is `Process Clarification`, so the row is not entry-stage and
`model_classification` asks what the model called the feed first -- and nobody has
written it down, because the answer is in the attachment. **Blank is the honest value
and the warning is a worklist entry**, which is exactly what that rule was built to be.
EAO-80 is not asked: `Keyword Update` is entry-stage and its blank is correct by
construction.

**EAO-81 (Caterpillar, thirteen Colombia security incidents) is held, and it is the one
row that is already settled in readable text.** Nitin answered on 04-Dec in full: the
incidents did not meet the EventWatch notification threshold, which publishes on
actionable supply chain risk, and the one that did -- the attack on power infrastructure
blacking out five departments -- got a WarRoom on 25-Nov. That is the HPE SEC shape and
it reads as `Process` / `Process Clarification`, **Inquiry**, `Missed_Flag` No. Two
things stop it going in without a ruling:

* **`Colombia` is in neither `COUNTRY_ISO` nor `COUNTRY_LATLON`**, so `validate.py`'s
  `country_iso` rule fails outright on the row. **Appending it is a code change riding
  on a data append**, which is not what a staged row normally is.
* **The `Event type` has no good fit.** Explosive and drone attacks on toll stations, a
  police command and an army battalion are neither `Protest/Riot` nor comfortably
  `Geopolitical`, and this file's rule is that the portal decides, never the tracker.

**One ticket, one row, thirteen incidents** -- unlike EAO-39 and EAO-54, where each event
needed its own assessment, this is one email asking one question that got one answer.

**Baseline on 06-Dec-2026:**

```
157 emails     = 126 complaints + 31 inquiries
126 complaints = 104 confirmed misses + 22 process issues
104 misses     =  63 Product + 41 Analyst + 0 Process
```

**EAO-77 is the worked example of an RCA ruling OUT both capture buckets at once**, and
the owner settled it on 07-Dec-2026. It was staged `Product` / `Keyword Update` under the
usual default, with the carrying-outlet question named as open. The RCA answers something
else entirely: *"The EventWatch feed harvesting algorithms successfully captured the
relevant news articles. However, the event was not published within the expected
reporting timeframe."* A technical issue in a recent release raised the volume of feeds
entering the reporting workflow, and the backlog delayed publication.

**Captured rules out BOTH entry-stage buckets, not just the staged one** -- `Source
Coverage` and `Keyword Update` each mean the articles never arrived. So the usual
carrying-outlet question had no answer to give, the way it had none on EAO-57. **Ask
whether the story was captured before asking which capture bucket applies.**

**It is `Platform Bug`, not `Alerting Gap`, and the owner's own words are what decided
it**: *"one of the service went down because of which the flow increased and the analyst
had no bandwidth to process the event. So, this is a product issue."* `Alerting Gap`
means captured and **never reached the analyst queue**; here the item DID reach the
queue and a person had no capacity to work it. That is the EAO-73 shape -- a confirmed
platform defect that delayed delivery -- so the row carries the defect.

**My own recommendation was `Alerting Gap` and it was wrong**, on a reading of the RCA's
phrase "events awaiting review and publication" as a surfacing failure. The owner's
sentence says the opposite in plain words. **A sub-type whose one-line meaning would be
false on the row is the wrong sub-type**, however well the category name fits.

`Improvement VS Bug` moves to **Bug** on the 27-Oct test: the RCA names the defect and
what was changed -- a release issue, resolved by Engineering, with release-checklist
validation added. `Reason` moves to `Delayed Event`, which folds to `Reported late`,
because the bulletin went out late rather than not at all; `Missed_Flag` stays **Yes**
under the delivery test. Focus follows the cause to `Notification Visibility Monitoring`.

**Moving a row off an entry-stage sub-type makes it owe a model call**, and that is the
rule working rather than a new gap. `model_classification` named one row before this and
names two after: `Platform Bug` is not entry-stage, so EAO-77 is now asked what the model
decided first, and its RCA does not say. The blank is honest and the warning is a
worklist entry. **Expect that warning to move every time a row leaves `Source Coverage`
or `Keyword Update`.**

**EAO-78's RCA CONFIRMS a filing rather than overturning one, and that is worth as much
as a reversal.** The row was appended `Product` / `Source Coverage` on engineering's
one-line answer, and the second-vendor comment of 03-Dec then reopened it here: a vendor
claiming to have captured the news reads as ingestion rather than coverage, so the row
carried the capture question as open again. **The RCA closes it from both directions
instead**: *"the relevant news articles were not captured by the EventWatch feed
harvesting algorithms"*, and the newly onboarded vendor's own feeds *"were not received
by the EventWatch system"*.

**"Feeds not received" IS the `Source Coverage` evidence standard, not an argument
against it** -- the Bombardier / STELIA thread reads *"the feed associated with that URL
has not been received by our application"* and that row is a source miss. Nothing
arrived by either route, which is what the sub-type means. **Do not read "another vendor
had it" as ingestion when the same sentence says their feeds did not reach us.**

Nothing moved: `Sub-type`, `Root Cause`, `Missed_Flag`, `Issue Type`, focus and
`Improvement VS Bug` are all unchanged. The last one stays `Improvement` on the 27-Oct
test -- PM is still investigating the discrepancy, so there is no named defect and no
shipped change. `Model Classification` stays blank and is correct by construction, since
`Source Coverage` is entry-stage.

**Two open actions are named on the row and neither is a threat to the classification**:
the original vendor has not confirmed adding the three Turkish outlets, and PM is working
with the new vendor on why its captured feeds did not arrive. `Automation Opportunity`
gained the second as feed-receipt verification, per the Bombardier rule that the remedy
follows the cause. The row went to `RCA Shared` on 07-Dec-2026 with the other three, per
the owner's standing rule below: the RCA is shared, so the record is complete, and the two
vendor actions stay named in `Comments` for whoever carries them.

## The container is Python 3.13, and `python3` is not it

**A rebuild on 06-Dec-2026 left `python3` resolving to 3.11.18 while every dependency
sat under `/usr/local/bin/python3.13`**, so all four gates died with
`ModuleNotFoundError: No module named 'pandas'` on a tracker that was perfectly fine.
`pip install -r requirements.txt` then reports "Requirement already satisfied" for
everything, which reads as success and changes nothing -- it is installing into 3.13,
which already had them.

**Call `python3.13` explicitly.** `python3 scripts/validate.py` is the command this file
has printed since the beginning and it is the one that fails; check
`python3 -V` against `python3.13 -V` before concluding anything about the data.

**Playwright is separate and needs installing per interpreter.** The container ships
Chromium at `/opt/pw-browsers/chromium` and a Node playwright, but the **Python** package
is not there after a rebuild, so `smoke_app.py` exits with "playwright is not installed"
-- which is a gate reporting its own absence rather than a page fault.
`python3.13 -m pip install playwright` fixes it, and **`playwright install` must not be
run**: it fetches a second browser that the pinned `CHROMIUM` path will not find.

## EAO-79: an RCA that reverses a staged INQUIRY into a miss

**The owner supplied both RCAs on 07-Dec-2026 and only one of them confirmed its row.**
EAO-78 and EAO-80 are documents that agreed with the filing; **EAO-79's moves four of
the five fields the daily re-check is told to hold** -- `Root Cause`, `Sub-type`,
`Issue Type` and `Missed_Flag` -- and is the clearest statement in the book of why a
staged inquiry cannot be trusted until somebody reads the investigation.

Western Digital asked on 05-Dec whether any reports or alerts exist for cargo warehouse
congestion at the Bangkok Flight Services facility at Suvarnabhumi Airport. It was staged
`Process` / `Process Clarification`, **Inquiry**, `Missed_Flag` **No**, on the reading
that the customer asked what exists rather than asserting a failure. The RCA says: *"The
EventWatch feed harvesting algorithms successfully captured relevant news articles ...
However, during human-in-the-loop review, the event was incorrectly classified as Not
Impactful and was not proactively reported. Following the customer inquiry, the event was
reassessed, and a WarRoom was created."*

That is this file's three-part `People` / `Review` test satisfied in one sentence --
**ingested, reached review, a human closed it Not Impactful** -- and the discharge test
settled the rest: **what went back was a WarRoom, not an explanation**, so it is a
Complaint; nothing reached Western Digital until they wrote in, so under the delivery test
it is a miss. Owed-ness needed no separate ruling, because the RCA calls the Not Impactful
call *incorrect* -- we concluded ourselves that it was reportable.

**EAO-47 is the precedent and it is the same customer.** Western Digital said no Nidec
event existed, the investigation found it captured and closed by an analyst, and that row
was corrected to Complaint / `People` / `Review` / Yes on exactly this reasoning.
**A Western Digital coverage question has now twice turned out to be an analyst miss.**

**The staging error worth keeping: "no alert and no WarRoom in the backend" is not
evidence that nothing was captured.** Customer Support's check is of the *publication*
side, and capture, classification, review and publication are four stages. An empty
backend is consistent with a source gap, a keyword gap, a model defect and an analyst
miss alike -- it rules out none of them, and reading it as "there may have been no
reportable event" is the symptom-for-cause fault this file records against `Mapping` and
`Event Identification`. **An empty backend tells you the outcome and nothing about the
stage.**

`Severity` went `Low` to `Medium`, matching the 26 other `People` / `Review` misses, and
the focus to `WarRoom & Decision Validation`, where 28 of the 31 sit. **`Model
Classification` stays blank** -- the RCA states who made the Not Impactful call and never
says what the models classified the feeds as first, so writing `Event` would be the
inference the column was made stored to replace. The row keeps its place on the
`model_classification` worklist.

**EAO-80's RCA CONFIRMS entry-stage and still does not settle the bucket.** It says the
articles *"were not captured by the EventWatch feed harvesting algorithms"* and were
*"unavailable for subsequent AI classification and human-in-the-loop review"*, which puts
`Missed_Flag` Yes and the blank `Model Classification` beyond argument. But the cause it
names is **"a feed capture gap"**, and that phrase is generic across both capture
buckets. Compare the two halves of EAO-25: Laredo's *"a keyword gap in the feed harvesting
algorithm"* against FXI's *"the sources were not in the vendor's monitoring network"*.
EAO-80 carries neither clause, so `Keyword Update` **stands as the staged reading rather
than an established one**, and the row says so -- whether ChemAnalyst sits in the vendor
network is still the open question, exactly as it was before the document arrived.

**An RCA confirming the stage is not an RCA settling the sub-type**, and recording it as
settled would have retired the one question that decides where the fix lands.

**Baseline on 07-Dec-2026:**

```
157 emails     = 127 complaints + 30 inquiries
127 complaints = 105 confirmed misses + 22 process issues
105 misses     =  63 Product + 42 Analyst + 0 Process
```

## EAO-81: a code change riding on a data append

**Settled on 07-Dec-2026. The `Event type` is `Geopolitical`, on the owner's call**, and
the candidate set was the whole question: the tracker's 28 values are only what has come
up, and the portal is what decides. The precedent that carried it is the **CJNG cartel
row** -- *"Military Operation Against CJNG Cartel Triggers Multi-State Violence in
Mexico"* -- organised armed violence across a country, disrupting routes, which is the
shape of thirteen explosive and drone attacks on toll stations, a police command and an
army battalion.

**`Protest/Riot` was the tempting wrong answer and the data refuses it.** All six rows
on it are truckers or farmers blockading roads. An armed attack is not a protest, and
filing it there would make one category mean two things -- the fault that emptied
`Event Identification`.

**`Power Outage` would have typed the row by the ONE incident that published.** The
attack on Colombia's power infrastructure got a WarRoom on 25-Nov-2026 and published on
the 26th; the other twelve did not. A row is a customer email, this is one email asking
one question that got one answer, so it takes one type -- and typing it by its single
published incident would misdescribe the other twelve. **Where a row covers many events,
the type describes what the customer asked about, not the subset we acted on.**

**It is an Inquiry, and the ticket's own last line is what settles it.** Caterpillar
asked *"why they were not published and what coverage criteria apply to such events"* --
a question about the criteria rather than an asserted failure. Nitin Rindhe answered on
04-Dec in full: EventWatch publishes where an incident presents an actionable supply
chain risk, and the toll attacks produced infrastructure damage and temporary traffic
restrictions with no sustained freight disruption in the available reports. `Process` /
`Process Clarification`, `Missed_Flag` **No**, Severity Low, focus
`Other Control Automation` -- the HPE SEC shape, and where eight of the fourteen
`Process Clarification` rows already sit.

**It went in `Pending` and moved to `Clarification Provided` the same day, which is the
rule working rather than a correction.** `Pending` is about whether an answer has gone
back, and nothing on the ticket established that it had: Nitin's comment is addressed to
Customer Support, the ticket's own description says the findings are what *"will help us
provide an appropriate explanation to the customer"*, and it is still In Progress with no
`resolutiondate`. **A Jira comment is written TO somebody, and who that is decides this
field** -- an explanation handed to CS is not an explanation delivered to the customer,
and the ticket cannot tell you which happened. The owner confirmed it had been shared,
so the status moved.

**The sentence on the row moved WITH the field, and that is the EAO-13 rule rather than
tidying.** `Comments` carried "nothing confirms the explanation has gone back to
Caterpillar, which is the one thing outstanding and why the status is Pending" -- true
when it was written and false the moment the status moved, which is exactly what
`stale_status` exists to catch and what the record card shows a reader side by side.
**A field and the paragraph under it are one edit, never two.** `Resolution Date` stays
blank: the ticket is open and carries no date, and a guessed one is worse than none.

**It went to `RCA Shared` the same week, with the other three**, per the owner's standing
rule below. It is the Pending count crossing zero that moves `smoke_app.EXPECTED`, not any
particular row leaving.

**Adding `Colombia` is a CODE change, and that is what held the row for three days.**
`validate.py`'s `country_iso` rule fails outright on a tracker value with no ISO code,
and `COUNTRY_LATLON` needs an anchor beside it or the country fills on the map with no
label -- the silent half-failure that pair exists to prevent. Both were added in the
same commit as the row (`COL`, and `(4.2, -73.5)`, the anchor an atlas puts the name on
rather than a true centroid). **A staged row that needs a map entry is not an ordinary
append**, and holding it until the type was settled was right: the alternative was two
commits where the first one fails the gate.

**Nothing on the dashboard moved, and that is the geography block's scope working.**
Colombia carries no confirmed miss, so it is not drawn -- *a country with emails and no
confirmed miss is no longer drawn* -- and the audit's reconciled labels are unmoved at
103 / 86 / 7 with "not rendered" steady at 3. **A new country is not automatically a new
label**, so do not read an unmoved audit here as a gate going blind.

**`smoke_app.EXPECTED` for All customer emails does not move either**, because EAO-79
and EAO-80 already had the tracker at non-zero `Pending` and the "Under investigation"
table was already drawing. All of those rows have since gone to `RCA Shared`, and the
minimum went back to 5 -- see the standing rule below.

**The `model_classification` worklist is three rows**: EAO-77, EAO-79 and EAO-81.
`Process Clarification` is not entry-stage, so EAO-81 is asked what the model called the
feeds first, and nothing in the ticket says. Nitin's *"following our assessment"* is a
statement about the reporting team, not about a model, and reading a first call out of it
is the inference this column was made stored to replace. **Blank, and on the worklist.**

**Baseline on 07-Dec-2026, after EAO-81:**

```
158 emails     = 127 complaints + 31 inquiries
127 complaints = 105 confirmed misses + 22 process issues
105 misses     =  63 Product + 42 Analyst + 0 Process
```

## EAO-80: the carrying-outlet question is a PROXY, and this is where it breaks

**Settled on 07-Dec-2026. `Keyword Update` to `Source Coverage`, on the owner's answer:**
*ChemAnalyst is in the vendor network but this news was not captured or sent to us.*

**That sentence breaks the question it answers.** This file's rule reads *"monitored means
the article arrived and the matching terms missed it, which is a keyword gap; not
monitored means it never arrived, which is a source gap"* -- it **defines** monitored as
arrived. The owner's answer is monitored **and** not arrived, which is a third state the
dichotomy has no slot for. **Asking whether the outlet is monitored is a proxy for
whether the article arrived, and the two come apart.**

**Read against the sub-type definitions instead of the proxy it is not close.**
`Source Coverage` means the story never arrived at all, which is what the owner said.
`Keyword Update` means it arrived and the terms missed it, which the same sentence
denies. **Where the heuristic and the definition disagree, the definition governs** --
the heuristic exists to establish the definition's fact, not to replace it.

**EAO-78 is the precedent and it was four days old.** Its newly onboarded vendor had
captured the news *within its own monitoring network* and *"the corresponding feeds were
not received by the EventWatch system"*, and that row is a source miss. **Being inside
the monitoring network is necessary, not sufficient** -- it says the outlet is watched,
never that a given article's feed arrived.

**The question to ask from now on is whether the ARTICLE arrived, not whether the outlet
is watched.** The outlet question is still the cheap first move, because its "not
monitored" answer settles a source gap outright; what it cannot do is settle a keyword
gap, which needs the article's own arrival confirmed. The three exceptions this file
already records were all caught by asking the outlet question, so it keeps its place --
with its limit now named.

`Root Cause` stays Product, `Missed_Flag` stays Yes and `Standard Automation Focus` stays
`Dynamic Source Discovery`, which is where the other feed-not-ingested source misses
already sit. `Automation Opportunity` follows the cause to **feed-receipt verification
for in-network chemical and petrochemical trade publications**, per the Bombardier rule.
`Model Classification` stays blank and is correct by construction either way, since both
buckets are entry-stage -- **which is why this move could not have been forced by the
model worklist**.

**No headline figure moved and that is the point of recording it.** The change is inside
Product: source misses 24 to 25, keyword 22 to 21, and the entry-stage dumbbell shifts
Supply Shortage from 4 keyword / 0 source to 3 / 1. 158 / 127 / 105 and 63 / 42 / 0 are
all unchanged, and the audit's labels are unmoved at 103 / 86 / 7 with "not rendered"
steady at 3.

**The staging default is now five right and four wrong**, all four exceptions source
gaps. EAO-80 was flagged here on the day it was staged as the default being used outside
its documented scope -- bankruptcy, insolvency and utility misses -- on a chemical-plant
maintenance event carried by a niche trade publication. **That flag was the right
instinct and it still did not change the filing**, because naming a guess as a guess is
not the same as establishing the answer. Only the owner's sentence did that.

**Baseline on 07-Dec-2026, after EAO-80:**

```
158 emails     = 127 complaints + 31 inquiries
127 complaints = 105 confirmed misses + 22 process issues
105 misses     =  63 Product + 42 Analyst + 0 Process
```

## Jira is READ-ONLY from here

**The owner's instruction of 07-Dec-2026: update the dashboard, not Jira.** The
connector can write -- `editJiraIssue` and `addCommentToJiraIssue` are both available to
a session that has it -- and it is not to be used. Settled classifications, status moves
and causes go onto the tracker and nowhere else.

**So the flow is one-way: Jira and the owner are the evidence, the tracker is the
record.** A row may quote a ticket, a comment or an RCA; nothing here posts back to the
ticket, resolves it, transitions it or comments on it. If a Jira field is wrong, that is
a person's edit to make.

## The model worklist is empty, and that is a STATE rather than a milestone

**The owner answered EAO-77, EAO-79 and EAO-81 on 07-Dec-2026: all three were
correctly identified as events.** `Model Classification` is `Event` on all three, and
`validate.py` now reports **zero warnings** -- the first clean run since the column was
added on 11-Nov.

**Every non-entry-stage miss in the book now carries a call.** The model block reads
**59 recorded (6 wrong, 53 right) + 46 entry-stage = 105**, and `model_note()` drops its
third clause because the captured-but-unrecorded population is **zero** -- the behaviour
this file already prescribes, since *a sentence naming an empty population is a figure a
reader goes looking for*.

**Do not read the empty worklist as the question being closed.** It will reopen the next
time a row leaves `Source Coverage` or `Keyword Update`, which is the rule working: an
entry-stage blank is correct by construction, and a row that moves off one starts owing a
call the same day. EAO-77 is the worked example -- it was staged `Keyword Update`, moved
to `Platform Bug` on the RCA, and was on the worklist within the hour.

**Two of the three carried a sentence explaining their own blank, and both were rewritten
in the same edit as the field.** EAO-77's read *"the RCA does not state it"* and EAO-79's
*"the RCA states who made the Not Impactful call and not what the models classified the
feeds as first"* -- both true when written and false the moment the owner answered, which
is `stale_status` in its other costume. **A field and the paragraph under it are one
edit**, and EAO-81 needed no prose change because it never claimed anything about the
blank.

**EAO-79's answer strengthens its filing rather than merely completing a column.** The
models handed review a correctly identified event and a person then closed it Not
Impactful, which is the three-part `People` / `Review` test satisfied at every step
rather than inferred from the last one.

## Shared with the customer means the row is DONE, and `Pending` is not a ticket mirror

**The owner's standing rule, restated in terms on 07-Dec-2026 because it had been broken
four times in one week:** *once it is shared with the customer the dashboard must be
updated. If there are further questions we can update that row accordingly and nothing
must be kept pending.*

**All four `Pending` rows went to `RCA Shared` in one commit** -- EAO-77, EAO-78, EAO-79
and EAO-80. Every one of them carried a complete RCA in its own `RCA Details`, supplied
by the owner, and every one of them ended its `Comments` with a sentence saying the
answer had not gone back: *"the ticket is at Approval Requested with the RCA in review"*,
*"attached and with the CSM for review"*, *"attached and in review and has not been
shared"*. Those sentences moved with the field, per the one-edit rule.

**The fault was reading the TICKET's state as the ROW's state.** `Approval Requested`,
`In Progress` and an attachment marked "in review" are Jira's workflow, and this file had
already ruled that Jira is evidence and the tracker is the record. A row whose RCA exists
and has gone out is a finished record whatever the ticket says next; waiting for the
ticket to close is waiting for a different system's housekeeping.

**An open action is not a reason to stay `Pending`.** EAO-78 has two live vendor
questions and EAO-77 a release-checklist change, and none of them reopens a record whose
RCA is shared. They are named in `Comments`, which is where a human reads them, exactly as
the NVR row's internal source check is. **`Pending` means no answer has gone to the
customer yet** -- nothing else, and never "something is still moving somewhere".

**The arithmetic consequences, all of which are the data behaving rather than a gate
moving:** zero `Pending` rows means `records.py` draws its `st.info` fallback instead of
the "Under investigation" table, so `smoke_app.EXPECTED` for All customer emails went
**6 to 5**; and `export_definitions.py` pruned `Pending` out of `definitions.json`,
which is the second edge of the transition this file already prescribes. Both in the same
commit, because `definitions_export` fails in between.

**Nothing else moved**: 158 / 127 / 105 and 63 / 42 / 0 are unchanged, the audit holds at
103 / 86 / 7 with "not rendered" steady at 3, and `validate.py` stays at zero warnings.
`Resolution Date` stays blank on all four -- none of the tickets carries a
`resolutiondate` and a guessed one is worse than none, which is unrelated to the status.

## Approval is the last step we can see, so it is the step the status follows

**The owner's ruling of 09-Dec-2026:** *Aashray's confirmation is everything. Tech support
shares it with the customer and we don't have access to tech support and customer emails
or chats.*

**This replaces the conclusion drawn on EAO-81, not the observation behind it.** That row
recorded that a Jira comment is written TO somebody, and who that is decides whether an
answer has gone back -- which is true, and which led here to holding a row `Pending` until
the owner confirmed delivery by hand. The ruling closes that loop a different way:
**Technical Support does the sending and the tracker has no view of it**, so waiting for
delivery evidence means waiting for something that can never arrive. The last visible step
is the approval, and that is what the record follows.

**So: an RCA attached and approved on the ticket is `RCA Shared`.** Not `Pending`, not
"approved but unsent". The approver's `Go ahead` completes the record the same way the
owner's own confirmation did before, and it needs no second question.

**What this does NOT change.** `Pending` still means no answer has gone back *as far as
anything visible shows* -- a ticket with no RCA, no approval and no explanation is still
`Pending`. And `Resolution Date` is untouched by any of it: it comes from the ticket's own
`resolutiondate` or stays blank, and EAO-82 has none.

**EAO-82 is the worked example and it never carried `Pending` at all.** Ford reported a
fatal fall of a contractor at the Cleveland-Cliffs Middletown Works on 08-Dec-2026; Nitin
Rindhe attached the RCA the same day and Aashray Thakkar approved it two hours later. The
row was proposed `Pending` on the EAO-81 reading and went in as `RCA Shared` on this one.

**It also went in with no `Staged from Jira` preamble, which is the other half of the
same point.** That preamble marks a row no human has reviewed. The owner had already
checked the backend, settled the cause, chosen the `Event type` and answered the model
call before the row existed. **A marker saying "nobody has looked at this" on a row the
owner settled first is the stale-preamble fault arriving one step earlier** -- do not
write it onto a row that was reviewed before it was appended.

**The classification came from a backend check, not from the RCA**, which is a `.docx` and
unreadable from here. The owner's three findings settle the three-part `People` / `Review`
test on their own: the articles reached the analyst portal, an analyst marked the event
Not Impactful, and the automated models had classified the feed `Event` first. So
`Model Classification` is `Event` and the model call was correct -- the review decision
was the first failure, which is what the filing rests on.

**`Factory Disruption` needed no new taxonomy work, and EAO-1 is why.** Eaton's Burnstein
von Seelen row is the same shape in every field: `Factory Disruption` / `People` /
`Review`, `Missed_Flag` Yes, Complaint, Medium, `WarRoom & Decision Validation`,
`Improvement`, `Model Classification` `Event`, `Reason` `Missed Event`. **A workplace
fatality had no precedent in the book** -- one row in 159 mentions a death, and it is the
Schaeffler CO2 leak, filed under `Chemical Spill` by its cause. The portal decides, never
the tracker, so the `Event type` was put to the owner rather than guessed.

**`smoke_app.EXPECTED` did not move, and the reason is the ruling itself.** The row was
predicted to take the `Pending` count from zero to one, returning the "Under investigation"
table and taking All customer emails 5 back to 6, with `Pending` returning to
`definitions.json`. `RCA Shared` means none of that happened. **A prediction made under
the old rule is not evidence of what the new rule does** -- re-check the Pending count
after a status ruling rather than carrying the arithmetic across.

**Baseline on 09-Dec-2026:**

```
159 emails     = 128 complaints + 31 inquiries
128 complaints = 106 confirmed misses + 22 process issues
106 misses     =  63 Product + 43 Analyst + 0 Process
```

## A type's ROWS are not its scope; its DEFINITION is

**EAO-83 is the first row where a cause hypothesis rested on a taxonomy claim that was
simply false, and checking the Definitions sheet is what caught it.** Ford reported on
08-Dec-2026 that no alert was generated for the eastbound I-94 closure at Parma,
Michigan, after a high-load semitruck struck the Sandstone Road overpass. The ticket's
own internal analysis names the cause: *"Our event classification also lacks a dedicated
type for highway closures and bridge strikes caused by accidents, which likely kept this
event from being escalated."*

**`Transport Disruption` is defined on the sheet as "Disruption to roads, bridges,
ports, rail, air, or logistics routes."** Roads and bridges, named first. The category
exists and has existed all along.

**What made it look absent is that all three rows carrying it were the FAA ground stop**
-- an air-traffic event -- so the value reads as an aviation type at a glance. It is not.
`Port Disruption`'s own definition says so from the other side: *"Distinct from Transport
Disruption, which covers a route, crossing or carrier rather than a port and its
hinterland."*

**This is the `Utility Disruption` fault running in reverse.** There, no existing value
looked like an exact fit, so a new one was invented and `Power Outage` was narrowed to
make room. Here, an existing value was read off the rows that happen to sit on it and
declared missing. Both mistakes come from treating the tracker's current contents as the
vocabulary. **The tracker only ever shows the values that have come up; the definition is
what the value means.** Read it before concluding a type does not fit, and before
reporting a taxonomy gap to anyone writing an RCA.

**The row is an INQUIRY and NOT a miss, and the first filing was wrong on four fields.**
It went in on 09-Dec-2026 as `People` / `Review`, Complaint, `Missed_Flag` Yes, on the
owner's ruling that a notification was owed because eastbound I-94 through Parma and
Jackson carries inbound automotive freight to the Jackson, Ann Arbor and Metro Detroit
sites. The response EventWatch then submitted to Ford settles it the other way, and the
owner applied it the same day: **the feeds WERE captured**, they were assessed against the
published risk-based threshold, and the Not Impactful call was **correct**.

Four grounds, all of them in the response: the closure was localized to a section of
eastbound I-94 rather than the regional network, authorities established designated
detours via Michigan Avenue and northbound M-60, publicly available information showed no
significant cargo backlogs or freight service suspensions, and no manufacturing,
warehouse, distribution or supplier operational impact was identified. A review through
09-Dec-2026 confirms it: the disruption stays geographically confined and westbound I-94
remains open.

**So it is `Process` / `Deliberate Rule` -- "the published rule applied, and the customer
queried the rule" -- and `Missed_Flag` is No.** `People` / `Review` says a person looked
carelessly and waved it through; here a person looked, applied the criteria, and got it
right. **A sub-type whose one-line meaning would be false on the row is the wrong
sub-type**, which is the EAO-77 lesson arriving from the other direction.

**EAO-22 is the template and it is almost the same document.** Eaton's Romania ANCPI
cyberattack: *"the EventWatch feed harvesting algorithms did capture reports ... evaluated
it against the current EventWatch reporting criteria and classified it Not Impactful ...
no reports of production delays or distribution disruption ... A written explanation was
provided; no RCA was issued or owed."* Captured, assessed, correctly judged out, customer
queried the rule.

**EAO-81 was the tempting second precedent and it is the weaker one.** Its answer is the
same shape -- below the actionable-supply-chain-risk threshold -- but its RCA never says
the feeds were captured, and the question was about the criteria for a CLASS of incident
rather than about one captured event correctly judged out. `Process Clarification` is the
broader bucket; `Deliberate Rule` is the one that names what happened.

**`Reason` moved with `Issue Type`, which is the trap this file already records.**
`Missed Event` folds to `Event missed`, so leaving it would have put a non-miss into the
category that means the customer never received the event. It is
`Coverage Verification Request` now, which folds to `Question about coverage` -- the
category this file says holds inquiries only.

**The title moved too**, off "No EventWatch Alert", which the record's own evidence now
contradicts -- the EAO-73 precedent. `Severity` went Medium to Low, matching EAO-81 and
the other no-fault threshold clarifications, and the focus follows the remedy to
`Other Control Automation`, since what the response actually proposes is publishing the
transportation-disruption threshold in customer-facing guidance.

**`Model Classification` is `Event`, and the blank lasted about seven hours.** The
response says only *"the feeds were classified as Not Impactful"* -- passive, no actor --
so the row went in blank and `validate.py` carried it as a worklist entry, which is what
that rule is for. The owner answered it the same day: *the event classification is
correct, they did check with the model.* **Asking is what closed it; inferring the actor
from that passive clause would have written a fact nobody had established**, which is the
inference this column was made stored to replace.

**`Event` and Not Impactful sit on one row without contradicting each other, because they
answer different questions.** `Model Classification` records the event-or-non-event call;
Not Impactful is the downstream impact judgement. A highway closure IS an event, so the
model was right to say so, and the published threshold is what ruled it out afterwards.

**EAO-22 carries `Non-Event` on the same shape and that is NOT an inconsistency.** Its
RCA says the AI models themselves classified it Not Impactful; here the model said Event
and a person applied the threshold. Two rows, one sub-type, two different model
behaviours -- which is exactly the half of the story `Root Cause` cannot hold and this
column exists to count.

**`smoke_app.EXPECTED` for All customer emails went 5 to 6 and back to 5 within the hour,
and `Pending` entered and left `definitions.json` with it.** The row was `Pending` while
the ticket was Open with no RCA and no approval; `Clarification Provided` closed it the
moment the response went back. Both edges of that transition got their export run, which
is what this file requires, and neither move is a gate being nudged.

**Baseline on 09-Dec-2026, after EAO-83:**

```
160 emails     = 128 complaints + 32 inquiries
128 complaints = 106 confirmed misses + 22 process issues
106 misses     =  63 Product + 43 Analyst + 0 Process
```

## The Jira check runs every four hours, not daily

**Changed on the owner's instruction of 09-Dec-2026.** It had run once a day at 03:34
UTC, which was the worst single slot available: the people who raise these tickets sit in
**two timezones** -- Kishor Patil and Amit Kadam in America/Los_Angeles, Rohit Chorghe in
Asia/Calcutta -- so tickets land across roughly 07:00 to 01:00 UTC and a run at 03:34 sits
in front of the whole window. Every ticket waited for the NEXT day's run: 8 to 21 hours.

**EAO-83 is the measurement.** It was created at 06:59 UTC, three and a half hours after
the routine fired, and would have sat until 03:34 the following day -- **20 and a half
hours**. EAO-77 had already cost a visible gap the same way, six hours after a run, and
Ford noticed.

It is `36 */4 * * *` now: 00:36, 04:36, 08:36, 12:36, 16:36 and 20:36 UTC, so the worst
case is four hours. **The cost is six session wakes a day rather than one**, which is
accepted because the no-change path is one JQL search and an exit -- the prompt now says
in terms that most runs will find nothing and that this is the expected outcome, not a
failure. Hourly was rejected: 24 times the idle cost for a lag nobody acts on at 3am.

**Both of the routine's "26"s were stale and both are 28.** It said the tracker holds
twenty-six `Event type` values (it holds 28, after `Price Fluctuation` and
`Factory Disruption`) and told the run to post a 26-column table (28 columns, after
`Country` and `Model Classification`). A routine that prints a column count is a routine
that goes stale silently; check it whenever a column or an enumerated value is added.

## `Review Backlog` is the analyst having it, knowing it, and having no capacity

**EAO-84 is the third row on this sub-type and the first where it was reached by the
owner correcting a `People` / `Review` reading.** Caterpillar asked on 09-Dec-2026 why the
04-Dec acquisition of Alfagomma by Danfoss was never published, both companies being
mapped Tier 1 suppliers. The ticket's own Decimal analysis said the feed was *"marked as
not impactful during our event team's review on December 5"*, which is the `People` /
`Review` three-part test in terms, and it was proposed that way. The owner checked the
backend: **the portal captured it, the human-in-the-loop review captured it too, and it
was not reported because other events were prioritised ahead of it.**

**That is a different stage, a different owner and a different remedy.** `Review` is a
look not taken, and it is People's. `Review Backlog` is a look taken, the right call
made, and no capacity to publish -- which the owner has twice settled as **Product**,
on EAO-61 and EAO-76, with focus `Other Control Automation` and the alert-generation
model as the remedy. EAO-76's RCA is almost this row word for word: *"The analyst
captured it and identified that it must be notified ... because the volume of events
waiting to be notified left no capacity to publish it sooner."*

**The test that separates them is what the analyst CONCLUDED, not what the ticket's
summary calls the decision.** A Not Impactful disposition can be a judgement about the
event or an artifact of a queue nobody could clear, and the ticket's prose does not
distinguish the two -- only the backend does. **Where a ticket says "marked Not
Impactful at review", ask whether the analyst agreed it was not impactful or simply
never got to it.**

**It supersedes the ticket, and the row says so.** `Comments` names the Decimal analysis
it replaces, per the EAO-13 rule, because the two accounts of one event would otherwise
sit in the tracker and in Jira saying different things.

**`Model Classification` is blank and that is a worklist entry, not a gap.**
`Review Backlog` is not entry-stage, so the row owes a call. Both sibling rows carry
`Event`, and the ticket says the announcement was *"correctly identified as an
acquisition involving suppliers in your network"* -- but neither statement says what the
**models** decided, and reading an actor into them is the inference this column was made
stored to replace. `validate.py` names it.

**`Country` is `Italy`, taken from Alfagomma as the acquired company** per the EAO-61
rule that an acquisition takes the affected company's home country rather than the
acquirer's. **It is the one field on this row that comes from outside the record** --
the ticket names no country -- and it is one edit to blank.

**EAO-82 carries Ford's challenge to its own RCA, and the row did not reopen.** Ford
reviewed the RCA on 09-Dec-2026 and asked EventWatch to verify the headline details on
the associated articles, correct anything inaccurate, establish why human validation did
not catch the discrepancies, and confirm the publication decision. The row stays
`RCA Shared`: an answer went back, and an open action on a settled row is named in
`Comments` and never moves the status. **It is named there precisely because the row is
not `Pending`, so the four-hourly re-check will never look at it again** -- which is the
cost this file already records for moving a row off `Pending`, now paid on a row that
was never on it.

## EAO-85: a capability question that was a miss, and the first row about a RULE

**Evergy is the first new account in months and the first ticket in the book about a
regulation rather than news about one.** They asked on 14-Dec-2026 whether the CBP interim
final rule for foreign importers of record (Federal Register 06-Nov-2026, 91 FR 69977,
docket USCBP-2026-1387, effective 05-Jan-2027) is monitored through Regulatory Lens, whether
any disruptions are associated with it, and whether Resilinc can identify affected equipment
suppliers. They added that the most recent related event they located was dated 30-Jul-2025.

**It was staged an Inquiry and the owner's own response overturned it the next morning.**
The staging read the three asks as capability questions and the dated-event remark as
coverage validation, on the NVR precedent that a coverage question asked alongside is not an
allegation of a miss. The response settles it the other way in four clauses: *"EventWatch
captured the relevant reports"*; the development was *"assessed as a change to customs
compliance procedures and was not taken forward for notification at that stage"*; *"On
further review ... we published a bulletin"*; and *"We have also shared the importance of
developments like this with the team, so that regulatory changes affecting customs and
import procedures are reported proactively."*

**A BULLETIN went back, so it is a Complaint.** The discharge test is what went back, and
this file already states it: an explanation means inquiry, a bulletin or a correction or an
admitted fault means complaint. Nothing reached Evergy until they wrote in, so under the
delivery test it is a miss.

**It is NOT the META NVIDIA Shield shape, and that was the test worth running.** There the
guidance was silent and agreeing to a better treatment was an enhancement, not a fault. Here
the response says this class IS monitored -- *"EventWatch tracks regulatory developments,
including CBP announcements, customs and import-export requirements, tariffs and trade
restrictions"* -- and that the team has since been briefed to report it. **A stated rule was
missed rather than improved on**, which is the difference between the two.

**The precedent is the GM OFAC row**, already in the book under the same `Event type`:
*"Feeds captured but classified as not impactful; NI review missed. Re-evaluated and
published."* Same four fields, same `Fixed` status. `People` / `Review`, `Missed_Flag` Yes,
Severity Medium, focus `WarRoom & Decision Validation`.

**`Review` rather than `Published Late`, on this file's own line between them**: a decision
went wrong, not a clock. The development was judged procedural and not reportable, and the
team has since been told otherwise. `Published Late` would say the call was right and the
escalation was slow, which the response contradicts.

**`Fixed` rather than `Clarification Provided`, because the corrective action is the
bulletin.** An explanation also went back, but what discharges a miss here is publishing the
thing that was not published. Customer Support confirmed receipt on 15-Dec and is sharing it
with the customer and the CSM, which under the 09-Dec approval rule is the last step the
tracker can see.

**`Model Classification` is blank and the row says why.** The response states who assessed
the development and never states what the models classified the feeds as first. `Review` is
not entry-stage, so the row owes a call and `validate.py` names it -- the worklist working,
not a gap. Reading an actor out of *"was assessed"* is the inference this column was made
stored to replace.

**Half the ticket is still open and that is named on the row.** Evergy's Regulatory Lens
and supplier-identification questions sit with Bharat Devisetti while Ankit Gupta is out of
office. The row is `Fixed`, so the four-hourly re-check will never look at it again, which
is the cost this file already records for moving a row off `Pending`.

**The general point: a question about COVERAGE can still be a question about a MISS.** The
three asks were about capability and the answer was that we had the story and did not
publish it. **Read what the investigation found before classifying on how the customer
phrased it** -- the same fault as EAO-79, where an empty backend made a miss look like an
inquiry, arriving this time from a ticket that reads entirely like an RFI.

**Baseline on 16-Dec-2026:**

```
162 emails     = 130 complaints + 32 inquiries
130 complaints = 108 confirmed misses + 22 process issues
108 misses     =  64 Product + 44 Analyst + 0 Process
```

Audit labels went 103 / 86 / 7 to **104 / 87 / 7** with "not rendered" steady at 3 -- a
matched pair across the two pages that share `render_customers()`, which is Evergy entering
Customers impacted. `smoke_app.EXPECTED` does not move: EAO-84 is still `Pending`, so the
"Under investigation" table was already drawing.

## Attached is enough: "our part is done" is the test, not the approval stamp

**The owner's ruling of 18-Dec-2026, on EAO-84:** *do not keep EAO-84 pending, our part is done.*
An RCA attached to the ticket is `RCA Shared`, whether or not an approval has been recorded
beside it.

**This narrows the 09-Dec rule rather than reversing it.** That one said the approval is the
last step the tracker can see, and it was right about the direction: the record follows the
last visible step on OUR side, because Technical Support sends it and we have no view of
that. What it got wrong was treating the approval as the only candidate for that step.
Attaching the RCA is the work; the approval is somebody else's queue, and a row held for it
is a row mirroring Jira's workflow -- the exact fault the 07-Dec rule named.

**So the test is whether EventWatch still owes work, not which box the ticket sits in.**
`Pending` means no RCA, no approval and no explanation exist. One of the three is enough.
EAO-82 happens to have had its approval two hours after the attachment, which made it look
like the approval was what mattered; EAO-84 is the case that separates them.

**I held this row for a day and asked twice, and the hold was wrong.** The 09-Dec wording
read literally supports it, which is why I asked rather than applied -- but the owner has now
corrected the Pending reading three times (07-Dec, 09-Dec, 18-Dec), always in the same
direction. **When a rule and its three corrections all point one way, the next ambiguous case
goes that way too**, and the ask costs a day of the dashboard being wrong.

**Two sentences moved with the field, which is the one-edit rule and both were false.**
`RCA Details` opened *"No RCA has been issued"* and `Comments` ended *"The ticket is Open with
no comments and no RCA"* -- true when written on 10-Dec and false from 17-Dec 10:11 PST.
The RCA is a `.docx` and unreadable from here, so the row says that rather than paraphrasing a
document nobody here can open, per the EAO-55 convention. **The two open items are named in
`Comments`**, because a row off `Pending` is a row the four-hourly re-check never looks at
again: the approval is not recorded, and the RCA's own cause has not been read into the record.

**EAO-83's `Resolution Date` is 17-Dec-2026**, taken from the ticket's own `resolutiondate`
when it closed. The row left `Pending` on 09-Dec, so the re-check had stopped scanning it and
the date had to be noticed by hand -- the cost this file already records for that move, now
paid for the second time in two days on two different rows. **A row that goes to
`Clarification Provided` or `RCA Shared` before its ticket closes will never get its
resolution date automatically.** Nothing on the dashboard moves: no cycle-time figure is
computed anywhere in the app.

**Zero `Pending` rows again, so the arithmetic follows the data as usual**: `records.py`
draws its `st.info` fallback, `smoke_app.EXPECTED` for All customer emails went 6 to 5, and
`export_definitions.py` pruned `Pending` out of `definitions.json` -- both edges in the one
commit, because `definitions_export` fails in between.

**Baseline on 18-Dec-2026, unchanged:**

```
162 emails     = 130 complaints + 32 inquiries
130 complaints = 108 confirmed misses + 22 process issues
108 misses     =  64 Product + 44 Analyst + 0 Process
```

Audit holds at 104 / 87 / 7 with "not rendered" steady at 3, and `validate.py` still names
EAO-84 and EAO-85 on the `model_classification` worklist.

## EAO-89: the RCA settles the STAGE and leaves the bucket open

**Appended 28-Dec-2026 on the owner's instruction, with the RCA text pasted in.** Eaton
asked on 22-Dec why no EventWatch alert covered the Aspia data breach, citing Aspia's own
trust-portal notice, and whether the event is relevant to the Insurance and Finance
industry classification. The RCA: *"The EventWatch feed harvesting algorithms did not
capture the relevant news feeds"*, and *"a feed-capture gap that prevented the relevant
articles from entering the subsequent AI classification and human-in-the-loop review
workflow"*. A bulletin was published after the inquiry; no WarRoom, because Aspia is not
mapped as a supplier by the customer.

**It is a Complaint on the discharge test: what went back was a BULLETIN.** An explanation
would have made it an inquiry; publishing the thing we had not published is a correction.
**And `Missed_Flag` is Yes although the supplier is unmapped**, which is the EAO-55 rule
rather than the NVR one -- *absence of supplier mapping is not absence of reportability*,
and we established reportability ourselves by publishing.

**The bucket is NOT settled, and this is the EAO-80 shape exactly.** *"A feed-capture gap"*
is generic across both entry-stage buckets: compare EAO-25's two halves, Laredo's *"a
keyword gap in the feed harvesting algorithm"* against FXI's *"the sources were not in the
vendor's monitoring network"*. EAO-89 carries neither clause. So `Keyword Update` stands as
the staged reading, the row says so, and the vendor ticket raised to establish the
underlying cause is what will answer it.

**The RCA's preventive measure leans the other way and is not evidence.** It proposes
broadening *regional and industry-specific source coverage* through an additional vendor,
which is source-gap language on a Nordic event. EAO-80 is the precedent that a remedy
direction is not proof of a cause -- there the flag was raised on the day of staging, was
the right instinct, and still did not change the filing until the owner's sentence did.

**`Country` is `Sweden`, and the convention is the BREACHED COMPANY's home country.** All
nineteen `Cyber Attack` rows read that way -- Murata and Daiwa Living are Japan, Nidec
Chaun Choung is Taiwan, Gindre India is India -- so the title's *"Affecting Operations in
Finland and Norway"* is scope, not location. **That also kept this out of the EAO-81 trap**:
Sweden already has its ISO code and its map anchor, so no code change rode on the append.
Finland and Norway are in neither map and would have needed both.

**No `Staged from Jira` preamble**, per the EAO-82 rule: the owner supplied the RCA and
settled the status before the row existed, so a marker saying no human has looked at it
would be false the day it was written. The sub-type is still a guess and the row says that
in its own words instead.

**Aashray Thakkar's 27-Dec review is recorded because it is an open action on a settled
row.** He asked for the news vendor's response to be added before the RCA goes to the
customer, and questioned its claim that new vendor onboarding is *planned*, saying it is
already done for the five event types planned. The row is `RCA Shared` on the owner's
*"nothing is pending from our end"*, so the four-hourly re-check will never look at it
again and that is where a human reads it.

## The baseline reported in chat had been wrong for days

**Recomputed on 28-Dec-2026 and found to disagree with what this session had been
reporting on every idle run.** The figures quoted were `165 = 133 complaints + 32
inquiries`, `110 misses`, `45 Analyst`. The tracker held `165 = 131 + 34`, `109 misses`,
`44 Analyst` -- wrong on four of the six numbers.

**Nothing on the dashboard was ever wrong.** Every figure there is computed from the CSV,
and all four gates passed throughout. The error was confined to the numbers typed into
chat reports: they were carried forward from a stale snapshot instead of being recomputed,
which is this file's own standing rule -- *numbers in prose are computed, never typed* --
broken in the one place the file does not police, a chat message rather than a page.

**The rule, extended: recompute the baseline from the CSV before quoting it, every time.**
A baseline is a property of the data on the day. Repeating one across runs is the same
fault as a stale `Staged from Jira` preamble or a sentence explaining a blank that has
since been filled, and it is harder to catch, because no gate reads a chat message.

**Baseline on 28-Dec-2026, after EAO-89:**

```
166 emails     = 132 complaints + 34 inquiries
132 complaints = 110 confirmed misses + 22 process issues
110 misses     =  66 Product + 44 Analyst + 0 Process
```

Entry-stage misses are 47 of 110 (25 source, 22 keyword); 63 carry a recorded model call.
Audit labels hold at 104 / 87 / 7 with "not rendered" steady at 3, and
`smoke_app.EXPECTED` does not move: the row is `RCA Shared`, so the Pending count stays at
zero and "Under investigation" goes on drawing its fallback.

## EAO-90: the RCA confirms a staged reading, and names the EAO-55 fault again

**Appended 28-Dec-2026 on the owner's instruction, with the RCA text pasted in.** META
reported on 23-Dec that BIS added 47 entities to the Entity List on 22-Dec, publication
backdated to 18-Dec, and that no notification or WarRoom appeared in their org. The row
had been held since the 23rd on a staged `People` / `Review`, chosen from the three
`Regulatory Change` analyst misses already in the book -- GM OFAC, EAO-23 and EAO-85, all
US federal announcements in English, all Medium, Improvement and
`WarRoom & Decision Validation`. **The RCA confirms it at every step rather than leaving
it inferred**: the articles were captured, they reached human-in-the-loop review, and the
reporting team closed them Not Impactful.

**The cause is the EAO-55 fault, a second time, and the RCA says so in its own words:**
*"The reporting team incorrectly considered the absence of supplier mapping as sufficient
grounds for classifying the event as Not Impactful."* EAO-55 stated the rule --
**absence of supplier mapping is not absence of reportability** -- and this row is the
rule being broken on a regulatory event. An internal Nonconformity was raised and the
guidelines reinforced at a refresher session.

**Complaint on the discharge test: a bulletin was published after the inquiry.** And
`Missed_Flag` is Yes although nothing was mapped, because **we established reportability
ourselves by republishing once we looked** -- the same reasoning EAO-89 carries three
rows earlier, where the supplier was also unmapped.

**`Improvement`, not `Bug`, on the 27-Oct test**: name the defect and what was changed.
There is no software defect here; what changed is a judgement and a refresher.

**One discrepancy is left standing on the row rather than resolved.** The ticket says the
update *directly impacted a META Tier 1 supplier*; the RCA says *none of the entities
involved were mapped as suppliers within the Resilinc database*. Those are not a
contradiction about what failed -- they are a question about the customer's supplier
mapping -- so the row names it and is not filed under it.

**`Model Classification` is blank and the worklist went 5 to 6.** `Review` is not
entry-stage, so the row is asked what the models decided first, and the RCA states who
made the Not Impactful call without ever saying what the models classified the feeds as.
That is the EAO-79 shape, where the blank stood until the owner answered from the backend.

**Baseline on 28-Dec-2026, after EAO-90:**

```
167 emails     = 133 complaints + 34 inquiries
133 complaints = 111 confirmed misses + 22 process issues
111 misses     =  66 Product + 45 Analyst + 0 Process
```

Entry-stage holds at 47 of 111; 64 carry a recorded model call. Audit labels are unmoved
at 104 / 87 / 7 with "not rendered" steady at 3 -- META is already on every account table
-- and `smoke_app.EXPECTED` does not move, the row being `RCA Shared`.
