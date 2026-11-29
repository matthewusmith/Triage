# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Research analysts and researchers tracking specific entities (cartels, terrorist
groups, criminal organizations, or any organization of interest) through press
reporting -- including analysts without coding skills. The intended audience is a
team or organization: each analyst runs their own local copy of Triage (their own
process, their own SQLite database, their own API keys) rather than sharing one
hosted instance. The person building Triage is currently also its only user, but the
product is meant to be handed to other analysts as-is, not rearchitected for
multi-tenancy first.

## Product Purpose

Triage turns hundreds of unstructured press reports into a small set of
evidence-grounded, reviewable findings about entities and indicators a researcher
defines. It exists to replace manual read-everything triage: a researcher defines
entities (with aliases) and indicators (the things they want to know about each
entity) once, and Triage searches recent press coverage (via Tavily), decides which
documents are relevant, extracts findings, and checks each one twice before showing
it to the analyst. Success is an analyst going from "hundreds of articles" to a
reviewed, exportable set of findings -- each carrying enough evidence and trust
signal that they can decide for themselves how much to rely on it -- in one sitting.

## Positioning

Unlike a naive "summarize these articles with an LLM" tool, Triage never presents a
finding without two independent, visible trust checks: a deterministic
substring/fuzzy match confirming the extracted quote actually appears in the source
document (`grounding_status`), and a second LLM pass that checks whether the
finding's assessment is a fair reading of that quote or overreaches it
(`verification_status`: supported / overstated / unsupported). Nothing is silently
dropped -- a finding with a fabricated quote or an overstated conclusion still shows
up, flagged, rather than being filtered out or fixed invisibly. This is what lets an
analyst working through volume trust the tool's flags instead of re-reading every
source themselves.

## Operating Context

An analyst's session: enter a group name, optional aliases, one or more indicators
(a name plus a description of what counts as evidence), and a required search
timeframe (a relative preset or an explicit date range) into the web app's search
form. Submitting kicks off a background pipeline run: Tavily search -> ingest ->
relevance triage -> (by default) a pause for the analyst's review -> extraction ->
verification -> event dating -> an indicator-level roll-up summary. The pause exists
so the analyst sees what the model judged relevant, and why, before the pipeline
spends its two costliest passes (extraction, verification) on it -- a master-detail
screen (report list left, reading pane right) ending in a "Continue" the analyst
clicks when satisfied. "Ask the model"/"Include anyway" are offered there for reports
the model left out; using one is itself the analyst acting on the review, so it also
runs the rest of the pipeline through to done, the same as "Continue". A per-search checkbox on the form skips the pause for an analyst who'd
rather the run go straight through, as it always used to. The analyst then works
three tabs. The Overview has one tab per indicator, the selected indicator's sourced
report (or, before one is written, its synthesized summary sentence), a "Start
reviewing" button, and a coverage check on the reports that weren't used. The
Findings tab works like a mail client: a list of reports on the left (filterable by
indicator, verification status and the analyst's own review status, and sortable),
and the open report on the right with every finding's quote highlighted in the
article and its findings grouped by indicator beside the text, where the analyst
confirms or dismisses them (with an optional note) and moves on to the next
indicator or report. The same list switches to "Not used" to show every retrieved
report that produced no findings -- including the ones the model excluded -- with its
reasoning, and lets the analyst send a wrongly excluded report back through the
pipeline (the same mechanism the pre-continue review pause uses). The Chat tab
answers free-form questions over the retrieved reports with citations. An analyst can
also upload their own report files (.pdf/.txt/.md) alongside a Tavily search. A session ends with exporting the reviewed results as CSVs (one row
per finding, plus two relevance-summary files) for further analysis outside the tool.
The same workflow exists as a CLI (`triage init/search/ingest/run/export/status`) for
scripting or non-web use -- there, running stages one at a time (`ingest`,
`relevance`, `extract`, `verify`) is the equivalent of the web app's review pause.

## Capabilities and Constraints

- Backend: Python, a SQLite database per research project (documents, relevance
  verdicts, datapoints/findings, LLM call log, analyst review state, cached
  indicator summaries).
- One project directory per tracked group, auto-created by the web app from the
  group name; the analyst never manages "projects" directly.
- Each pipeline pass (relevance, extraction, verification) runs its per-document LLM
  calls concurrently (`model.max_concurrency` in `project.yaml`, default 8), with
  jittered rate-limit backoff -- reruns skip already-processed documents unless
  forced, so an interrupted run can just be restarted. A document whose call fails
  after retries is left unprocessed (not dropped) and is reported on the run, so
  running the search again retries it.
- Background pipeline runs execute on an in-memory job registry (daemon threads),
  polled by the frontend -- appropriate for one local analyst at a time, not a
  durable multi-user queue. Only one run per project at a time: a second search or
  upload for a project that's already running is refused (HTTP 409). A run paused for
  the analyst's relevance review frees that slot immediately -- it isn't "running"
  while waiting on a person -- so an "Ask the model"/"Include anyway" recheck or the eventual "Continue"
  isn't blocked behind its own pause.
- Requires `ANTHROPIC_API_KEY` and `TAVILY_API_KEY` per local install; no built-in
  auth, accounts, or multi-tenant data separation, by design (see Users).
- Indicator names must be identifier-safe (letters/digits/underscore) at the config
  layer; the web UI's human-readable labels are slugified/prettified at the
  boundary.
- Relevance screening asks the model about every retrieved report by default. An optional
  keyword pre-filter (off by default) skips reports that lack the entity's name/aliases
  verbatim; it saves calls but misses variant spellings, and whatever it skips stays visible
  and recoverable under "Not used" on the Findings tab. Editing indicators does not re-judge reports that
  already have a verdict (they're flagged as judged against an earlier indicator list).
- `triage score` measures how often the analyst's own confirm/dismiss decisions
  agree with the pipeline's verdicts (precision of surfaced findings, with confidence
  intervals; auto-confirmed findings are excluded as circular). It cannot measure
  recall or relevance-triage accuracy, since analysts only ever see what was
  surfaced -- that needs a hand-labeled sample of documents, which doesn't exist yet
  and is a known, intentional gap for now.
- Sourced indicator reports, written on demand: a bottom line, themed claims, conflicts,
  gaps and a timeline, where every claim cites finding ids. Citations of findings the model
  wasn't shown are rejected. Each claim's displayed confidence is the lower of the model's own
  rating and a ceiling computed from the cited evidence, recomputed at read time. Findings
  carry an `event_date` (when the event happened, not when it was published). Findings
  extracted before that field existed are dated by a one-off backfill pass.
- A coverage check on the Overview flags excluded reports that look like unfair exclusions.
  Examples are pre-filter skips caused by a different spelling of the entity, and "not
  relevant" verdicts on reports that name the entity many times.

## Evidence on Hand

Real end-to-end runs exist against the Sinaloa Cartel and other groups (web-app project
directories on the development machine, not shipped with the code) -- genuine Tavily search results and Anthropic-graded
findings, including real examples of `overstated` verdicts the pipeline correctly
flagged (e.g. a quote hedged with "believed to be" whose extracted assessment stated
it as settled fact). No fabricated testimonials, benchmarks, or customer references
exist or should be introduced.

## Product Principles

1. Never hide a flagged finding -- grounding and verification failures stay visible
   with their reasoning attached; the analyst decides, the tool doesn't filter.
2. Every claim on screen traces to a real quote in a real source document the
   analyst can open and re-read in context.
3. The analyst is the primary audience for craft, not a developer -- no CLI
   knowledge, no code, no notion of "projects" should be required to search, review,
   and export.
4. Distributed, not centralized -- each analyst's install is self-contained (own
   data, own keys, own process); the product does not assume or require a shared
   backend.

## Accessibility & Inclusion

No accessibility standard has been established as a requirement yet.
