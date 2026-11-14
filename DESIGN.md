---
name: Triage
description: A reading room for evidence-grounded findings on the entities you track.
colors:
  ledger-navy: "#2B3A55"
  ledger-navy-deep: "#1F2C43"
  reading-room-cream: "#FAF6EF"
  card-white: "#FFFFFF"
  ledger-cream: "#FDFBF6"
  card-catalog-tan: "#F1EADA"
  folder-tan: "#E3DACB"
  paper-fold: "#EFE9DA"
  input-border-tan: "#D9CFBC"
  worn-ink: "#241F18"
  faded-ink: "#6B6255"
  pencil-faint: "#A69C8B"
  highlighter-yellow: "#FCE9A8"
  verified-sage: "#2F6B4F"
  verified-sage-wash: "#E7F1EA"
  caution-amber: "#92600F"
  caution-amber-wash: "#FBF0DC"
  confirmed-green: "#087a08"
  confirmed-green-wash: "#E3F3E3"
  dismissed-red: "#b52424"
  dismissed-red-wash: "#FBE7E7"
typography:
  headline:
    fontFamily: "Source Serif 4, Georgia, serif"
    fontSize: "32px"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "normal"
  title:
    fontFamily: "Source Serif 4, Georgia, serif"
    fontSize: "22px"
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: "0.04em"
  body-serif:
    fontFamily: "Source Serif 4, Georgia, serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.6
    letterSpacing: "normal"
  body:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.5
    letterSpacing: "normal"
  label:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: "0.04em"
rounded:
  sm: "4px"
  md: "6px"
  lg: "8px"
  full: "999px"
spacing:
  xs: "6px"
  sm: "8px"
  md: "16px"
  lg: "24px"
  xl: "40px"
components:
  button-primary:
    backgroundColor: "{colors.ledger-navy}"
    textColor: "{colors.card-white}"
    rounded: "{rounded.sm}"
    padding: "14px 28px"
  button-secondary:
    backgroundColor: "{colors.card-white}"
    textColor: "{colors.ledger-navy}"
    rounded: "{rounded.sm}"
    padding: "10px 18px"
  button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.ledger-navy}"
    rounded: "{rounded.sm}"
    padding: "8px 4px"
  chip:
    backgroundColor: "{colors.card-white}"
    textColor: "{colors.worn-ink}"
    rounded: "{rounded.full}"
    padding: "7px 14px"
  chip-active:
    backgroundColor: "{colors.worn-ink}"
    textColor: "{colors.ledger-cream}"
    rounded: "{rounded.full}"
    padding: "7px 14px"
  input:
    backgroundColor: "{colors.card-white}"
    textColor: "{colors.worn-ink}"
    rounded: "{rounded.sm}"
    padding: "12px 14px"
  card:
    backgroundColor: "{colors.card-white}"
    rounded: "{rounded.lg}"
    padding: "18px"
---

# Design System: Triage

## Overview

**Creative North Star: "The Reading Room"**

Triage looks like a quiet archive reading room, not a SaaS dashboard: warm cream
paper, a serif for anything meant to be read closely, hairline borders instead of
shadows, and a single navy accent spent sparingly. The system exists to support long
stretches of careful reading and judgment — an analyst opening report after report,
deciding what to trust — so nothing competes with the text on the page. Chrome
(labels, filters, buttons) stays small, sans-serif, and procedural; content (a report's
prose, a finding's assessment) gets the serif and the room to breathe.

Two color families do double duty without colliding: a muted, editorial pair
(sage green / amber) reports what the pipeline itself concluded
(`verification_status` — supported vs. overstated/unsupported), while a brighter,
more conventional pair (green / red) reports what the analyst personally decided
(`review_status` — confirmed vs. dismissed). The distinction is deliberate: machine
confidence reads as part of the page's quiet palette; a human's own decision reads
with the immediacy of a checkmark or an X.

Nothing in the system currently uses shadows except one element built to visually
float above the page rather than sit on it: the toast notification. Everything else
— cards, tables, panels, buttons — is flat, bounded only by a 1px hairline border.

**Key Characteristics:**
- Warm cream paper background, serif reading type, sans-serif structural chrome
- One filled navy action per screen; everything else outlined or ghost
- Flat by default — hairline borders carry all separation, no drop shadows on structural surfaces
- Full-pill shapes for anything that behaves like a tag, filter, or status; small rectangular radii for anything that behaves like a container
- Two deliberately distinct color pairs for "what the pipeline concluded" vs. "what the analyst decided"

## Colors

A cream-and-navy archive palette: warm neutrals for paper and ink, one cool navy
accent, and two separate status-color families that never share a role.

### Primary
- **Ledger Navy** (`#2B3A55`): the one accent color. Wordmark, links, the single
  primary button per screen, active-filter text on hover-free chips, focus outline.
- **Ledger Navy Deep** (`#1F2C43`): link hover only; not yet extended to button hover
  (see Do's and Don'ts).

### Neutral
- **Reading Room Cream** (`#FAF6EF`): the page background — the "paper" the rest of
  the system sits on.
- **Card White** (`#FFFFFF`): every card, table, panel, and button surface that sits
  above the page.
- **Ledger Cream** (`#FDFBF6`): a second, slightly warmer near-white with two jobs —
  the background of form fields nested inside a bordered container (so a nested
  input reads as a shade lighter than its own container), and the "inverse ink" text
  color used on dark fills (the toast, an active filter chip).
- **Card Catalog Tan** (`#F1EADA`): a secondary warm surface — table header rows,
  alias tags — one step warmer than white, one step lighter than the border tan.
- **Folder Tan** (`#E3DACB`): the standard 1px container border (cards, tables,
  panels, the tab strip).
- **Paper Fold** (`#EFE9DA`): a softer internal divider — table row rules, the
  hairline between sections inside the report margin note.
- **Deep Folder Tan** (`#D9CFBC`): a slightly darker tan reserved specifically for
  form-field borders (text inputs, date inputs), keeping fields visually distinct
  from container borders even though both are "tan."
- **Worn Ink** (`#241F18`): primary text, and the fill for an active/selected chip.
- **Faded Ink** (`#6B6255`): secondary text — taglines, filter labels, metadata lines.
- **Pencil Faint** (`#A69C8B`): tertiary text — placeholders, fine print, an
  unreviewed finding's neutral dot.
- **Highlighter Yellow** (`#FCE9A8`): exactly one job — the background behind a
  quoted passage in the report reader, standing in for a highlighter pen on paper.

### Status pair 1 — what the pipeline concluded
- **Verified Sage** (`#2F6B4F` on `#E7F1EA` wash): `verification_status: supported`.
- **Caution Amber** (`#92600F` on `#FBF0DC` wash): `verification_status: overstated`
  or `unsupported` — both currently share this pair; there is no third color for
  "unsupported" specifically.

### Status pair 2 — what the analyst decided
- **Confirmed Green** (`#087a08` on `#E3F3E3` wash): the analyst marked a finding
  confirmed. Deliberately brighter/truer than Verified Sage. Darkened from an
  earlier `#0ca30c` after an audit found the brighter value failed WCAG contrast
  (~2.9:1) against its own wash at the sizes it's actually used at; this value
  clears 4.5:1 while staying clearly distinct from Verified Sage's more olive tone.
- **Dismissed Red** (`#b52424` on `#FBE7E7` wash): the analyst marked a finding
  dismissed. Also darkened from an earlier `#d03b3b` (~4.0:1) for the same reason.
- *Unreviewed* re-uses **Card Catalog Tan** / **Pencil Faint** rather than a new
  color — an unreviewed finding is meant to look like untouched paper, not like a
  third status color.

### Named Rules
**The Two Ledgers Rule.** Verification status and review status never share a color
family. If a future screen needs to show both at once, keep the muted sage/amber
pair for the pipeline's own verdict and the bright green/red pair for the analyst's;
collapsing them into one palette erases the distinction the whole review workflow is
built on.

## Typography

**Body/Reading Font:** Source Serif 4 (with Georgia, serif fallback)
**UI/Structural Font:** IBM Plex Sans (with system-ui, sans-serif fallback)

**Character:** A newspaper-and-index-card pairing. The serif (loaded at weights 400,
600, 700, using its optical-size axis) carries anything meant to be read start to
finish — headlines, report prose, a finding's assessment sentence. The sans (400,
500, 600) carries everything structural — labels, buttons, filters, metadata — kept
small and often uppercase so it never competes with the reading type.

### Hierarchy
- **Headline** (700, 32–34px, 1.2 line-height, serif): the page's one big title per
  screen — "Start a new search," a tracked group's name on the Overview.
- **Title** (700, 22–28px, 1.2–1.3, serif): the wordmark, and a report's own
  headline in the reader view.
- **Body — Serif** (400, 16–17px, 1.6–1.75): reading content — report paragraphs,
  a finding's assessment. Report paragraphs run at the wider end (17px/1.75) since
  they're the longest continuous reading in the product.
- **Body — Sans** (400–600, 13–15px, 1.4–1.5): UI text, buttons, form inputs, table
  cells, filter labels.
- **Label** (600, 11–13px, uppercase, 0.03–0.05em letter-spacing): section headers
  ("By indicator," "Reports returned"), field labels, micro-headers inside the
  margin note ("Triage finding," "Your review"). This is the system's only
  uppercase type; it always pairs with wide letter-spacing to stay legible that
  small.

### Named Rules
**The Two Voices Rule.** Serif is for reading; sans is for operating. A sentence the
analyst is meant to read start-to-finish (an assessment, a report paragraph, a page
headline) is serif. A word or number the analyst scans rather than reads (a label,
a count, a filename) is sans. Neither font stands in for the other.

## Layout

A persistent `260px` Sidebar occupies the far left edge on every screen (search,
results, report reader) — see Navigation below. To its right, a single-column page
(`max-width: 1760px` for the results screens, whose Overview dashboard and Findings
split view use the width; `1180px` for other pages; centered within the remaining width); the search form narrows further to `720px` since it's one column of form
fields. Page padding is `40px` horizontal on desktop, dropping to `24px 16px` under
`720px` width, where the findings table collapses from a table to stacked blocks,
the report's two-column grid (`1fr` reading column + `320px` margin note) collapses
to one column, and the Sidebar itself collapses from a permanent column into an
off-canvas drawer (see Elevation & Depth) opened via a topbar menu icon-button — an
explicit, accepted consequence of the Topbar now spanning the main-content column
rather than the full window edge-to-edge on desktop, since the Sidebar occupies the
far-left edge instead.

The review gate (the pause after relevance triage, before extraction, where the
analyst confirms what the model judged relevant) uses a second, distinct two-column
pattern from the report reader's: a `380px 1fr` grid (`24px` gap) of report list and
reading pane, both `position: sticky; top: 24px` **and** height-capped at
`calc(100vh - 48px)` with their own internal scroll, rather than the reader's single
sticky margin note beside an unbounded-height main column. The difference is
deliberate — the report reader's reading column is the thing being read, so letting
it (and the page) scroll naturally is correct; the review gate's reading pane is
scratch space for skimming one report at a time while stepping through a list, so
both panels stay pinned in the viewport and only their own contents scroll. Below
`900px` (not the usual `720px` — this pattern needs more room before stacking reads
cleanly) it collapses to one column and both panels lose their sticky/height-capped
behavior, reading top to bottom like the rest of the page.

Spacing is a loose rhythm anchored at a few repeated values rather than a strict
scale: `6px` for an icon sitting next to its label inside one control, `8px` between
sibling chips or buttons in a row, `16px` for grid gaps between cards, `24px` after
a section header or between a page's title block and its content, and `40px` for
page-level padding and the gap between the report's reading column and its margin
note (`48px`). Values outside this anchor set (`12`, `18`, `20`, `28`) show up for
component-internal padding (card/row padding, table cell padding) rather than
page-level rhythm.

## Elevation & Depth

Flat by design. Every structural surface — cards, tables, panels, buttons, the
sticky margin note — sits at zero elevation, separated from its neighbors only by a
1px hairline border (Folder Tan or Paper Fold). There is exactly one shadow in the
entire system.

### Shadow Vocabulary
- **Toast float** (`box-shadow: 0 8px 20px rgba(36,31,24,0.25)`): the transient
  confirmation toast.
- **Sidebar drawer float** (same `box-shadow: 0 8px 20px rgba(36,31,24,0.25)` value,
  reused rather than a new one invented): the Sidebar only takes this on below the
  `720px` breakpoint, where it becomes an off-canvas drawer instead of a permanent
  column. At rest (desktop width, permanently docked) it is flat like everything
  else — the shadow belongs to the *drawer* state specifically, not the Sidebar as
  a component.

### Named Rules
**The Flat Reading Room Rule.** Nothing at rest gets a shadow. If something needs to
announce itself as temporary or above the page — a toast, an open drawer, a future
modal — that is exactly when a shadow is earned; a shadow on a card or a button
would say the paper metaphor doesn't apply to it, which isn't true anywhere yet.

## Shapes

Two radius languages, split strictly by what a shape *does*, not what it's made of:

- **Containers** (buttons, inputs, the topbar-adjacent tab strip's top corners) use
  a small rectangular radius — `4px` for buttons and inputs, `6px` for the
  tab strip and toast/error-banner. Cards, tables, panels, and the source list use
  `8px`.
- **Tags and status** (filter chips, the alias/timeframe chips, status pills, the
  review-status dot, icon buttons) are always fully rounded (`999px`) — geometry
  itself signals "this behaves like a badge or a toggle," independent of color.

### Named Rules
**The Container/Tag Split Rule.** If a new element holds content, it gets a small
rectangular radius (4–8px depending on size). If a new element *is* a piece of
metadata — a status, a filter, a count — it gets a full pill. A rectangular chip or
a pill-shaped card both violate the same rule from opposite directions.

## Components

### Buttons
- **Shape:** `4px` radius, matching the input radius.
- **Primary** (`button-primary`): filled Ledger Navy, white text, `14px 28px`
  padding, `15px/600` sans label. Exactly one per screen — "Search press
  reporting →," "Start reviewing →," "Confirm & next." Disabled state drops to
  `0.5` opacity with `cursor: not-allowed`; no other disabled treatment exists yet.
- **Secondary** (`button-secondary`): white fill, Ledger Navy border and text,
  `10px 18px` padding — used for the one-off "Export results" action and the
  "Add" alias button (which overrides its border/text to neutral tan/ink rather
  than navy, since it's a minor in-form action, not a page-level one).
- **Ghost** (`button-ghost`): no border or fill, Ledger Navy text, `8px 4px`
  padding, always paired with a small inline SVG icon ("← Back to results," "+ Add
  indicator"). This is the system's only always-icon-plus-text button, distinct
  from the Sidebar's "+ New search" action (bordered, `secondary-btn`-style —
  a persistent, page-level action earns a border; an in-flow navigational link
  doesn't).
- **Icon-only** (`icon-btn`): a circular hit area (currently unsized by CSS beyond
  the pager's explicit `30px`), no fill, Faded Ink icon color. Used for the report
  pager's prev/next and for removing an alias/indicator row.
- **Hover / Focus:** every interactive element gets the same `2px` Ledger Navy
  focus-visible outline; no button currently has a distinct hover treatment beyond
  the cursor changing to a pointer (see Do's and Don'ts).

### Chips
- **Style:** full-pill, `1px` Folder Tan border, `7px 14px` padding, `13px` sans
  text. Used for verification-status filters, indicator filters, review-status
  filters, and timeframe presets.
- **State:** inactive = white fill / Worn Ink text / Folder Tan border. Active =
  Worn Ink fill / Ledger Cream text / Worn Ink border — the same "invert to ink"
  treatment every active chip uses, regardless of what it filters.
- **Variant:** the timeframe-preset and custom-range chips use the same chip
  markup but override to a `6px` (not full-pill) radius — a small, deliberate
  exception for chips that behave more like segmented-control buttons than tags.

### Cards / Containers
- **Corner Style:** `8px` radius.
- **Background:** Card White on Reading Room Cream page background.
- **Shadow Strategy:** none (see Elevation & Depth).
- **Border:** `1px` Folder Tan.
- **Internal Padding:** `18px` (indicator cards, source rows), `20px` (the report
  margin note).

### Inputs / Fields
- **Style:** `1px` Deep Folder Tan border, `4px` radius, `12px 14px` padding,
  `16px` text (the one UI text that runs larger than 14–15px, matching form-field
  conventions over the system's usual small-text density). Fields nested inside a
  bordered container (the indicator name/description rows, the report's own note
  field) drop to Ledger Cream background instead of white, so the nesting reads
  visually.
- **Focus:** the global `2px` Ledger Navy outline; no distinct border-color change
  on focus beyond that.
- **Placeholder:** always Pencil Faint.

### Navigation
- **Topbar:** Ledger Cream background (`#FDFBF6`), `1px` Folder Tan bottom border,
  `20px 40px` padding. Wordmark in Title type with `0.04em` letter-spacing. Spans
  only the main-content column (not the full window), since the Sidebar occupies
  the far-left edge. On desktop the right side is otherwise empty; below `720px` it
  holds a menu icon-button that opens the Sidebar drawer.
- **Sidebar:** a persistent `260px` left column present on every screen, Ledger
  Cream background matching the Topbar (both are structural chrome, not content),
  `1px` Folder Tan right border, `20px 16px` padding. Holds, top to bottom: a
  pinned "+ New search" secondary-style action, a "Tracked entities" Label header,
  then one row per tracked entity.
  - **Tracked-entity row:** default = transparent background, Worn Ink entity name
    (`14px/600` sans) over a Faded Ink metadata line (last-searched date, or "Never
    searched"). Hover = Card Catalog Tan fill, the same warm-surface role already
    used for table header rows and alias tags. Active (the currently-open entity) =
    the system's existing "invert to ink" treatment — Worn Ink fill, Ledger Cream
    text — the same state `.chip.active` already defines, now extended from a
    filter selection to a persistent navigation selection.
  - **Run-history sub-list:** an expand chevron (`icon-btn`) on each row reveals an
    inline list of that entity's past search runs, left-bordered `2px` Folder Tan
    rather than boxed in its own card (nested detail, not a new container).
    Exclusively Label/Body-Sans type — a date range, an indicator-name snapshot, a
    document count, a timestamp are all scanned metadata, never given the serif
    reading treatment, per the Two Voices Rule.
  - Below `720px` the Sidebar becomes an off-canvas drawer (see Elevation & Depth)
    rather than a permanent column.
- **Results tabs:** a four-item tab strip (Overview / Findings / Screening / Chat)
  directly under the page header, `6px 6px 0 0` radius (rounded top corners only,
  flush against the content below), active tab filled Ledger Navy with white text,
  inactive transparent with Faded Ink text, and a Card Catalog Tan hover wash on an
  inactive tab.

### Status Pill
A small filled-pill label (`4px 10px` padding, `12px/600` text) that always pairs
color with a text word ("Supported," "Overstated," "Confirmed") — see the Two
Ledgers Rule for which color family applies. Never rendered as a bare color swatch
without its label.

### Mention Card
The Screening tab's "Show details" expansion normally lists per-entity relevance
reasoning as a table (Entity / Mentioned / Indicators touched / The model's reason)
— fine at full page width, but a 4-column table in the review gate's `380px` list
column crams the long reason text into one narrow column against three nearly-empty
ones. There, the same data renders instead as one small stacked card per entity:
`8px 10px` padding, `1px` Folder Tan border, `6px` radius, Card White background —
entity name and a plain (non-color-coded) "Mentioned"/"Not mentioned" chip on one
line, then indicators touched, then the reason, each its own line at full card
width. A column-width trigger, not a viewport one, same as the review gate's
Layout entry above — pick this form whenever the same data needs to render in a
narrow column, not only inside the review gate specifically.

## Do's and Don'ts

### Do:
- **Do** keep exactly one filled Ledger Navy (`button-primary`) action visible per
  screen. Every other action is a ghost, secondary, or chip.
- **Do** give a full-pill (`999px`) radius to anything that behaves like a tag,
  filter, or status, and a small rectangular radius (`4–8px`) to anything that
  behaves like a container — never the reverse.
- **Do** keep the muted Verified Sage / Caution Amber pair reserved for
  `verification_status` and the brighter Confirmed Green / Dismissed Red pair
  reserved for `review_status`. Never let a new status borrow the other pair's
  colors.
- **Do** set reading content (report paragraphs, a finding's assessment sentence,
  page headlines) in Source Serif 4, and structural/UI text (labels, filters,
  buttons, metadata) in IBM Plex Sans. Never swap the two roles.
- **Do** pair every status pill and dot with a visible text word; color never
  carries meaning alone anywhere in the system today.

### Don't:
- **Don't** add a `box-shadow` to any structural surface (cards, tables, panels,
  buttons, inputs). The one shadow in the system belongs to the toast, because it
  is the one element meant to float above the page rather than sit on it.
- **Don't** introduce a third font family or a second serif/sans pairing — Source
  Serif 4 and IBM Plex Sans are the whole type system.
- **Don't** invent a third color family for a new kind of status. Extend one of
  the two existing pairs, or bring a genuinely new decision to a Named Rule
  discussion before adding a third.
- **Don't** drop the uppercase treatment or letter-spacing on Label type to save
  space — at 11–13px, the wide letter-spacing is what keeps it legible, not
  decoration.
