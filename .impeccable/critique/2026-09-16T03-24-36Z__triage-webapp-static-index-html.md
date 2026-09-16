---
target: critique the Triage app's UI
total_score: 25
max_score: 40
na_heuristics: 
p0_count: 1
p1_count: 3
target_identity: "file:C:\\Users\\matth\\Documents\\Triage\\triage\\webapp\\static\\index.html"
target_fingerprint: "sha256:af609e12aa708c9b0c71f562629d29eb45c497dda53946842d3d0512a75a99f6"
target_path: "C:\\Users\\matth\\Documents\\Triage\\triage\\webapp\\static\\index.html"
timestamp: 2026-09-16T03-24-36Z
slug: triage-webapp-static-index-html
closed: true
---
Method: dual-agent (Assessment A: independent design review · Assessment B: detector + tooling evidence — run as two isolated, parallel sub-agents with no visibility into each other's output)

## Design Health Score

| # | Heuristic | Score | Key Issue |
|---|-----------|-------|-----------|
| 1 | Visibility of System Status | 2 | Pipeline stage text exists but no progress bar/ETA for a documented multi-minute sequential run; filter/sort clicks show no in-flight state |
| 2 | Match System / Real World | 4 | "Indicators," "grounded," "supported/overstated/unsupported," the highlighter-pen metaphor genuinely fit an analyst's mental model |
| 3 | User Control and Freedom | 3 | Back/prev/next/Escape all work; "select all" is silently page-scoped (max 50) with no disclosure it isn't "select all matching filter" |
| 4 | Consistency and Standards | 2 | Confirm/Dismiss buttons and the review-status dot both violate DESIGN.md's own stated rules; raw hex literals duplicate documented tokens instead of referencing them |
| 5 | Error Prevention | 3 | Timeframe validation gates submit, but indicator count doesn't (can submit with zero indicators) and duplicate aliases aren't blocked |
| 6 | Recognition Rather Than Recall | 2 | Findings tab stacks 4 visually-identical chip rows (3 filters + 1 sort) with no labels distinguishing them |
| 7 | Flexibility and Efficiency | 3 | Real, visible keyboard accelerators (j/k, c/d, Esc) with on-screen hints — genuine credit — but filters reset on every project switch and page size is fixed |
| 8 | Aesthetic and Minimalist Design | 3 | Overview and Report Reader are restrained; Findings tab stacks 4 chip rows + 2 conditional bars + upload control at equal visual weight |
| 9 | Error Recovery | 2 | Errors surface as raw `err.message` with no guidance; a failed background job can go completely unreported (see P1 below) |
| 10 | Help and Documentation | 1 | No glossary/tooltip anywhere for "grounding" or "supported/overstated/unsupported," despite the audience explicitly including non-technical analysts |
| **Total** | | **25/40** | **Acceptable — solid foundation, several fixable gaps before this is ready to hand to a non-technical analyst** |

All 10 heuristics were genuinely scored (none marked n/a) — this is an Operate-mode working tool, so Flexibility/Efficiency and Help/Documentation apply in full.

## Design Specificity Verdict

**Mixed, and the split is legible by screen.** The Overview tab and the Report Reader are genuinely authored for this product: the sticky 320px margin-note beside the reading column, the literal cited quote highlighted in place via `<mark>` (not a generic "citation" badge), the serif/sans "Two Voices" split enforced even inside a data table, and the auto-triage reassurance copy all tie directly to the product's core claim — every finding traces to a real quote you can see highlighted in place. That's not swappable with another SaaS category without rewriting the mechanism, not just the labels.

The Findings tab and the new Sidebar are the opposite: strip the copy and the Findings tab is a generic admin data-grid (checkbox column, filter-chip row, sort-as-chips, bulk-action bar, paginated table), and the Sidebar is a generic "recent items" nav rail with expandable history, skinned in cream/navy. Given the product's own framing — going from "hundreds of articles" to reviewed findings "in one sitting" — the highest-traffic screen for that exact task is also the least product-specific one in the app.

**Deterministic scan (Assessment B):** 41 raw hits from the bundled detector across `index.html`, `app.js`, and `styles.css` — 37 `design-system-font-size`, 2 `design-system-color`, 1 `cream-palette`, 1 `design-system-radius`. After checking each against DESIGN.md's actual documented ranges (not just its single-value frontmatter tokens, which the detector matches literally): **38 of 41 are false positives.** The `cream-palette` hit is DESIGN.md's own named, intentional `reading-room-cream` token — the entire design's stated creative north star. 36 of the 37 font-size hits fall inside DESIGN.md's documented prose ranges (Headline 32–34px, Title 22–28px, Body-Serif 16–17px, Body-Sans 13–15px, Label 11–13px); the detector only checks against the single frontmatter number per role and has no way to see the prose ranges.

**Three findings are genuine, undocumented drift**, and they sharpen — with concrete file:line evidence — the general "raw hex literals bypass tokens" pattern Assessment A flagged independently from the code itself:
- `styles.css:170` `.key-hint { font-size: 10px }` — below the documented Label floor (11px). A one-off keyboard-hint badge sized smaller than any ramp step.
- `styles.css:64` `#cfc7b8` — the metadata-line color on an *active* (inverted) sidebar row. DESIGN.md explicitly specifies Ledger Cream text for this exact inverted state (and the sibling rule one line above correctly uses it for the entity name); this value matches no documented token.
- `styles.css:147` `#8A8069` — the `.finding-quote` italic color. No documented token is this color; closest neighbors (Faded Ink, Pencil Faint) are visibly different.

One more is borderline: `styles.css:151` `.report-body mark { border-radius: 2px }` is below DESIGN.md's smallest documented radius step (4px) — a small, defensible exception (an 4px+ radius would look odd on a short inline highlight) but technically undocumented.

**Visual overlays:** not available — no browser automation tool exists in this session, so no live-page injection or screenshot evidence was attempted. Everything above is grounded in direct source reading, not live rendering.

## Overall Impression

The two screens that carry this product's actual differentiating claim — the report reader and the overview — are its best work. The screen that carries its actual *daily-use* claim — reviewing at volume — is its weakest, both visually (a generic, overloaded data-grid) and functionally (a P0-severity default-state risk sits on the very first screen an analyst sees). The single biggest opportunity is closing the design-system's own rules against itself: DESIGN.md already prescribes the fix for the two most consequential issues found (Confirm/Dismiss should be `button-primary`; the review dot should never carry meaning by color alone) — this isn't a case of the system being wrong, it's a case of the shipped code not fully following its own documented rules yet.

## What's Working

1. **The margin-note report reader.** A sticky 320px annotation column beside a serif reading pane, with the exact cited quote highlighted in place via `<mark>`. This puts the product's central trust claim — every claim traces to a real quote — directly on screen rather than leaving it implicit in the pipeline's back end.
2. **Auto-triage's reassurance copy.** "Exact quote match + independently supported verdict. Always reviewable and reversible." sits at exactly the moment trust anxiety peaks (delegating a confirm decision to automation) and answers it specifically rather than generically.
3. **The progressive-review banner.** A well-targeted response to the pipeline's own documented architectural constraint (no concurrency, multi-minute runs) — it converts dead wait time into review time instead of leaving the analyst staring at a spinner.

## Priority Issues

**[P0] The search form's default state is a live, submittable real search, not a blank form.** `groupName` defaults to `'Sinaloa Cartel'`, `aliases` to `['Cártel de Sinaloa', 'Federación']`, and all 6 `DEFAULT_INDICATORS` are pre-filled — this is live input value, not placeholder text, indistinguishable from something the analyst actually typed. Nothing gates the submit button on indicator count or on whether these are the defaults versus real input. A first-timer who doesn't read carefully can click "Search press reporting →" untouched and kick off a real, billed Tavily/Anthropic search against a specific, sensitive example entity instead of their own.
**Why it matters**: this is the very first screen every analyst sees, and the failure mode is a real external API call against a real (and sensitive) named entity, not a cosmetic mistake.
**Fix**: default `groupName`/`aliases` to empty with placeholder text; if the six starter indicators are worth keeping as a template, make that an explicit opt-in ("Load example indicators") rather than baked into the app's actual submit-ready state.
**Suggested command**: `/impeccable onboard`

**[P1] The highest-stakes, most-repeated action in the product has the weakest button.** DESIGN.md explicitly names "Confirm & next" as an example of `button-primary` (filled Ledger Navy), and states the rule "keep exactly one filled Ledger Navy action visible per screen." The shipped Report Reader instead renders Confirm/Dismiss with fully custom inline styles — white background, light-tan outline — that only pick up color *after* a decision is already made. On first view of any unreviewed finding (the common case), both buttons look like the system's weakest treatment, and the screen where the product's core work happens ends up with zero filled-navy actions.
**Why it matters**: the app's own visual language (search screen, "Start reviewing →") trains an analyst to look for the filled navy button as "the thing to do here" — the Report Reader breaks that exact pattern at the moment it matters most.
**Fix**: give the default/neutral state of Confirm and Dismiss primary-button visual weight (equal weight between the two is fine — falling back to the weakest style for both is not).
**Suggested command**: `/impeccable polish`

**[P1] A failed background job can be completely invisible.** `pollJob`'s error branch sets `state.submitError` and re-renders, but that value is only ever displayed inside the search screen. Once an analyst has followed the "review while running" progressive banner into the results view, a job that errors out mid-run leaves no banner, no toast, nothing — the analyst has no way to learn the run failed and their finding set is incomplete.
**Why it matters**: this is the product's own core trust principle — "never hide a flagged finding" — failing one level up: the run's own failure gets hidden, and a silent partial result looks identical to success in a trust-grounded tool.
**Fix**: route job errors through the toast unconditionally, or add a persistent "this run didn't finish" banner tied to job state regardless of current view.
**Suggested command**: `/impeccable harden`

**[P1 — accessibility] The "brighter, more legible" analyst-decision colors fail contrast where the muted pipeline-verdict colors pass.** Computed against WCAG 2.1: Confirmed Green on its wash ≈2.9:1 (fails even the 3:1 large-text floor), Dismissed Red on its wash ≈4.0:1 (fails the 4.5:1 normal-text minimum at the 12px sizes these are actually used at). The muted Verified Sage/Caution Amber pair, by contrast, both clear 4.5:1+. The pair DESIGN.md deliberately made brighter for immediacy is, for a low-vision user, the less legible one.
**Why it matters**: the colors specifically meant to carry the analyst's own decision — arguably the most important signal in the review workflow — are the ones least likely to be readable.
**Fix**: darken the confirmed/dismissed foreground colors (or lighten their washes) until both clear 4.5:1 at the sizes actually used.
**Suggested command**: `/impeccable audit`

**[P2 — accessibility] Icon-only controls inconsistently lack accessible names.** The sidebar's expand-chevron and menu-toggle both carry `aria-label` — the pattern exists in this codebase — but the alias/indicator remove buttons, the Report Reader's prev/next pager, and the Findings-table pagination buttons are all bare icon buttons with no `aria-label`; a screen reader announces only "button." Relatedly, the review-status dot carries its meaning by color alone with text only in a `title` attribute (unreliably announced, invisible without a mouse) — directly against DESIGN.md's own stated rule that color never carries meaning alone, and redundant with the compliant status pill already next to it in the same row.
**Why it matters**: this is an inconsistency the codebase already knows how to fix correctly in one place (the sidebar) and simply didn't apply everywhere.
**Fix**: add `aria-label` to every icon-only control; drop the review-status dot or give it a real visible label.
**Suggested command**: `/impeccable audit`

## Persona Red Flags

**Jordan (Confused First-Timer)** — most relevant given the product's explicit non-technical-analyst audience.
- Opens the app to a fully pre-filled, submittable "Sinaloa Cartel" search (the P0 above) with no visual cue distinguishing it from a form she's expected to fill in herself.
- Sees "3 supported · 1 overstated" on an indicator card with zero explanation of what those words mean for how much to trust a finding.
- Lands on the Findings tab facing four visually-identical chip rows before reaching any actual content — nothing tells her row 4 is a sort control, not another filter.
- Opens a finding expecting the app's own established pattern ("the filled navy button is the main action") to tell her what to do — Confirm/Dismiss break that exact pattern (P1 above).

**Sam (Accessibility-Dependent)**
- The review-status dot fails DESIGN.md's own rule (color-only meaning, `title`-only text).
- Confirmed/Dismissed pill text fails contrast at the sizes used — the *analyst's own decision*, arguably the most important signal, is the least legible one.
- Every icon-only button named in P2 announces as unlabeled to a screen reader.
- Toast notifications render as a plain `<div>` with no `role="status"`/`aria-live` — no announcement when e.g. "Auto-confirmed 4 findings" appears.
- Credit where due: the global keyboard focus-visible outline is applied uniformly and works well — a real positive to preserve.

**Riley (Deliberate Stress Tester)**
- Can delete every indicator row and still submit — nothing gates the submit button on indicator count, despite indicators being the entire premise of the search.
- Can add the same alias twice — `addAlias()` only guards against empty input, never duplicates.
- Can leave an indicator name blank while its description is filled with zero inline feedback before a full pipeline run kicks off.
- Would be the one to discover the silent-job-failure bug (P1 above) by deliberately reviewing while a run is still in progress and letting it fail.
- Credit where due: a genuinely empty result set (0 documents) renders gracefully — "0 findings" and muted italic "Summary not generated yet." rather than a blank page or crash.

## Minor Observations

- Below the 720px breakpoint, the report reader's two-column grid collapses to one column but DOM order stays reading-column-then-margin-note — Confirm/Dismiss end up below the entire article body, meaning a long scroll before reaching the primary action on the exact viewport where on-the-go review is most likely.
- The sidebar's expand-chevron is 26×26px — below common ~44px touch-target guidance, notably inside the one breakpoint (sub-720px) that is touch-first by definition.
- A failed search run in the sidebar's history renders as plain text "· failed" in the same ink color as everything else, even though the system already has a warning vocabulary (caution-amber, dismissed-red) sitting unused exactly where it would help fastest scanning.
- Bare "Loading…" text is the only loading treatment across Overview, Report Reader, and the sidebar's project list — functional, but the plainest possible option next to the polish elsewhere (the margin note, the highlight styling).
- `unsupported` and `overstated` verdicts map to the identical color — a known, documented gap (DESIGN.md says as much), but it means two verdicts with materially different implications are visually indistinguishable except by reading the pill's text.
- Three small undocumented values from the detector scan (genuine, not false positives): `.key-hint`'s 10px font-size (below the Label floor), `#cfc7b8` (inverted-sidebar-row metadata color), `#8A8069` (finding-quote color) — each an easy one-line fix to either match an existing token or become a deliberate, documented addition.
- `.report-body mark`'s 2px border-radius is below DESIGN.md's documented radius scale — likely a defensible small exception, worth either documenting or nudging to the 4px step.

## Questions to Consider

1. What if the Findings table were demoted to an "audit/export view," and the *default* Findings experience were the one-at-a-time queue the Report Reader already trains analysts to use via j/k/c/d? The product's own value proposition is "review at volume" — volume review of evidentiary claims may want a stack, not a spreadsheet.
2. What if the sidebar's run-history log actively surfaced staleness — an entity last searched 6 months ago gets a badge — turning a passive, manually-expanded audit trail into a live "these need re-checking" work queue?
3. What if the Sinaloa Cartel example lived entirely outside submittable state — a one-click "Load a sample project" affordance on a genuinely blank form — keeping the onboarding value for a first-timer while removing the accidental-real-search risk for everyone else?
