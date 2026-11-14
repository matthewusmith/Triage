'use strict';

/* ---------- helpers ---------- */

function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
    return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
  });
}

// Fallback for an indicator slug with no entry in the current project's indicator list
// -- e.g. a report judged against an indicator since renamed or removed (see the
// "stale verdict" flag on the Screening tab). Mirrors prettify_indicator_name in
// triage/webapp/projects.py so a stale chip still reads as a label ("Financial
// health"), not a raw config identifier ("financial_health").
function prettifyIndicatorSlug(slug) {
  var words = String(slug == null ? '' : slug).replace(/_/g, ' ').trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : slug;
}

function icon(name) {
  var icons = {
    back: '<line x1="19" y1="12" x2="5" y2="12"></line><polyline points="12 19 5 12 12 5"></polyline>',
    forward: '<line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline>',
    plus: '<line x1="12" y1="5" x2="12" y2="19"></line><line x1="5" y1="12" x2="19" y2="12"></line>',
    x: '<line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line>',
    check: '<polyline points="20 6 9 17 4 12"></polyline>',
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line>',
    menu: '<line x1="3" y1="6" x2="21" y2="6"></line><line x1="3" y1="12" x2="21" y2="12"></line><line x1="3" y1="18" x2="21" y2="18"></line>',
    'chevron-down': '<polyline points="6 9 12 15 18 9"></polyline>',
    'chevron-up': '<polyline points="18 15 12 9 6 15"></polyline>',
    info: '<circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line>'
  };
  return '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' + icons[name] + '</svg>';
}

function scrollToTop() {
  try { window.scrollTo(0, 0); } catch (e) { /* no-op */ }
}

/* ---------- loading skeletons (shape-matched placeholders, see styles.css) ---------- */

function skeletonLine(mod) {
  return '<div class="skeleton skeleton-line' + (mod ? ' ' + mod : '') + '"></div>';
}

function skeletonSourceRow() {
  return '<div class="skeleton-source-row"><div>' + skeletonLine('sm') + skeletonLine('xs') + '</div>' +
    '<div class="skeleton skeleton-line xs" style="width:70px;margin:0;"></div></div>';
}

// Sidebar's "Tracked entities" list, before the first /api/projects response lands.
function renderSidebarSkeleton() {
  var row = '<div class="skeleton-sidebar-row">' + skeletonLine() + skeletonLine() + '</div>';
  return row + row + row;
}

// A tracked entity's expanded run history, before /api/projects/:slug/runs resolves.
function renderRunHistorySkeleton() {
  return '<div class="sidebar-run-history">' + skeletonLine('md') + skeletonLine('sm') + '</div>';
}

// The results page shell (Overview shape), before /overview resolves -- shown regardless
// of which tab was last open, since no tab can render until the overview itself loads.
function renderResultsSkeleton() {
  return (
    '<div class="page wide">' +
      '<div class="skeleton skeleton-line title"></div>' +
      '<div class="skeleton skeleton-line sm" style="margin-bottom:24px;"></div>' +
      '<div class="skeleton" style="height:38px;width:340px;border-radius:6px 6px 0 0;margin-bottom:28px;"></div>' +
      // the Overview's shape now: indicator tabs, then the report's two top panels
      '<div style="display:flex;gap:8px;margin-bottom:28px;">' +
        '<div class="skeleton" style="height:84px;width:170px;border-radius:8px;"></div>' +
        '<div class="skeleton" style="height:84px;width:170px;border-radius:8px;"></div>' +
        '<div class="skeleton" style="height:84px;width:170px;border-radius:8px;"></div></div>' +
      '<div style="display:grid;grid-template-columns:1.3fr 1fr;gap:20px;">' +
        '<div class="skeleton" style="height:300px;border-radius:8px;"></div>' +
        '<div class="skeleton" style="height:300px;border-radius:8px;"></div></div>' +
    '</div>'
  );
}

// The screening list, before /screening resolves.
function renderScreeningSkeleton() {
  return skeletonLine('sm') + '<div style="margin:14px 0 16px;">' + skeletonLine('lg') + '</div>' +
    '<div class="screening-list">' + skeletonSourceRow() + skeletonSourceRow() + skeletonSourceRow() + '</div>';
}

// The report reader (with the margin note) or a plain document read (without it), before
// the article body has loaded.
function renderReadingSkeleton(withMarginNote) {
  var body =
    '<div class="skeleton skeleton-line title" style="width:70%;"></div>' +
    '<div class="skeleton skeleton-line sm" style="margin-bottom:28px;"></div>' +
    skeletonLine('lg') + skeletonLine('lg') + skeletonLine('md') +
    '<div style="height:12px;"></div>' +
    skeletonLine('lg') + skeletonLine('sm');
  if (!withMarginNote) return '<div class="page"><div style="max-width:720px;">' + body + '</div></div>';
  return '<div class="page"><div class="report-grid"><div>' + body + '</div><div class="skeleton skeleton-margin-note"></div></div></div>';
}

function apiGet(url) {
  return fetch(url).then(function (r) {
    if (!r.ok) return r.json().catch(function () { return {}; }).then(function (b) { throw new Error(b.error || ('Request failed: ' + url)); });
    return r.json();
  });
}
function apiPost(url, body) {
  return fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) })
    .then(function (r) {
      return r.json().then(function (b) {
        if (!r.ok) throw new Error(b.error || ('Request failed: ' + url));
        return b;
      });
    });
}
function apiPostForm(url, formData) {
  return fetch(url, { method: 'POST', body: formData }).then(function (r) {
    return r.json().then(function (b) {
      if (!r.ok) throw new Error(b.error || ('Request failed: ' + url));
      return b;
    });
  });
}

// An opt-in example project (see "Load example project" on the search screen) --
// deliberately NOT the form's default state, since a live, submittable search
// against a real, specific entity should never be one un-noticed click away.
var SAMPLE_ENTITY = { groupName: 'Sinaloa Cartel', aliases: ['Cártel de Sinaloa', 'Federación'] };
var DEFAULT_INDICATORS = [
  { name: 'Financial health', description: 'Evidence of funding sources, shortfalls, seizures, or windfalls.' },
  { name: 'Leadership', description: 'Evidence about leadership changes, structure, or capability.' },
  { name: 'Violence', description: 'Evidence of attacks, kidnappings, killings, or other violent acts by individuals associated with the group.' },
  { name: 'Territory', description: 'Evidence of control or controlling presence over towns, cities, or provinces.' },
  { name: 'External relationships', description: 'Evidence of alliances, partnerships, or rivalries with other actors, including non-state actors, governments, and international organizations.' },
  { name: 'Internal relationships', description: 'Evidence of internal alliances, factions, or rivalries within the group itself.' }
];

var TIMEFRAME_PRESETS = [
  { value: 'week', label: 'Past week' },
  { value: 'month', label: 'Past month' },
  { value: 'year', label: 'Past year' },
  { value: 'all', label: 'All time' }
];

var STATUS_COLORS = {
  supported: { bg: 'var(--supported-bg)', fg: 'var(--supported-fg)' },
  overstated: { bg: 'var(--overstated-bg)', fg: 'var(--overstated-fg)' },
  unsupported: { bg: 'var(--overstated-bg)', fg: 'var(--overstated-fg)' }
};
var REVIEW_COLORS = {
  confirmed: { bg: 'var(--confirmed-bg)', fg: 'var(--confirmed-fg)' },
  dismissed: { bg: 'var(--dismissed-bg)', fg: 'var(--dismissed-fg)' },
  // ink-muted, not the tan-on-tan pencil-faint pair -- that combination is ~2.3:1 and
  // fails WCAG AA for the pill's own text. SCREENING_NEUTRAL below reuses this rather
  // than redefining it, so the fix can't drift out of sync between tabs again.
  unreviewed: { bg: 'var(--unreviewed-bg)', fg: 'var(--ink-muted)' }
};

/* ---------- state ---------- */

var state = {
  view: 'search',
  resultsTab: 'overview',
  projectSlug: null,
  groupName: '',
  aliases: [],
  aliasInput: '',
  indicators: [],
  timeframeMode: 'preset',
  timeframePreset: 'month',
  customStart: '',
  customEnd: '',
  // Per-search choice, decided fresh on the search form each time (not remembered):
  // pause after relevance so the analyst can review what the model judged relevant
  // before extraction/verification run.
  reviewBeforeContinue: true,
  submitError: null,
  // True only for the brief window between clicking "Search press reporting" and the
  // POST resolving with a job id and project slug -- before that, there's no slug yet
  // to key a jobsBySlug bucket by. Everything after that lives in jobsBySlug.
  submitting: false,
  // Per-project job status, keyed by slug: { jobId, status, step, message, progress,
  // failures, pollHandle, refreshing, tickCount, finishedAt }. Keyed by slug (not a
  // single global job) so a run started for one entity never shows up as the status of
  // whatever entity the analyst has since navigated to -- see jobFor/isJobActive.
  jobsBySlug: {},
  overview: null,
  // Findings tab: the report list on the left (one entry per report with a matching
  // finding), the open report and its findings on the right.
  reportList: null,
  reportListTotals: null,
  listError: null,
  findingsQuery: '',
  findingsSort: 'needs_review',
  // The reader's navigation list: [{id, document_id}] -- every matching finding, in the
  // order the list shows them. j/k step through it.
  queue: [],
  pendingDocId: null,
  pendingScroll: null,
  hideMarks: false,
  // a note being typed for the open indicator's findings, kept across the re-renders a click causes
  draftNote: '',
  draftNoteFor: null,
  // Findings tab: reports 'used' (with findings) or 'unused' (left out), and which kind of unused
  findingsScope: 'used',
  unusedOutcome: 'all',
  // Overview: the coverage check at the bottom
  coverage: null,
  coverageLoading: false,
  coverageError: null,
  autoTriageCount: 0,
  autoTriageBusy: false,
  statusFilter: 'all',
  indicatorFilter: 'all',
  reviewFilter: 'all',
  activeFindingId: null,
  activeDocument: null,
  reportSiblings: [],
  reportError: null,
  toast: null,
  // Set when a run finishes but some documents/steps failed after retries: the run is
  // "done", yet its result set is incomplete. Tied to a project slug so it doesn't
  // follow the analyst into a different entity's results.
  runNotice: null,
  uploadBusy: false,
  projects: [],
  projectsLoaded: false,
  expandedProjectSlug: null,
  expandedRuns: null,
  sidebarOpen: false,
  // Screening tab: what happened to every retrieved report (see /screening). Loaded when
  // the tab is opened; `screeningFilter` is an outcome or 'all'; `screeningExpanded`
  // maps document id -> true for rows showing their full per-entity reasoning.
  screening: null,
  screeningError: null,
  screeningFilter: 'all',
  screeningExpanded: {},
  screeningIndicatorsOpen: false,
  screeningBusy: false,
  screeningScrollY: null,
  // The pre-continue review gate's reading pane: which report (by document id) is
  // currently open on the right, alongside the list on the left. Separate from
  // activeDocument/reportError's other user (renderDocumentView), which those two
  // fields are shared with -- the gate never runs at the same time as that view.
  reviewActiveDocId: null,
  chatMessages: [],
  chatCitations: {},
  chatLoaded: false,
  chatInput: '',
  chatBusy: false,
  searchCriteriaOpen: false,
  // Overview: which indicator's report is showing, the reports fetched so far (slug ->
  // payload from /indicators/<slug>/report), which claims have their evidence expanded.
  overviewIndicator: null,
  indicatorReports: {},
  indicatorReportLoading: null,
  indicatorReportError: null,
  openCitations: {},
  showUncited: false
};

// Stages a still-running job passes through after relevance triage -- once here,
// enough findings usually exist for progressive review to be worthwhile.
var PAST_RELEVANCE_STAGES = ['extracting', 'verifying', 'dating', 'summarizing'];

// The job currently tracked for a project, or null if none has been started/polled
// this session. Every status display should go through this (or isJobActive) rather
// than reading state.jobsBySlug directly, so "no slug" and "no job for this slug" are
// handled the same way everywhere.
function jobFor(slug) {
  return slug ? (state.jobsBySlug[slug] || null) : null;
}
function isJobActive(slug) {
  var j = jobFor(slug);
  return !!j && j.status === 'running';
}

// Drops job buckets that finished a while ago, so a long session doesn't accumulate
// one entry per project ever searched. Running jobs are never pruned. Called from the
// sidebar's periodic refresh (see boot()) rather than its own timer.
var FINISHED_JOB_BUCKET_TTL_MS = 5 * 60 * 1000;
function pruneFinishedJobs() {
  var cutoff = Date.now() - FINISHED_JOB_BUCKET_TTL_MS;
  Object.keys(state.jobsBySlug).forEach(function (slug) {
    var b = state.jobsBySlug[slug];
    if (b.status !== 'running' && b.finishedAt && b.finishedAt < cutoff) delete state.jobsBySlug[slug];
  });
}

/* ---------- job status bar: one prominent, reusable "a run is in progress" display ---------- */

var JOB_STAGE_ORDER = ['searching', 'ingesting', 'relevance', 'extracting', 'verifying', 'dating', 'summarizing'];
var JOB_STAGE_LABELS = {
  searching: 'Searching', ingesting: 'Ingesting', relevance: 'Relevance',
  extracting: 'Extracting', verifying: 'Verifying', dating: 'Dating', summarizing: 'Summarizing',
  reporting: 'Writing report'
};
var REPORT_JOB_STAGE_ORDER = ['dating', 'reporting'];

// jobState: a state.jobsBySlug[...] bucket, or null/undefined -- renders nothing
// unless a job is actually running, so the call site can call this unconditionally.
// reviewClickId: when given, and the job has moved past relevance (so there's likely
// something to look at), the whole bar becomes a clickable element with this id --
// bindEvents wires up what "click" does. extraClass: appended to the outer element's
// class list (see .job-status-float -- the single floating instance mounted in
// render(), fixed above the page rather than inline in any one view, so it stays
// visible no matter which screen the analyst is on, including ones with no job-aware
// rendering of their own like the report reader).
function renderJobStatusBar(jobState, reviewClickId, extraClass) {
  if (!jobState || jobState.status !== 'running') return '';

  var stageOrder = jobState.kind === 'report' ? REPORT_JOB_STAGE_ORDER : JOB_STAGE_ORDER;
  var stepIndex = stageOrder.indexOf(jobState.step);
  var stages = stageOrder.map(function (stage, i) {
    var cls = 'job-stage-chip';
    if (stepIndex !== -1) {
      if (i < stepIndex) cls += ' done';
      else if (i === stepIndex) cls += ' current';
      else cls += ' upcoming';
    } else {
      cls += ' upcoming';
    }
    return '<span class="' + cls + '">' + JOB_STAGE_LABELS[stage] + '</span>';
  }).join('');

  var p = jobState.progress;
  var barCls = 'job-progress-track' + (p && p.total ? '' : ' job-progress-indeterminate');
  var fillStyle = p && p.total ? ' style="width:' + Math.round((p.done / p.total) * 100) + '%;"' : '';
  var bar = '<div class="' + barCls + '"><div class="job-progress-fill"' + fillStyle + '></div></div>';

  var pastRelevance = p && PAST_RELEVANCE_STAGES.indexOf(p.stage) !== -1;
  var clickable = pastRelevance && !!reviewClickId;

  return (
    '<div class="job-status-bar' + (clickable ? ' job-status-bar-clickable' : '') + (extraClass ? ' ' + extraClass : '') + '"' +
      (clickable ? ' id="' + reviewClickId + '"' : '') + ' role="status">' +
      '<div class="job-stage-row">' + stages + '</div>' +
      bar +
      '<p class="job-status-caption">' + esc(jobState.message || 'Working…') + '</p>' +
      (clickable ? '<p class="job-status-cta">Some findings are ready — review while this finishes →</p>' : '') +
    '</div>'
  );
}

function isTimeframeValid() {
  if (state.timeframeMode === 'preset') return true;
  return !!(state.customStart && state.customEnd && state.customStart <= state.customEnd);
}

function hasValidIndicators() {
  return state.indicators.some(function (i) { return i.name.trim() && i.description.trim(); });
}

// Typing in an indicator field deliberately doesn't call render() (a re-render would
// drop focus mid-word), so the submit button's disabled state and the "add an
// indicator" hint -- both computed at render time -- have to be refreshed in place.
function syncSearchValidity() {
  var ok = hasValidIndicators();
  var hint = document.getElementById('indicator-hint');
  if (hint) hint.hidden = ok;
  var btn = document.getElementById('btn-submit-search');
  if (btn) btn.disabled = !(ok && isTimeframeValid()) || state.submitting || isJobActive(state.projectSlug);
}

function loadExampleProject() {
  state.groupName = SAMPLE_ENTITY.groupName;
  state.aliases = SAMPLE_ENTITY.aliases.slice();
  state.indicators = DEFAULT_INDICATORS.map(function (d) { return { name: d.name, description: d.description }; });
  render();
}

function currentTimeframePayload() {
  if (state.timeframeMode === 'preset') return { time_range: state.timeframePreset };
  return { start_date: state.customStart, end_date: state.customEnd };
}

/* ---------- app root ---------- */

var app = document.getElementById('app');

function render() {
  var viewHtml = '';
  if (state.view === 'search') viewHtml = renderSearchView();
  else if (state.view === 'results') viewHtml = renderResultsView();
  else if (state.view === 'review') viewHtml = renderReviewGateView();
  else if (state.view === 'document') viewHtml = renderDocumentView();

  // render() replaces the whole DOM subtree on every call, which would otherwise reset
  // the review gate's independently-scrolling report list back to the top on every
  // re-render -- not just navigation, but any incidental one (a chip filter click, a
  // job-progress poll tick while a recheck runs). Carry its scroll position across the
  // rebuild by default; an explicit navigation (Prev/Next, clicking a row) then scrolls
  // the newly active row into view right after, overriding this with the new position.
  var prevList = document.querySelector('.review-gate-list');
  var prevListScrollTop = prevList ? prevList.scrollTop : null;
  // The Findings tab has two independently scrolling panes; both survive a re-render.
  var prevRows = document.getElementById('rl-rows');
  var prevRowsTop = prevRows ? prevRows.scrollTop : null;
  var prevPane = document.getElementById('reading-pane');
  var prevPaneTop = prevPane ? prevPane.scrollTop : null;
  var prevPaneDoc = prevPane ? prevPane.dataset.doc : null;

  var html =
    '<div class="app-shell">' +
      renderSidebar() +
      (state.sidebarOpen ? '<div class="sidebar-scrim" id="sidebar-scrim"></div>' : '') +
      '<div class="app-main">' + renderTopBar() + '<main id="main-content">' + viewHtml + '</main></div>' +
    '</div>';
  // A single floating instance, fixed above the page rather than inline in any one
  // view -- outside .app-shell (like the toast below) so it stays put regardless of
  // which screen is showing or how far it's scrolled, including views with no
  // job-aware rendering of their own (the report/document reader).
  html += renderJobStatusBar(jobFor(state.projectSlug), 'btn-review-while-running', 'job-status-float');
  if (state.toast) html += '<div class="toast" role="status" aria-live="polite">' + esc(state.toast) + '</div>';
  app.innerHTML = html;
  bindSidebarEvents();
  bindEvents();

  if (prevListScrollTop != null) {
    var newList = document.querySelector('.review-gate-list');
    if (newList) newList.scrollTop = prevListScrollTop;
  }
  var newRows = document.getElementById('rl-rows');
  if (newRows && prevRowsTop != null) newRows.scrollTop = prevRowsTop;
  var newPane = document.getElementById('reading-pane');
  if (newPane && prevPaneTop != null && newPane.dataset.doc === prevPaneDoc) newPane.scrollTop = prevPaneTop;
  applyPendingScroll();
}

/* ---------- top bar ---------- */

function renderTopBar() {
  return (
    '<header class="topbar">' +
      '<div style="display:flex;align-items:baseline;">' +
        '<span class="wordmark">TRIAGE</span><span class="tagline">Press reporting analysis</span>' +
      '</div>' +
      '<button id="btn-toggle-sidebar" class="icon-btn sidebar-toggle-btn" aria-label="Tracked entities">' + icon('menu') + '</button>' +
    '</header>'
  );
}

/* ---------- sidebar (tracked entities + search history) ---------- */

function formatShortDateTime(iso) {
  if (!iso) return '';
  var d = new Date(iso);
  if (isNaN(d.getTime())) return '';
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
}

function formatDateRange(startIso, endIso) {
  var s = new Date(startIso + 'T00:00:00'), e = new Date(endIso + 'T00:00:00');
  var sameMonth = s.getFullYear() === e.getFullYear() && s.getMonth() === e.getMonth();
  var mS = s.toLocaleDateString('en-US', { month: 'short' });
  if (sameMonth) return mS + ' ' + s.getDate() + '–' + e.getDate() + ', ' + e.getFullYear();
  var mE = e.toLocaleDateString('en-US', { month: 'short' });
  return mS + ' ' + s.getDate() + ' – ' + mE + ' ' + e.getDate() + ', ' + e.getFullYear();
}

function formatRunTimeframe(run) {
  if (run.time_range) {
    var preset = TIMEFRAME_PRESETS.filter(function (p) { return p.value === run.time_range; })[0];
    return preset ? preset.label : run.time_range;
  }
  if (run.start_date && run.end_date) return formatDateRange(run.start_date, run.end_date);
  return 'All time';
}

function formatRunCounts(run) {
  return (run.written_count == null ? '—' : run.written_count) + ' written of ' +
    (run.fetched_count == null ? '—' : run.fetched_count) + ' fetched';
}

function renderSidebar() {
  var rows;
  if (!state.projectsLoaded) {
    rows = renderSidebarSkeleton();
  } else if (!state.projects.length) {
    rows = '<p class="sidebar-empty">No entities yet.</p>';
  } else {
    rows = state.projects.map(function (p) {
      var active = p.slug === state.projectSlug;
      var expanded = p.slug === state.expandedProjectSlug;
      var history = '';
      if (expanded) {
        if (!state.expandedRuns) {
          history = renderRunHistorySkeleton();
        } else if (!state.expandedRuns.length) {
          history = '<div class="sidebar-run-history"><p class="sidebar-run-meta">No search runs recorded.</p></div>';
        } else {
          history = '<div class="sidebar-run-history">' + state.expandedRuns.map(function (run) {
            return (
              '<div class="sidebar-run-row">' +
                '<span class="sidebar-run-range">' + esc(formatRunTimeframe(run)) +
                  (run.status === 'error' ? ' &middot; failed' : '') + '</span>' +
                '<span class="sidebar-run-indicators">' + esc(run.indicator_names.join(', ') || 'No indicators') + '</span>' +
                '<span class="sidebar-run-meta">' + esc(formatRunCounts(run)) + ' &middot; ' + esc(formatShortDateTime(run.started_at)) + '</span>' +
              '</div>'
            );
          }).join('') + '</div>';
        }
      }
      // The session's own poll (isJobActive) is more current than the sidebar's ~15s
      // baseline refresh (p.running) for a job this tab already knows about -- fall
      // back to the server's flag for one started elsewhere that hasn't been attached
      // to yet (see attachToExternalJob).
      var running = isJobActive(p.slug) || p.running;
      var runningDot = running
        ? '<span class="sidebar-entity-running-dot" aria-hidden="true"></span>' : '';
      var metaText = running ? 'Running…'
        : (p.last_searched_at ? esc(formatShortDateTime(p.last_searched_at)) : 'Never searched');
      return (
        '<div class="sidebar-entity">' +
          '<div class="sidebar-entity-row-wrap">' +
            '<button class="sidebar-entity-row' + (active ? ' active' : '') + '" data-slug="' + esc(p.slug) + '">' +
              '<span class="sidebar-entity-name">' + esc(p.name) + '</span>' +
              '<span class="sidebar-entity-meta">' + runningDot + metaText + '</span>' +
            '</button>' +
            '<button class="icon-btn sidebar-entity-expand" data-slug="' + esc(p.slug) + '" aria-label="Search history">' + icon(expanded ? 'chevron-up' : 'chevron-down') + '</button>' +
          '</div>' + history +
        '</div>'
      );
    }).join('');
  }
  return (
    '<nav class="sidebar' + (state.sidebarOpen ? ' open' : '') + '" aria-label="Tracked entities">' +
      '<button id="btn-new-search" class="sidebar-new-search">' + icon('plus') + ' New search</button>' +
      '<p class="sidebar-section-label">Tracked entities</p>' +
      '<div class="sidebar-entity-list">' + rows + '</div>' +
    '</nav>'
  );
}

function loadProjects() {
  return apiGet('/api/projects').then(function (res) {
    state.projects = res.projects;
    state.projectsLoaded = true;
    pruneFinishedJobs();
    // Picks up a job running for an entity this session hasn't polled itself -- e.g.
    // started from another browser tab, or still finishing after a page reload.
    res.projects.forEach(function (p) {
      if (p.running && p.running_job_id) attachToExternalJob(p.slug, p.running_job_id);
    });
  }).catch(function () {
    state.projectsLoaded = true;
  });
}

function selectProject(slug) {
  // Every tracked entity has its own separate database, so ids are not shared across
  // projects -- clear every bit of the previous project's findings/selection state,
  // not just the overview, so nothing stale (a selected row, an active report) can be
  // mistaken for something in the newly-selected project.
  state.projectSlug = slug;
  state.view = 'results';
  state.resultsTab = 'overview';
  state.sidebarOpen = false;
  state.overview = null;
  state.reportList = null;
  state.reportListTotals = null;
  state.listError = null;
  state.findingsQuery = '';
  state.pendingDocId = null;
  state.pendingScroll = null;
  state.queue = [];
  state.screening = null;
  state.screeningError = null;
  state.screeningFilter = 'all';
  state.screeningExpanded = {};
  state.screeningIndicatorsOpen = false;
  state.screeningBusy = false;
  state.reviewActiveDocId = null;
  state.statusFilter = 'all';
  state.indicatorFilter = 'all';
  state.reviewFilter = 'all';
  state.activeFindingId = null;
  state.activeDocument = null;
  state.reportSiblings = [];
  state.chatMessages = [];
  state.chatCitations = {};
  state.chatLoaded = false;
  state.chatInput = '';
  state.chatBusy = false;
  state.searchCriteriaOpen = false;
  state.overviewIndicator = null;
  state.indicatorReports = {};
  state.indicatorReportLoading = null;
  state.indicatorReportError = null;
  state.openCitations = {};
  state.showUncited = false;
  state.findingsScope = 'used';
  state.unusedOutcome = 'all';
  state.coverage = null;
  state.coverageLoading = false;
  state.coverageError = null;
  try { localStorage.setItem(LAST_PROJECT_KEY, slug); } catch (e) { /* private mode etc. */ }
  render();
  scrollToTop();
  loadOverview().then(render).catch(function (err) { state.toast = err.message; render(); });
}

function toggleProjectHistory(slug) {
  if (state.expandedProjectSlug === slug) {
    state.expandedProjectSlug = null;
    state.expandedRuns = null;
    render();
    return;
  }
  state.expandedProjectSlug = slug;
  state.expandedRuns = null;
  render();
  apiGet('/api/projects/' + slug + '/runs').then(function (res) {
    if (state.expandedProjectSlug !== slug) return; // analyst moved on before this resolved
    state.expandedRuns = res.runs;
    render();
  }).catch(function () {
    if (state.expandedProjectSlug !== slug) return;
    state.expandedRuns = [];
    render();
  });
}

function bindSidebarEvents() {
  var newSearchBtn = document.getElementById('btn-new-search');
  if (newSearchBtn) newSearchBtn.onclick = function () {
    state.projectSlug = null;
    state.view = 'search';
    state.sidebarOpen = false;
    render();
    scrollToTop();
  };
  document.querySelectorAll('.sidebar-entity-row').forEach(function (btn) {
    btn.onclick = function () { selectProject(btn.dataset.slug); };
  });
  document.querySelectorAll('.sidebar-entity-expand').forEach(function (btn) {
    btn.onclick = function (e) { e.stopPropagation(); toggleProjectHistory(btn.dataset.slug); };
  });
  var scrim = document.getElementById('sidebar-scrim');
  if (scrim) scrim.onclick = function () { state.sidebarOpen = false; render(); };
  var toggle = document.getElementById('btn-toggle-sidebar');
  if (toggle) toggle.onclick = function () { state.sidebarOpen = !state.sidebarOpen; render(); };
}

/* ---------- search view ---------- */

function renderSearchView() {
  var aliasChips = state.aliases.map(function (a, i) {
    return '<span style="display:inline-flex;align-items:center;gap:6px;background:var(--surface-alt);border:1px solid var(--border);border-radius:999px;padding:6px 8px 6px 14px;font-size:14px;">' +
      esc(a) + '<button class="icon-btn remove-alias" data-index="' + i + '" aria-label="Remove alias ' + esc(a) + '">' + icon('x') + '</button></span>';
  }).join('');

  var indicatorRows = state.indicators.map(function (ind, i) {
    return '<div style="position:relative;background:var(--surface);border:1px solid var(--border);border-radius:6px;padding:16px 44px 16px 16px;">' +
      '<button class="icon-btn remove-indicator" data-index="' + i + '" aria-label="Remove indicator ' + (i + 1) + '" style="position:absolute;top:12px;right:12px;">' + icon('x') + '</button>' +
      '<label class="visually-hidden" for="indicator-name-' + i + '">Indicator ' + (i + 1) + ' name</label>' +
      '<input type="text" id="indicator-name-' + i + '" class="indicator-name" data-index="' + i + '" value="' + esc(ind.name) + '" placeholder="Indicator name, e.g. Leadership" style="margin-bottom:8px;font-size:15px;font-weight:600;background:var(--ledger-cream);">' +
      '<label class="visually-hidden" for="indicator-desc-' + i + '">Indicator ' + (i + 1) + ' description</label>' +
      '<textarea id="indicator-desc-' + i + '" class="indicator-desc" data-index="' + i + '" rows="2" placeholder="What counts as evidence for this indicator?" style="background:var(--ledger-cream);">' + esc(ind.description) + '</textarea>' +
    '</div>';
  }).join('');

  var timeframeChips = TIMEFRAME_PRESETS.map(function (p) {
    var active = state.timeframeMode === 'preset' && state.timeframePreset === p.value;
    return '<button class="chip timeframe-preset' + (active ? ' active' : '') + '" data-value="' + p.value + '" style="padding:9px 16px;border-radius:6px;">' + esc(p.label) + '</button>';
  }).join('');
  var customActive = state.timeframeMode === 'custom';

  var customBlock = customActive ? (
    '<div style="display:flex;gap:12px;margin-bottom:8px;">' +
      '<div style="flex:1;"><label style="display:block;font-size:12px;color:var(--ink-muted);margin-bottom:6px;" for="custom-start">Start date</label>' +
        '<input type="date" id="custom-start" value="' + esc(state.customStart) + '"></div>' +
      '<div style="flex:1;"><label style="display:block;font-size:12px;color:var(--ink-muted);margin-bottom:6px;" for="custom-end">End date</label>' +
        '<input type="date" id="custom-end" value="' + esc(state.customEnd) + '"></div>' +
    '</div>' +
    (!isTimeframeValid() ? '<p style="font-size:13px;color:var(--overstated-fg);margin:0 0 8px;">Enter both a start and end date to continue.</p>' : '')
  ) : '';

  var valid = isTimeframeValid() && hasValidIndicators();
  var errorBlock = state.submitError ? '<div class="error-banner">' + esc(state.submitError) + '</div>' : '';
  // Covers only the brief window between clicking submit and the POST resolving with a
  // slug -- once it resolves, the floating job-status overlay (see render()) takes
  // over, keyed by that slug.
  var startingBlock = (state.submitting && !jobFor(state.projectSlug))
    ? '<p style="font-size:14px;color:var(--ink-muted);">Starting…</p>' : '';
  // Only offered while the form is genuinely untouched -- a one-click way to see a
  // real example without that example ever being the form's own default, submittable
  // state.
  var showLoadExample = !state.groupName && !state.aliases.length && !state.indicators.length;
  var loadExampleBlock = showLoadExample
    ? '<button id="btn-load-example" class="ghost-btn" style="margin-bottom:24px;">' + icon('plus') + ' Load example project</button>'
    : '';

  return (
    '<div class="page narrow"><div style="width:100%;max-width:720px;">' +
      '<h1 style="font-size:34px;font-weight:700;margin:0 0 8px;">Start a new search</h1>' +
      '<p style="font-size:15px;color:var(--ink-muted);line-height:1.6;margin:0 0 32px;">Enter the group you\'re researching and the indicators you want Triage to look for. Triage will search recent press coverage, pull out grounded findings, and flag anything that overreaches.</p>' +
      errorBlock +
      loadExampleBlock +

      '<div style="margin-bottom:28px;"><label class="field-label" for="group-name">Group</label>' +
        '<input type="text" id="group-name" value="' + esc(state.groupName) + '" placeholder="e.g. Sinaloa Cartel"></div>' +

      '<div style="margin-bottom:36px;"><label class="field-label" for="alias-input">Also known as <span style="text-transform:none;font-weight:400;color:var(--ink-faint);">(optional)</span></label>' +
        '<div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px;">' + aliasChips + '</div>' +
        '<div style="display:flex;gap:8px;"><input type="text" id="alias-input" value="' + esc(state.aliasInput) + '" placeholder="Add an alias and press Enter">' +
        '<button id="btn-add-alias" class="secondary-btn" style="border-color:#D9CFBC;color:var(--ink);">Add</button></div></div>' +

      '<div style="margin-bottom:12px;"><label class="field-label" style="margin-bottom:4px;">Indicators</label>' +
        '<p style="margin:0;font-size:13px;color:var(--ink-muted);">What do you want to know about this group? Add as many as you need.</p></div>' +
      '<div style="display:flex;flex-direction:column;gap:12px;margin-bottom:14px;">' + indicatorRows + '</div>' +
      '<p id="indicator-hint" style="font-size:13px;color:var(--overstated-fg);margin:0 0 14px;"' + (hasValidIndicators() ? ' hidden' : '') + '>Add at least one indicator with a name and description to continue.</p>' +
      '<button id="btn-add-indicator" class="ghost-btn" style="margin-bottom:36px;">' + icon('plus') + ' Add indicator</button>' +

      '<div style="margin-bottom:12px;"><label class="field-label" style="margin-bottom:4px;">Timeframe</label>' +
        '<p style="margin:0;font-size:13px;color:var(--ink-muted);">Only articles published in this window will be searched. Required for every search.</p></div>' +
      '<div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:12px;">' + timeframeChips +
        '<button id="btn-custom-range" class="chip' + (customActive ? ' active' : '') + '" style="padding:9px 16px;border-radius:6px;">Custom range</button></div>' +
      customBlock +
      '<div style="margin-bottom:32px;"></div>' +

      '<div style="display:flex;align-items:flex-start;gap:10px;margin-bottom:28px;">' +
        '<input type="checkbox" id="review-before-continue" style="margin-top:3px;"' + (state.reviewBeforeContinue ? ' checked' : '') + '>' +
        '<label for="review-before-continue" style="font-size:13px;color:var(--ink-muted);line-height:1.5;">' +
          'Review what the model judges relevant before extracting findings' +
          '<span style="display:block;font-size:12px;color:var(--ink-faint);">Pauses once the relevance check finishes so you can catch anything miscategorized before the costlier extraction and verification calls run.</span>' +
        '</label>' +
      '</div>' +

      '<div style="display:flex;align-items:center;justify-content:flex-end;gap:16px;">' + startingBlock +
        '<button id="btn-submit-search" class="primary-btn"' + (!valid || state.submitting || isJobActive(state.projectSlug) ? ' disabled' : '') + '>Search press reporting →</button></div>' +
      '<p style="text-align:right;font-size:12px;color:var(--ink-faint);margin-top:10px;">Reviews up to 20 recent articles per group.</p>' +
    '</div></div>'
  );
}

/* ---------- results view (Overview / Findings) ---------- */

function renderResultsView() {
  var ov = state.overview;
  if (!ov) return renderResultsSkeleton();

  var TAB_LABELS = { overview: 'Overview', findings: 'Findings', chat: 'Chat' };
  var tabs = ['overview', 'findings', 'chat'].map(function (t) {
    var active = state.resultsTab === t;
    return '<button class="results-tab' + (active ? ' active' : '') + '" data-tab="' + t + '">' + TAB_LABELS[t] + '</button>';
  }).join('');

  var stats = ov.stats;

  var body = state.resultsTab === 'overview' ? renderOverviewTab(ov)
    : state.resultsTab === 'findings' ? renderFindingsTab()
    : renderChatTab();

  return (
    '<div class="page wide">' +
      '<div style="display:flex;align-items:flex-start;justify-content:space-between;margin-bottom:6px;">' +
        '<h1 style="font-size:32px;font-weight:700;margin:0;">' + esc(ov.group) + '</h1>' +
        '<div style="display:flex;gap:10px;">' +
          '<button id="btn-search-criteria" class="secondary-btn" style="display:flex;align-items:center;gap:8px;">' + icon('info') + ' Search criteria</button>' +
          '<button id="btn-export" class="secondary-btn" style="display:flex;align-items:center;gap:8px;">' + icon('download') + ' Export results</button>' +
        '</div>' +
      '</div>' +
      (state.resultsTab === 'findings' ? '<div style="height:14px;"></div>' :
        '<p style="font-size:14px;color:var(--ink-muted);margin:0 0 24px;">' +
          stats.documents_total + (stats.documents_total === 1 ? ' report' : ' reports') + ' retrieved &middot; ' +
          ov.sources.length + ' with findings &middot; ' + stats.datapoints_total + ' findings extracted' +
        '</p>') +
      renderRunNotice() +
      '<div style="display:flex;gap:4px;border-bottom:1px solid var(--border);margin-bottom:' + (state.resultsTab === 'findings' ? '16' : '28') + 'px;">' + tabs + '</div>' +
      body +
      (state.searchCriteriaOpen ? renderSearchCriteriaModal(ov) : '') +
    '</div>'
  );
}

var RUN_NOTICE_MAX_LISTED = 5;
var RUN_NOTICE_MAX_ERROR_CHARS = 160;
var RUN_STAGE_NAMES = {
  relevance: 'Relevance check', extracting: 'Extraction', verifying: 'Verification', dating: 'Dating', summarizing: 'Summary'
};

// A run that finished with failures is not a clean "done": the findings below may be
// missing whatever couldn't be processed. Kept on screen until the analyst dismisses it.
function renderRunNotice() {
  var n = state.runNotice;
  if (!n || n.slug !== state.projectSlug) return '';
  var items = n.failures.slice(0, RUN_NOTICE_MAX_LISTED).map(function (f) {
    var err = f.error.length > RUN_NOTICE_MAX_ERROR_CHARS ? f.error.slice(0, RUN_NOTICE_MAX_ERROR_CHARS) + '…' : f.error;
    return '<li><strong>' + esc(RUN_STAGE_NAMES[f.stage] || f.stage) + '</strong> &middot; ' + esc(err) + '</li>';
  }).join('');
  var more = n.failures.length > RUN_NOTICE_MAX_LISTED
    ? '<li>…and ' + (n.failures.length - RUN_NOTICE_MAX_LISTED) + ' more.</li>' : '';
  return '<div class="warning-banner" role="alert">' +
    '<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;">' +
      '<div><p style="margin:0 0 6px;font-weight:600;">' + esc(n.message) + '</p>' +
      '<p style="margin:0 0 6px;">These results may be incomplete. Running the search again retries them.</p>' +
      '<ul style="margin:0;padding-left:18px;">' + items + more + '</ul></div>' +
      '<button id="btn-dismiss-run-notice" class="icon-btn" aria-label="Dismiss this notice">' + icon('x') + '</button>' +
    '</div></div>';
}

function renderSearchCriteriaModal(ov) {
  var aliasChips = ov.aliases.length
    ? ov.aliases.map(function (a) { return '<span class="detail-chip">' + esc(a) + '</span>'; }).join('')
    : '<span style="font-size:13px;color:var(--ink-faint);">No aliases recorded.</span>';

  var indicatorRows = ov.indicators.map(function (ind) {
    return '<div class="criteria-indicator">' +
      '<p class="criteria-indicator-name">' + esc(ind.name) + '</p>' +
      '<p class="criteria-indicator-desc">' + esc(ind.description) + '</p>' +
    '</div>';
  }).join('');

  // The most recent search's timeframe -- a project that's only ever had manual
  // uploads, or one that predates search_runs tracking, has no recorded run at all.
  var timeframeText = ov.last_run ? formatRunTimeframe(ov.last_run) : 'No search history recorded for this entity.';
  var multiRunNote = ov.run_count > 1
    ? ' <span style="color:var(--ink-faint);">&middot; ' + ov.run_count + ' searches run -- see full history in the sidebar</span>'
    : '';

  return (
    '<div class="modal-scrim" id="search-criteria-scrim"></div>' +
    '<div class="modal" role="dialog" aria-modal="true" aria-label="Search criteria">' +
      '<div style="display:flex;align-items:flex-start;justify-content:space-between;margin-bottom:20px;">' +
        '<div>' +
          '<p class="section-label" style="margin:0 0 4px;">Search criteria</p>' +
          '<h2 class="serif" style="margin:0;font-size:22px;">' + esc(ov.group) + '</h2>' +
        '</div>' +
        '<button id="btn-close-criteria" class="icon-btn" aria-label="Close">' + icon('x') + '</button>' +
      '</div>' +
      '<p class="section-label" style="margin:0 0 8px;">Also known as</p>' +
      '<div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:24px;">' + aliasChips + '</div>' +
      '<p class="section-label" style="margin:0 0 8px;">Timeframe</p>' +
      '<p style="font-size:14px;margin:0 0 24px;">' + esc(timeframeText) + multiRunNote + '</p>' +
      '<p class="section-label" style="margin:0 0 12px;">Indicators</p>' +
      '<div style="display:flex;flex-direction:column;gap:12px;">' + indicatorRows + '</div>' +
    '</div>'
  );
}

// Closes the search-criteria modal and returns focus to the button that opened it --
// paired with focusing #btn-close-criteria on open, this keeps keyboard/screen-reader
// focus from getting lost when the modal unmounts.
function closeSearchCriteria() {
  state.searchCriteriaOpen = false;
  render();
  var trigger = document.getElementById('btn-search-criteria');
  if (trigger) trigger.focus();
}

/* ---------- overview: sourced indicator reports ---------- */

var CONF_LABELS = { high: 'High', medium: 'Medium', low: 'Low' };
var MONTH_ABBR = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

// Confidence is shown as text AND a three-bar meter (never color alone), in the accent
// navy rather than the sage/amber/red used for verification and review -- a confidence
// level and a fact-check verdict are different questions and must not read as one.
function confBadge(level) {
  return '<span class="conf conf-' + level + '"><span class="conf-bars" aria-hidden="true"><i></i><i></i><i></i></span>' +
    CONF_LABELS[level] + ' confidence</span>';
}

// 'YYYY' / 'YYYY-MM' / 'YYYY-MM-DD' as the precision the report actually supports.
function fmtEventDate(s) {
  var m = /^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?$/.exec(s || '');
  if (!m) return s || '';
  if (!m[2]) return m[1];
  var mon = MONTH_ABBR[+m[2] - 1] || m[2];
  return m[3] ? (+m[3]) + ' ' + mon + ' ' + m[1] : mon + ' ' + m[1];
}
function fmtPublished(s) {
  var d = new Date(s);
  if (!s || isNaN(d.getTime())) return s || '';
  return d.getUTCDate() + ' ' + MONTH_ABBR[d.getUTCMonth()] + ' ' + d.getUTCFullYear();
}

function plural(n, one, many) { return n + ' ' + (n === 1 ? one : many); }

// Which indicator's report is showing. The URL hash (#indicator=slug) keeps the choice
// across a refresh without navigating anywhere -- the report swaps in place.
function currentIndicatorSlug() {
  var ov = state.overview;
  if (!ov || !ov.indicators.length) return null;
  var slugs = ov.indicators.map(function (i) { return i.slug; });
  if (state.overviewIndicator && slugs.indexOf(state.overviewIndicator) !== -1) return state.overviewIndicator;
  var m = /indicator=([^&]+)/.exec(window.location.hash || '');
  var fromHash = m ? decodeURIComponent(m[1]) : null;
  return slugs.indexOf(fromHash) !== -1 ? fromHash : slugs[0];
}

function loadIndicatorReport(slug) {
  var proj = state.projectSlug;
  state.indicatorReportLoading = slug;
  return apiGet('/api/projects/' + proj + '/indicators/' + encodeURIComponent(slug) + '/report')
    .then(function (res) {
      if (state.projectSlug !== proj) return;
      state.indicatorReports[slug] = res;
      state.indicatorReportError = null;
    })
    .catch(function (err) {
      if (state.projectSlug !== proj) return;
      state.indicatorReportError = err.message || 'Could not load this report.';
    })
    .then(function () {
      if (state.indicatorReportLoading === slug) state.indicatorReportLoading = null;
    });
}

// Called after every Overview render: fetches the showing indicator's report the first
// time it's needed. Kept out of render() itself so drawing never starts a request.
function ensureIndicatorReport() {
  var slug = currentIndicatorSlug();
  if (!slug || state.indicatorReports[slug] || state.indicatorReportLoading === slug || state.indicatorReportError) return;
  loadIndicatorReport(slug).then(render);
}

function selectIndicator(slug) {
  state.overviewIndicator = slug;
  state.indicatorReportError = null;
  state.openCitations = {};
  state.showUncited = false;
  try { window.history.replaceState(null, '', '#indicator=' + encodeURIComponent(slug)); } catch (e) { /* no-op */ }
  render();
  loadIndicatorReport(slug).then(render);
}

function generateReport(slug) {
  var proj = state.projectSlug;
  if (isJobActive(proj)) return;
  apiPost('/api/projects/' + proj + '/indicators/' + encodeURIComponent(slug) + '/report')
    .then(function (res) {
      pollJob(res.job_id, proj, function () {
        Promise.all([loadIndicatorReport(slug), loadOverview(), loadProjects()]).then(render).catch(render);
      });
      state.jobsBySlug[proj].kind = 'report';
      render();
    })
    .catch(function (err) { state.toast = err.message; render(); });
}

function basisText(b) {
  var parts = [plural(b.total, 'finding', 'findings') + ' from ' + plural(b.sources, 'outlet', 'outlets'), b.strong + ' well supported'];
  if (b.flagged) parts.push(b.flagged + ' flagged by the fact-check');
  if (b.confirmed) parts.push(b.confirmed + ' confirmed by you');
  return parts.join(' · ');
}

// Memo layout. The page reads as prose: a lede, then one paragraph per claim with at most
// four bullets behind it. Everything that lets the analyst check the claim -- the source
// behind each superscript, why a confidence level was given -- is one click away rather
// than printed beside every sentence.

// Superscript source numbers for one block of text (a paragraph or a bullet). Clicking one
// opens that source's quote under the block (see renderSourceNotes).
function citeSup(blockKey, ids, num) {
  if (!ids.length) return '';
  return '<sup class="cites">' + ids.map(function (id) {
    var open = !!state.openCitations[blockKey + ':' + id];
    return '<button type="button" class="cite' + (open ? ' open' : '') + '" data-key="' + blockKey + ':' + id +
      '" aria-expanded="' + open + '" aria-label="Source ' + num[id] + '">' + num[id] + '</button>';
  }).join('<span class="cite-sep">,</span>') + '</sup>';
}

function renderSourceNotes(blockKey, ids, payload, num) {
  var csv = ids.join(',');
  return ids.filter(function (id) { return state.openCitations[blockKey + ':' + id]; }).map(function (id) {
    var f = payload.evidence[String(id)];
    var sc = STATUS_COLORS[f.verification_status] || STATUS_COLORS.supported;
    var when = fmtPublished(f.published) + (f.event_date ? ' · event ' + fmtEventDate(f.event_date) : '');
    return '<div class="src-note">' +
      '<p class="src-note-meta"><span class="src-note-num">' + num[id] + '</span>' + esc(f.outlet || f.filename) + ' · ' + esc(when) +
        ' <span class="status-pill" style="background:' + sc.bg + ';color:' + sc.fg + ';">' +
        f.verification_status.charAt(0).toUpperCase() + f.verification_status.slice(1) + '</span>' +
        (f.review_status === 'confirmed' ? ' <span class="status-pill" style="background:var(--confirmed-bg);color:var(--confirmed-fg);">Confirmed</span>' : '') +
      '</p>' +
      '<p class="src-note-quote">&ldquo;' + esc(f.evidence_quote) + '&rdquo;</p>' +
      '<button type="button" class="link-btn open-evidence" data-id="' + f.id + '" data-ids="' + csv + '">Read it in the article →</button>' +
    '</div>';
  }).join('');
}

// The confidence level beside a claim. Clicking it says why (the model's reason, and what the
// evidence rules did to it) -- shown once asked for, so the page stays quiet by default.
function confTag(claim, key) {
  var open = !!state.openCitations['why:' + key];
  return '<button type="button" class="conf-tag why-toggle conf-' + claim.confidence + '" data-key="why:' + key + '" aria-expanded="' + open + '">' +
    '<span class="conf-bars" aria-hidden="true"><i></i><i></i><i></i></span>' + CONF_LABELS[claim.confidence] + ' confidence' +
    '<span class="conf-hint">' + (open ? 'hide' : 'why?') + '</span></button>';
}

function renderWhy(claim, key) {
  if (!state.openCitations['why:' + key]) return '';
  var text = claim.confidence_reason ? esc(claim.confidence_reason) : '';
  if (claim.capped) {
    text += (text ? ' ' : '') + '<strong>Lowered from ' + CONF_LABELS[claim.model_confidence] + ':</strong> ' + esc(claim.cap_reason);
  }
  return '<p class="why">' + text + '<span class="why-basis">' + esc(basisText(claim.basis)) + '</span></p>';
}

function renderBullets(items, keyPrefix, payload, num) {
  if (!items.length) return '';
  return '<ul class="memo-bullets">' + items.map(function (it, i) {
    var key = keyPrefix + i;
    return '<li>' + esc(it.text) + citeSup(key, it.finding_ids, num) + renderSourceNotes(key, it.finding_ids, payload, num) + '</li>';
  }).join('') + '</ul>';
}

// One claim as a dashboard card: confidence label, headline, the paragraph, then the
// evidence bullets. The card keeps its natural height (the grid aligns to the top), so
// opening a source quote in one card never stretches its neighbour.
function renderCard(s, i, payload, num) {
  var key = 's' + i;
  var c = s.claim;
  return '<article class="panel claim-card">' +
    '<h3 class="card-h">' + esc(s.heading) + '</h3>' +
    '<p class="card-p">' + esc(c.text) + citeSup(key, c.finding_ids, num) + '</p>' +
    renderSourceNotes(key, c.finding_ids, payload, num) +
    renderBullets(s.support, key + 'b', payload, num) +
    '<div class="conf-foot">' + renderWhy(c, key) + confTag(c, key) + '</div>' +
  '</article>';
}

function dateToMs(s) {
  var p = s.split('-');
  return Date.UTC(+p[0], p[1] ? +p[1] - 1 : 0, p[2] ? +p[2] : 1);
}

// Numbered dots on a time axis scaled to the real dates (so a three-week gap looks like
// one). Dots too close to share a row stack upward. The list below carries the same
// numbers and is the accessible version of the graph.
function renderChronologyGraph(dated) {
  if (dated.length < 2) return '';
  var W = 400, padX = 18, step = 22, gap = 24;
  var ms = dated.map(function (e) { return dateToMs(e.date); });
  var min = Math.min.apply(null, ms), max = Math.max.apply(null, ms);
  var span = Math.max(max - min, 86400000);
  var lastX = [], maxLane = 0;
  var dots = dated.map(function (e, i) {
    var x = padX + ((ms[i] - min) / span) * (W - 2 * padX);
    var lane = 0;
    while (lastX[lane] !== undefined && x - lastX[lane] < gap) lane++;
    lastX[lane] = x;
    maxLane = Math.max(maxLane, lane);
    return { x: x, lane: lane, n: i + 1 };
  });
  var H = 34 + (maxLane + 1) * step, axisY = H - 24;
  var parts = ['<line class="cg-axis" x1="' + padX + '" y1="' + axisY + '" x2="' + (W - padX) + '" y2="' + axisY + '"/>'];
  dots.forEach(function (d) {
    var y = axisY - 14 - d.lane * step;
    parts.push('<line class="cg-stem" x1="' + d.x.toFixed(1) + '" y1="' + (y + 9) + '" x2="' + d.x.toFixed(1) + '" y2="' + axisY + '"/>');
    parts.push('<circle class="cg-dot" cx="' + d.x.toFixed(1) + '" cy="' + y + '" r="9"/>');
    parts.push('<text class="cg-n" x="' + d.x.toFixed(1) + '" y="' + y + '" text-anchor="middle" dominant-baseline="central">' + d.n + '</text>');
  });
  parts.push('<text class="cg-tick" x="' + padX + '" y="' + (axisY + 17) + '" text-anchor="start">' + esc(fmtEventDate(dated[0].date)) + '</text>');
  parts.push('<text class="cg-tick" x="' + (W - padX) + '" y="' + (axisY + 17) + '" text-anchor="end">' + esc(fmtEventDate(dated[dated.length - 1].date)) + '</text>');
  return '<svg class="chrono-graph" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' + dated.length +
    ' dated events from ' + esc(fmtEventDate(dated[0].date)) + ' to ' + esc(fmtEventDate(dated[dated.length - 1].date)) + '">' + parts.join('') + '</svg>';
}

function renderChronology(rep, payload, num) {
  if (!rep.timeline.length) {
    return '<section class="panel chrono"><p class="panel-label">Chronology</p><p class="memo-note">No dated events in this report.</p></section>';
  }
  var dated = rep.timeline.filter(function (e) { return e.date; });
  var undated = rep.timeline.filter(function (e) { return !e.date; });
  function row(e, n, key) {
    return '<li><span class="tl-n' + (n ? '' : ' none') + '">' + (n || '·') + '</span>' +
      '<span class="tl-date">' + (e.date ? esc(fmtEventDate(e.date)) : 'Undated') + '</span>' +
      '<span class="tl-label">' + esc(e.label) + citeSup(key, e.finding_ids, num) + renderSourceNotes(key, e.finding_ids, payload, num) + '</span></li>';
  }
  return '<section class="panel chrono"><p class="panel-label">Chronology</p>' +
    renderChronologyGraph(dated) +
    '<ol class="chrono-list">' +
      dated.map(function (e, i) { return row(e, i + 1, 'tl' + i); }).join('') +
      undated.map(function (e, i) { return row(e, 0, 'tu' + i); }).join('') +
    '</ol>' +
    '<p class="memo-note" style="margin:8px 0 0;">When the reports say each event happened, not when it was published.</p></section>';
}

function renderStats(rep, p, outletCount) {
  var t = { high: 0, medium: 0, low: 0 };
  rep.sections.forEach(function (s) { t[s.claim.confidence] += 1; });
  var total = t.high + t.medium + t.low;
  var bar = total ? '<span class="tally-bar" aria-hidden="true">' + ['high', 'medium', 'low'].filter(function (l) { return t[l]; }).map(function (l) {
    return '<span class="tally-seg conf-fill-' + l + '" style="flex:' + t[l] + ';"></span>';
  }).join('') + '</span>' : '';
  return '<div class="stats">' +
    '<div class="stat"><span class="stat-n">' + p.finding_count + '</span><span class="stat-l">findings</span></div>' +
    '<div class="stat"><span class="stat-n">' + outletCount + '</span><span class="stat-l">outlets</span></div>' +
    '<div class="stat stat-wide"><span class="stat-n">' + total + '</span><span class="stat-l">claims &middot; ' +
      t.high + ' high, ' + t.medium + ' medium, ' + t.low + ' low</span>' + bar + '</div>' +
  '</div>';
}

function renderSources(rep, payload, num) {
  var all = rep.citation_order.join(',');
  // One row per article: two findings from the same report share a row and list both numbers.
  var docs = [], byDoc = {};
  rep.citation_order.forEach(function (id) {
    var f = payload.evidence[String(id)];
    if (!byDoc[f.document_id]) { byDoc[f.document_id] = { f: f, ids: [] }; docs.push(byDoc[f.document_id]); }
    byDoc[f.document_id].ids.push(id);
  });
  var items = docs.map(function (d) {
    return '<li><span class="src-n">' + d.ids.map(function (id) { return num[id]; }).join(', ') + '</span><span class="src-body">' +
      '<button type="button" class="src-link open-evidence" data-id="' + d.ids[0] + '" data-ids="' + all + '">' + esc(d.f.outlet || d.f.filename) + '</button>' +
      '<span class="src-date">' + esc(fmtPublished(d.f.published)) + '</span>' +
      '<span class="src-title">' + esc(d.f.title) + '</span></span></li>';
  }).join('');

  var uncited = '';
  if (rep.uncited_ids.length) {
    uncited = '<button type="button" id="btn-toggle-uncited" class="link-btn">' + (state.showUncited ? 'Hide' : 'Show') + ' ' +
      plural(rep.uncited_ids.length, 'finding', 'findings') + ' not used in this report</button>' +
      (state.showUncited ? '<ul class="unused">' + rep.uncited_ids.map(function (id) {
        var f = payload.evidence[String(id)];
        var sc = STATUS_COLORS[f.verification_status] || STATUS_COLORS.supported;
        return '<li><span class="status-pill" style="background:' + sc.bg + ';color:' + sc.fg + ';">' +
          f.verification_status.charAt(0).toUpperCase() + f.verification_status.slice(1) + '</span> ' +
          esc(f.assessment) + ' <span class="src-date">' + esc(f.outlet || f.filename) + '</span></li>';
      }).join('') + '</ul>' : '');
  }
  return '<section class="panel sources-panel"><p class="panel-label">Sources</p><ol class="sources">' + items + '</ol>' + uncited + '</section>';
}

function renderIndicatorReport(slug, card) {
  var p = state.indicatorReports[slug];
  if (!p) {
    return state.indicatorReportError
      ? '<div class="dash"><p class="memo-note">' + esc(state.indicatorReportError) + '</p></div>'
      : '<div class="dash"><p class="memo-note">Loading the report…</p></div>';
  }
  var busy = isJobActive(state.projectSlug);
  var name = p.indicator.name;
  var genLabel = busy ? 'Working…' : (p.state === 'ready' ? 'Regenerate' : 'Write the report');
  var genBtn = '<button type="button" id="btn-gen-report" class="' + (p.state === 'ready' && !p.stale ? 'secondary-btn' : 'primary-btn') + '"' +
    (busy || !p.finding_count ? ' disabled' : '') + ' data-slug="' + esc(slug) + '">' + genLabel + '</button>';
  var kicker = esc(state.overview.group) + ' &middot; Indicator report';

  if (p.state !== 'ready') {
    return '<div class="dash"><header class="dash-header"><div><p class="memo-kicker">' + kicker + '</p>' +
      '<h2 class="dash-title">' + esc(name) + '</h2><p class="memo-dek">' + esc(p.indicator.description) + '</p></div></header>' +
      '<section class="panel" style="max-width:640px;">' +
      (p.finding_count
        ? '<p class="card-p">' + plural(p.finding_count, 'finding', 'findings') + ' so far. Triage can write them up as a short report: ' +
          'a bottom line, a chronology, and one card per claim with its sourced evidence and a confidence level you can check against the quotes.</p>' +
          (card && card.summary ? '<p class="memo-note">Quick take: ' + esc(card.summary) + '</p>' : '') +
          '<p style="margin:0 0 6px;">' + genBtn + '</p><p class="memo-note" style="margin:0;">One AI call' +
          (p.undated_count ? ', plus dating ' + plural(p.undated_count, 'finding', 'findings') + ' first' : '') + '.</p>'
        : '<p class="card-p" style="margin:0;">No findings for this indicator yet.</p>') +
      '</section></div>';
  }

  var rep = p.report;
  var num = {};
  rep.citation_order.forEach(function (id, i) { num[id] = i + 1; });
  var outlets = {};
  Object.keys(p.evidence).forEach(function (id) { var f = p.evidence[id]; outlets[f.outlet || f.filename] = true; });
  var outletCount = Object.keys(outlets).length;

  var stale = p.stale
    ? '<div class="warning-banner" role="status" style="margin-bottom:18px;"><p style="margin:0;">The findings have changed since this report was written (new, dismissed or re-verified findings). Regenerate it to bring it up to date.</p></div>'
    : '';

  var bl = rep.bottom_line;
  var lede = '<section class="panel hero-lede"><p class="panel-label">Bottom line</p>' +
    '<p class="lede-text">' + esc(bl.text) + citeSup('bl', bl.finding_ids, num) + '</p>' +
    renderSourceNotes('bl', bl.finding_ids, p, num) +
    '<div class="conf-foot conf-foot-hero">' + renderWhy(bl, 'bl') + confTag(bl, 'bl') + '</div>' +
    renderStats(rep, p, outletCount) + '</section>';

  var conflicts = rep.conflicts.length
    ? '<section class="panel"><p class="panel-label">Where sources disagree</p>' + renderBullets(rep.conflicts, 'cf', p, num) + '</section>' : '';
  var gaps = rep.gaps.length
    ? '<section class="panel"><p class="panel-label">What the reports don’t say</p><ul class="memo-bullets">' +
      rep.gaps.map(function (g) { return '<li>' + esc(g) + '</li>'; }).join('') + '</ul></section>' : '';

  return '<div class="dash">' +
    '<header class="dash-header">' +
      '<div><p class="memo-kicker">' + kicker + '</p><h2 class="dash-title">' + esc(name) + '</h2>' +
        '<p class="memo-dek">' + esc(p.indicator.description) + '</p></div>' +
      '<div class="dash-actions"><p>Written ' + esc(formatShortDateTime(p.generated_at)) +
        (p.undated_count ? ' &middot; ' + plural(p.undated_count, 'finding', 'findings') + ' undated' : '') + '</p>' +
        '<div><button type="button" id="btn-see-findings" class="link-btn" data-slug="' + esc(slug) + '">All findings →</button> ' + genBtn + '</div></div>' +
    '</header>' +
    stale +
    '<div class="hero">' + lede + renderChronology(rep, p, num) + '</div>' +
    '<div class="card-grid-2">' + rep.sections.map(function (s, i) { return renderCard(s, i, p, num); }).join('') + '</div>' +
    ((conflicts || gaps) ? '<div class="card-grid-2">' + conflicts + gaps + '</div>' : '') +
    renderSources(rep, p, num) +
  '</div>';
}

function renderIndicatorStrip(ov, current) {
  var tabs = ov.indicators.map(function (card) {
    var active = card.slug === current;
    var badge = card.report_state === 'ready'
      ? confBadge(card.report_confidence).replace(' confidence</span>', '</span>') + (card.report_stale ? ' <span class="ind-stale" title="Findings changed since this report was written">updated since</span>' : '')
      : '<span class="ind-none">No report yet</span>';
    return '<button type="button" role="tab" aria-selected="' + active + '" class="ind-tab' + (active ? ' active' : '') + '" data-slug="' + esc(card.slug) + '">' +
      '<span class="ind-name">' + esc(card.name) + '</span>' +
      '<span class="ind-meta">' + plural(card.count, 'finding', 'findings') + '</span>' +
      '<span class="ind-badge">' + badge + '</span>' +
    '</button>';
  }).join('');
  return '<div class="ind-strip" role="tablist" aria-label="Indicators">' + tabs + '</div>';
}

function renderOverviewTab(ov) {
  var current = currentIndicatorSlug();
  var card = ov.indicators.filter(function (c) { return c.slug === current; })[0];

  // Feeds the "Start reviewing" button's label.
  var reportsLeft = ov.sources.filter(function (s) { return s.reviewed < s.count; }).length;
  var anyReviewed = ov.sources.some(function (s) { return s.reviewed > 0; });

  var startLabel = reportsLeft === 0 ? 'Review all findings again →'
    : anyReviewed ? 'Continue reviewing · ' + reportsLeft + (reportsLeft === 1 ? ' report' : ' reports') + ' left →'
    : 'Start reviewing →';

  return (
    renderIndicatorStrip(ov, current) +
    (current ? renderIndicatorReport(current, card) : '<p style="color:var(--ink-faint);">No indicators in this project.</p>') +
    '<p style="margin:4px 0 0;"><button id="btn-start-reviewing" class="primary-btn">' + startLabel + '</button></p>' +
    renderCoverage()
  );
}

function reviewLabelFor(f) {
  if (f.review_status === 'confirmed' && f.review_source === 'auto_rule') return 'Confirmed (auto)';
  return f.review_status.charAt(0).toUpperCase() + f.review_status.slice(1);
}

/* ---------- findings: report list (left) + reading pane (right) ---------- */

// The Findings tab works like a mail client. The left pane lists reports (the unit you
// read); the right pane is the open report with every finding's quote highlighted in the
// text and the active finding docked above it, where you confirm or dismiss it. The four
// filters apply to findings -- a report is listed if it has at least one match.

var FINDINGS_SORTS = [
  { value: 'needs_review', label: 'Needs review first' },
  { value: 'newest', label: 'Newest first' },
  { value: 'outlet', label: 'Outlet A–Z' }
];
var VERIFICATION_OPTIONS = [
  { value: 'all', label: 'Any' }, { value: 'supported', label: 'Supported' },
  { value: 'overstated', label: 'Overstated' }, { value: 'unsupported', label: 'Unsupported' }
];
var REVIEW_OPTIONS = [
  { value: 'all', label: 'Any' }, { value: 'unreviewed', label: 'Unreviewed' },
  { value: 'confirmed', label: 'Confirmed' }, { value: 'auto_confirmed', label: 'Auto-confirmed' },
  { value: 'dismissed', label: 'Dismissed' }
];
var GROUNDING_LINES = {
  confirmed: { cls: 'ok', text: 'Quote found in the report' },
  fuzzy_match: { cls: 'warn', text: 'Quote approximately matches the report' },
  not_found: { cls: 'bad', text: 'Quote not found in the report' },
  pending: { cls: 'warn', text: 'Quote not checked yet' }
};
var WIDE_LAYOUT_MIN_PX = 1100; // below this the list and the pane take turns (see .split in the CSS)

function resetFindingFilters() {
  state.statusFilter = 'all';
  state.indicatorFilter = 'all';
  state.reviewFilter = 'all';
  state.findingsQuery = '';
}

function listParams() {
  var p = new URLSearchParams();
  if (state.statusFilter !== 'all') p.set('verification', state.statusFilter);
  if (state.indicatorFilter !== 'all') p.set('indicator', state.indicatorFilter);
  if (state.reviewFilter !== 'all') p.set('review', state.reviewFilter);
  if (state.findingsQuery) p.set('q', state.findingsQuery);
  p.set('sort', state.findingsSort);
  return p;
}

function loadReportList() {
  var slug = state.projectSlug;
  return apiGet('/api/projects/' + slug + '/report-list?' + listParams().toString()).then(function (res) {
    if (state.projectSlug !== slug) return;
    state.reportList = res.reports;
    state.reportListTotals = res.totals;
    state.listError = null;
    buildQueue();
  }).catch(function (err) {
    if (state.projectSlug !== slug) return;
    state.listError = err.message || 'Could not load the reports.';
  });
}

function listItem(docId) {
  var list = state.reportList || [];
  for (var i = 0; i < list.length; i++) if (list[i].document_id === docId) return list[i];
  return null;
}

function currentDocId() {
  return state.pendingDocId || (state.activeDocument ? state.activeDocument.id : null);
}

function findingById(id) {
  for (var i = 0; i < state.reportSiblings.length; i++) if (state.reportSiblings[i].id === id) return state.reportSiblings[i];
  return null;
}

/* ----- left pane ----- */

function selectHtml(id, label, options, current) {
  return '<label class="rl-sel"><span>' + esc(label) + '</span><select id="' + id + '">' + options.map(function (o) {
    return '<option value="' + esc(o.value) + '"' + (o.value === current ? ' selected' : '') + '>' + esc(o.label) + '</option>';
  }).join('') + '</select></label>';
}

// Typing in the search box must not rebuild the page (that would drop focus mid-word), so
// the list refreshes in place.
function refreshListPane() {
  var rows = document.getElementById('rl-rows');
  var count = document.getElementById('rl-count');
  if (rows) rows.innerHTML = renderListRows();
  if (count) count.textContent = listCountText();
}

/* ----- right pane ----- */

function renderFindingsTab() {
  var hasActive = !!currentDocId();
  return '<div class="split-wrap"><div class="split' + (hasActive ? ' has-active' : '') + '">' +
    renderListPane() + renderReadingPane() + '</div></div>';
}

/* ----- opening reports and findings ----- */

function scrollWithin(container, el, ratio) {
  var c = container.getBoundingClientRect(), r = el.getBoundingClientRect();
  container.scrollTop += (r.top - c.top) - container.clientHeight * ratio;
}

function selectReport(docId) {
  if (docId === currentDocId() && state.activeFindingId) return;
  loadReportPane(docId, null);
}

// A link from elsewhere (Overview evidence, Screening) may point at a report the current
// filters hide; show it by clearing them rather than opening a pane that isn't in the list.
function ensureListHas(docId) {
  var has = function () { return !!listItem(docId); };
  var first = state.reportList === null ? refreshFindings() : Promise.resolve();
  return first.then(function () {
    if (has()) return;
    resetFindingFilters();
    return loadReportList();
  });
}

function openFindingsTab() {
  state.view = 'results';
  state.resultsTab = 'findings';
  scrollToTop();
  render();
  return refreshFindings().then(maybeAutoSelect).catch(function (err) { state.toast = err.message; render(); });
}

function applyListFilters() {
  return loadReportList().then(maybeAutoSelect);
}

// Overview's "Start reviewing": everything still undecided, flagged reports first. With
// nothing left it opens everything instead, so the button never dead-ends.
function startReviewSession() {
  state.findingsScope = 'used';
  resetFindingFilters();
  state.reviewFilter = 'unreviewed';
  state.findingsSort = 'needs_review';
  state.activeDocument = null; state.pendingDocId = null; state.reportSiblings = []; state.activeFindingId = null;
  state.view = 'results';
  state.resultsTab = 'findings';
  scrollToTop();
  render();
  refreshFindings().then(function () {
    if (state.reportList && !state.reportList.length) { state.reviewFilter = 'all'; return loadReportList(); }
  }).then(function () {
    if (state.reportList && state.reportList.length) return loadReportPane(state.reportList[0].document_id, null);
    render();
  }).catch(function (err) { state.toast = err.message; render(); });
}

function closePane() {
  state.activeDocument = null; state.pendingDocId = null; state.reportSiblings = []; state.activeFindingId = null;
  render();
}

/* ----- reviewing ----- */

function reloadOpenReport() {
  var doc = state.activeDocument;
  if (!doc) return Promise.resolve();
  var slug = state.projectSlug;
  return apiGet('/api/projects/' + slug + '/findings?document_id=' + doc.id + '&page_size=500').then(function (res) {
    if (state.projectSlug !== slug || !state.activeDocument || state.activeDocument.id !== doc.id) return;
    state.reportSiblings = res.findings;
  });
}

function applyAutoTriage() {
  state.autoTriageBusy = true;
  render();
  apiPost('/api/projects/' + state.projectSlug + '/findings/auto-triage')
    .then(function (res) {
      state.autoTriageBusy = false;
      state.toast = 'Auto-confirmed ' + res.count + ' finding' + (res.count === 1 ? '' : 's') + '.';
      return Promise.all([refreshFindings(), reloadOpenReport()]);
    })
    .then(render)
    .catch(function (err) {
      state.autoTriageBusy = false;
      state.toast = err.message;
      render();
    });
}

// After a render that changed what's open. `top` opens a report at its headline -- reading
// starts there. `quote` brings the open finding's quote into view, which is only for when
// the analyst asked for it (picking a finding, stepping within a report, following a
// citation). The open report's row is kept visible in the list. Anything else keeps its
// scroll position (render() restores it), so an incidental re-render never moves you.
function applyPendingScroll() {
  var want = state.pendingScroll;
  state.pendingScroll = null;
  if (!want) return;
  var pane = document.getElementById('reading-pane');
  if (want.top && pane) pane.scrollTop = 0;
  if (want.quote) {
    var mark = document.getElementById('active-quote');
    if (pane && mark) scrollWithin(pane, mark, 0.4);
  }
  if (want.row) {
    var list = document.getElementById('rl-rows'), row = list && list.querySelector('.rl-row.active');
    if (list && row) {
      var lr = list.getBoundingClientRect(), rr = row.getBoundingClientRect();
      if (rr.top < lr.top || rr.bottom > lr.bottom) scrollWithin(list, row, 0.3);
    }
  }
}

// Loads a report and its findings into the pane. preferId picks which finding opens; with
// none given, it's the first unreviewed one among those matching the list's filters (so
// opening a report lands where the work is), else the first. The pane opens at the top of
// the report unless toQuote says the analyst was sent to a particular quote.
function loadReportPane(docId, preferId, toQuote) {
  var slug = state.projectSlug;
  var scroll = function () { return toQuote ? { quote: true, row: true } : { top: true, row: true }; };
  state.pendingDocId = docId;
  state.reportError = null;
  state.activeFindingId = preferId || null;
  var cached = state.activeDocument && state.activeDocument.id === docId ? state.activeDocument : null;
  if (!cached) { state.activeDocument = null; state.reportSiblings = []; }
  state.pendingScroll = scroll();
  render();
  return Promise.all([
    cached ? Promise.resolve(cached) : apiGet('/api/projects/' + slug + '/documents/' + docId),
    apiGet('/api/projects/' + slug + '/findings?document_id=' + docId + '&page_size=500')
  ]).then(function (res) {
    if (state.projectSlug !== slug || state.pendingDocId !== docId) return;
    state.activeDocument = res[0];
    state.reportSiblings = res[1].findings;
    state.pendingDocId = null;
    if (!preferId || !findingById(preferId)) {
      // A report opens on its first indicator, in the order the rail lists them -- predictably,
      // whatever has or hasn't been decided (the rail's marks show where the work is). When the
      // list's filters are narrowing things down, it opens on the first indicator with a match.
      // (Not "the first finding the server returned": that sorts indicators alphabetically, which
      // is not the order the rail shows them in.)
      var item = listItem(docId);
      var matching = item ? item.finding_ids : [];
      var inFilter = function (s) { return !matching.length || matching.indexOf(s.id) !== -1; };
      var groups = buildGroups(state.reportSiblings), pick = null;
      groups.some(function (g) {
        pick = g.points.filter(inFilter)[0] || null;
        return !!pick;
      });
      state.activeFindingId = (pick || (groups[0] && groups[0].points[0]) || {}).id || null;
    }
    state.pendingScroll = scroll();
    render();
  }).catch(function (err) {
    if (state.projectSlug !== slug || state.pendingDocId !== docId) return;
    state.pendingDocId = null;
    state.reportError = err.message || 'Could not load this report.';
    render();
  });
}

// opts.toQuote: bring the finding's quote into view when its report opens (a citation from
// the Overview). Without it a report opens at its headline.
function openFinding(id, documentId, opts) {
  var f = findingById(id);
  var docId = f ? f.document_id : documentId;
  if (docId === undefined || docId === null) return;
  var arriving = state.resultsTab !== 'findings' || state.view !== 'results';
  state.view = 'results';
  state.resultsTab = 'findings';
  state.findingsScope = 'used';
  if (arriving) scrollToTop();
  if (f && state.activeDocument && state.activeDocument.id === docId) {
    // another finding in the report already on screen: take the analyst to its quote
    state.activeFindingId = id;
    state.pendingScroll = { quote: true, row: true };
    render();
    return;
  }
  var toQuote = !!(opts && opts.toQuote);
  ensureListHas(docId).then(function () { return loadReportPane(docId, id, toQuote); })
    .catch(function (err) { state.toast = err.message; render(); });
}

function openEvidence(idsCsv, id) {
  var payload = state.indicatorReports[currentIndicatorSlug()];
  if (!payload) return;
  openFinding(id, payload.evidence[String(id)].document_id, { toQuote: true });
}

/* ----- findings grouped by indicator ----- */

// A report often has several findings under one indicator. They stay separate records (each is
// one specific, quotable claim -- that precision is what the Overview report cites), but the
// analyst decides them together: the unit of review is a report's findings for one indicator.

function isFlagged(f) { return f.verification_status === 'overstated' || f.verification_status === 'unsupported'; }

// A report's findings grouped by indicator, in the project's indicator order (the server groups
// the report list the same way).
function buildGroups(sibs) {
  var order = state.overview.indicators.map(function (i) { return i.slug; });
  var by = {}, groups = [];
  sibs.forEach(function (s) {
    var g = by[s.indicator_slug];
    if (!g) { g = by[s.indicator_slug] = { slug: s.indicator_slug, indicator: s.indicator, points: [] }; groups.push(g); }
    g.points.push(s);
  });
  groups.sort(function (a, b) {
    var ia = order.indexOf(a.slug), ib = order.indexOf(b.slug);
    return (ia < 0 ? 999 : ia) - (ib < 0 ? 999 : ib);
  });
  return groups;
}

function groupState(g) {
  var st = { total: g.points.length, undecided: 0, confirmed: 0, dismissed: 0, flaggedOpen: 0 };
  g.points.forEach(function (p) {
    if (p.review_status === 'confirmed') st.confirmed += 1;
    else if (p.review_status === 'dismissed') st.dismissed += 1;
    else { st.undecided += 1; if (isFlagged(p)) st.flaggedOpen += 1; }
  });
  return st;
}

function focusedFinding() {
  return findingById(state.activeFindingId) || state.reportSiblings[0] || null;
}

function activeGroup() {
  var f = focusedFinding();
  if (!f) return null;
  var groups = buildGroups(state.reportSiblings);
  for (var i = 0; i < groups.length; i++) if (groups[i].slug === f.indicator_slug) return groups[i];
  return null;
}

function groupKey(f) { return f.document_id + ':' + f.indicator_slug; }

// Where the open group sits in the list's queue (-1 when the report isn't in the list).
function groupQueueIndex(f) {
  for (var i = 0; i < state.queue.length; i++) {
    if (state.queue[i].document_id === f.document_id && state.queue[i].slug === f.indicator_slug) return i;
  }
  return -1;
}

// One entry per group with a matching finding, in the order the list shows them. J/K step
// through these.
function buildQueue() {
  state.queue = [];
  (state.reportList || []).forEach(function (r) {
    (r.groups || []).forEach(function (g) {
      if (g.finding_ids.length) state.queue.push({ id: g.finding_ids[0], document_id: r.document_id, slug: g.slug });
    });
  });
}

function groupDot(g) {
  var st = groupState(g);
  if (!st.undecided) {
    if (st.dismissed === st.total) return '<span class="rt-dot rt-dismissed" role="img" aria-label="Dismissed" title="Dismissed">' + icon('x') + '</span>';
    var auto = g.points.every(function (p) { return p.review_status === 'confirmed' && p.review_source === 'auto_rule'; });
    var label = auto ? 'Confirmed (auto)' : 'Reviewed';
    return '<span class="rt-dot rt-confirmed" role="img" aria-label="' + label + '" title="' + label + '">' + icon('check') + '</span>';
  }
  if (st.flaggedOpen) return '<span class="rt-dot rt-flag" role="img" aria-label="Flagged by the fact-check, not reviewed" title="Flagged by the fact-check">!</span>';
  return '<span class="rt-dot rt-open" role="img" aria-label="Not reviewed" title="Not reviewed"></span>';
}

/* ----- the article ----- */

// The article with every finding's quote marked. The open group's quotes are the strong marks
// (the focused finding's also carries id="active-quote", which the pane scrolls to); other
// groups' are quieter. Numbers match the rail. A quote the grounding check couldn't find at all
// (flagged on its card) has no span and so isn't marked.
function renderArticle(doc, siblings, focus) {
  var body = doc.body;
  var spans = doc.spans || {};
  var groups = buildGroups(siblings), gnum = {};
  groups.forEach(function (g, i) { gnum[g.slug] = i + 1; });

  var cands = [];
  siblings.forEach(function (s) {
    var sp = spans[String(s.id)];
    if (sp) cands.push({ s: sp[0], e: sp[1], f: s, n: gnum[s.indicator_slug] });
  });
  // when two quotes overlap, the focused one wins, then the open group's, then the earlier
  function rank(c) { return c.f.id === focus.id ? 0 : (c.f.indicator_slug === focus.indicator_slug ? 1 : 2); }
  cands.sort(function (a, b) { return rank(a) - rank(b) || a.s - b.s; });
  var marks = [];
  cands.forEach(function (c) {
    if (!marks.some(function (m) { return c.s < m.e && m.s < c.e; })) marks.push(c);
  });
  marks.sort(function (a, b) { return a.s - b.s; });
  var marked = {};
  marks.forEach(function (m) { marked[m.f.id] = true; });

  var html = '', re = /[^\n]+/g, para, tagged = {};
  while ((para = re.exec(body)) !== null) {
    var ps = para.index, pe = ps + para[0].length;
    if (!para[0].trim()) continue;
    var out = '', pos = ps;
    marks.forEach(function (m) {
      if (m.e <= ps || m.s >= pe) return;
      var from = Math.max(m.s, ps), to = Math.min(m.e, pe);
      var inGroup = m.f.indicator_slug === focus.indicator_slug, isFocus = m.f.id === focus.id;
      var first = !tagged[m.f.id];
      tagged[m.f.id] = true;
      out += esc(body.slice(pos, from)) +
        '<mark class="q q-' + m.f.review_status + (inGroup ? ' active' : '') + (isFocus ? ' focus' : '') + '" data-id="' + m.f.id + '"' +
        (isFocus && first ? ' id="active-quote"' : '') + '>' + esc(body.slice(from, to)) + '</mark>' +
        (to === m.e ? '<sup class="qn">' + m.n + '</sup>' : '');
      pos = to;
    });
    // Scraped pages are full of page chrome ("World", "WHY FOLLOW?", bylines): a paragraph of a
    // few words with no sentence punctuation and no quote in it is set small and faint, so the
    // prose stands out. Nothing is hidden or altered -- it is only styled.
    var plain = para[0].trim();
    var isFragment = pos === ps && plain.split(/\s+/).length <= 4 && !/[.!?:;,"”)]$/.test(plain);
    html += '<p' + (isFragment ? ' class="frag"' : '') + '>' + out + esc(body.slice(pos, pe)) + '</p>';
  }
  return { html: html, marked: marked };
}

/* ----- the open group's card ----- */

function renderGroupCard(g, focusId, marked, nextLabel) {
  var st = groupState(g), n = g.points.length;
  var key = g.points[0].document_id + ':' + g.slug;
  var points = g.points.map(function (p) {
    var sc = STATUS_COLORS[p.verification_status] || STATUS_COLORS.supported;
    var gl = GROUNDING_LINES[p.grounding_status] || GROUNDING_LINES.pending;
    var ok = p.review_status === 'confirmed', no = p.review_status === 'dismissed';
    return '<li class="gp-point' + (p.id === focusId ? ' focus' : '') + (ok ? ' gp-confirmed' : '') + (no ? ' gp-dismissed' : '') + '" data-id="' + p.id + '">' +
      '<div class="gp-row"><p class="gp-assess">' + esc(p.assessment) + '</p>' +
        '<span class="gp-decide">' +
          '<button type="button" class="gp-btn gp-ok' + (ok ? ' on' : '') + '" data-id="' + p.id + '" data-status="confirmed" aria-pressed="' + ok +
            '" aria-label="Confirm this finding" title="' + (ok ? 'Confirmed. Click to undo.' : 'Confirm this finding') + '">' + icon('check') + '</button>' +
          '<button type="button" class="gp-btn gp-no' + (no ? ' on' : '') + '" data-id="' + p.id + '" data-status="dismissed" aria-pressed="' + no +
            '" aria-label="Dismiss this finding" title="' + (no ? 'Dismissed. Click to undo.' : 'Dismiss this finding') + '">' + icon('x') + '</button>' +
        '</span></div>' +
      '<p class="gp-quote">&ldquo;' + esc(p.evidence_quote) + '&rdquo;' +
        (marked[p.id] ? ' <button type="button" class="link-btn gp-jump" data-id="' + p.id + '">Jump to quote</button>' : '') + '</p>' +
      '<p class="rp-flags"><span class="status-pill" style="background:' + sc.bg + ';color:' + sc.fg + ';">' +
        p.verification_status.charAt(0).toUpperCase() + p.verification_status.slice(1) + '</span> ' +
        '<span class="rp-ground rp-ground-' + gl.cls + '">' + esc(gl.text) + '</span></p>' +
      (p.verification_note ? '<p class="rp-note rp-note-clamp" title="' + esc(p.verification_note) + '">' + esc(p.verification_note) + '</p>' : '') +
      (p.review_status === 'confirmed' && p.review_source === 'auto_rule'
        ? '<p class="rp-note">Auto-confirmed by rule (exact quote match and a supported verdict). Decide it yourself to override.</p>' : '') +
      (p.review_note ? '<p class="gp-usernote">Your note: ' + esc(p.review_note) + '</p>' : '') +
    '</li>';
  }).join('');

  // What the big buttons act on: every finding still undecided, or -- once all are decided --
  // the whole group again.
  var scope = n === 1 ? '' : (st.undecided && st.undecided < n ? ' ' + st.undecided + ' left' : ' all ' + n);
  var draft = state.draftNoteFor === key ? state.draftNote : '';
  return '<div class="rp-card">' +
    '<div class="rp-card-main"><ul class="gp-points">' + points + '</ul></div>' +
    '<div class="rp-card-act">' +
      '<textarea id="review-note" aria-label="A note, added to the findings you decide here (optional)" rows="2" placeholder="Note (optional)">' + esc(draft) + '</textarea>' +
      '<div class="rv-btns">' +
        '<button type="button" id="btn-confirm" class="rv-btn rv-confirm' + (st.confirmed === n ? ' active' : '') + '">' + icon('check') + ' Confirm' + scope + ' &amp; ' + nextLabel + '<span class="key-hint">C</span></button>' +
        '<button type="button" id="btn-dismiss" class="rv-btn rv-dismiss' + (st.dismissed === n ? ' active' : '') + '">' + icon('x') + ' Dismiss' + scope + ' &amp; ' + nextLabel + '<span class="key-hint">D</span></button>' +
      '</div>' +
    '</div>' +
  '</div>';
}

// The open report. Reading comes first: the headline, then the text. The findings sit beside the
// text as a rail (wide panes) or in a bar docked above it (narrow ones), one row per indicator;
// both come from this one markup, switched by the stylesheet's container query on the pane.
function renderReportBody() {
  var doc = state.activeDocument, sibs = state.reportSiblings;
  var f = focusedFinding();
  var article = renderArticle(doc, sibs, f);
  var groups = buildGroups(sibs);

  var qi = groupQueueIndex(f);
  var next = qi !== -1 ? state.queue[qi + 1] : null;
  var nextLabel = qi === -1 ? 'next' : (!next ? 'finish' : (next.document_id !== f.document_id ? 'next report' : 'next'));
  var hasPrev = qi > 0, hasNext = qi !== -1 && !!next;
  var reviewed = groups.filter(function (g) { return groupState(g).undecided === 0; }).length;

  var items = groups.map(function (g, i) {
    var open = g.slug === f.indicator_slug, n = g.points.length;
    var more = n > 1 ? ' (+' + (n - 1) + ' more)' : '';
    return '<li class="rp-item' + (open ? ' active' : '') + '">' +
      '<button type="button" class="rp-tab' + (open ? ' active' : '') + '" data-slug="' + esc(g.slug) + '" aria-pressed="' + open +
        '" title="' + esc(g.indicator) + ' (' + plural(n, 'finding', 'findings') + ')" aria-label="' + esc(g.indicator) + ', ' + plural(n, 'finding', 'findings') + '">' +
        '<span class="rp-tab-n">' + (i + 1) + '</span>' +
        '<span class="rp-tab-text"><span class="rp-tab-name">' + esc(g.indicator) + (n > 1 ? ' <span class="rp-count">' + n + '</span>' : '') + '</span>' +
          (open ? '' : '<span class="rp-tab-snippet">' + esc(g.points[0].assessment + more) + '</span>') + '</span>' +
        groupDot(g) + '</button>' +
      (open ? renderGroupCard(g, f.id, article.marked, nextLabel) : '') +
    '</li>';
  }).join('');

  var confirmable = sibs.filter(function (s) {
    return s.review_status === 'unreviewed' && s.verification_status === 'supported' &&
      (s.grounding_status === 'confirmed' || s.grounding_status === 'fuzzy_match');
  });
  var bulk = confirmable.length > 1
    ? '<button type="button" class="secondary-btn rp-bulk js-confirm-supported">Confirm the ' + confirmable.length + ' supported findings</button>' : '';
  var link = /^https?:\/\//.test(doc.source || '')
    ? ' · <a class="rp-link" href="' + esc(doc.source) + '" target="_blank" rel="noopener noreferrer">Open the original ↗</a>' : '';

  // reading on to the next report in the list
  var list = state.reportList || [], di = -1;
  list.forEach(function (r, i) { if (r.document_id === doc.id) di = i; });
  var nextReport = di !== -1 ? list[di + 1] : null;
  var end = '<div class="rp-end">' + (nextReport
    ? '<span>End of report</span><button type="button" id="btn-next-report" class="secondary-btn" data-doc-id="' + nextReport.document_id + '">Next: ' + esc(nextReport.title) + ' →</button>'
    : '<span>End of report. That was the last one in this list.</span>') + '</div>';

  return '<div class="rp-layout">' +
    '<div class="rp-main">' +
      '<div class="rp-head">' +
        '<div class="rp-meta"><button type="button" id="btn-rp-back" class="ghost-btn rp-back">' + icon('back') + ' Reports</button>' +
          '<span class="rp-outlet">' + esc(doc.outlet || '') + '</span>' +
          (doc.published ? ' · <span>' + esc(fmtPublished(doc.published)) + '</span>' : '') + link +
          ' · <button type="button" id="btn-toggle-marks" class="link-btn">' + (state.hideMarks ? 'Show highlights' : 'Hide highlights') + '</button>' +
          '<span class="rp-bulk-meta">' + bulk + '</span></div>' +
        '<h2 class="rp-title">' + esc(doc.title) + '</h2>' +
      '</div>' +
      '<div class="rp-article report-body' + (state.hideMarks ? ' no-marks' : '') + '">' + article.html + '</div>' +
      end +
    '</div>' +
    '<aside class="rp-rail" aria-label="Findings in this report, by indicator">' +
      '<div class="rp-rail-head"><span class="rp-rail-title">Findings</span><span class="rp-progress">' + reviewed + ' of ' + groups.length + ' reviewed</span>' +
        '<span class="rp-nav"><button type="button" id="btn-prev" class="icon-btn" aria-label="Previous indicator (K)"' + (hasPrev ? '' : ' disabled') + '>' + icon('back') + '</button>' +
          '<button type="button" id="btn-next" class="icon-btn" aria-label="Next indicator (J)"' + (hasNext ? '' : ' disabled') + '>' + icon('forward') + '</button></span></div>' +
      '<ol class="rp-list">' + items + '</ol>' +
      '<div class="rp-rail-foot">' + bulk + '</div>' +
    '</aside>' +
  '</div>';
}

/* ----- the report list ----- */

function renderUsedRows() {
  var list = state.reportList;
  if (state.listError) return '<p class="rl-empty">' + esc(state.listError) + '</p>';
  if (list === null) return '<p class="rl-empty">Loading…</p>';
  if (!list.length) {
    return '<div class="rl-empty"><p>No reports match these filters.</p><button type="button" id="btn-clear-filters" class="link-btn">Clear filters</button></div>';
  }
  var activeId = currentDocId();
  return list.map(function (r) {
    var done = r.reviewed >= r.total;
    var status = done
      ? '<span class="rl-done">' + icon('check') + ' Reviewed</span>'
      : '<span>' + r.group_reviewed + ' of ' + plural(r.group_total, 'indicator', 'indicators') + ' reviewed</span>' +
        (r.flagged_unreviewed ? '<span class="rl-flag">' + plural(r.flagged_unreviewed, 'flagged', 'flagged') + '</span>' : '');
    var count = r.matching !== r.total ? r.matching + ' of ' + plural(r.total, 'finding', 'findings') + ' match' : plural(r.total, 'finding', 'findings');
    return '<button type="button" class="rl-row' + (r.document_id === activeId ? ' active' : '') + (done ? ' done' : '') + '" data-doc-id="' + r.document_id + '">' +
      '<span class="rl-top"><span class="rl-outlet">' + esc(r.outlet || r.filename) + '</span><span class="rl-date">' + esc(fmtPublished(r.published)) + '</span></span>' +
      '<span class="rl-title">' + esc(r.title) + '</span>' +
      '<span class="rl-meta"><span class="rl-inds">' + esc(r.indicators.join(' · ')) + '</span>' +
        '<span>' + esc(count) + '</span>' + status + '</span>' +
    '</button>';
  }).join('');
}

// The list row shows whole-report progress; keep it current as decisions are made, without
// re-sorting the list under the analyst's cursor (it re-sorts the next time it loads).
function refreshListItemStats(docId) {
  var item = listItem(docId);
  if (!item || !state.activeDocument || state.activeDocument.id !== docId) return;
  var sibs = state.reportSiblings, groups = buildGroups(sibs);
  item.total = sibs.length;
  item.reviewed = sibs.filter(function (s) { return s.review_status !== 'unreviewed'; }).length;
  item.flagged_unreviewed = sibs.filter(function (s) { return s.review_status === 'unreviewed' && isFlagged(s); }).length;
  item.group_total = groups.length;
  item.group_reviewed = groups.filter(function (g) { return groupState(g).undecided === 0; }).length;
  (item.groups || []).forEach(function (ig) {
    var g = groups.filter(function (x) { return x.slug === ig.slug; })[0];
    if (!g) return;
    var st = groupState(g);
    ig.total = st.total; ig.reviewed = st.confirmed + st.dismissed; ig.flagged_unreviewed = st.flaggedOpen;
  });
}

/* ----- moving and deciding ----- */

function pickFinding(id) {
  state.activeFindingId = id;
  state.pendingScroll = { quote: true };
  render();
}

function pickGroup(slug) {
  var g = buildGroups(state.reportSiblings).filter(function (x) { return x.slug === slug; })[0];
  if (g) pickFinding(g.points[0].id);
}

function goToOffset(delta) {
  var f = focusedFinding();
  if (!f) return;
  var qi = groupQueueIndex(f);
  var target = null;
  if (qi !== -1) {
    target = state.queue[qi + delta] || null;
  } else {
    // Not in the list (a link into a report the list doesn't include): step within the report.
    var groups = buildGroups(state.reportSiblings), gi = -1;
    groups.forEach(function (g, i) { if (g.slug === f.indicator_slug) gi = i; });
    var g2 = groups[gi + delta];
    if (g2) target = { id: g2.points[0].id, document_id: f.document_id, slug: g2.slug };
  }
  if (!target) {
    state.toast = delta > 0 ? 'That was the last one in this list.' : 'This is the first one in this list.';
    render();
    return;
  }
  // Within a report, follow to the next indicator's quote; into another report, start at its headline.
  openFinding(target.id, target.document_id, { toQuote: target.document_id === f.document_id });
}

function applyReviewLocally(id, status, note) {
  var match = findingById(id);
  if (!match) return;
  match.review_status = status;
  match.review_source = 'human';
  if (note !== undefined) match.review_note = note;
}

// The big Confirm / Dismiss buttons (and the C / D keys): decide the open indicator's findings
// together -- those still undecided, or all of them if everything is already decided. A note in
// the box is added to the findings decided here; otherwise their own notes are left alone.
function setReview(status) {
  var g = activeGroup();
  if (!g) return;
  var st = groupState(g);
  var targets = g.points.filter(function (p) { return st.undecided ? p.review_status === 'unreviewed' : true; });
  var box = document.getElementById('review-note');
  var note = box ? box.value.trim() : '';
  var body = { ids: targets.map(function (p) { return p.id; }), status: status };
  if (note) body.note = note;
  var docId = g.points[0].document_id;
  apiPost('/api/projects/' + state.projectSlug + '/findings/bulk-review', body)
    .then(function () {
      targets.forEach(function (p) { applyReviewLocally(p.id, status, note ? note : undefined); });
      state.draftNote = '';
      refreshListItemStats(docId);
      goToOffset(1);
    })
    .catch(function (err) { state.toast = err.message; render(); });
}

// The small check / cross on one finding: decide just that one and stay put. Pressing the
// choice already made undoes it.
function setPointReview(id, status) {
  var f = findingById(id);
  if (!f) return;
  var next = f.review_status === status ? 'unreviewed' : status;
  apiPost('/api/projects/' + state.projectSlug + '/findings/' + id + '/review', { status: next })
    .then(function () {
      applyReviewLocally(id, next);
      refreshListItemStats(f.document_id);
      render();
    })
    .catch(function (err) { state.toast = err.message; render(); });
}

// Confirms the report's findings that are both fact-checked "supported" and found in the
// text -- never the flagged ones, which need a human look. Their notes are left alone.
function confirmSupportedInReport() {
  var ids = state.reportSiblings.filter(function (s) {
    return s.review_status === 'unreviewed' && s.verification_status === 'supported' &&
      (s.grounding_status === 'confirmed' || s.grounding_status === 'fuzzy_match');
  }).map(function (s) { return s.id; });
  if (!ids.length) return;
  var docId = state.activeDocument.id;
  apiPost('/api/projects/' + state.projectSlug + '/findings/bulk-review', { ids: ids, status: 'confirmed' })
    .then(function () {
      ids.forEach(function (id) { applyReviewLocally(id, 'confirmed'); });
      refreshListItemStats(docId);
      state.toast = 'Confirmed ' + plural(ids.length, 'finding', 'findings') + '.';
      render();
    })
    .catch(function (err) { state.toast = err.message; render(); });
}

/* ---------- findings: reports that weren't used ---------- */

// Reports that didn't become findings (skipped over the name, judged not relevant, nothing
// extracted, unreadable, not judged yet) live beside the ones that did: the same list, the same
// reading pane. Opening one shows the article with the reason it was left out and the action that
// can bring it in -- where this used to be a separate Screening tab.

function screeningRow(docId) {
  var s = state.screening;
  if (!s) return null;
  for (var i = 0; i < s.reports.length; i++) if (s.reports[i].document_id === docId) return s.reports[i];
  return null;
}

function unusedCount() {
  var s = state.screening;
  return s ? s.funnel.total - s.funnel.used : 0;
}

// The reports the "Not used" view lists: those not used, narrowed by the outcome chips and the
// search box. null until the screening data has loaded.
function unusedReports() {
  var s = state.screening;
  if (!s) return null;
  var q = state.findingsQuery.trim().toLowerCase();
  return s.reports.filter(function (r) {
    if (r.outcome === 'used') return false;
    if (state.unusedOutcome !== 'all' && r.outcome !== state.unusedOutcome) return false;
    return !q || (r.title + ' ' + (r.outlet || '') + ' ' + (r.reason || '')).toLowerCase().indexOf(q) !== -1;
  });
}

function unusedReasonLine(r) {
  if (r.outcome === 'skipped') return 'The name wasn’t found in the text, so the model never read it.';
  if (r.outcome === 'unreadable') return 'No usable text could be read from this file.';
  if (r.outcome === 'unjudged') return 'The model hasn’t judged this report yet.';
  if (r.outcome === 'no_findings') return 'Judged relevant, but no specific finding was extracted.';
  return r.reason ? '“' + r.reason + '”' : 'The model gave no reason.';
}

function renderUnusedRows() {
  if (state.screeningError && !state.screening) return '<p class="rl-empty">' + esc(state.screeningError) + '</p>';
  var list = unusedReports();
  if (list === null) return '<p class="rl-empty">Loading…</p>';
  if (!list.length) {
    return '<div class="rl-empty"><p>' + (unusedCount() ? 'No reports match.' : 'Every report was used.') + '</p>' +
      (unusedCount() ? '<button type="button" id="btn-clear-filters" class="link-btn">Clear filters</button>' : '') + '</div>';
  }
  var activeId = currentDocId();
  return list.map(function (r) {
    var o = SCREENING_OUTCOMES[r.outcome];
    return '<button type="button" class="rl-row nu' + (r.document_id === activeId ? ' active' : '') + '" data-doc-id="' + r.document_id + '">' +
      '<span class="rl-top"><span class="rl-outlet">' + esc(r.outlet || r.filename) + '</span><span class="rl-date">' + esc(fmtPublished(r.published)) + '</span></span>' +
      '<span class="rl-title">' + esc(r.title) + '</span>' +
      '<span class="rl-meta"><span class="status-pill" style="background:' + o.colors.bg + ';color:' + o.colors.fg + ';">' + esc(o.label) + '</span>' +
        (r.included_by_analyst ? '<span class="screening-tag">Included by you</span>' : '') +
        '<span class="nu-reason">' + esc(unusedReasonLine(r)) + '</span></span>' +
    '</button>';
  }).join('');
}

function renderListRows() {
  return state.findingsScope === 'unused' ? renderUnusedRows() : renderUsedRows();
}

function listCountText() {
  if (state.findingsScope === 'unused') {
    var u = unusedReports();
    return u ? plural(u.length, 'report', 'reports') + ' not used' : '';
  }
  var t = state.reportListTotals;
  return t ? plural(t.reports, 'report', 'reports') + ' · ' + plural(t.findings, 'finding', 'findings') : '';
}

function renderListPane() {
  var s = state.screening;
  var unused = state.findingsScope === 'unused';
  var usedN = s ? s.funnel.used : (state.reportListTotals ? state.reportListTotals.reports : 0);

  // Only offered when something was left out (and the data to say so has loaded).
  var scope = unusedCount() > 0 || unused
    ? '<div class="rl-scope" role="group" aria-label="Which reports">' +
        '<button type="button" class="rl-scope-btn' + (!unused ? ' active' : '') + '" data-scope="used" aria-pressed="' + !unused + '">With findings <span class="rl-scope-n">' + usedN + '</span></button>' +
        '<button type="button" class="rl-scope-btn' + (unused ? ' active' : '') + '" data-scope="unused" aria-pressed="' + unused + '">Not used <span class="rl-scope-n">' + unusedCount() + '</span></button>' +
      '</div>' : '';

  var controls;
  if (unused) {
    var f = s ? s.funnel : null;
    var chips = f ? [{ value: 'all', label: 'All', count: unusedCount() }].concat(
      SCREENING_ORDER.filter(function (o) { return o !== 'used' && f[o] > 0; }).map(function (o) {
        return { value: o, label: SCREENING_OUTCOMES[o].chip, count: f[o] };
      })).map(function (c) {
        return '<button type="button" class="chip rl-chip' + (state.unusedOutcome === c.value ? ' active' : '') + '" data-value="' + c.value + '">' +
          esc(c.label) + ' <span class="chip-count">' + c.count + '</span></button>';
      }).join('') : '';
    controls = '<div class="rl-chips">' + chips + '</div>';
  } else {
    var indicatorOptions = [{ value: 'all', label: 'All indicators' }].concat(
      state.overview.indicators.map(function (i) { return { value: i.slug, label: i.name }; })
    );
    controls = '<div class="rl-selects">' +
        selectHtml('rl-indicator', 'Indicator', indicatorOptions, state.indicatorFilter) +
        selectHtml('rl-verification', 'Fact-check', VERIFICATION_OPTIONS, state.statusFilter) +
        selectHtml('rl-review', 'Review', REVIEW_OPTIONS, state.reviewFilter) +
        selectHtml('rl-sort', 'Sort', FINDINGS_SORTS, state.findingsSort) +
      '</div>';
  }

  var auto = !unused && state.autoTriageCount > 0
    ? '<button type="button" id="btn-auto-triage" class="secondary-btn rl-auto"' + (state.autoTriageBusy ? ' disabled' : '') +
        ' title="Exact quote match and an independently supported verdict. Always reviewable and reversible.">' +
        (state.autoTriageBusy ? 'Auto-confirming…' : 'Auto-confirm ' + plural(state.autoTriageCount, 'high-confidence finding', 'high-confidence findings')) + '</button>'
    : '';
  return '<aside class="list-pane" aria-label="Reports">' +
    '<div class="rl-filters">' + scope +
      '<input type="search" id="rl-search" class="rl-search" placeholder="' + (unused ? 'Search these reports' : 'Search reports and findings') + '" aria-label="Search reports" value="' + esc(state.findingsQuery) + '">' +
      controls +
      '<div class="rl-bar"><span id="rl-count" class="rl-count">' + esc(listCountText()) + '</span>' +
        '<label class="rl-add' + (state.uploadBusy ? ' disabled' : '') + '">' + icon('plus') + ' Add reports' +
          '<input type="file" id="upload-input" multiple accept=".pdf,.txt,.md" hidden' + (state.uploadBusy ? ' disabled' : '') + '></label></div>' +
      auto +
    '</div>' +
    '<div class="rl-rows" id="rl-rows">' + renderListRows() + '</div>' +
  '</aside>';
}

/* ----- the pane for a report that wasn't used ----- */

function renderUnusedBody() {
  var doc = state.activeDocument, s = state.screening, r = screeningRow(doc.id);
  var article = renderArticle(doc, [], { id: -1, indicator_slug: '' });
  var indicatorName = {};
  if (s) s.indicators.forEach(function (i) { indicatorName[i.slug] = i.name; });
  var busy = state.screeningBusy || isJobActive(state.projectSlug);

  var rail;
  if (!r) {
    rail = '<div class="nu-card"><p class="nu-lead">No findings were extracted from this report.</p></div>';
  } else {
    var o = SCREENING_OUTCOMES[r.outcome];
    var action = '';
    if (r.action === 'ask_model') {
      action = '<button type="button" class="primary-btn nu-act" data-action="ask_model" data-doc-id="' + r.document_id + '"' + (busy ? ' disabled' : '') + '>' +
        (busy ? 'Working…' : 'Ask the model about this report') + '</button>' +
        '<p class="nu-help">The model reads it against your indicators. If it finds something, it’s extracted and moves to “With findings”.</p>';
    } else if (r.action === 'include') {
      action = '<button type="button" class="primary-btn nu-act" data-action="include" data-doc-id="' + r.document_id + '"' + (busy ? ' disabled' : '') + '>' +
        (busy ? 'Working…' : 'Include anyway') + '</button>' +
        '<p class="nu-help">Overrides the model’s verdict: findings are extracted from this report and it moves to “With findings”.</p>';
    }
    rail = '<div class="nu-card">' +
      '<p class="nu-status"><span class="status-pill" style="background:' + o.colors.bg + ';color:' + o.colors.fg + ';">' + esc(o.label) + '</span>' +
        (r.included_by_analyst ? ' <span class="screening-tag">Included by you</span>' : '') + '</p>' +
      '<p class="nu-lead">' + esc(SCREENING_EXPLAINERS[r.outcome] || '') + '</p>' +
      (r.outcome === 'not_relevant' && r.reason && !r.mentions.length ? '<p class="nu-quote">“' + esc(r.reason) + '”</p>' : '') +
      renderScreeningDetail(r, indicatorName, s, true) +
      action +
    '</div>';
  }

  var list = unusedReports() || [], di = -1;
  list.forEach(function (x, i) { if (x.document_id === doc.id) di = i; });
  var nextReport = di !== -1 ? list[di + 1] : null;
  var end = '<div class="rp-end">' + (nextReport
    ? '<span>End of report</span><button type="button" id="btn-next-report" class="secondary-btn" data-doc-id="' + nextReport.document_id + '">Next: ' + esc(nextReport.title) + ' →</button>'
    : '<span>End of report.</span>') + '</div>';
  var link = /^https?:\/\//.test(doc.source || '')
    ? ' · <a class="rp-link" href="' + esc(doc.source) + '" target="_blank" rel="noopener noreferrer">Open the original ↗</a>' : '';

  return '<div class="rp-layout">' +
    '<div class="rp-main">' +
      '<div class="rp-head">' +
        '<div class="rp-meta"><button type="button" id="btn-rp-back" class="ghost-btn rp-back">' + icon('back') + ' Reports</button>' +
          '<span class="rp-outlet">' + esc(doc.outlet || '') + '</span>' +
          (doc.published ? ' · <span>' + esc(fmtPublished(doc.published)) + '</span>' : '') + link + '</div>' +
        '<h2 class="rp-title">' + esc(doc.title) + '</h2>' +
      '</div>' +
      '<div class="rp-article report-body">' + article.html + '</div>' +
      end +
    '</div>' +
    '<aside class="rp-rail" aria-label="Why this report wasn’t used">' +
      '<div class="rp-rail-head"><span class="rp-rail-title">Not used</span></div>' + rail +
    '</aside>' +
  '</div>';
}

function renderReadingPane() {
  var docId = currentDocId();
  var inner;
  if (!docId) {
    inner = state.findingsScope === 'unused'
      ? '<div class="rp-empty"><p class="rp-empty-title">Select a report to see why it wasn’t used</p>' +
        '<p>You read the article here, with the reason it was left out and the action that can bring it in.</p></div>'
      : '<div class="rp-empty"><p class="rp-empty-title">Select a report to read it</p>' +
        '<p>Every finding’s quote is highlighted in the text. Confirm or dismiss findings as you read.</p>' +
        '<p class="rp-keys"><span class="key-hint">J</span> / <span class="key-hint">K</span> next and previous indicator &nbsp; ' +
        '<span class="key-hint">C</span> confirm &nbsp; <span class="key-hint">D</span> dismiss</p></div>';
  } else if (state.reportError) {
    inner = '<div class="rp-empty"><div class="error-banner">' + esc(state.reportError) + '</div></div>';
  } else if (!state.activeDocument || state.activeDocument.id !== docId) {
    inner = '<div class="rp-pad">' + renderReadingSkeleton(false).replace(/^<div class="page">|<\/div>$/g, '') + '</div>';
  } else if (state.reportSiblings.length) {
    inner = renderReportBody();
  } else {
    inner = renderUnusedBody();
  }
  return '<section class="reading-pane" id="reading-pane" data-doc="' + (docId || '') + '" aria-label="Report">' + inner + '</section>';
}

function maybeAutoSelect() {
  if (!currentDocId() && window.innerWidth >= WIDE_LAYOUT_MIN_PX) {
    var first = state.findingsScope === 'unused' ? (unusedReports() || [])[0] : (state.reportList || [])[0];
    if (first) return loadReportPane(first.document_id, null);
  }
  render();
}

// Switches the list between reports with findings and the ones that weren't used.
function setScope(scope, outcome) {
  state.findingsScope = scope;
  state.unusedOutcome = outcome || 'all';
  state.findingsQuery = '';
  state.activeDocument = null; state.pendingDocId = null; state.reportSiblings = []; state.activeFindingId = null;
  render();
  (scope === 'unused' ? loadScreening() : loadReportList()).then(maybeAutoSelect);
}

// Sends the given reports back through the pipeline: 'ask_model' (relevance on exactly these, for
// reports the model never saw) or 'include' (analyst override of a "not relevant" verdict). One
// background job; pollJob keeps the progress line live and surfaces any per-report failure through
// the usual run notice.
function runRecheck(action, ids) {
  if (!ids.length || state.screeningBusy || isJobActive(state.projectSlug)) return;
  state.screeningBusy = true;
  render();
  var slug = state.projectSlug;
  apiPost('/api/projects/' + slug + '/screening/recheck', { action: action, document_ids: ids })
    .then(function (res) {
      pollJob(res.job_id, slug, function () {
        state.screeningBusy = false;
        // From the pre-continue review gate the whole run is now finished: move on to the results
        // the same way "Continue" would.
        if (state.view === 'review') {
          Promise.all([loadOverview(), loadProjects()]).then(function () {
            state.view = 'results';
            state.resultsTab = 'overview';
            scrollToTop();
            render();
          });
          return;
        }
        state.coverage = null; // the coverage notes are re-read the next time they're shown
        var openId = state.activeDocument ? state.activeDocument.id : null;
        Promise.all([loadScreening(), loadOverview(), loadProjects(), refreshFindings()]).then(function () {
          // an unused report that was just brought in now has findings: follow it into the list
          var row = openId ? screeningRow(openId) : null;
          if (state.view === 'results' && state.resultsTab === 'findings' && state.findingsScope === 'unused' && row && row.outcome === 'used') {
            state.toast = 'Included. ' + plural(row.finding_count, 'finding', 'findings') + ' extracted.';
            state.findingsScope = 'used';
            resetFindingFilters();
            return loadReportList().then(function () { return loadReportPane(openId, null); });
          }
          if (state.findingsScope === 'unused' && !unusedCount()) state.findingsScope = 'used';
          render();
        }).catch(render);
      });
    })
    .catch(function (err) { state.screeningBusy = false; state.toast = err.message; render(); });
}

// Re-fetches the list, the auto-triage count and the screening data -- call after anything that may
// have changed them (a filter, a run finishing, an upload).
function refreshFindings() {
  return Promise.all([loadReportList(), loadAutoTriagePreview(), loadScreening()]);
}

/* ---------- overview: coverage ---------- */

function loadCoverage() {
  var slug = state.projectSlug;
  state.coverageLoading = true;
  return apiGet('/api/projects/' + slug + '/coverage').then(function (res) {
    if (state.projectSlug !== slug) return;
    state.coverage = res;
    state.coverageError = null;
  }).catch(function (err) {
    if (state.projectSlug !== slug) return;
    state.coverageError = err.message || 'Could not check coverage.';
  }).then(function () { state.coverageLoading = false; });
}

function ensureCoverage() {
  if (state.coverage || state.coverageLoading || state.coverageError) return;
  loadCoverage().then(render);
}

// Opens the Findings tab on the reports that weren't used -- all of them, one outcome, or one report.
function openNotUsed(outcome, docId) {
  state.view = 'results';
  state.resultsTab = 'findings';
  scrollToTop();
  state.findingsScope = 'unused';
  state.unusedOutcome = outcome || 'all';
  state.findingsQuery = '';
  state.activeDocument = null; state.pendingDocId = null; state.reportSiblings = []; state.activeFindingId = null;
  render();
  loadScreening().then(function () {
    return docId ? loadReportPane(docId, null) : maybeAutoSelect();
  });
}

// The last thing on the Overview: how much of what was retrieved the report above is built from,
// and anything about the reports left out that looks wrong. Quiet when nothing does.
function renderCoverage() {
  var c = state.coverage;
  if (!c) return '';
  var f = c.funnel;
  var notUsed = f.total - f.used;
  if (!f.total) return '';

  var line = notUsed === 0
    ? 'All ' + plural(f.total, 'retrieved report', 'retrieved reports') + ' were read and produced findings.'
    : '<strong>' + plural(f.total, 'report', 'reports') + ' retrieved</strong> &middot; ' + f.used + ' used &middot; ' + notUsed + ' not used. ' +
      '<button type="button" class="link-btn cov-review" data-outcome="all">See the ' + notUsed + ' not used →</button>';
  var s = c.searches;
  var searches = s.runs > 0 && s.discarded_too_short
    ? '<p class="cov-sub">Your searches returned ' + s.fetched + ' results; ' + s.discarded_too_short + ' had too little text to use and were dropped before they could be stored.</p>' : '';

  var busy = state.screeningBusy || isJobActive(state.projectSlug);
  var notes = c.notes.map(function (n) {
    var buttons = '';
    if (n.action === 'ask_model') {
      buttons += '<button type="button" class="primary-btn cov-ask" data-ids="' + esc(JSON.stringify(n.document_ids)) + '"' + (busy ? ' disabled' : '') + '>' +
        'Ask the model about ' + (n.document_ids.length === 1 ? 'this report' : 'these ' + n.document_ids.length) + '</button>';
    }
    if (n.kind === 'skipped' || n.kind === 'unjudged' || n.kind === 'unreadable') {
      buttons += '<button type="button" class="secondary-btn cov-review" data-outcome="' + n.kind + '">Look at them →</button>';
    }
    var items = n.items ? '<ul class="cov-items">' + n.items.map(function (it) {
      return '<li><button type="button" class="link-btn cov-open" data-doc-id="' + it.document_id + '">' + esc(it.title) + '</button>' +
        ' <span class="cov-n">named ' + it.mentions + ' times</span></li>';
    }).join('') + '</ul>' : '';
    return '<div class="cov-note cov-' + n.severity + '" role="' + (n.severity === 'warn' ? 'alert' : 'note') + '">' +
      '<p class="cov-text">' + esc(n.text) + '</p><p class="cov-detail">' + esc(n.detail) + '</p>' + items +
      (buttons ? '<div class="cov-actions">' + buttons + '</div>' : '') +
    '</div>';
  }).join('');

  return '<section class="coverage"><p class="panel-label">Coverage</p><p class="cov-line">' + line + '</p>' + searches + notes + '</section>';
}

/* ----- events ----- */

var listSearchTimer = null;

function bindFindingsEvents(q, qa) {
  var search = q('#rl-search');
  if (search) search.oninput = function (e) {
    state.findingsQuery = e.target.value;
    clearTimeout(listSearchTimer);
    listSearchTimer = setTimeout(function () {
      if (state.findingsScope === 'unused') refreshListPane(); else loadReportList().then(refreshListPane);
    }, 250);
  };
  [['rl-indicator', 'indicatorFilter'], ['rl-verification', 'statusFilter'], ['rl-review', 'reviewFilter'], ['rl-sort', 'findingsSort']]
    .forEach(function (pair) {
      var el = q('#' + pair[0]);
      if (el) el.onchange = function () { state[pair[1]] = el.value; applyListFilters(); };
    });

  var rows = q('#rl-rows');
  if (rows) rows.onclick = function (e) {
    var row = e.target.closest('.rl-row');
    if (row) { selectReport(+row.dataset.docId); return; }
    if (e.target.closest('#btn-clear-filters')) {
      if (state.findingsScope === 'unused') { state.unusedOutcome = 'all'; state.findingsQuery = ''; render(); }
      else { resetFindingFilters(); applyListFilters(); }
    }
  };
  qa('.rl-scope-btn').forEach(function (btn) {
    btn.onclick = function () { if (btn.dataset.scope !== state.findingsScope) setScope(btn.dataset.scope); };
  });
  qa('.rl-chip').forEach(function (btn) { btn.onclick = function () { state.unusedOutcome = btn.dataset.value; render(); }; });
  qa('.nu-act').forEach(function (btn) { btn.onclick = function () { runRecheck(btn.dataset.action, [+btn.dataset.docId]); }; });

  var autoBtn = q('#btn-auto-triage');
  if (autoBtn) autoBtn.onclick = applyAutoTriage;
  var uploadInput = q('#upload-input');
  if (uploadInput) uploadInput.onchange = function (e) { uploadFiles(e.target.files); };

  qa('.rp-tab').forEach(function (tab) { tab.onclick = function () { pickGroup(tab.dataset.slug); }; });
  qa('.gp-btn').forEach(function (btn) { btn.onclick = function () { setPointReview(+btn.dataset.id, btn.dataset.status); }; });
  qa('.gp-jump').forEach(function (btn) { btn.onclick = function () { pickFinding(+btn.dataset.id); }; });
  var noteBox = q('#review-note');
  if (noteBox) noteBox.oninput = function (e) {
    var f = focusedFinding();
    state.draftNote = e.target.value;
    state.draftNoteFor = f ? groupKey(f) : null;
  };
  qa('.rp-article mark.q').forEach(function (m) { m.onclick = function () { pickFinding(+m.dataset.id); }; });
  var prev = q('#btn-prev'), next = q('#btn-next');
  if (prev) prev.onclick = function () { goToOffset(-1); };
  if (next) next.onclick = function () { goToOffset(1); };
  var confirmBtn = q('#btn-confirm'), dismissBtn = q('#btn-dismiss');
  if (confirmBtn) confirmBtn.onclick = function () { setReview('confirmed'); };
  if (dismissBtn) dismissBtn.onclick = function () { setReview('dismissed'); };
  qa('.js-confirm-supported').forEach(function (btn) { btn.onclick = confirmSupportedInReport; });
  var marksBtn = q('#btn-toggle-marks');
  if (marksBtn) marksBtn.onclick = function () { state.hideMarks = !state.hideMarks; render(); };
  var nextReportBtn = q('#btn-next-report');
  if (nextReportBtn) nextReportBtn.onclick = function () { selectReport(+nextReportBtn.dataset.docId); };
  var jump = q('#btn-jump-to-quote');
  if (jump) jump.onclick = function () { state.pendingScroll = { quote: true }; applyPendingScroll(); };
  var back = q('#btn-rp-back');
  if (back) back.onclick = closePane;
}

// The floating job-status overlay's click target: works from any view by loading what's
// needed and landing on Findings.
function jumpToLiveFindings() {
  loadOverview().then(openFindingsTab);
}

/* ---------- screening (what happened to every retrieved report, and why) ---------- */

// Screening's neutral outcomes (not_relevant, unjudged, unreadable, no_findings) share
// the same ink-muted-on-tan pair as REVIEW_COLORS.unreviewed -- see the comment there.
var SCREENING_NEUTRAL = REVIEW_COLORS.unreviewed;

// Text + color together (never color alone). "Skipped" gets the caution color because a
// report the model never saw is the outcome most likely to hide something that matters.
var SCREENING_OUTCOMES = {
  skipped:      { label: 'Skipped',               chip: 'Skipped (name not found)', colors: STATUS_COLORS.overstated },
  not_relevant: { label: 'Not relevant',          chip: 'Judged not relevant',      colors: SCREENING_NEUTRAL },
  unjudged:     { label: 'Not judged yet',        chip: 'Not judged yet',           colors: SCREENING_NEUTRAL },
  unreadable:   { label: 'Unreadable',            chip: 'Unreadable',               colors: SCREENING_NEUTRAL },
  no_findings:  { label: 'Relevant, no findings', chip: 'Relevant, no findings',    colors: SCREENING_NEUTRAL },
  used:         { label: 'Used',                  chip: 'Used',                     colors: STATUS_COLORS.supported }
};
var SCREENING_ORDER = ['skipped', 'not_relevant', 'unjudged', 'unreadable', 'no_findings', 'used'];

var SCREENING_EXPLAINERS = {
  all: 'Every report Triage retrieved for this entity, what it decided about each, and why. Reports that most need a look are listed first.',
  skipped: 'The keyword pre-filter found neither the entity name nor any alias, word for word, in these reports, so the model was never asked about them. A variant spelling (“Hezbollah” for “Lebanese Hezbollah”) is the usual cause — worth a look.',
  not_relevant: 'The model read each of these and judged that it doesn’t discuss any of your indicators for the entity. Its reasoning is shown; if you disagree, include the report and it will be sent through extraction.',
  unjudged: 'These readable reports have no verdict yet — a run may still be going, or the model call for them failed.',
  unreadable: 'No usable text could be read from these files, so they were never judged.',
  no_findings: 'Judged relevant (or included by you), but extraction found no specific finding to record.',
  used: 'Judged relevant; their findings are in the Findings tab.'
};

function loadScreening() {
  var slug = state.projectSlug;
  return apiGet('/api/projects/' + slug + '/screening').then(function (data) {
    if (state.projectSlug !== slug) return; // analyst moved on before this resolved
    state.screening = data;
    state.screeningError = null;
  }).catch(function (err) {
    if (state.projectSlug !== slug) return;
    state.screeningError = err.message || 'Could not load the screening details.';
  });
}

function screeningSourceLine(r) {
  if (r.verdict_source === 'analyst_override') {
    return 'You included this report' + (r.overridden_at ? ' on ' + formatShortDateTime(r.overridden_at) : '') +
      '. The model had judged it not relevant.';
  }
  if (r.verdict_source === 'scan_fastpath') return 'Skipped by the keyword pre-filter — no model call was made.';
  if (r.verdict_source === 'llm') {
    return 'Judged by ' + (r.model_version || 'the model') + (r.judged_at ? ' on ' + formatShortDateTime(r.judged_at) : '') + '.';
  }
  return 'No verdict recorded.';
}

function renderScreeningDetail(r, indicatorName, s, compact) {
  var parts = [];
  if (r.outcome === 'skipped') {
    var looked = s.entities.map(function (e) {
      return '<strong>' + esc(e.name) + '</strong>' + (e.aliases.length ? ' (aliases: ' + e.aliases.map(esc).join(', ') + ')' : ' (no aliases listed)');
    }).join('; ');
    parts.push('<p class="screening-detail-line">The pre-filter looked for, word for word: ' + looked + '.</p>');
  } else if (r.mentions.length && compact) {
    // The 4-column table reads fine at full page width but crams the long "reason"
    // column against near-empty entity/mentioned/indicator columns in the review
    // gate's narrow list -- a stacked card per entity uses the width evenly instead.
    parts.push('<div class="screening-mentions-compact">' + r.mentions.map(function (m) {
      var touchedList = m.indicators_touched.length
        ? m.indicators_touched.map(function (i) { return esc(indicatorName[i] || prettifyIndicatorSlug(i)); }).join(', ') : 'None';
      var warn = m.scan_disagreement
        ? '<p class="screening-detail-line screening-mention-warn">Name found in the text, but the model said it wasn’t mentioned.</p>' : '';
      return '<div class="screening-mention-card">' +
        '<div class="screening-mention-head"><strong>' + esc(m.entity) + '</strong>' +
          '<span class="screening-tag">' + (m.mentioned ? 'Mentioned' : 'Not mentioned') + '</span></div>' +
        '<p class="screening-detail-line"><strong>Indicators touched:</strong> ' + touchedList + '</p>' +
        '<p class="screening-detail-line">' + esc(m.reason) + '</p>' +
        warn +
      '</div>';
    }).join('') + '</div>');
  } else if (r.mentions.length) {
    parts.push('<table class="screening-mentions"><thead><tr><th>Entity</th><th>Mentioned</th><th>Indicators touched</th><th>The model’s reason</th></tr></thead><tbody>' +
      r.mentions.map(function (m) {
        return '<tr><td>' + esc(m.entity) + '</td><td>' + (m.mentioned ? 'Yes' : 'No') + '</td>' +
          '<td>' + (m.indicators_touched.length ? m.indicators_touched.map(function (i) { return esc(indicatorName[i] || prettifyIndicatorSlug(i)); }).join(', ') : 'None') + '</td>' +
          '<td>' + esc(m.reason) + (m.scan_disagreement ? ' <span class="screening-tag screening-tag-warn">Name found in the text, but the model said it wasn’t mentioned</span>' : '') + '</td></tr>';
      }).join('') + '</tbody></table>');
  }
  parts.push('<p class="screening-detail-line">' + esc(screeningSourceLine(r)) + '</p>');
  if (r.stale) {
    parts.push('<p class="screening-detail-line">Your indicators have changed since the model judged this report, so its verdict may not reflect the current list.</p>');
  }
  return '<div class="screening-detail">' + parts.join('') + '</div>';
}

function renderScreeningRow(r, indicatorName, s) {
  var o = SCREENING_OUTCOMES[r.outcome];
  var expanded = !!state.screeningExpanded[r.document_id];
  var busy = state.screeningBusy || isJobActive(state.projectSlug);
  // Only meaningful in the pre-continue review gate, where a row's report can be open
  // in the reading pane alongside the list -- the retrospective Screening tab never
  // sets reviewActiveDocId, so this is always false there.
  var active = state.view === 'review' && r.document_id === state.reviewActiveDocId;

  var tags = '';
  if (r.included_by_analyst) tags += '<span class="screening-tag">Included by you</span>';
  if (r.stale) tags += '<span class="screening-tag screening-tag-warn">Judged against an earlier indicator list</span>';

  var reason;
  if (r.outcome === 'skipped') reason = 'Neither the name nor an alias appears in the text, so the model was never asked.';
  else if (r.outcome === 'unreadable') reason = 'No usable text could be read from this file.';
  else if (r.outcome === 'unjudged') reason = 'The model hasn’t judged this report yet.';
  else reason = r.reason ? '“' + r.reason + '”' : 'The model gave no reason.';

  var touched = r.indicators_touched.map(function (slug) {
    return '<span class="detail-chip">' + esc(indicatorName[slug] || prettifyIndicatorSlug(slug)) + '</span>';
  }).join('');
  var findings = r.finding_count
    ? '<span class="screening-findings">' + r.finding_count + (r.finding_count === 1 ? ' finding' : ' findings') + '</span>' : '';
  var meta = [r.outlet, r.published, r.origin === 'upload' ? 'Uploaded by you' : ''].filter(Boolean).map(esc).join(' &middot; ');

  var actions = '<button type="button" class="ghost-btn screening-read" data-doc-id="' + r.document_id + '">Read report</button>';
  if (r.finding_count) {
    actions += '<button type="button" class="ghost-btn screening-review" data-doc-id="' + r.document_id + '">Review findings →</button>';
  }
  if (r.action === 'ask_model') {
    actions += '<button type="button" class="secondary-btn screening-recheck" data-action="ask_model" data-doc-id="' + r.document_id + '"' + (busy ? ' disabled' : '') + '>Ask the model</button>';
  } else if (r.action === 'include') {
    actions += '<button type="button" class="secondary-btn screening-recheck" data-action="include" data-doc-id="' + r.document_id + '"' + (busy ? ' disabled' : '') + '>Include anyway</button>';
  }

  return '<div class="screening-row' + (active ? ' active' : '') + '">' +
    '<div class="screening-row-head">' +
      '<div class="screening-row-main">' +
        '<p class="screening-title screening-title-open" data-doc-id="' + r.document_id + '">' + esc(r.title) + '</p>' +
        (meta ? '<p class="screening-meta">' + meta + '</p>' : '') +
        '<p class="screening-reason">' + esc(reason) + '</p>' +
        ((touched || findings) ? '<div class="screening-chips">' + touched + findings + '</div>' : '') +
      '</div>' +
      '<div class="screening-row-side"><span class="status-pill" style="background:' + o.colors.bg + ';color:' + o.colors.fg + ';">' + esc(o.label) + '</span>' + tags + '</div>' +
    '</div>' +
    '<div class="screening-actions">' + actions +
      '<button type="button" class="ghost-btn screening-toggle" data-doc-id="' + r.document_id + '" aria-expanded="' + expanded + '">' +
        (expanded ? 'Hide details' : 'Show details') + '</button>' +
    '</div>' +
    (expanded ? renderScreeningDetail(r, indicatorName, s, state.view === 'review') : '') +
  '</div>';
}

/* ---------- review gate: relevance is done, review before extraction runs ---------- */

// The same filter state (state.screeningFilter) the retrospective Screening tab uses,
// applied to the currently loaded screening data -- shared by the row list and the
// reading pane's Prev/Next so they agree on what "next report" means.
function reviewFilteredReports() {
  var s = state.screening;
  if (!s) return [];
  var f = s.funnel;
  var filter = (state.screeningFilter !== 'all' && !f[state.screeningFilter]) ? 'all' : state.screeningFilter;
  return s.reports.filter(function (r) { return filter === 'all' || r.outcome === filter; });
}

// Keeps the list in sync with whichever report is open in the reading pane -- scrolls
// the list's own internal scroll (not the page) so the active row is in view whether
// the analyst got here by clicking a row directly (already visible, effectively a
// no-op) or by stepping through with Prev/Next (where it actually needs to move).
function scrollActiveReviewRowIntoView() {
  var list = document.querySelector('.review-gate-list');
  var activeRow = list && list.querySelector('.screening-row.active');
  if (activeRow) activeRow.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
}

// Opens a report inline in the gate's reading pane -- unlike openDocument, this never
// changes state.view, so the report list on the left stays put and the analyst can
// keep clicking through reports without a trip back to the full results.
function openReviewDocument(documentId) {
  var slug = state.projectSlug;
  state.reviewActiveDocId = documentId;
  state.activeDocument = null;
  state.reportError = null;
  render();
  scrollActiveReviewRowIntoView();
  apiGet('/api/projects/' + slug + '/documents/' + documentId).then(function (doc) {
    if (state.projectSlug !== slug || state.reviewActiveDocId !== documentId) return; // moved on already
    state.activeDocument = doc;
    render();
  }).catch(function (err) {
    if (state.projectSlug !== slug || state.reviewActiveDocId !== documentId) return;
    state.reportError = err.message || 'Could not load this report.';
    render();
  });
}

function reviewReaderStep(direction) {
  var reports = reviewFilteredReports();
  var i = -1;
  for (var k = 0; k < reports.length; k++) {
    if (reports[k].document_id === state.reviewActiveDocId) { i = k; break; }
  }
  var next = i + direction;
  if (next < 0 || next >= reports.length) return;
  openReviewDocument(reports[next].document_id);
}

function renderReviewReadingPane(reports) {
  var activeId = state.reviewActiveDocId;
  if (activeId == null) {
    return '<div class="review-gate-reader review-gate-reader-empty">' +
      '<p style="color:var(--ink-faint);font-size:14px;">Click a report on the left to read it here.</p>' +
    '</div>';
  }
  if (state.reportError) {
    return '<div class="review-gate-reader"><div class="error-banner">' + esc(state.reportError) + '</div></div>';
  }
  var doc = state.activeDocument;
  if (!doc || doc.id !== activeId) {
    return '<div class="review-gate-reader">' +
      skeletonLine('sm') + skeletonLine('xs') + '<div style="height:12px;"></div>' +
      skeletonLine('lg') + skeletonLine('lg') + skeletonLine('md') +
    '</div>';
  }

  var i = -1;
  for (var k = 0; k < reports.length; k++) { if (reports[k].document_id === activeId) { i = k; break; } }
  var hasPrev = i > 0;
  var hasNext = i !== -1 && i < reports.length - 1;
  var position = i !== -1 ? '<span class="review-gate-reader-position">Report ' + (i + 1) + ' of ' + reports.length + '</span>' : '<span></span>';

  var paragraphs = doc.body.split(/\n+/).filter(function (p) { return p.trim(); })
    .map(function (p) { return '<p>' + esc(p) + '</p>'; }).join('');

  // The nav bar sits outside review-gate-reader-body's own scroll, so Prev/Next stay
  // put at the top of the (fixed-height, sticky) pane no matter how far the article
  // itself is scrolled -- no trip back to the top of the page to move to the next one.
  return (
    '<div class="review-gate-reader">' +
      '<div class="review-gate-reader-nav">' + position +
        '<div class="review-gate-reader-nav-buttons">' +
          '<button type="button" id="review-reader-prev" class="icon-btn" aria-label="Previous report" style="opacity:' + (hasPrev ? '1' : '0.4') + ';cursor:' + (hasPrev ? 'pointer' : 'default') + ';"' + (hasPrev ? '' : ' disabled') + '>' + icon('back') + '</button>' +
          '<button type="button" id="review-reader-next" class="icon-btn" aria-label="Next report" style="opacity:' + (hasNext ? '1' : '0.4') + ';cursor:' + (hasNext ? 'pointer' : 'default') + ';"' + (hasNext ? '' : ' disabled') + '>' + icon('forward') + '</button>' +
        '</div>' +
      '</div>' +
      '<div class="review-gate-reader-body">' +
        '<div class="report-body">' +
          '<h2 style="font-size:21px;line-height:1.3;margin:0 0 10px;">' + esc(doc.title) + '</h2>' +
          '<p style="font-size:13px;color:var(--ink-muted);margin:0 0 4px;">' + esc(doc.outlet) + (doc.published ? ' &middot; ' + esc(doc.published) : '') + '</p>' +
          '<p style="font-size:12px;color:var(--ink-faint);margin:0 0 20px;word-break:break-all;">' + esc(doc.source) + '</p>' +
          paragraphs +
        '</div>' +
      '</div>' +
    '</div>'
  );
}

function renderReviewGateView() {
  if (state.screeningError && !state.screening) {
    return '<div class="page"><div class="error-banner">' + esc(state.screeningError) + '</div></div>';
  }
  var s = state.screening;
  if (!s) return '<div class="page">' + renderScreeningSkeleton() + '</div>';

  var f = s.funnel;
  var indicatorName = {};
  s.indicators.forEach(function (i) { indicatorName[i.slug] = i.name; });

  var filter = (state.screeningFilter !== 'all' && !f[state.screeningFilter]) ? 'all' : state.screeningFilter;
  var chips = [{ value: 'all', label: 'All reports', count: f.total }].concat(
    SCREENING_ORDER.filter(function (o) { return f[o] > 0; }).map(function (o) {
      return { value: o, label: SCREENING_OUTCOMES[o].chip, count: f[o] };
    })
  ).map(function (c) {
    return '<button type="button" class="chip screening-chip' + (filter === c.value ? ' active' : '') + '" data-value="' + c.value + '">' +
      esc(c.label) + ' <span class="chip-count">' + c.count + '</span></button>';
  }).join('');

  var reports = reviewFilteredReports();
  // Judged relevant so far: no_findings (extraction hasn't run yet, so every relevant
  // report currently lands here) plus used (only possible after a recheck's own
  // extraction pass already ran on some of them).
  var relevantCount = f.no_findings + f.used;

  var busy = state.screeningBusy || isJobActive(state.projectSlug);
  var bulkIds = filter === 'skipped' || filter === 'unjudged'
    ? reports.filter(function (r) { return r.action === 'ask_model'; }).map(function (r) { return r.document_id; }) : [];
  var bulk = bulkIds.length
    ? '<button type="button" id="btn-screening-bulk" class="secondary-btn" data-ids="' + esc(JSON.stringify(bulkIds)) + '"' + (busy ? ' disabled' : '') + '>' +
        'Ask the model about all ' + bulkIds.length + (bulkIds.length === 1 ? ' report' : ' reports') + '</button>'
    : '';

  var list = '<div class="screening-list review-gate-list">' +
    (reports.map(function (r) { return renderScreeningRow(r, indicatorName, s); }).join('') ||
      '<p style="padding:18px;color:var(--ink-faint);font-size:13px;">No reports match this filter.</p>') + '</div>';

  return (
    '<div class="page">' +
      '<h1 style="font-size:32px;font-weight:700;margin:0 0 8px;">Review before continuing</h1>' +
      '<p style="font-size:14px;color:var(--ink-muted);margin:0 0 20px;max-width:760px;">' +
        f.total + (f.total === 1 ? ' report' : ' reports') + ' retrieved and checked for relevance. ' +
        relevantCount + (relevantCount === 1 ? ' report looks' : ' reports look') +
        ' relevant and will move on to extraction. Click a report to read it, correct anything the model got wrong, then continue.' +
      '</p>' +
      '<div class="screening-chip-row" style="margin-bottom:8px;">' + chips + '</div>' +
      (bulk ? '<div style="margin-bottom:14px;">' + bulk + '</div>' : '') +
      '<div class="review-gate-grid">' + list + renderReviewReadingPane(reports) + '</div>' +
      '<button type="button" id="btn-continue-review" class="primary-btn" style="width:100%;margin-top:24px;"' + (busy ? ' disabled' : '') + '>' +
        'Continue → send ' + relevantCount + (relevantCount === 1 ? ' report' : ' reports') + ' to extraction</button>' +
    '</div>'
  );
}

/* ---------- chat (ad-hoc Q&A over this entity's retrieved reports) ---------- */

// Matches the model's [filename] citations (see build_chat_system_prompt) -- any
// bracketed text that isn't a known filename (or a "; "/", "-separated list of them,
// which the model sometimes writes for one claim backed by multiple reports) is left
// as plain escaped text, so this never turns arbitrary bracket usage in a reply into
// a broken link.
var CHAT_CITATION_RE = /\[([^\[\]]+)\]/g;

function renderCitationBracket(raw, citations) {
  var parts = raw.split(/\s*[;,]\s*/);
  var anyKnown = parts.some(function (p) { return citations[p]; });
  if (!anyKnown) return esc('[' + raw + ']');
  return parts.map(function (p) {
    var meta = citations[p];
    if (!meta) return esc(p);
    var label = meta.title + (meta.outlet ? ' — ' + meta.outlet : '');
    return '<button type="button" class="chat-citation" data-doc-id="' + meta.id + '">' + esc(label) + '</button>';
  }).join(', ');
}

/* --- Markdown subset for assistant replies ---------------------------------------------
   Models answer in Markdown whether asked to or not, so a reply is rendered as one: paragraphs,
   **bold**, *italic*, `code`, headings, bullet/numbered lists (nested), rules, fenced code and
   pipe tables. Deliberately a small hand-written subset, not a library -- Triage runs on analysts'
   own machines, sometimes behind restrictive networks, so no CDN dependency -- and NOT a general
   Markdown-to-HTML converter: replies are built from untrusted press text, so every piece of
   model output goes through esc() and nothing (links, raw HTML, images) is ever passed through.

   Citations ([file.txt] -> a clickable button) and `code` spans are swapped for placeholder
   tokens first, so their brackets/backticks can't be mangled by the Markdown rules and a
   **bold** span can wrap a citation. The tokens are private-use characters, stripped from the
   input up front so a report can't forge one. */

var CHAT_TOKEN_OPEN = '';
var CHAT_TOKEN_CLOSE = '';
var CHAT_TOKEN_RE = /(\d+)/g;
var CHAT_BULLET_RE = /^(\s*)[*+\-•]\s+(.*)$/;
var CHAT_ORDERED_RE = /^(\s*)\d+[.)]\s+(.*)$/;
var CHAT_HR_RE = /^\s*([-*_])(\s*\1){2,}\s*$/;
var CHAT_HEADING_RE = /^\s*#{1,6}\s+(.*?)\s*#*\s*$/;
var CHAT_TABLE_SEP_RE = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;

function chatRestoreTokens(html, tokens, useRaw) {
  // Two passes: a token's own html can contain another placeholder (a citation inside a
  // code span); anything still unresolved after that is dropped rather than shown.
  for (var pass = 0; pass < 2; pass++) {
    html = html.replace(CHAT_TOKEN_RE, function (m, i) {
      var t = tokens[+i];
      return t === undefined ? '' : (useRaw ? t.raw : t.html);
    });
  }
  return html.replace(/[]/g, '');
}

function chatRenderInline(text, tokens) {
  var html = esc(text);
  html = html.replace(/\*\*([^*\n]+?)\*\*/g, '<strong>$1</strong>');
  html = html.replace(/(^|[^*\w])\*([^*\s][^*\n]*?)\*(?!\*)/g, '$1<em>$2</em>');
  return chatRestoreTokens(html, tokens, false);
}

function chatTableCells(row) {
  return row.trim().replace(/^\|/, '').replace(/\|$/, '').split('|');
}

function chatRenderBlocks(text, tokens) {
  var lines = text.split('\n');
  var out = [], para = [], stack = [], fence = null;
  var inline = function (t) { return chatRenderInline(t, tokens); };

  function flushPara() {
    if (para.length) { out.push('<p>' + para.map(inline).join('<br>') + '</p>'); para = []; }
  }
  function closeLists() {
    while (stack.length) out.push('</li></' + stack.pop().type + '>');
  }
  // Nesting follows indentation: a deeper marker opens a list inside the current item, a
  // shallower one closes lists back out, and a marker of the other kind at the same depth
  // starts a fresh list.
  function listItem(type, indent, content) {
    while (stack.length && indent < stack[stack.length - 1].indent) out.push('</li></' + stack.pop().type + '>');
    var top = stack[stack.length - 1];
    if (top && indent === top.indent && top.type === type) {
      out.push('</li><li>' + inline(content));
    } else if (top && indent === top.indent) {
      out.push('</li></' + stack.pop().type + '>');
      stack.push({ type: type, indent: indent });
      out.push('<' + type + '><li>' + inline(content));
    } else {
      stack.push({ type: type, indent: indent });
      out.push('<' + type + '><li>' + inline(content));
    }
  }
  function codeBlock(codeLines) {
    out.push('<pre><code>' + esc(chatRestoreTokens(codeLines.join('\n'), tokens, true)) + '</code></pre>');
  }

  for (var i = 0; i < lines.length; i++) {
    var line = lines[i].replace(/\t/g, '    ');
    var m;

    if (/^\s*```/.test(line)) {
      if (fence) { codeBlock(fence); fence = null; }
      else { flushPara(); closeLists(); fence = []; }
      continue;
    }
    if (fence) { fence.push(line); continue; }

    // A blank line ends a paragraph but not a list -- models often put blank lines
    // between bullets, and a list resumed after one is still the same list.
    if (!line.trim()) { flushPara(); continue; }

    if (CHAT_HR_RE.test(line)) { flushPara(); closeLists(); out.push('<hr>'); continue; }

    if ((m = CHAT_HEADING_RE.exec(line))) {
      flushPara(); closeLists();
      out.push('<p class="chat-heading">' + inline(m[1]) + '</p>');
      continue;
    }

    if (/^\s*\|/.test(line) && i + 1 < lines.length && CHAT_TABLE_SEP_RE.test(lines[i + 1])) {
      flushPara(); closeLists();
      var head = chatTableCells(line), body = [];
      i += 2;
      while (i < lines.length && /^\s*\|/.test(lines[i])) { body.push(chatTableCells(lines[i])); i++; }
      i--;
      out.push('<div class="chat-table-wrap"><table class="chat-table"><thead><tr>' +
        head.map(function (c) { return '<th>' + inline(c.trim()) + '</th>'; }).join('') +
        '</tr></thead><tbody>' + body.map(function (r) {
          return '<tr>' + r.map(function (c) { return '<td>' + inline(c.trim()) + '</td>'; }).join('') + '</tr>';
        }).join('') + '</tbody></table></div>');
      continue;
    }

    if ((m = CHAT_BULLET_RE.exec(line))) { flushPara(); listItem('ul', m[1].length, m[2]); continue; }
    if ((m = CHAT_ORDERED_RE.exec(line))) { flushPara(); listItem('ol', m[1].length, m[2]); continue; }

    // An indented line right after a list item continues that item; anything else ends the list.
    if (stack.length && /^\s+/.test(line)) { out.push('<br>' + inline(line.trim())); continue; }
    closeLists();
    para.push(line.trim());
  }

  if (fence) codeBlock(fence);  // an unclosed fence still shows what it had
  flushPara();
  closeLists();
  return out.join('');
}

function renderChatMessageHtml(content, citations) {
  var tokens = [];
  var text = String(content).replace(/[]/g, '').replace(/\r\n?/g, '\n');
  var stash = function (html, raw) {
    tokens.push({ html: html, raw: raw });
    return CHAT_TOKEN_OPEN + (tokens.length - 1) + CHAT_TOKEN_CLOSE;
  };
  text = text.replace(CHAT_CITATION_RE, function (whole, raw) {
    return stash(renderCitationBracket(raw, citations), whole);
  });
  text = text.replace(/`([^`\n]+)`/g, function (whole, code) {
    return stash('<code>' + esc(code) + '</code>', whole);
  });
  return chatRenderBlocks(text, tokens);
}

function renderChatTab() {
  var messages = state.chatMessages.map(function (m) {
    var isUser = m.role === 'user';
    var body = isUser ? esc(m.content) : renderChatMessageHtml(m.content, state.chatCitations);
    return '<div class="chat-row ' + (isUser ? 'chat-row-user' : 'chat-row-assistant') + '">' +
      '<div class="chat-bubble ' + (isUser ? 'chat-bubble-user' : 'chat-bubble-assistant') + '">' + body + '</div>' +
    '</div>';
  }).join('');

  var emptyState = !state.chatMessages.length
    ? '<p class="chat-empty">Ask about the reports Triage retrieved for this entity -- things that might not map onto ' +
      'one of your tracked indicators. Answers are grounded only in these reports, with clickable citations back to the source.</p>'
    : '';

  var thinking = state.chatBusy
    ? '<div class="chat-row chat-row-assistant"><div class="chat-bubble chat-bubble-assistant chat-bubble-thinking">Thinking…</div></div>'
    : '';

  return (
    '<div class="chat-panel">' +
      '<div style="display:flex;justify-content:flex-end;margin-bottom:10px;">' +
        '<button id="btn-chat-new" class="ghost-btn" style="font-size:13px;"' + (state.chatMessages.length ? '' : ' disabled') + '>' + icon('plus') + ' New chat</button>' +
      '</div>' +
      '<div class="chat-messages" id="chat-messages">' + (emptyState || messages) + thinking + '</div>' +
      '<div class="chat-input-row">' +
        '<textarea id="chat-input" aria-label="Message" rows="2" placeholder="Ask about these reports…"' + (state.chatBusy ? ' disabled' : '') + '>' + esc(state.chatInput) + '</textarea>' +
        '<button id="btn-chat-send" class="primary-btn"' + (state.chatBusy ? ' disabled' : '') + '>Send</button>' +
      '</div>' +
    '</div>'
  );
}

// A chat citation opens the report itself, not the finding-anchored report reader --
// there's no specific finding/quote tied to a whole-document citation (the model may
// be pointing at the document generally, or at something the pipeline never even
// extracted as a finding), so this is a plain, single-column reading view.
function renderDocumentView() {
  var doc = state.activeDocument;
  if (state.reportError) {
    return '<div class="page"><div class="error-banner">' + esc(state.reportError) + '</div>' +
      '<button id="btn-back-results" class="ghost-btn" style="padding:0;">' + icon('back') + ' Back to results</button></div>';
  }
  if (!doc) return renderReadingSkeleton(false);

  var paragraphs = doc.body.split(/\n+/).filter(function (p) { return p.trim(); })
    .map(function (p) { return '<p>' + esc(p) + '</p>'; }).join('');

  return (
    '<div class="page">' +
      '<button id="btn-back-results" class="ghost-btn" style="padding:0;margin-bottom:24px;">' + icon('back') + ' Back to results</button>' +
      '<div class="report-body" style="max-width:720px;">' +
        '<h1 style="font-size:28px;line-height:1.3;margin:0 0 10px;">' + esc(doc.title) + '</h1>' +
        '<p style="font-size:13px;color:var(--ink-muted);margin:0 0 4px;">' + esc(doc.outlet) + (doc.published ? ' &middot; ' + esc(doc.published) : '') + '</p>' +
        '<p style="font-size:12px;color:var(--ink-faint);margin:0 0 28px;word-break:break-all;">' + esc(doc.source) + '</p>' +
        paragraphs +
      '</div>' +
    '</div>'
  );
}

/* ---------- report view ---------- */

/* ---------- actions ---------- */

function submitSearch() {
  if (!isTimeframeValid() || state.submitting || isJobActive(state.projectSlug)) return;
  state.submitError = null;
  state.submitting = true;
  render();

  apiPost('/api/search', {
    group: state.groupName,
    aliases: state.aliases,
    indicators: state.indicators,
    timeframe: currentTimeframePayload(),
    review_before_continue: state.reviewBeforeContinue
  }).then(function (res) {
    state.submitting = false;
    state.projectSlug = res.project;
    try { localStorage.setItem(LAST_PROJECT_KEY, res.project); } catch (e) { /* private mode etc. */ }
    loadProjects().then(render); // the sidebar picks up the new/updated entity right away
    pollJob(res.job_id, res.project, function (job) {
      if (job.status === 'awaiting_review') {
        enterReviewGate();
        return;
      }
      Promise.all([loadOverview(), loadProjects()]).then(function () {
        // If the analyst already jumped ahead via the progressive-results banner,
        // don't yank them back to Overview -- just let the data refresh quietly.
        if (state.view === 'search') {
          state.view = 'results';
          state.resultsTab = 'overview';
          scrollToTop();
        }
        render();
      });
    });
  }).catch(function (err) {
    state.submitting = false;
    state.submitError = err.message;
    render();
  });
}

// The pre-continue review gate: relevance is done, extraction hasn't started. Loads
// the same screening data the (retrospective) Screening tab uses, then either shows
// it for review or -- if there's nothing to review, e.g. every result was too short to
// keep -- just continues straight on rather than presenting an empty gate.
function enterReviewGate() {
  state.view = 'review';
  state.reviewActiveDocId = null;
  state.activeDocument = null;
  state.reportError = null;
  scrollToTop();
  render();
  loadScreening().then(function () {
    if (state.screening && state.screening.funnel.total === 0) {
      continueFromReview();
      return;
    }
    render();
  });
}

function continueFromReview() {
  var slug = state.projectSlug;
  if (isJobActive(slug)) return;
  // A placeholder bucket (no jobId yet) for immediate busy feedback -- pollJob
  // overwrites it with the real one once the POST resolves; clearing a null
  // pollHandle there is a harmless no-op.
  state.jobsBySlug[slug] = {
    jobId: null, status: 'running', step: 'starting', message: 'Starting…',
    progress: null, failures: [], pollHandle: null, refreshing: false, tickCount: 0, finishedAt: null
  };
  render();
  apiPost('/api/projects/' + slug + '/continue', {}).then(function (res) {
    pollJob(res.job_id, slug, function () {
      Promise.all([loadOverview(), loadProjects()]).then(function () {
        state.view = 'results';
        state.resultsTab = 'overview';
        scrollToTop();
        render();
      });
    });
  }).catch(function (err) {
    delete state.jobsBySlug[slug];
    state.toast = err.message;
    render();
  });
}

// Keyed by project slug, not a single global job -- a run started for one entity must
// never read as the status of whatever entity the analyst has since navigated to (see
// jobsBySlug on state). jobId is checked on every tick so a job superseded by a newer
// one for the same slug (shouldn't normally happen -- one run per project at a time --
// but defends against it) stops updating the bucket once it's no longer current.
function pollJob(jobId, slug, onDone) {
  var existing = state.jobsBySlug[slug];
  if (existing && existing.pollHandle) clearInterval(existing.pollHandle);
  var bucket = state.jobsBySlug[slug] = {
    jobId: jobId, status: 'running', step: 'starting', message: 'Starting…',
    progress: null, failures: [], pollHandle: null, refreshing: false, tickCount: 0, finishedAt: null
  };
  bucket.pollHandle = setInterval(function () {
    apiGet('/api/jobs/' + jobId).then(function (job) {
      var b = state.jobsBySlug[slug];
      if (!b || b.jobId !== jobId) return; // superseded -- this poller's work is done
      b.status = job.status;
      b.step = job.step;
      b.message = job.message || '';
      b.progress = job.progress || null;
      b.failures = job.failures || [];
      if (job.status === 'done' || job.status === 'awaiting_review') {
        clearInterval(b.pollHandle);
        b.finishedAt = Date.now();
        state.runNotice = (job.failures && job.failures.length)
          ? { slug: slug, message: job.message, failures: job.failures }
          : null;
        onDone(job);
      } else if (job.status === 'error') {
        clearInterval(b.pollHandle);
        b.finishedAt = Date.now();
        // Every kind of job funnels through here, so clear each flag that would
        // otherwise leave its own button disabled forever after a failed run.
        state.uploadBusy = false;
        state.screeningBusy = false;
        var message = job.error || 'The search failed.';
        // submitError only ever renders on the search screen -- but the analyst may
        // have already followed the progressive-results banner into the results view
        // before this run failed. A failed run is itself a flagged finding and must
        // stay visible regardless of which screen they're on, so it also goes to the
        // toast, which renders on every view.
        state.submitError = message;
        state.toast = message;
        render();
      } else {
        maybeLiveRefresh(slug, job);
        render();
      }
    }).catch(function () { /* transient poll failure -- try again next tick */ });
  }, 1200);
}

// Keeps Overview/Findings/Screening data climbing while the analyst watches a run,
// instead of only refreshing once the whole job reaches a terminal state. Throttled
// (not every 1.2s tick) and scoped to the project currently on screen -- a job running
// for a project the analyst has navigated away from never fetches data on its behalf.
var LIVE_REFRESH_EVERY_N_TICKS = 4; // ~5s at pollJob's 1200ms interval
function maybeLiveRefresh(slug, job) {
  if (state.projectSlug !== slug || state.view !== 'results') return;
  if (!job.progress || PAST_RELEVANCE_STAGES.indexOf(job.progress.stage) === -1) return;
  var bucket = state.jobsBySlug[slug];
  if (!bucket || bucket.refreshing) return;
  bucket.tickCount += 1;
  if (bucket.tickCount % LIVE_REFRESH_EVERY_N_TICKS !== 0) return;
  bucket.refreshing = true;
  var tasks = [loadOverview()]; // stats line at the top of every results tab
  if (state.resultsTab === 'findings') tasks.push(refreshFindings());
  Promise.all(tasks).then(function () {
    var b = state.jobsBySlug[slug];
    if (b) b.refreshing = false;
    render();
  }).catch(function () {
    var b = state.jobsBySlug[slug];
    if (b) b.refreshing = false;
  });
}

// Attaches a poller to a job this session didn't itself start -- one started from
// another browser tab/session, discovered via /api/projects' "running" field (see
// loadProjects). A no-op if already tracking this exact job.
function attachToExternalJob(slug, jobId) {
  var existing = state.jobsBySlug[slug];
  if (existing && existing.jobId === jobId) return;
  pollJob(jobId, slug, function () {
    loadProjects().then(render);
    if (state.projectSlug === slug && state.view === 'results') {
      Promise.all([loadOverview(), loadScreening(), refreshFindings()]).then(render).catch(render);
    } else {
      render();
    }
  });
}

function loadOverview() {
  var slug = state.projectSlug;
  return apiGet('/api/projects/' + slug + '/overview').then(function (ov) {
    if (state.projectSlug !== slug) return; // analyst moved on before this resolved
    state.overview = ov;
    // Reviewing findings changes a report's confidence badges, so re-fetch the one on
    // screen (a report not yet opened is fetched on demand -- see ensureIndicatorReport).
    var cur = currentIndicatorSlug();
    if (cur && state.indicatorReports[cur]) return loadIndicatorReport(cur);
  });
}

/* ---------- review queue ---------- */

function loadAutoTriagePreview() {
  return apiGet('/api/projects/' + state.projectSlug + '/findings/auto-triage').then(function (res) {
    state.autoTriageCount = res.count;
  });
}

function loadChatMessages() {
  var slug = state.projectSlug;
  return apiGet('/api/projects/' + slug + '/chat').then(function (res) {
    if (state.projectSlug !== slug) return; // analyst moved on before this resolved
    state.chatMessages = res.messages;
    state.chatCitations = res.citations || {};
    state.chatLoaded = true;
  });
}

function sendChatMessage() {
  var text = state.chatInput.trim();
  if (!text || state.chatBusy) return;
  var slug = state.projectSlug;
  state.chatMessages = state.chatMessages.concat([{ role: 'user', content: text }]);
  state.chatInput = '';
  state.chatBusy = true;
  render();
  apiPost('/api/projects/' + slug + '/chat', { message: text }).then(function (res) {
    if (state.projectSlug !== slug) return; // analyst moved on before this resolved
    state.chatMessages = state.chatMessages.concat([res.reply]);
    state.chatCitations = res.citations || state.chatCitations;
    state.chatBusy = false;
    render();
  }).catch(function (err) {
    if (state.projectSlug !== slug) return;
    state.chatBusy = false;
    // The user's message stays in the transcript (the backend already persisted it,
    // and re-sending would duplicate it) -- only the failed reply is reported.
    state.toast = err.message || 'The reply failed.';
    render();
  });
}

function clearChat() {
  var slug = state.projectSlug;
  apiPost('/api/projects/' + slug + '/chat/clear').then(function () {
    if (state.projectSlug !== slug) return;
    state.chatMessages = [];
    render();
  }).catch(function (err) { state.toast = err.message; render(); });
}

// Opens a report's full text (from a chat citation or the Screening tab); Back returns to
// whichever results tab you came from.
function openDocument(documentId) {
  var slug = state.projectSlug;
  state.activeDocument = null;
  state.reportError = null;
  state.view = 'document';
  render();
  scrollToTop();
  apiGet('/api/projects/' + slug + '/documents/' + documentId).then(function (doc) {
    if (state.projectSlug !== slug) return; // analyst moved on before this resolved
    state.activeDocument = doc;
    render();
  }).catch(function (err) {
    if (state.projectSlug !== slug) return;
    state.reportError = err.message || 'Could not load this report.';
    render();
  });
}

// Leaves a plain report view (a chat citation opens one) for the results.
function backToResults() {
  state.view = 'results';
  scrollToTop();
  render();
  // Re-read the overview rather than showing what it looked like before; a failed refresh
  // still renders what we have.
  loadOverview().then(render).catch(render);
}

function doExport() {
  window.location.href = '/api/projects/' + state.projectSlug + '/export';
}

function uploadFiles(fileList) {
  if (!fileList.length) return;
  var fd = new FormData();
  for (var i = 0; i < fileList.length; i++) fd.append('files', fileList[i]);
  state.uploadBusy = true;
  render();
  var slug = state.projectSlug;
  apiPostForm('/api/projects/' + slug + '/reports', fd).then(function (res) {
    pollJob(res.job_id, slug, function () {
      state.uploadBusy = false;
      Promise.all([loadOverview(), refreshFindings(), loadProjects()]).then(render);
    });
  }).catch(function (err) {
    state.uploadBusy = false;
    state.toast = err.message;
    render();
  });
}

/* ---------- event binding ---------- */

function bindEvents() {
  var q = function (sel) { return app.querySelector(sel); };
  var qa = function (sel) { return app.querySelectorAll(sel); };

  // The floating job-status overlay (see render()) sits outside every per-view block
  // below -- it's mounted unconditionally, so its click target needs one handler that
  // works no matter which view is currently showing, rather than a copy per view.
  var reviewWhileRunning = q('#btn-review-while-running');
  if (reviewWhileRunning) reviewWhileRunning.onclick = jumpToLiveFindings;

  if (state.view === 'search') {
    var loadExampleBtn = q('#btn-load-example');
    if (loadExampleBtn) loadExampleBtn.onclick = loadExampleProject;
    q('#group-name').oninput = function (e) { state.groupName = e.target.value; };
    q('#alias-input').oninput = function (e) { state.aliasInput = e.target.value; };
    q('#alias-input').onkeydown = function (e) { if (e.key === 'Enter') { e.preventDefault(); addAlias(); } };
    q('#btn-add-alias').onclick = addAlias;
    qa('.remove-alias').forEach(function (btn) {
      btn.onclick = function () { state.aliases.splice(+btn.dataset.index, 1); render(); };
    });
    qa('.indicator-name').forEach(function (el) {
      el.oninput = function () { state.indicators[+el.dataset.index].name = el.value; syncSearchValidity(); };
    });
    qa('.indicator-desc').forEach(function (el) {
      el.oninput = function () { state.indicators[+el.dataset.index].description = el.value; syncSearchValidity(); };
    });
    qa('.remove-indicator').forEach(function (btn) {
      btn.onclick = function () { state.indicators.splice(+btn.dataset.index, 1); render(); };
    });
    q('#btn-add-indicator').onclick = function () { state.indicators.push({ name: '', description: '' }); render(); };
    qa('.timeframe-preset').forEach(function (btn) {
      btn.onclick = function () { state.timeframeMode = 'preset'; state.timeframePreset = btn.dataset.value; render(); };
    });
    q('#btn-custom-range').onclick = function () { state.timeframeMode = 'custom'; render(); };
    q('#review-before-continue').onchange = function (e) { state.reviewBeforeContinue = e.target.checked; };
    var cs = q('#custom-start'), ce = q('#custom-end');
    if (cs) cs.oninput = function (e) { state.customStart = e.target.value; render(); };
    if (ce) ce.oninput = function (e) { state.customEnd = e.target.value; render(); };
    q('#btn-submit-search').onclick = submitSearch;
  }

  if (state.view === 'results') {
    qa('.results-tab').forEach(function (btn) {
      btn.onclick = function () {
        state.resultsTab = btn.dataset.tab;
        scrollToTop();
        if (btn.dataset.tab === 'findings') {
          openFindingsTab();
        } else if (btn.dataset.tab === 'chat' && !state.chatLoaded) {
          loadChatMessages().then(render);
        } else {
          render();
          // Decisions made in the Findings tab change Overview's progress and report badges.
          if (btn.dataset.tab === 'overview') loadOverview().then(render);
        }
      };
    });
    // #btn-export only exists once renderResultsView() has real overview data --
    // while it's still showing the results skeleton, this element (and everything
    // below it) isn't in the DOM yet.
    var exportBtn = q('#btn-export');
    if (exportBtn) exportBtn.onclick = doExport;
    var dismissNoticeBtn = q('#btn-dismiss-run-notice');
    if (dismissNoticeBtn) dismissNoticeBtn.onclick = function () { state.runNotice = null; render(); };
    var criteriaBtn = q('#btn-search-criteria');
    if (criteriaBtn) criteriaBtn.onclick = function () {
      state.searchCriteriaOpen = true;
      render();
      var closeBtn = document.getElementById('btn-close-criteria');
      if (closeBtn) closeBtn.focus();
    };
    var closeCriteriaBtn = q('#btn-close-criteria');
    if (closeCriteriaBtn) closeCriteriaBtn.onclick = closeSearchCriteria;
    var criteriaScrim = q('#search-criteria-scrim');
    if (criteriaScrim) criteriaScrim.onclick = closeSearchCriteria;

    if (state.resultsTab === 'overview') {
      qa('.ind-tab').forEach(function (tab) {
        tab.onclick = function () { selectIndicator(tab.dataset.slug); };
      });
      var genBtn = q('#btn-gen-report');
      if (genBtn) genBtn.onclick = function () { generateReport(genBtn.dataset.slug); };
      var seeFindingsBtn = q('#btn-see-findings');
      if (seeFindingsBtn) seeFindingsBtn.onclick = function () {
        state.findingsScope = 'used';
        resetFindingFilters();
        state.indicatorFilter = seeFindingsBtn.dataset.slug;
        openFindingsTab();
      };
      // Superscript sources and "why this confidence" both toggle a small disclosure.
      qa('.cite, .why-toggle').forEach(function (btn) {
        btn.onclick = function () {
          var key = btn.dataset.key;
          state.openCitations[key] = !state.openCitations[key];
          render();
        };
      });
      qa('.open-evidence').forEach(function (btn) {
        btn.onclick = function () { openEvidence(btn.dataset.ids, +btn.dataset.id); };
      });
      var uncitedBtn = q('#btn-toggle-uncited');
      if (uncitedBtn) uncitedBtn.onclick = function () { state.showUncited = !state.showUncited; render(); };
      ensureIndicatorReport();
      ensureCoverage();
      qa('.cov-ask').forEach(function (btn) { btn.onclick = function () { runRecheck('ask_model', JSON.parse(btn.dataset.ids)); }; });
      qa('.cov-review').forEach(function (btn) { btn.onclick = function () { openNotUsed(btn.dataset.outcome); }; });
      qa('.cov-open').forEach(function (btn) { btn.onclick = function () { openNotUsed('all', +btn.dataset.docId); }; });
      var startBtn = q('#btn-start-reviewing');
      if (startBtn) startBtn.onclick = startReviewSession;
    }

    if (state.resultsTab === 'findings') bindFindingsEvents(q, qa);

    if (state.resultsTab === 'chat') {
      var chatInput = q('#chat-input');
      if (chatInput) {
        chatInput.oninput = function (e) { state.chatInput = e.target.value; };
        chatInput.onkeydown = function (e) {
          if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendChatMessage(); }
        };
      }
      var sendBtn = q('#btn-chat-send');
      if (sendBtn) sendBtn.onclick = sendChatMessage;
      var newChatBtn = q('#btn-chat-new');
      if (newChatBtn) newChatBtn.onclick = clearChat;
      qa('.chat-citation').forEach(function (btn) {
        btn.onclick = function () { openDocument(+btn.dataset.docId); };
      });

      var messagesEl = q('#chat-messages');
      if (messagesEl) messagesEl.scrollTop = messagesEl.scrollHeight;
    }
  }

  if (state.view === 'review') {
    qa('.screening-chip').forEach(function (btn) {
      btn.onclick = function () { state.screeningFilter = btn.dataset.value; render(); };
    });
    qa('.screening-toggle').forEach(function (btn) {
      btn.onclick = function () {
        var id = btn.dataset.docId;
        state.screeningExpanded[id] = !state.screeningExpanded[id];
        render();
      };
    });
    // Opens inline in the reading pane on the right -- the list here stays put, unlike
    // the retrospective Screening tab's "Read report", which navigates away. The title
    // itself is clickable too, not just the button.
    qa('.screening-read, .screening-title-open').forEach(function (el) {
      el.onclick = function () { openReviewDocument(+el.dataset.docId); };
    });
    qa('.screening-recheck').forEach(function (btn) {
      btn.onclick = function () { runRecheck(btn.dataset.action, [+btn.dataset.docId]); };
    });
    var reviewBulkBtn = q('#btn-screening-bulk');
    if (reviewBulkBtn) reviewBulkBtn.onclick = function () { runRecheck('ask_model', JSON.parse(reviewBulkBtn.dataset.ids)); };
    var readerPrevBtn = q('#review-reader-prev'), readerNextBtn = q('#review-reader-next');
    if (readerPrevBtn) readerPrevBtn.onclick = function () { reviewReaderStep(-1); };
    if (readerNextBtn) readerNextBtn.onclick = function () { reviewReaderStep(1); };
    var continueBtn = q('#btn-continue-review');
    if (continueBtn) continueBtn.onclick = continueFromReview;
  }

  if (state.view === 'document') {
    var docBackBtn = q('#btn-back-results');
    if (docBackBtn) docBackBtn.onclick = backToResults;
  }
}

// j/k or arrow keys step through the report reader; c/d confirm/dismiss -- the same
// actions the on-screen pager and buttons already trigger, just reachable without a
// mouse. Bound once on document (not per-render, unlike the innerHTML-scoped
// listeners above) so it survives every re-render without stacking duplicates.
function handleGlobalKeydown(e) {
  if (state.searchCriteriaOpen) {
    if (e.key === 'Escape') { e.preventDefault(); closeSearchCriteria(); return; }
    if (e.key === 'Tab') {
      var modal = document.querySelector('.modal');
      var focusable = modal ? modal.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])') : [];
      if (focusable.length) {
        var first = focusable[0], last = focusable[focusable.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    }
    return; // swallow every other key while the modal has focus
  }
  if (state.view !== 'results' || state.resultsTab !== 'findings' || !state.activeFindingId) return;
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  var tag = (e.target && e.target.tagName || '').toLowerCase();
  if (tag === 'textarea' || tag === 'input' || tag === 'select') return;
  if (e.key === 'j' || e.key === 'ArrowRight') { e.preventDefault(); goToOffset(1); }
  else if (e.key === 'k' || e.key === 'ArrowLeft') { e.preventDefault(); goToOffset(-1); }
  else if (e.key === 'c' || e.key === 'C') { e.preventDefault(); setReview('confirmed'); }
  else if (e.key === 'd' || e.key === 'D') { e.preventDefault(); setReview('dismissed'); }
  else if (e.key === 'Escape' && window.innerWidth < WIDE_LAYOUT_MIN_PX) { e.preventDefault(); closePane(); }
}
document.addEventListener('keydown', handleGlobalKeydown);

function addAlias() {
  var text = state.aliasInput.trim();
  if (!text) return;
  var isDuplicate = state.aliases.some(function (a) { return a.toLowerCase() === text.toLowerCase(); });
  if (!isDuplicate) state.aliases.push(text);
  state.aliasInput = '';
  render();
  var el = document.getElementById('alias-input');
  if (el) el.focus();
}

/* ---------- boot ---------- */

var LAST_PROJECT_KEY = 'triage_last_project';

// Keeps the sidebar's per-entity "running" indicator honest for a job this session
// hasn't polled directly -- started from another browser tab, or still finishing
// after a page reload. The dot doesn't need second-by-second precision (a job this
// session itself started is already polled every 1.2s via pollJob), so one slow,
// always-on interval is enough rather than a second fast timer.
var SIDEBAR_REFRESH_MS = 15000;

function boot() {
  loadProjects().then(render);
  setInterval(function () { loadProjects().then(render); }, SIDEBAR_REFRESH_MS);

  var lastSlug = null;
  try { lastSlug = localStorage.getItem(LAST_PROJECT_KEY); } catch (e) { /* private mode etc. */ }

  if (!lastSlug) { render(); return; }

  state.projectSlug = lastSlug;
  loadOverview().then(function () {
    if (state.projectSlug !== lastSlug) return; // analyst already opened something else
    state.view = 'results';
    state.resultsTab = 'overview';
    render();
  }).catch(function () {
    if (state.projectSlug !== lastSlug) return; // analyst already opened something else
    // Stale/missing project (e.g. deleted on disk) -- fall back to a fresh search
    // rather than getting stuck.
    try { localStorage.removeItem(LAST_PROJECT_KEY); } catch (e) { /* no-op */ }
    state.projectSlug = null;
    render();
  });
}

boot();
