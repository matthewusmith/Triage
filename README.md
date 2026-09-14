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

This ingests, triages, extracts, and verifies in one go. Or run the stages one at a
time: `ingest`, `relevance`, `extract`, `verify` (each takes `--project`, and
`--limit N` / `--force` to reprocess).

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

The results screens mirror the CSV columns above -- an overview with a roll-up
summary per indicator (a small extra AI call synthesizing that indicator's findings,
hedged the same way the pipeline hedges everything else), a filterable findings
table, and a report reader with the exact quote highlighted in the source text. You
can mark each finding confirmed/dismissed with your own notes as you go (saved in
`triage.db`, separate from the pipeline's own verification call), upload your own
report files alongside a search, and export a zip of the same three CSVs from the
Overview screen.

Requires `ANTHROPIC_API_KEY` and `TAVILY_API_KEY` in the `.env` of whichever
directory you run this command from (same lookup the CLI already uses).

## Running the notebook (no command line needed)

If you're not comfortable with the command line, open `notebooks/phase1_walkthrough.ipynb`
in Jupyter Lab instead -- it walks through the same steps interactively:

```
./.venv/Scripts/python.exe -m jupyter lab
```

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

- Documents are processed sequentially, one AI call per document per stage (relevance,
  then extraction for relevant documents only, then verification for documents with
  new datapoints) -- so roughly 2-3 calls per relevant document, 1 call per
  not-relevant one. Hundreds of documents will take a while; there's no concurrency
  in this version.
- Reruns skip documents already processed at each stage, so an interrupted run (or
  Ctrl-C) can just be restarted -- use `--force` to reprocess everything instead.
- There's no built-in accuracy scoring yet (comparing results against a hand-labeled
  sample) -- that's a natural next addition once you have real results to calibrate
  against.
