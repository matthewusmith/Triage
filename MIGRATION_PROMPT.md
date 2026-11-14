# Prompt: merge the new Triage version into the org-network copy

> **Matt -- how to use this file**
>
> 1. On the org machine, unzip `Triage-port.zip` into a **new** folder next to the
>    existing copy. Do not unzip it on top of the old copy.
> 2. Fill in the two paths below.
> 3. Open your coding assistant in the parent folder of both copies and tell it:
>    "Read `<NEW>/MIGRATION_PROMPT.md` and follow it."
> 4. It will stop after Phase 1 and show you a list of the org integrations it found.
>    Check that list carefully before you let it continue. That list is the point of
>    this whole exercise.
>
> Once the port is done and working, delete this file.

```
OLD (existing org copy, has the working network hookups): {{FILL_IN path}}
NEW (unzipped from Triage-port.zip, newer app code):     {{FILL_IN path}}
```

---

You are merging two copies of **Triage**, a Python 3.11+ / Flask / vanilla-JS tool. It
uses an LLM to triage press reports for relevance to tracked entities, extract
quote-grounded findings, verify them, and show them in a local web app. Each project's
data lives in its own SQLite `triage.db`.

- **NEW** is the newer version of the app. **Its code wins everywhere**, except in the
  places listed next.
- **OLD** is an older version already running on this network. Someone changed it to
  work here: for example the LLM endpoint, the news-search source, database
  connections, auth, proxy or certificate settings, and package sources. **Those
  network integrations ("hookups") are critical and must survive.** NEW knows nothing
  about them. It still calls the public Anthropic API and Tavily.

Your job is to produce a copy that has NEW's code with OLD's hookups re-applied, and
that is verified working on this network.

## Ground rules

- **Never modify OLD.** It is the reference and the rollback. Do all work in a third
  folder, `MERGED`, which starts as a copy of NEW. Put it next to the other two unless
  Matt says otherwise.
- **Never print, copy into chat, or commit secret values.** List `.env` *keys* only,
  never their values. Copy OLD's `.env` into MERGED as a file, without echoing it.
- **Back up before touching data.** Before any MERGED code opens an existing OLD
  `triage.db`, copy it to `triage.db.bak-<date>`. Opening a DB with the new code
  migrates its schema, and that migration only adds things.
- **Re-apply hookups into NEW's files. Don't copy OLD files over them.** The boundary
  files (`triage/llm/client.py`, `triage/llm/prompts.py`, `triage/db/store.py`,
  `triage/webapp/app.py`, `triage/webapp/jobs.py`) changed substantially in NEW. Copying
  an OLD file over one of them silently deletes new features.
- **Ask, don't guess.** If a hookup's purpose is unclear, or OLD and NEW conflict in a
  way these rules don't settle, stop and ask Matt. A wrong guess about a network
  integration fails quietly in production, not loudly in a test.
- Keep the change scoped. Don't refactor, rename or "clean up" anything else.

## Phase 1 -- Inventory OLD's hookups (read-only, then STOP)

### Isolate what was changed for this network

Find the version OLD started from, so you can separate org edits from ordinary app
changes.

- **If OLD has a `.git` folder:** run `git -C OLD log --oneline` and `git -C OLD status`.
  The org edits are its uncommitted changes plus any commits not in the list below.
- **If it doesn't:** NEW's full history is in `_history/triage.bundle` inside the zip.
  Run `git clone _history/triage.bundle HISTORY`. Then diff OLD's `triage/` folder
  against each commit below (`git -C HISTORY checkout <hash>`) and pick the commit with
  the smallest diff as OLD's base. What's left in that diff is the org edits.

Commits in NEW's history, oldest first:

| Commit | What it was |
|---|---|
| `7bbbbd6` | Initial commit |
| `b908ca4` | Scale pipeline for volume, search-history sidebar |
| `78a1568` | Ad-hoc report Q&A chat, new-machine setup docs |
| `6990ff3` (merged as `cad6397`) | Report-first review, Screening tab, local-model support, accuracy scoring |
| `fa55a18` (merged as `70e65af`) | Harden results/report UI, document Chat |
| `70eff06` | Coverage check, event dating, indicator reports, UI and store updates |
| `30910df` and later on branch `port-to-org` | Port cleanup, docs, this prompt |

If nothing matches closely, say so and do a full manual read of OLD instead. Don't
assume.

### Look for these specifically

Search all of OLD, not only the diff. Include files that don't exist in NEW and files
outside `triage/`.

- **LLM access:** client construction, base URL, auth headers or tokens, API version
  params, SDK choice (Anthropic vs. OpenAI-compatible vs. something else), model names
  in `triage/config.py`, `triage/webapp/projects.py` and
  `triage/scaffold/project_template.yaml`, timeouts, and any custom retry or error
  handling.
- **News search:** what replaced or supplements Tavily in
  `triage/ingestion/tavily_search.py`: endpoint, auth, request and response field
  mapping.
- **Database:** whether OLD still uses per-project SQLite through `TriageStore`
  (`triage/db/store.py`), or connects to anything else (a server DB, a shared path, a
  connection string). Note any schema changes OLD made.
- **Network plumbing:** proxy settings (`HTTPS_PROXY`, `NO_PROXY`), custom CA bundles
  (`REQUESTS_CA_BUNDLE`, `SSL_CERT_FILE`, an `http_client`/`verify=` argument),
  internal pip index (`pip.conf`/`pip.ini`, `--index-url` in requirements), and
  extra dependencies in `requirements*.txt`.
- **Configuration:** every environment variable OLD reads (search for `os.environ` and
  `getenv`), and the *key names* in OLD's `.env` and `.env.example`.
- **Running and deployment:** start scripts, service or scheduled-task definitions,
  host/port binding (NEW binds to `127.0.0.1` only and has no login), any added
  authentication, reverse proxy config, and logging destinations.
- **Data on disk:** where OLD's project folders and `triage.db` files live, and roughly
  how many there are.
- **Version control and CI:** OLD's git remote (`git -C OLD remote -v`), branch, and any
  CI or pipeline files. MERGED starts as a plain copy of NEW with no `.git`, so ask Matt
  how MERGED should be versioned, for example as a new commit on OLD's repo or branch.

### Deliverable, then STOP

Give Matt a table with one row per hookup:

| # | Hookup | Where in OLD (file:line) | What it does | Where it goes in MERGED | Risk / open question |

Below the table, list anything you couldn't classify. **Then stop and wait for Matt to
confirm or correct the list.** Don't start Phase 2 until he does.

## Facts about NEW (checked against the code when this prompt was written)

Use these to place each hookup. Re-read the files yourself before editing; this is a map,
not a substitute.

**LLM boundary: `triage/llm/client.py`.** This is the only module that calls the SDK.
- `get_client()` returns `anthropic.Anthropic()`, which reads `ANTHROPIC_API_KEY` and
  `ANTHROPIC_BASE_URL` from the environment. `.env` is loaded once by `triage/env.py`,
  and shell values win over `.env` values.
- `request_with_retries(client, *, model, system, messages, tool, parse, label, ...)`
  forces exactly one tool call through `client.messages.create(..., tools=[tool],
  tool_choice={"type":"tool","name":...})`. It retries on truncation
  (`stop_reason == "max_tokens"` doubles the token limit), on schema-validation failure
  (feeds the error back as an `is_error` `tool_result`), and on 429/5xx (backoff with
  jitter, honors `Retry-After`). It fails fast on a context-window overflow (see
  `_is_context_overflow`, which matches one server's error text). It raises
  `LLMCallFailure` when retries run out, and every pipeline stage catches that per
  document. Keep that behavior.
- `request_chat_reply(...)` is the same call without a forced tool. It backs the web
  app's Chat tab.
- **Callers (more than in OLD):** `triage/pipeline/relevance.py`, `extraction.py`,
  `verification.py`, `summarization.py`, **`dating.py` (new)** and **`reports.py`
  (new)** call `request_with_retries`. `triage/webapp/app.py` calls
  `request_chat_reply`. `get_client()` is called from `triage/cli.py`,
  `triage/webapp/jobs.py` and `triage/webapp/app.py` (the Chat endpoint). If OLD changed
  these function signatures, every one of these callers is affected.
- **`triage/llm/prompts.py` uses Anthropic-specific shapes.** It has **six** tool
  builders (`build_relevance_tool`, `build_extraction_tool`,
  `build_verification_tool`, `build_dating_tool`, `build_report_tool`,
  `build_summary_tool`), each returning `{"name","description","input_schema"}`. It
  also marks system blocks with `cache_control: {"type":"ephemeral"}` (Anthropic prompt
  caching, around line 42). If OLD moved to a non-Anthropic API, apply OLD's envelope
  conversion to all six tools, including the two OLD never had, and handle
  `cache_control` the way OLD did.
- If the org endpoint is OpenAI-compatible, the usual translation is:
  - system goes in as a `{"role":"system"}` message
  - `tools=[{"type":"function","function":{name,description,parameters}}]`
  - the tool call comes back at `choices[0].message.tool_calls[0].function.arguments`
    (a JSON **string**)
  - truncation is `finish_reason == "length"`
  - usage fields are `prompt_tokens`/`completion_tokens`

  Follow OLD's actual implementation over this list wherever they differ.
- `TriageStore.log_llm_call()` in `triage/db/store.py` reads `input_tokens`,
  `output_tokens`, `cache_read_input_tokens` and `cache_creation_input_tokens` off the
  usage object with `getattr`, so missing fields become NULL. Adjust it only if OLD's
  usage shape needs mapping.

**Search boundary: `triage/ingestion/tavily_search.py`.** This is the only module that
calls Tavily, through `urllib`. It reads `TAVILY_API_KEY`.
- Other modules import these names from it, so keep them all exported with the same
  signatures. If OLD renamed the module, add aliases rather than editing callers:
  - `triage/cli.py`: `DEFAULT_MAX_RESULTS`, `TavilySearchError`, `resolve_date_params`,
    `search_entity_into_reports`
  - `triage/webapp/jobs.py`: `TavilySearchError`, `search_entity_into_reports`
  - `triage/webapp/app.py`: `DEFAULT_MAX_RESULTS`, `TavilySearchError`,
    `parse_report_header`, `resolve_date_params`
  - **`triage/report_info.py` (new)**: `parse_report_header`
- Each search result becomes a `.txt` file in the project's `reports/` folder with a
  small header (URL, title, published date) that `parse_report_header` reads back. The
  web app now shows that header in several places, so keep the format the same, or
  update the writer and the parser together.

**Database: `triage/db/store.py`.** This is per-project SQLite.
- `_migrate()` runs on every open. It re-runs the `CREATE ... IF NOT EXISTS` schema
  (adding new tables such as `search_runs`), then adds these columns if missing:
  `relevance_verdicts.verdict_source`, `relevance_verdicts.prior_source`,
  `relevance_verdicts.overridden_at`, `analyst_review.source` and
  `datapoints.event_date`.
- Existing OLD databases should open and upgrade automatically, but test this on a
  backup copy first. If OLD's schema has org-specific additions, or OLD doesn't use
  SQLite, stop and ask Matt.

**Config and environment variables in NEW:**
- `ANTHROPIC_API_KEY`, `ANTHROPIC_BASE_URL`, `TAVILY_API_KEY`
- `TRIAGE_MODEL`, which overrides `model.name`
- `TRIAGE_MAX_CONCURRENCY`
- `TRIAGE_KEYWORD_PREFILTER`

The default model name is `claude-sonnet-5`. It appears in `triage/config.py`,
`triage/webapp/projects.py` and `triage/scaffold/project_template.yaml`. The web app
rewrites each project's `project.yaml` on every search, so a model name the org
gateway needs must be in `projects.py` (or set through `TRIAGE_MODEL`), not only in an
existing `project.yaml`.

**Tests:** `pytest` runs fully offline. The baseline on the source machine is **232
passed**.
- Tests import `FakeClient` (and `fake_rate_limit_error`/`fake_server_error`) directly
  from `tests/fake_anthropic.py` and pass it in as the client. `tests/conftest.py` only
  isolates environment variables.
- Several tests assert Anthropic-shaped behavior (`tests/test_client_retries.py`,
  `tests/test_concurrency.py`, the pipeline tests, and `tests/test_indicator_report.py`,
  which is new). If OLD switched SDKs, these need the same adaptation OLD gave its own
  tests, so the count may change. Explain any difference from 232.
- If OLD has its own test double (for example a fake OpenAI client), list it in the
  inventory and reuse it rather than writing a new one.
- Search tests are in `tests/test_tavily_search.py`.

**Removed from NEW on purpose (don't restore from OLD unless it was an org hookup):**
`start-local.ps1` (LM Studio launcher), `notebooks/`, `design/`, `.impeccable/`, and
`jupyterlab` in `requirements-dev.txt`.

## Phase 2 -- Build MERGED (after Matt confirms the inventory)

1. Copy NEW to `MERGED`, leaving out `_history/`.
   Create its `.venv` the way OLD installs packages (OLD's pip index or
   proxy, if any). Run `pytest` before changing anything, and expect 232 passed.
   - If it fails because of the environment (for example, the `anthropic` package isn't
     available from the org index), don't stop. Record which tests fail and why, port the
     LLM client first, then continue. 232 is the baseline from the source machine.
   - If it fails for any other reason, stop and report.
2. Re-apply each confirmed hookup, one at a time, into NEW's version of the file the
   inventory pointed to. After each LLM or search change, update the matching offline
   test fakes (`tests/fake_anthropic.py`, `tests/test_tavily_search.py`) so tests still
   run with no network access, and re-run `pytest`.
3. Add any extra dependencies OLD needed to `requirements.txt`.
4. Copy OLD's `.env` into MERGED without displaying it. Compare its *key names* against
   what MERGED's code now reads, and report any missing or unused keys. Update
   `.env.example` with the org key names, empty and with comments.
5. Update `README.md` so its setup sections (keys, endpoints, outbound hosts, "Get the
   code", smoke test) describe this network's setup instead of the public
   Anthropic/Tavily one. Mention Tavily only if it's still used. Rename user-facing
   "Tavily" wording, such as the CLI help in `triage/cli.py` (`"Fetch news via Tavily
   into reports/"`), only if the source changed.

## Phase 3 -- Verify

1. `pytest`: all tests pass offline. Report the count. It should be 232 plus any tests
   you added.
2. **Live check of every inventoried hookup.** For each row in the table, show evidence
   that it works in MERGED: a real LLM call, a real search, a DB connection, and so on.
3. **End-to-end smoke test** on a throwaway project, following README's "Manual smoke
   test against the real API" with 2-3 real reports. Then run
   `SELECT stage, input_tokens, output_tokens FROM llm_calls;` and confirm the token
   counts are non-null.
4. **Existing data:** copy one or two of OLD's real project folders into a scratch
   location, start MERGED's web app against them
   (`python -m triage webapp --projects-dir <scratch> --port <free port>`), and confirm
   they open, migrate, and show their findings.
   - Don't point MERGED at project folders that are still inside OLD, or that OLD is
     still serving. Opening them migrates their databases, which would change OLD's
     data while OLD is supposed to be untouched.
   - At cutover, either copy the real project folders out to MERGED's projects
     directory, or migrate them in place after OLD is stopped and the backups exist.
     Ask Matt which.
5. Report back:
   - the final hookup table with a "verified how" column
   - test counts
   - anything you couldn't verify
   - the exact cutover steps you recommend

## Phase 4 -- Cutover (only when Matt says go)

Have MERGED take over OLD's place, using whatever start method or service OLD used.
Keep OLD untouched for at least a few weeks as a rollback. Don't delete OLD, the DB
backups, or `HISTORY`; Matt decides when those go.

## Out of scope

- No changes to the pipeline logic (`triage/pipeline/*.py`), the frontend
  (`triage/webapp/static/*`), `triage/schema.py` or the grounding/screening logic,
  unless a hookup truly requires it. If one does, stop and explain why first.
- No new features, no refactors, and no dependency upgrades beyond what the hookups
  need.
