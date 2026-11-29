# Triage

A tool for researchers who need to work through hundreds of short (2-3 page)
unstructured reports -- press reports, literature, blog posts -- to figure out which
are relevant to entities/topics they're researching, and pull out the exact language
discussing specific indicators of interest so it can be captured as a datapoint.

You define your own entities (e.g. the groups/organizations/people you're tracking)
and indicators (the things you want to know about each one) in a project config file.
Triage reads your reports, decides which are relevant, extracts evidence-grounded
findings, and gives you both a queryable database and CSV files you can open directly
in Excel or Google Sheets.

![Triage in action: an indicator report with a cited quote, reviewing findings in the article, a flagged "overstated" finding, and a report the model left out](docs/triage-demo.gif)

*The group, outlets and articles in this demo are fictional.*

## How it works

1. **Relevance triage** -- a cheap pass over every document asking "does this mention
   any of my entities, and does it touch any of my indicators for them?" This is what
   turns hundreds of documents into a manageable set to look at closely.
2. **Extraction** -- for documents flagged relevant, pull out specific findings: an
   entity, an indicator, a short interpretive assessment, and a verbatim quote from the
   document backing it up. A deterministic check (no extra AI call) then verifies each
   quote is actually in the source text, flagging anything that doesn't match.
3. **Verification** -- a second check specifically asks "does this assessment actually
   follow from this quote, or does it overreach?" This catches a real quote paired with
   a conclusion that goes further than the text supports.
4. **Summaries** -- a short roll-up per indicator of what its findings say. In the web
   app you can also ask for a fuller, sourced **indicator report** (see "Indicator
   reports" below).

Extraction also records when each finding's event took place (`event_date`), which is
not the same as the article's publish date, so findings can be placed on a timeline.

Every finding stays visible with its checks attached -- nothing is silently dropped,
so you can decide for yourself how much to trust each one.

## Setup

```
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements-dev.txt   # Windows
# source .venv/bin/activate && pip install -r requirements-dev.txt  # macOS/Linux
```

Copy `.env.example` to `.env` and fill in your `ANTHROPIC_API_KEY`. (Get one at
https://console.anthropic.com/ if you don't have one.)

## Trying it for the first time on a new computer

Follow this straight through if you're setting Triage up somewhere it's never run
before (e.g. a work laptop, to see whether it's usable on your company's network).
Each analyst's install is self-contained -- your own process, your own database, your
own API keys -- so nothing here depends on anything from another machine.

**0. Before you start**

- You'll need Python 3.11+ and Git available on the new machine (`python --version`,
  `git --version`).
- Triage calls out to `api.anthropic.com` (always) and `api.tavily.com` (only if you
  use the search feature) over HTTPS. If the network has a restrictive proxy or
  firewall, confirm with IT that outbound access to those hosts is allowed -- otherwise
  every AI call will time out or fail.
- Decide where your API key is coming from. Don't just copy your personal `.env` file
  over from another machine without thinking about it -- check whether your
  organization has its own Anthropic/Tavily keys you should use instead, and whether
  bringing a personal key onto a company machine is fine under your company's policies.
- This tool is built for tracking sensitive entities (cartels, terrorist groups, etc.)
  by design -- the `web-projects/`, `scratch-project/`, and any `*.db`/`exports/`
  directories hold real research data and are deliberately excluded from git (see
  `.gitignore`). A fresh `git clone` will *not* bring any of that over, which is what
  you want for a clean first test; don't manually copy those folders to a shared or
  company machine unless you've thought through your data-handling obligations first.

**1. Get the code**

Either clone the repository or unzip a copy of the project folder, then `cd` into it:

```
git clone <repository-url> Triage    # or unzip Triage.zip
cd Triage
```

If you're moving Triage onto a network where an older copy is already set up with its
own integrations (an internal LLM gateway, search API, database, proxy settings),
don't overwrite that copy -- merge the new code into it so those integrations are kept.

**2. Create the virtual environment and install dependencies**

```
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements-dev.txt   # Windows
# source .venv/bin/activate && pip install -r requirements-dev.txt  # macOS/Linux
```

**3. Add your API keys**

```
copy .env.example .env      # Windows
# cp .env.example .env      # macOS/Linux
```

Open `.env` and fill in `ANTHROPIC_API_KEY` (required for everything) and
`TAVILY_API_KEY` (only needed if you want Triage to pull in news coverage
automatically instead of uploading your own files).

**4. Confirm the install works before spending any API credits**

```
./.venv/Scripts/python.exe -m pytest
```

This runs entirely offline against a scripted fake AI client -- if all tests pass,
your Python environment and dependencies are set up correctly, independent of network
access or API keys.

**5. Launch the web app**

```
./.venv/Scripts/python.exe -m triage webapp --projects-dir ./web-projects --port 5000
```

Open `http://127.0.0.1:5000` in a browser **on that same computer** -- the app only
binds to localhost (there's no login/auth built in by design, so it isn't meant to be
reachable from other machines on the network).

**6. Run one real end-to-end test**

This step spends real API credits, so use a throwaway example:

1. In the web form, enter a test group name (e.g. "Test Group"), one indicator (a
   short name plus a description of what counts as evidence for it), and a timeframe
   (e.g. "week"). Leave "Review what the model judges relevant before extracting
   findings" checked (it's on by default).
2. Submit and watch the background job move through search -> ingest -> relevance
   triage, then stop: the app pauses on a review screen listing every retrieved
   report and what the model judged relevant, before spending any extraction or
   verification calls.
3. Click a report to read it in the pane on the right; click "Continue" once you're
   satisfied, and watch the job move on through extraction -> verification -> dating ->
   summary.
4. On the Overview tab, check the indicator's "Quick take" summary. Optionally click
   "Write the report" (one more AI call) and check that its citations open the right
   quotes.
5. On the Findings tab, open a report and confirm each finding's quote is highlighted
   in the article text; type a note and try Confirm & next or Dismiss & next.
6. Click "Export results" (beside the entity's name) and open the CSV zip to confirm it
   looks right.

If that works end to end, Triage is confirmed working on the new machine.

## Starting a research project

```
python -m triage init /path/to/my-project --name "My Research Project"
```

This creates `project.yaml`, a `reports/` folder, an `exports/` folder, and a `.env`
stub inside that directory. Edit `project.yaml`:

```yaml
name: "My Research Project"
entities:
  - name: "Group Alpha"
    aliases: ["Alpha Front", "GA"]     # optional -- other names this entity goes by
indicators:
  - name: "financial_health"           # letters/digits/underscore only
    description: "Evidence of funding sources, shortfalls, seizures, or windfalls."
  - name: "leadership"
    description: "Evidence about leadership changes, structure, or capability."
```

You can list as many entities and indicators as you need -- two, twenty, it doesn't
matter, nothing else needs to change.

Drop your reports (`.pdf`, `.txt`, or `.md`) into the project's `reports/` folder, add
your API key to that project's `.env`, then run:

```
python -m triage run --project /path/to/my-project
```

This ingests, triages, extracts, verifies, and writes the per-indicator summaries in one
go. Or run the stages one at a time: `ingest`, `relevance`, `extract`, `verify`,
`summarize` (each takes `--project`; `--force` reprocesses, and the per-document stages
also take `--limit N`).

### Finding reports via Tavily search (optional)

Instead of (or in addition to) uploading files yourself, you can pull in recent news
coverage of your entities automatically, before running `ingest`:

```
python -m triage search --project /path/to/my-project --max-results 20 --time-range month
# or a custom range:
python -m triage search --project /path/to/my-project --start-date 2026-08-01 --end-date 2026-09-01
```

This calls the [Tavily](https://tavily.com/) search API once per entity in your
`project.yaml` and writes each result as a plain `.txt` file into that project's
`reports/` folder (with the source URL, title, and publish date as a small header) --
after that, they're indistinguishable from files you dropped in yourself, and flow
through `ingest`/`run` exactly the same way. `--max-results` caps how many articles are
fetched per entity (Tavily's own ceiling is 20).

A timeframe is required on every search -- either `--time-range` (`day`/`week`/`month`/
`year`/`all`, relative to today) or an explicit `--start-date`/`--end-date` pair
(`YYYY-MM-DD`), never both. `--time-range all` is the explicit way to search without a
date filter. The timeframe is a per-run choice, not part of `project.yaml` -- rerun the
same project with a different window whenever you like.

Requires a `TAVILY_API_KEY` -- note this reads from whichever `.env` is found starting
from your current directory (the same lookup `ANTHROPIC_API_KEY` uses), not necessarily
the project's own `.env` stub, unless you're running commands from inside the project
directory itself.

Check progress at any time:

```
python -m triage status --project /path/to/my-project
```

Export to spreadsheet-friendly CSVs:

```
python -m triage export --project /path/to/my-project
```

This writes `exports/datapoints.csv` (one row per finding -- open this first),
`exports/relevance_summary.csv` (one row per document), and
`exports/relevance_entities.csv` (one row per document x entity, useful for spotting
cases where the AI's relevance call disagreed with a plain text search for the
entity's name).

Everything also lives in `triage.db`, a single SQLite file, if you want to query it
directly (e.g. with the free [DB Browser for SQLite](https://sqlitebrowser.org/)).

### Reading the results

In `datapoints.csv`, two columns tell you how much to trust each row:

- `grounding_status`: `confirmed`/`fuzzy_match` means the quote was verified against
  the source document; `not_found` means the quote doesn't actually appear in the
  document -- treat that finding with real suspicion.
- `verification_status`: `supported` means a second check agreed the assessment
  follows from the quote; `overstated` means the quote is real but the assessment
  claims more than it shows; `unsupported` means the assessment doesn't follow from
  the quote at all.

### Checking accuracy

As you confirm or dismiss findings in the web app, you're also producing labels. This
compares them with the pipeline's own verdicts:

```
python -m triage score --project /path/to/my-project
python -m triage score --all-projects ./web-projects       # pool every project
python -m triage score --all-projects ./web-projects --format csv   # or json
```

It reports how often you confirmed findings the pipeline called `supported` versus
`overstated`/`unsupported`, split by quote-grounding status and by indicator, with a 95%
confidence interval on each rate (with a few dozen decisions the intervals are wide --
trust them over the bare percentages). It also treats `overstated`/`unsupported` as the
pipeline predicting "the analyst will dismiss this" and reports how precise and how
complete that prediction was.

Two things to keep in mind. Findings that were auto-confirmed (the "Auto-confirm" button)
are left out, because they restate the pipeline's own verdict -- but opening one and
deciding by hand makes it a real label again. And this only measures the findings the
pipeline *showed* you: anything it missed, or any document it wrongly judged irrelevant,
never reaches you to be judged, so it can't appear here.

## Web app (no command line needed)

For an analyst who'd rather not touch the command line at all:

```
python -m triage webapp --projects-dir ./web-projects --port 5000
```

Open `http://127.0.0.1:5000` in a browser. This is the same pipeline end to end --
searching, ingesting, triaging, extracting, and verifying -- driven from a form
instead of flags: enter a group, its aliases, your indicators, and a required
timeframe, and submit. Each submitted group gets its own project directory
(auto-created under `--projects-dir`, same layout as `triage init`) -- you never see
or manage "projects" directly, just search by group name again to update it.

**Review before extracting.** By default, a search stops right after relevance triage
-- before extraction or verification, the two more expensive AI passes -- so you can
see what the model judged relevant (and why) before spending those calls on it. The
review screen is a report list on the left and a reading pane on the right: click a
title (or "Read report") to open a report inline without losing your place in the
list, and use the arrows in the reading pane to step through reports one at a time.
Click "Continue" to send whatever's currently judged relevant on to extraction. "Ask the
model" and "Include anyway" (the same actions as for reports that weren't used, see
"Reports that weren't used" below) are there if the model left out something you want,
but using either one *also* continues: it handles the chosen reports, then runs extraction
and verification on everything relevant and takes you to the results, exactly as "Continue"
would. So read through first, and use them on your last correction (or use "Ask the model
about all N reports", shown when the list is filtered to skipped or not-yet-judged
reports, to handle several at once). Anything you didn't act on stays exactly as it was --
readable and recoverable later under "Not used" on the Findings tab, never lost. Uncheck "Review what the model judges relevant before extracting findings" on
the search form if you'd rather the whole pipeline just run straight through, the way
it always used to.

Each tracked entity's results have three tabs:

- **Overview** -- one tab per indicator across the top (with its finding count and, once
  written, the confidence of its report), the selected indicator's report below (see
  "Indicator reports"), a "Start reviewing" button, and the coverage check at the bottom.
  Before a report is written, the indicator shows its short roll-up summary (a small extra
  AI call synthesizing that indicator's findings, hedged the same way the pipeline hedges
  everything else) as a "Quick take".
- **Findings** -- a list of reports on the left and a reading pane on the right, where the
  article opens with every finding's quote highlighted in the text (see "Reviewing by
  report").
- **Chat** -- free-form questions over the retrieved reports (see below).

You can mark each finding confirmed/dismissed with your own notes as you go (saved in
`triage.db`, separate from the pipeline's own verification call), add your own report
files alongside a search ("Add reports" on the Findings tab), check what the search was
for ("Search criteria"), and download a zip of the same three CSVs ("Export results").
Both buttons sit beside the entity's name on every tab. While a run is going, a progress
panel floats at the top right; once findings start arriving you can click it to start
reviewing before the run finishes.

Requires `ANTHROPIC_API_KEY` and `TAVILY_API_KEY` in the `.env` of whichever
directory you run this command from (same lookup the CLI already uses).

**Reviewing by report.** Findings are reviewed a whole report at a time, so you read each
article once instead of revisiting it under every indicator. The Findings tab works like a
mail client: the left pane lists reports with findings (outlet, date, title, the indicators
it touches, and how many of its indicators you've reviewed, with flagged findings called
out), filtered by indicator, fact-check verdict and your review status, sorted "Needs review
first", "Newest first" or "Outlet A–Z", and searchable. Opening a report shows the article
with every finding's quote highlighted, and its findings grouped by indicator in a numbered
rail beside the text (or docked above it when the reading pane is too narrow for both). Each finding shows its
assessment, quote, fact-check verdict and whether the quote was found in the text.

- The small check and cross on a finding decide just that one (click again to undo).
- **Confirm & next** / **Dismiss & next** (keys **C** / **D**; the label shows how many
  findings it covers, e.g. "Confirm all 2 & next") decide the open indicator's undecided
  findings together, adding the optional note to them, then move on. The button
  says "next report" when the next step leaves this article, and "finish" at the end of the
  list. **J** / **K** (or the arrow keys) step to the next and previous indicator.
- "Confirm the N supported findings" confirms a report's findings that are both fact-checked
  "supported" and found in the text, never the flagged ones. "Auto-confirm N high-confidence
  findings" at the top of the list does the same across the whole entity (exact quote match
  plus a supported verdict). Both are reversible, and auto-confirmed findings are marked as
  such.

"Start reviewing" on the Overview opens the list on every report with an undecided finding,
flagged ones first (or everything, once nothing is left undecided). "All findings →" on an
indicator report opens the list filtered to that indicator, and "Read it in the article →"
under any cited quote opens that report at the quote.

**Reports that weren't used.** The Findings tab also lists *every* report Triage retrieved that
didn't produce findings: switch the list from **With findings** to **Not used** (the switch
appears once at least one report was left out). Chips narrow the list by what happened to
each report: skipped by the optional keyword pre-filter; judged not relevant; not yet judged;
unreadable; or relevant but nothing extracted. Opening one shows the article with why it was
left out: the model's reason, which indicators it said the report touches, its per-entity
reasoning, and who judged it and when. If a report was wrongly left out, **Ask the model**
(for reports the model never read) sends it through relevance, extraction and verification,
and **Include anyway** (for reports the model read and rejected) overrides its call and sends
the report to extraction. Either way, a report that yields findings moves to "With findings";
the model's original reasoning is kept and the report is labelled "Included by you". A report
the model judged against an earlier version of your indicators is flagged, since editing
indicators does not re-judge reports already screened.

**Indicator reports.** On the Overview, "Write the report" asks the model for a structured,
sourced report on one indicator. It reads every finding you haven't dismissed and returns a
bottom line, themed claims, conflicts, gaps and a timeline, and every claim cites the findings
behind it. A citation of a finding the model wasn't shown is rejected. The quotes, outlets,
dates and verdicts are looked up from the findings themselves, not copied from the model's
output. Each claim's confidence is capped by the strength of the evidence it cites, and that
cap is recomputed whenever the report is shown. So confirming findings raises a claim's
confidence without a new model call. A report goes stale when the findings under it change;
click "Regenerate" to rewrite it.

**Coverage check.** At the bottom of the Overview, Triage shows how many reports were
retrieved, used and not used (with a link to the "Not used" list), and checks whether the
reports that *didn't* produce findings were fairly left out. It warns when the keyword
pre-filter skipped most reports because the press spells the entity differently, and when the
model judged a report not relevant even though the report names the entity many times. It
also lists reports that haven't been judged yet or have no readable text, with buttons to ask
the model about them or look at them. Search results with too little text to use are dropped
before they're stored, so they can't be listed anywhere, but this section says how many there
were.

**Chat: ad-hoc questions over the retrieved reports.** The Chat tab lets you ask a free-form
question about everything Triage retrieved for that entity -- things that don't map onto one of
your defined indicators, so they'd never show up as a finding. Answers are grounded only in the
project's own reports, with clickable `[filename]` citations back to the source article. This is
a separate conversation from the pipeline's own extraction/verification calls and isn't checked
the same two ways a finding is -- treat it as a research aid, not a finding.

## Pointing at a different model endpoint

Triage talks to Anthropic's Messages API through the Anthropic SDK, which reads
`ANTHROPIC_BASE_URL` and `ANTHROPIC_API_KEY` itself -- so any Anthropic-compatible server
(a corporate gateway or proxy, or a local model server) can stand in with no code
changes. `TRIAGE_MODEL` and `TRIAGE_MAX_CONCURRENCY` override the model name and
concurrency from `project.yaml`; see `.env.example`. Each finding's `model_version`
records which model produced it, and if a server rejects a prompt as too long for its
loaded context window, the error says so instead of retrying.

Results from a different (especially smaller) model will differ -- it may extract less,
or judge "does this overreach?" differently -- so re-check findings before trusting them.
Keep such runs in a separate `--projects-dir` so they don't mix with your normal results.

## Running the tests

```
./.venv/Scripts/python.exe -m pytest
```

The test suite runs entirely offline against a scripted fake AI client -- no API key
needed and no cost.

## Manual smoke test against the real API

Not part of the automated test suite (it spends real API credits), but worth doing
once after setup or after changing the prompts:

1. `python -m triage init scratch-project --name "Smoke Test"`
2. Edit `scratch-project/project.yaml` with 1-2 real entities/indicators you care about.
3. Drop 2 real short reports into `scratch-project/reports/`.
4. Add your API key to `scratch-project/.env`.
5. `python -m triage run --project scratch-project`
6. Inspect `scratch-project/triage.db` and `scratch-project/exports/*.csv` -- do the
   relevance calls and datapoints look reasonable?
7. Check the `llm_calls` table (e.g. `SELECT * FROM llm_calls;` in a SQLite browser) --
   the second document processed in each stage should show
   `cache_read_input_tokens > 0`, confirming prompt caching is working.

## Notes on scale and cost

- One AI call per document per stage (relevance, then extraction for relevant
  documents only, then verification for documents with new datapoints) -- so roughly
  2-3 calls per relevant document and 1 per not-relevant one. (An optional keyword
  pre-filter -- `keyword_prefilter: true` in `project.yaml`, or `TRIAGE_KEYWORD_PREFILTER=1` --
  skips the call for any report that lacks your entity's name or an alias word for word.
  It's cheaper for very large batches but silently misses variant spellings such as
  "Hezbollah" for "Lebanese Hezbollah", so it's off by default; anything it skips is
  always listed under "Not used" on the Findings tab.) Calls within a stage run
  concurrently (8 at a time by default; set `model.max_concurrency` in `project.yaml`,
  or `--max-concurrency` on the CLI, and lower it if you hit rate limits).
- On top of that: one summary call per indicator whose set of findings changed since its
  last summary, and one call each time you click
  "Write the report"/"Regenerate" for an indicator report. Findings extracted by an older
  version without an event date get one dating call per report, once. New findings already
  carry their date, so that pass does nothing for them.
- Reruns skip documents already processed at each stage, so an interrupted run (or
  Ctrl-C) can just be restarted -- use `--force` to reprocess everything instead.
- In the web app, the default review-before-continuing pause (see "Review before
  extracting" above) doesn't reduce relevance calls -- every retrieved report still
  gets one -- but it's the checkpoint before extraction and verification, the two
  priciest stages. It can only add reports, not remove them: "Ask the model" and
  "Include anyway" send more reports on, but there is no way to drop a report the model
  judged relevant, so every one of those still gets its extraction and verification
  calls.
- Once you've confirmed/dismissed some findings, `triage score` shows how well the
  pipeline's verdicts matched your decisions (see "Checking accuracy" above). What
  isn't built yet is scoring against a hand-labeled sample of *documents*, which is
  the only way to measure findings the pipeline missed.
