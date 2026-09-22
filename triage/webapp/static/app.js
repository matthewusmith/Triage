'use strict';

/* ---------- helpers ---------- */

function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
    return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
  });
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
    '<div class="page">' +
      '<div class="skeleton skeleton-line title"></div>' +
      '<div class="skeleton skeleton-line sm" style="margin-bottom:24px;"></div>' +
      '<div class="skeleton" style="height:38px;width:340px;border-radius:6px 6px 0 0;margin-bottom:28px;"></div>' +
      '<div class="card-grid"><div class="skeleton skeleton-card"></div><div class="skeleton skeleton-card"></div></div>' +
      '<div class="source-list">' + skeletonSourceRow() + skeletonSourceRow() + skeletonSourceRow() + '</div>' +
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
  submitError: null,
  jobActive: false,
  jobMessage: '',
  jobPollHandle: null,
  jobProgress: null,
  overview: null,
  findings: [],
  findingsTotal: 0,
  findingsPage: 1,
  findingsPageSize: 50,
  // Report-first by default: one report's findings sit together, so reviewing walks a
  // report once instead of revisiting it under each indicator.
  findingsSort: 'by_report',
  // Per-report title/outlet/progress for the reports on the current findings page,
  // keyed by document id (string) -- from the /findings response.
  findingsReports: {},
  // The reader's navigation list: [{id, document_id}], a snapshot taken when a review
  // starts (from Overview, a report row, or a table row). Deliberately separate from
  // state.findings, which is only the current page of the table.
  queue: [],
  // Index in `queue` of the last finding actually worked through (-1 = none yet).
  queueCursor: -1,
  selectedFindingIds: [],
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
  chatMessages: [],
  chatCitations: {},
  chatLoaded: false,
  chatInput: '',
  chatBusy: false,
  searchCriteriaOpen: false
};

// Stages a still-running job passes through after relevance triage -- once here,
// enough findings usually exist for progressive review to be worthwhile.
var PAST_RELEVANCE_STAGES = ['extracting', 'verifying', 'summarizing'];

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
  if (btn) btn.disabled = !(ok && isTimeframeValid()) || state.jobActive;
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
  else if (state.view === 'report') viewHtml = renderReportView();
  else if (state.view === 'document') viewHtml = renderDocumentView();

  var html =
    '<div class="app-shell">' +
      renderSidebar() +
      (state.sidebarOpen ? '<div class="sidebar-scrim" id="sidebar-scrim"></div>' : '') +
      '<div class="app-main">' + renderTopBar() + '<main id="main-content">' + viewHtml + '</main></div>' +
    '</div>';
  if (state.toast) html += '<div class="toast" role="status" aria-live="polite">' + esc(state.toast) + '</div>';
  app.innerHTML = html;
  bindSidebarEvents();
  bindEvents();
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
      return (
        '<div class="sidebar-entity">' +
          '<div class="sidebar-entity-row-wrap">' +
            '<button class="sidebar-entity-row' + (active ? ' active' : '') + '" data-slug="' + esc(p.slug) + '">' +
              '<span class="sidebar-entity-name">' + esc(p.name) + '</span>' +
              '<span class="sidebar-entity-meta">' + (p.last_searched_at ? esc(formatShortDateTime(p.last_searched_at)) : 'Never searched') + '</span>' +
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
  state.findings = [];
  state.findingsReports = {};
  state.queue = [];
  state.queueCursor = -1;
  state.screening = null;
  state.screeningError = null;
  state.screeningFilter = 'all';
  state.screeningExpanded = {};
  state.screeningIndicatorsOpen = false;
  state.screeningBusy = false;
  state.findingsTotal = 0;
  state.findingsPage = 1;
  state.selectedFindingIds = [];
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
  var jobBlock = state.jobActive ? '<p style="font-size:14px;color:var(--ink-muted);">' + esc(state.jobMessage) + '</p>' : '';
  var showProgressiveBanner = state.jobActive && state.jobProgress &&
    PAST_RELEVANCE_STAGES.indexOf(state.jobProgress.stage) !== -1;
  var progressiveBanner = showProgressiveBanner
    ? '<div class="progressive-banner" id="btn-review-while-running">Some findings are ready — review while this finishes →</div>'
    : '';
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
      progressiveBanner +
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

      '<div style="display:flex;align-items:center;justify-content:flex-end;gap:16px;">' + jobBlock +
        '<button id="btn-submit-search" class="primary-btn"' + (!valid || state.jobActive ? ' disabled' : '') + '>Search press reporting →</button></div>' +
      '<p style="text-align:right;font-size:12px;color:var(--ink-faint);margin-top:10px;">Reviews up to 20 recent articles per group.</p>' +
    '</div></div>'
  );
}

/* ---------- results view (Overview / Findings) ---------- */

function renderResultsView() {
  var ov = state.overview;
  if (!ov) return renderResultsSkeleton();

  var TAB_LABELS = { overview: 'Overview', findings: 'Findings', screening: 'Screening', chat: 'Chat' };
  var tabs = ['overview', 'findings', 'screening', 'chat'].map(function (t) {
    var active = state.resultsTab === t;
    return '<button class="results-tab' + (active ? ' active' : '') + '" data-tab="' + t + '">' + TAB_LABELS[t] + '</button>';
  }).join('');

  var stats = ov.stats;

  var body = state.resultsTab === 'overview' ? renderOverviewTab(ov)
    : state.resultsTab === 'findings' ? renderFindingsTab()
    : state.resultsTab === 'screening' ? renderScreeningTab()
    : renderChatTab();

  return (
    '<div class="page">' +
      '<div style="display:flex;align-items:flex-start;justify-content:space-between;margin-bottom:6px;">' +
        '<h1 style="font-size:32px;font-weight:700;margin:0;">' + esc(ov.group) + '</h1>' +
        '<div style="display:flex;gap:10px;">' +
          '<button id="btn-search-criteria" class="secondary-btn" style="display:flex;align-items:center;gap:8px;">' + icon('info') + ' Search criteria</button>' +
          '<button id="btn-export" class="secondary-btn" style="display:flex;align-items:center;gap:8px;">' + icon('download') + ' Export results</button>' +
        '</div>' +
      '</div>' +
      '<p style="font-size:14px;color:var(--ink-muted);margin:0 0 24px;">' +
        stats.documents_total + (stats.documents_total === 1 ? ' report' : ' reports') + ' retrieved &middot; ' +
        ov.sources.length + ' with findings &middot; ' + stats.datapoints_total + ' findings extracted' +
      '</p>' +
      renderRunNotice() +
      '<div style="display:flex;gap:4px;border-bottom:1px solid var(--border);margin-bottom:28px;">' + tabs + '</div>' +
      body +
      (state.searchCriteriaOpen ? renderSearchCriteriaModal(ov) : '') +
    '</div>'
  );
}

var RUN_NOTICE_MAX_LISTED = 5;
var RUN_NOTICE_MAX_ERROR_CHARS = 160;
var RUN_STAGE_NAMES = {
  relevance: 'Relevance check', extracting: 'Extraction', verifying: 'Verification', summarizing: 'Summary'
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

function renderOverviewTab(ov) {
  var cards = ov.indicators.map(function (card) {
    return '<div class="indicator-card open-indicator" data-slug="' + esc(card.slug) + '" role="button" tabindex="0">' +
      '<p class="name">' + esc(card.name) + '</p>' +
      '<p class="summary">' + (card.summary ? esc(card.summary) : '<em style="color:var(--ink-faint);">Summary not generated yet.</em>') + '</p>' +
      '<p class="stats">' + card.count + ' findings &middot; ' + card.supported + ' supported &middot; ' + card.overstated + ' overstated</p>' +
      '<p class="reviewed">' + card.reviewed + ' of ' + card.count + ' reviewed</p>' +
    '</div>';
  }).join('');

  // Listed in the order a review session will visit them (reports with an unreviewed
  // flagged finding first, finished ones last -- the server sorts them that way).
  var reportsLeft = ov.sources.filter(function (s) { return s.reviewed < s.count; }).length;
  var anyReviewed = ov.sources.some(function (s) { return s.reviewed > 0; });

  var sources = ov.sources.map(function (src) {
    var done = src.reviewed >= src.count;
    var progress = done
      ? 'All ' + src.count + (src.count === 1 ? ' finding' : ' findings') + ' reviewed'
      : src.count + (src.count === 1 ? ' finding' : ' findings') + ' &middot; ' + src.reviewed + ' reviewed';
    var flagged = src.flagged_unreviewed
      ? '<p class="source-flagged">' + src.flagged_unreviewed + ' flagged, not yet reviewed</p>' : '';
    return '<div class="source-row open-source' + (done ? ' done' : '') + '" data-doc-id="' + src.document_id + '" role="button" tabindex="0">' +
      '<div><p class="outlet">' + esc(src.outlet || src.title) + '</p><p class="title">' + esc(src.title) + '</p></div>' +
      '<div class="meta"><p style="margin:0 0 3px;">' + esc(src.published || '') + '</p><p style="margin:0;">' + progress + '</p>' + flagged + '</div>' +
    '</div>';
  }).join('');

  var startLabel = reportsLeft === 0 ? 'Review all findings again →'
    : anyReviewed ? 'Continue reviewing · ' + reportsLeft + (reportsLeft === 1 ? ' report' : ' reports') + ' left →'
    : 'Start reviewing →';

  return (
    '<p class="section-label">By indicator</p>' +
    '<div class="card-grid">' + cards + '</div>' +
    '<p class="section-label">Reports with findings</p>' +
    '<p class="section-sub">' + ov.sources.length + ' of ' + ov.stats.documents_total + ' retrieved ' +
      (ov.stats.documents_total === 1 ? 'report' : 'reports') + ' produced findings. ' +
      '<button type="button" id="btn-open-screening" class="link-btn">See how every report was screened →</button></p>' +
    '<div class="source-list">' + (sources || '<p style="padding:14px 18px;color:var(--ink-faint);font-size:13px;">No reports yet.</p>') + '</div>' +
    '<button id="btn-start-reviewing" class="primary-btn" style="width:100%;text-align:left;">' + startLabel + '</button>'
  );
}

function reviewLabelFor(f) {
  if (f.review_status === 'confirmed' && f.review_source === 'auto_rule') return 'Confirmed (auto)';
  return f.review_status.charAt(0).toUpperCase() + f.review_status.slice(1);
}

function renderReportGroupRow(documentId) {
  var info = state.findingsReports[String(documentId)];
  if (!info) return '';
  var progress = info.total + (info.total === 1 ? ' finding' : ' findings') + ' &middot; ' + info.reviewed + ' reviewed' +
    (info.flagged_unreviewed ? ' &middot; ' + info.flagged_unreviewed + ' flagged' : '');
  var done = info.reviewed >= info.total;
  return '<tr class="report-group-row"><td colspan="6"><div class="report-group">' +
    '<div><p class="report-group-title">' + esc(info.title) + '</p>' +
      '<p class="report-group-meta">' + esc(info.outlet || '') + (info.outlet && info.published ? ' &middot; ' : '') + esc(info.published || '') + '</p></div>' +
    '<div class="report-group-actions"><span class="report-group-progress">' + progress + '</span>' +
      '<button type="button" class="secondary-btn review-report-btn" data-doc-id="' + documentId + '">' +
        (done ? 'Review again' : 'Review this report') + ' →</button></div>' +
  '</div></td></tr>';
}

function renderFindingsTab() {
  function chipRow(idPrefix, options, current, extra) {
    return '<div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:8px;">' + options.map(function (o) {
      var active = current === o.value;
      return '<button class="chip ' + idPrefix + (active ? ' active' : '') + '" data-value="' + esc(o.value) + '" style="' + (extra || '') + '">' + esc(o.label) + '</button>';
    }).join('') + '</div>';
  }

  // Sourced from the project's full indicator taxonomy (state.overview.indicators),
  // not from state.findings -- that list is whatever's currently filtered/paginated,
  // so building the chip row from it would make every indicator but the active one
  // vanish the moment you filter to one (there'd be no way back to a different
  // indicator without first clicking "All indicators"). The chip's value is the slug
  // (indicator_slug) -- that's what the backend's ?indicator= filter matches against
  // (dp.indicator_name in the DB is the slug, e.g. "external_relationships"), not the
  // prettified label ("External relationships") shown on the chip itself.
  var indicatorOptions = [{ value: 'all', label: 'All indicators' }].concat(
    state.overview.indicators.map(function (i) { return { value: i.slug, label: i.name }; })
  );

  var statusOptions = [
    { value: 'all', label: 'All' }, { value: 'supported', label: 'Supported' },
    { value: 'overstated', label: 'Overstated' }, { value: 'unsupported', label: 'Unsupported' }
  ];
  var reviewOptions = [
    { value: 'all', label: 'All' }, { value: 'unreviewed', label: 'Unreviewed' },
    { value: 'confirmed', label: 'Confirmed' }, { value: 'auto_confirmed', label: 'Auto-confirmed' },
    { value: 'dismissed', label: 'Dismissed' }
  ];
  var sortOptions = [
    { value: 'by_report', label: 'By report' },
    { value: 'needs_review_first', label: 'Needs review first' },
    { value: 'default', label: 'Default order' }
  ];

  var allOnPageSelected = state.findings.length > 0 &&
    state.findings.every(function (f) { return state.selectedFindingIds.indexOf(f.id) !== -1; });

  // Sorted by report, each report's rows sit under a header naming it and showing how
  // far along it is -- the unit of work, rather than a flat run of findings.
  var byReport = state.findingsSort === 'by_report';
  var lastDocumentId = null;

  var rows = state.findings.map(function (f) {
    var sc = STATUS_COLORS[f.verification_status] || STATUS_COLORS.supported;
    var rc = REVIEW_COLORS[f.review_status] || REVIEW_COLORS.unreviewed;
    var checked = state.selectedFindingIds.indexOf(f.id) !== -1;
    var groupRow = '';
    if (byReport && f.document_id !== lastDocumentId) {
      lastDocumentId = f.document_id;
      groupRow = renderReportGroupRow(f.document_id);
    }
    return groupRow + '<tr class="finding-row" data-id="' + f.id + '" role="button" tabindex="0">' +
      '<td style="width:22px;"><input type="checkbox" class="row-select" data-id="' + f.id + '" aria-label="Select finding"' + (checked ? ' checked' : '') + '></td>' +
      '<td data-label="Indicator" style="width:150px;font-size:13px;color:var(--ink-muted);">' + esc(f.indicator) + '</td>' +
      '<td data-label="Finding"><p class="finding-assessment">' + esc(f.assessment) + '</p><p class="finding-quote">&ldquo;' + esc(f.evidence_quote.slice(0, 110)) + (f.evidence_quote.length > 110 ? '…' : '') + '&rdquo;</p></td>' +
      '<td data-label="Verification" style="width:110px;"><span class="status-pill" style="background:' + sc.bg + ';color:' + sc.fg + ';">' + f.verification_status.charAt(0).toUpperCase() + f.verification_status.slice(1) + '</span></td>' +
      '<td data-label="Review" style="width:140px;"><span class="status-pill" style="background:' + rc.bg + ';color:' + rc.fg + ';">' + esc(reviewLabelFor(f)) + '</span></td>' +
      '<td data-label="Source" style="width:190px;font-size:13px;color:var(--accent);text-decoration:underline;">' + esc(f.filename) + '</td>' +
    '</tr>';
  }).join('');

  var totalPages = Math.max(1, Math.ceil(state.findingsTotal / state.findingsPageSize));
  var pagination =
    '<div style="display:flex;align-items:center;justify-content:space-between;margin:14px 0 0;">' +
      '<span style="font-size:12px;color:var(--ink-faint);">Page ' + state.findingsPage + ' of ' + totalPages +
        ' &middot; ' + state.findingsTotal + ' finding' + (state.findingsTotal === 1 ? '' : 's') + '</span>' +
      '<div class="pager">' +
        '<button id="btn-findings-prev-page" class="icon-btn" aria-label="Previous page" style="width:30px;height:30px;opacity:' +
          (state.findingsPage > 1 ? '1' : '0.4') + ';cursor:' + (state.findingsPage > 1 ? 'pointer' : 'default') + ';">' + icon('back') + '</button>' +
        '<button id="btn-findings-next-page" class="icon-btn" aria-label="Next page" style="width:30px;height:30px;opacity:' +
          (state.findingsPage < totalPages ? '1' : '0.4') + ';cursor:' + (state.findingsPage < totalPages ? 'pointer' : 'default') + ';">' + icon('forward') + '</button>' +
      '</div>' +
    '</div>';

  var bulkBar = state.selectedFindingIds.length ? (
    '<div class="bulk-bar">' +
      '<span>' + state.selectedFindingIds.length + ' selected</span>' +
      '<button id="btn-bulk-confirm" class="secondary-btn">' + icon('check') + ' Confirm selected</button>' +
      '<button id="btn-bulk-dismiss" class="secondary-btn">' + icon('x') + ' Dismiss selected</button>' +
      '<button id="btn-bulk-clear" class="ghost-btn">Clear selection</button>' +
    '</div>'
  ) : '';

  var autoTriageBar = state.autoTriageCount > 0 ? (
    '<div style="margin-bottom:16px;">' +
      '<button id="btn-auto-triage" class="secondary-btn"' + (state.autoTriageBusy ? ' disabled' : '') + '>' +
        (state.autoTriageBusy ? 'Auto-confirming…' :
          ('Auto-confirm ' + state.autoTriageCount + ' high-confidence finding' + (state.autoTriageCount === 1 ? '' : 's'))) +
      '</button>' +
      '<span style="font-size:12px;color:var(--ink-faint);margin-left:10px;">Exact quote match + independently supported verdict. Always reviewable and reversible.</span>' +
    '</div>'
  ) : '';

  return (
    chipRow('status-chip', statusOptions, state.statusFilter) +
    chipRow('indicator-chip', indicatorOptions, state.indicatorFilter) +
    chipRow('review-chip', reviewOptions, state.reviewFilter) +
    chipRow('sort-chip', sortOptions, state.findingsSort) +
    autoTriageBar +
    bulkBar +
    '<div style="margin-bottom:20px;">' +
      '<label class="field-label" for="upload-input" style="display:inline-block;margin-right:8px;">Add your own reports</label>' +
      '<input type="file" id="upload-input" multiple accept=".pdf,.txt,.md" style="font-size:13px;">' +
      (state.uploadBusy ? '<span style="font-size:13px;color:var(--ink-muted);margin-left:8px;">Processing…</span>' : '') +
    '</div>' +
    '<table class="findings"><thead><tr><th><input type="checkbox" id="select-all-page" aria-label="Select all on this page"' + (allOnPageSelected ? ' checked' : '') + '></th><th>Indicator</th><th>Finding</th><th>Verification</th><th>Review</th><th>Source</th></tr></thead>' +
    '<tbody>' + (rows || '<tr><td colspan="6" style="padding:20px;color:var(--ink-faint);">No findings match these filters.</td></tr>') + '</tbody></table>' +
    pagination
  );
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

function openScreeningTab() {
  state.resultsTab = 'screening';
  scrollToTop();
  render();
  loadScreening().then(render);
}

// Sends the given reports back through the pipeline: 'ask_model' (relevance on exactly
// these, for reports the model never saw) or 'include' (analyst override of a "not
// relevant" verdict). One background job; pollJob keeps the progress line live and
// surfaces any per-report failure through the usual run notice.
function runRecheck(action, ids) {
  if (!ids.length || state.screeningBusy || state.jobActive) return;
  state.screeningBusy = true;
  state.jobMessage = 'Starting…';
  render();
  apiPost('/api/projects/' + state.projectSlug + '/screening/recheck', { action: action, document_ids: ids })
    .then(function (res) {
      pollJob(res.job_id, function () {
        state.screeningBusy = false;
        Promise.all([loadScreening(), loadOverview(), loadProjects()]).then(render).catch(render);
      });
    })
    .catch(function (err) { state.screeningBusy = false; state.toast = err.message; render(); });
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

function renderScreeningDetail(r, indicatorName, s) {
  var parts = [];
  if (r.outcome === 'skipped') {
    var looked = s.entities.map(function (e) {
      return '<strong>' + esc(e.name) + '</strong>' + (e.aliases.length ? ' (aliases: ' + e.aliases.map(esc).join(', ') + ')' : ' (no aliases listed)');
    }).join('; ');
    parts.push('<p class="screening-detail-line">The pre-filter looked for, word for word: ' + looked + '.</p>');
  } else if (r.mentions.length) {
    parts.push('<table class="screening-mentions"><thead><tr><th>Entity</th><th>Mentioned</th><th>Indicators touched</th><th>The model’s reason</th></tr></thead><tbody>' +
      r.mentions.map(function (m) {
        return '<tr><td>' + esc(m.entity) + '</td><td>' + (m.mentioned ? 'Yes' : 'No') + '</td>' +
          '<td>' + (m.indicators_touched.length ? m.indicators_touched.map(function (i) { return esc(indicatorName[i] || i); }).join(', ') : 'None') + '</td>' +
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
  var busy = state.screeningBusy || state.jobActive;

  var tags = '';
  if (r.included_by_analyst) tags += '<span class="screening-tag">Included by you</span>';
  if (r.stale) tags += '<span class="screening-tag screening-tag-warn">Judged against an earlier indicator list</span>';

  var reason;
  if (r.outcome === 'skipped') reason = 'Neither the name nor an alias appears in the text, so the model was never asked.';
  else if (r.outcome === 'unreadable') reason = 'No usable text could be read from this file.';
  else if (r.outcome === 'unjudged') reason = 'The model hasn’t judged this report yet.';
  else reason = r.reason ? '“' + r.reason + '”' : 'The model gave no reason.';

  var touched = r.indicators_touched.map(function (slug) {
    return '<span class="detail-chip">' + esc(indicatorName[slug] || slug) + '</span>';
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

  return '<div class="screening-row">' +
    '<div class="screening-row-head">' +
      '<div class="screening-row-main">' +
        '<p class="screening-title">' + esc(r.title) + '</p>' +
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
    (expanded ? renderScreeningDetail(r, indicatorName, s) : '') +
  '</div>';
}

function renderScreeningTab() {
  if (state.screeningError && !state.screening) {
    return '<div class="error-banner">' + esc(state.screeningError) + '</div>';
  }
  var s = state.screening;
  if (!s) return renderScreeningSkeleton();

  var f = s.funnel;
  var indicatorName = {};
  s.indicators.forEach(function (i) { indicatorName[i.slug] = i.name; });

  // A filter whose reports all got re-checked away shouldn't leave an empty list behind.
  var filter = (state.screeningFilter !== 'all' && !f[state.screeningFilter]) ? 'all' : state.screeningFilter;

  var chips = [{ value: 'all', label: 'All reports', count: f.total }].concat(
    SCREENING_ORDER.filter(function (o) { return f[o] > 0; }).map(function (o) {
      return { value: o, label: SCREENING_OUTCOMES[o].chip, count: f[o] };
    })
  ).map(function (c) {
    return '<button type="button" class="chip screening-chip' + (filter === c.value ? ' active' : '') + '" data-value="' + c.value + '">' +
      esc(c.label) + ' <span class="chip-count">' + c.count + '</span></button>';
  }).join('');

  var reports = s.reports.filter(function (r) { return filter === 'all' || r.outcome === filter; });

  var searchLine = s.searches.runs > 0
    ? ' Your searches returned ' + s.searches.fetched + ' results in total' +
      (s.searches.discarded_too_short ? '; ' + s.searches.discarded_too_short + ' had too little text to use and were dropped before they could be stored' : '') + '.'
    : '';

  var indicatorsBlock =
    '<button type="button" id="btn-screening-indicators" class="ghost-btn" style="padding:0;" aria-expanded="' + state.screeningIndicatorsOpen + '">' +
      'The model judged against ' + s.indicators.length + (s.indicators.length === 1 ? ' indicator' : ' indicators') + ' ' + icon(state.screeningIndicatorsOpen ? 'chevron-up' : 'chevron-down') + '</button>' +
    (state.screeningIndicatorsOpen
      ? '<dl class="screening-indicators">' + s.indicators.map(function (i) {
          return '<dt>' + esc(i.name) + '</dt><dd>' + esc(i.description) + '</dd>';
        }).join('') + '</dl>'
      : '');

  var note = SCREENING_EXPLAINERS[filter];
  if (filter === 'skipped' && !s.keyword_prefilter) {
    note += ' The pre-filter is now off, so new searches send every report to the model; these were skipped in earlier runs.';
  }

  var bulkIds = filter === 'skipped' || filter === 'unjudged'
    ? reports.filter(function (r) { return r.action === 'ask_model'; }).map(function (r) { return r.document_id; }) : [];
  var busy = state.screeningBusy || state.jobActive;
  var bulk = bulkIds.length
    ? '<button type="button" id="btn-screening-bulk" class="primary-btn" data-ids="' + esc(JSON.stringify(bulkIds)) + '"' + (busy ? ' disabled' : '') + '>' +
        'Ask the model about all ' + bulkIds.length + (bulkIds.length === 1 ? ' report' : ' reports') + '</button>'
    : '';

  var progress = state.screeningBusy
    ? '<div class="screening-progress" role="status">' + esc(state.jobMessage || 'Working…') + '</div>' : '';

  return '<div class="screening">' +
    '<p class="screening-summary"><strong>' + f.total + (f.total === 1 ? ' report' : ' reports') + ' retrieved.</strong>' + esc(searchLine) + '</p>' +
    '<div style="margin-bottom:14px;">' + indicatorsBlock + '</div>' +
    '<div class="screening-chip-row">' + chips + '</div>' +
    '<p class="screening-note">' + esc(note) + '</p>' +
    (bulk ? '<div style="margin-bottom:16px;">' + bulk + '</div>' : '') +
    progress +
    '<div class="screening-list">' + (reports.map(function (r) { return renderScreeningRow(r, indicatorName, s); }).join('') ||
      '<p style="padding:18px;color:var(--ink-faint);font-size:13px;">No reports.</p>') + '</div>' +
  '</div>';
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

function findingById(id) {
  for (var i = 0; i < state.findings.length; i++) if (state.findings[i].id === id) return state.findings[i];
  // A sibling clicked from the report reader's "other findings" list may not be on
  // the currently loaded/filtered Findings page -- it's always in reportSiblings.
  for (var j = 0; j < state.reportSiblings.length; j++) if (state.reportSiblings[j].id === id) return state.reportSiblings[j];
  return null;
}

function renderReportView() {
  var f = findingById(state.activeFindingId);
  var doc = state.activeDocument;
  if (state.reportError) {
    return '<div class="page"><div class="error-banner">' + esc(state.reportError) + '</div>' +
      '<button id="btn-back-results" class="ghost-btn" style="padding:0;">' + icon('back') + ' Back to results</button></div>';
  }
  if (!f || !doc) return renderReadingSkeleton(true);

  var qc = queueContext(f);
  var hasPrev = qc.hasPrev;
  var hasNext = qc.hasNext;
  // Where you are: which report of the queue, and which finding of that report. The
  // report part is dropped when the queue is a single report (nothing to count).
  var whereParts = [];
  if (qc.reportCount > 1) whereParts.push('Report ' + qc.reportIndex + ' of ' + qc.reportCount);
  whereParts.push(qc.inQueue ? 'Finding ' + qc.position + ' of ' + qc.inReport : 'Not in this queue');
  var whereText = whereParts.join(' · ');

  var paragraphs = doc.body.split(/\n+/).filter(function (p) { return p.trim(); }).map(function (p) {
    var i = p.indexOf(f.evidence_quote);
    if (i === -1) return '<p>' + esc(p) + '</p>';
    return '<p>' + esc(p.slice(0, i)) + '<mark id="active-quote">' + esc(f.evidence_quote) + '</mark>' + esc(p.slice(i + f.evidence_quote.length)) + '</p>';
  }).join('');
  // Not every finding's quote lands an exact substring match (grounding_status can be
  // 'fuzzy_match' or 'not_found') -- only offer to jump to it when it's actually
  // highlighted somewhere in the body above.
  var hasQuoteMark = paragraphs.indexOf('id="active-quote"') !== -1;

  var sc = STATUS_COLORS[f.verification_status] || STATUS_COLORS.supported;
  var rc = REVIEW_COLORS[f.review_status] || REVIEW_COLORS.unreviewed;
  var confirmActive = f.review_status === 'confirmed';
  var dismissActive = f.review_status === 'dismissed';
  // Says out loud when this decision ends the current report, so moving on to a new
  // one is never a surprise.
  var nextLabel = !hasNext ? 'finish' : (qc.nextIsNewReport ? 'next report' : 'next');

  var siblingsBlock = state.reportSiblings.length > 1 ? (
    '<div style="padding-top:16px;margin-top:16px;border-top:1px solid var(--border-soft);">' +
      '<p style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:0.05em;color:var(--ink-faint);margin:0 0 10px;">Other findings in this report</p>' +
      state.reportSiblings.map(function (s) {
        var active = s.id === f.id;
        var src = REVIEW_COLORS[s.review_status] || REVIEW_COLORS.unreviewed;
        return '<button type="button" class="sibling-finding-row' + (active ? ' active' : '') + '" data-id="' + s.id + '"' + (active ? ' disabled' : '') + '>' +
          '<span class="sibling-indicator">' + esc(s.indicator) + '</span>' +
          '<span class="status-pill" style="background:' + src.bg + ';color:' + src.fg + ';">' + esc(reviewLabelFor(s)) + '</span>' +
        '</button>';
      }).join('') +
    '</div>'
  ) : '';

  return (
    '<div class="page">' +
      '<div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:24px;">' +
        '<button id="btn-back-results" class="ghost-btn" style="padding:0;">' + icon('back') + ' Back to results</button>' +
        '<div class="pager">' +
          '<button id="btn-prev" class="icon-btn" aria-label="Previous finding" style="opacity:' + (hasPrev ? '1' : '0.4') + ';cursor:' + (hasPrev ? 'pointer' : 'default') + ';">' + icon('back') + '</button>' +
          '<span style="font-size:13px;color:var(--ink-muted);padding:0 4px;">' + esc(whereText) + '</span>' +
          '<button id="btn-next" class="icon-btn" aria-label="Next finding" style="cursor:pointer;">' + icon('forward') + '</button>' +
        '</div>' +
      '</div>' +
      '<div class="report-grid">' +
        '<div class="report-body">' +
          '<h1 style="font-size:28px;line-height:1.3;margin:0 0 10px;">' + esc(doc.title) + '</h1>' +
          '<p style="font-size:13px;color:var(--ink-muted);margin:0 0 4px;">' + esc(doc.outlet) + (doc.published ? ' &middot; ' + esc(doc.published) : '') + '</p>' +
          '<p style="font-size:12px;color:var(--ink-faint);margin:0 0 28px;word-break:break-all;">' + esc(doc.source) + '</p>' +
          paragraphs +
        '</div>' +
        '<div class="margin-note">' +
          '<p style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:0.05em;color:var(--ink-faint);margin:0 0 12px;">Triage finding</p>' +
          '<p style="font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:0.03em;color:var(--ink-muted);margin:0 0 6px;">' + esc(f.indicator) + '</p>' +
          '<p class="serif" style="font-size:16px;line-height:1.55;margin:0 0 16px;">' + esc(f.assessment) + '</p>' +
          '<div style="display:flex;align-items:center;justify-content:space-between;gap:6px;margin-bottom:12px;">' +
            '<span style="display:flex;align-items:center;gap:6px;font-size:13px;color:var(--supported-fg);">' + icon('check') + ' Quote ' + esc(f.grounding_status) + ' in source</span>' +
            (hasQuoteMark ? '<button id="btn-jump-to-quote" class="ghost-btn" style="padding:2px 4px;font-size:12px;white-space:nowrap;">Jump to quote ' + icon('chevron-down') + '</button>' : '') +
          '</div>' +
          '<span class="status-pill" style="background:' + sc.bg + ';color:' + sc.fg + ';margin-bottom:12px;">' + f.verification_status.charAt(0).toUpperCase() + f.verification_status.slice(1) + '</span>' +
          (f.verification_note ? '<p style="font-size:13px;line-height:1.5;color:var(--ink-muted);margin:0 0 16px;padding-top:12px;border-top:1px solid var(--border-soft);">' + esc(f.verification_note) + '</p>' : '') +
          '<div style="padding-top:16px;border-top:1px solid var(--border-soft);">' +
            '<p id="review-note-label" style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:0.05em;color:var(--ink-faint);margin:0 0 10px;">Your review</p>' +
            '<textarea id="review-note" aria-labelledby="review-note-label" rows="3" placeholder="Add a note for your own review (optional)" style="margin-bottom:12px;font-size:13px;background:var(--ledger-cream);">' + esc(f.review_note) + '</textarea>' +
            '<div style="display:flex;gap:8px;">' +
              // Confirm carries the same button-primary weight DESIGN.md itself names
              // ("Confirm & next" is its own example) whenever a decision hasn't been
              // made yet -- the one filled Ledger Navy action on this screen, not the
              // system's weakest tertiary style. Once confirmed, it switches to the
              // brighter analyst-decision green like every other confirmed state.
              '<button id="btn-confirm" style="flex:1;display:flex;align-items:center;justify-content:center;gap:6px;padding:9px 10px;font-size:13px;font-weight:600;border-radius:4px;cursor:pointer;border:1px solid ' + (confirmActive ? REVIEW_COLORS.confirmed.fg : 'var(--accent)') + ';background:' + (confirmActive ? REVIEW_COLORS.confirmed.bg : 'var(--accent)') + ';color:' + (confirmActive ? REVIEW_COLORS.confirmed.fg : '#fff') + ';">' + icon('check') + ' Confirm &amp; ' + nextLabel + '<span class="key-hint">C</span></button>' +
              '<button id="btn-dismiss" style="flex:1;display:flex;align-items:center;justify-content:center;gap:6px;padding:9px 10px;font-size:13px;font-weight:600;border-radius:4px;cursor:pointer;border:1px solid ' + (dismissActive ? REVIEW_COLORS.dismissed.fg : 'var(--accent)') + ';background:' + (dismissActive ? REVIEW_COLORS.dismissed.bg : '#fff') + ';color:' + (dismissActive ? REVIEW_COLORS.dismissed.fg : 'var(--accent)') + ';">' + icon('x') + ' Dismiss &amp; ' + nextLabel + '<span class="key-hint">D</span></button>' +
            '</div>' +
          '</div>' +
          siblingsBlock +
        '</div>' +
      '</div>' +
    '</div>'
  );
}

/* ---------- actions ---------- */

function submitSearch() {
  if (!isTimeframeValid() || state.jobActive) return;
  state.submitError = null;
  state.jobActive = true;
  state.jobMessage = 'Starting…';
  render();

  apiPost('/api/search', {
    group: state.groupName,
    aliases: state.aliases,
    indicators: state.indicators,
    timeframe: currentTimeframePayload()
  }).then(function (res) {
    state.projectSlug = res.project;
    state.jobProgress = null;
    try { localStorage.setItem(LAST_PROJECT_KEY, res.project); } catch (e) { /* private mode etc. */ }
    loadProjects().then(render); // the sidebar picks up the new/updated entity right away
    pollJob(res.job_id, function () {
      state.jobActive = false;
      state.jobProgress = null;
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
    state.jobActive = false;
    state.submitError = err.message;
    render();
  });
}

function pollJob(jobId, onDone) {
  var handle = setInterval(function () {
    apiGet('/api/jobs/' + jobId).then(function (job) {
      state.jobMessage = job.message || '';
      state.jobProgress = job.progress || null;
      if (job.status === 'done') {
        clearInterval(handle);
        state.runNotice = (job.failures && job.failures.length)
          ? { slug: state.projectSlug, message: job.message, failures: job.failures }
          : null;
        onDone();
      } else if (job.status === 'error') {
        clearInterval(handle);
        state.jobActive = false;
        state.jobProgress = null;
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
        render();
      }
    }).catch(function () { /* transient poll failure -- try again next tick */ });
  }, 1200);
}

function loadOverview() {
  var slug = state.projectSlug;
  return apiGet('/api/projects/' + slug + '/overview').then(function (ov) {
    if (state.projectSlug !== slug) return; // analyst moved on before this resolved
    state.overview = ov;
  });
}

// The Findings tab's active filters and sort, as query params -- shared by the table
// fetch and the reader's queue fetch, so a review session walks exactly what the
// table shows.
function findingFilterParams() {
  var params = new URLSearchParams();
  if (state.statusFilter !== 'all') params.set('verification', state.statusFilter);
  if (state.indicatorFilter !== 'all') params.set('indicator', state.indicatorFilter);
  if (state.reviewFilter !== 'all') params.set('review', state.reviewFilter);
  params.set('sort', state.findingsSort);
  return params;
}

function loadFindings() {
  var params = findingFilterParams();
  params.set('page', state.findingsPage);
  params.set('page_size', state.findingsPageSize);
  return apiGet('/api/projects/' + state.projectSlug + '/findings?' + params.toString()).then(function (res) {
    state.findings = res.findings;
    state.findingsReports = res.reports || {};
    state.findingsTotal = res.total;
    state.selectedFindingIds = [];
  });
}

/* ---------- review queue ---------- */

function fetchQueue(params) {
  var slug = state.projectSlug;
  return apiGet('/api/projects/' + slug + '/findings/queue?' + new URLSearchParams(params).toString())
    .then(function (res) { return res.queue; });
}

// Where the active finding sits in state.queue, and what "next"/"previous" mean from
// there. A finding opened from the reader's "other findings in this report" list may
// not be in the queue at all (already reviewed, or filtered out). Peeking at one
// shouldn't move you: "next"/"previous" stay relative to the last finding you were
// actually working through (state.queueCursor), so a glance at a decided sibling
// doesn't skip the rest of the report. If the cursor is in another report, it falls
// back to that report's own slot in the queue.
function queueContext(f) {
  var q = state.queue;
  var idx = -1, first = -1, last = -1, inReport = 0, position = 0, docs = [], seen = {};
  q.forEach(function (e, i) {
    if (!seen[e.document_id]) { seen[e.document_id] = true; docs.push(e.document_id); }
    if (e.document_id === f.document_id) {
      if (first === -1) first = i;
      last = i;
      inReport += 1;
      if (e.id === f.id) { idx = i; position = inReport; }
    }
  });
  var inQueue = idx !== -1;
  var cur = state.queueCursor;
  var cursorHere = !inQueue && cur >= 0 && q[cur] && q[cur].document_id === f.document_id;
  var anchor = inQueue ? idx : (cursorHere ? cur : null);
  var prevIndex = anchor !== null ? anchor - 1 : first - 1;
  var nextIndex = anchor !== null ? anchor + 1 : last + 1;
  var reportKnown = first !== -1;
  return {
    inQueue: inQueue,
    prevIndex: prevIndex,
    nextIndex: nextIndex,
    hasPrev: reportKnown && prevIndex >= 0,
    hasNext: reportKnown && nextIndex < q.length,
    nextIsNewReport: reportKnown && nextIndex < q.length && q[nextIndex].document_id !== f.document_id,
    reportIndex: docs.indexOf(f.document_id) + 1,
    reportCount: docs.length,
    position: position,
    inReport: inReport
  };
}

// Starts a review over a queue, opening at startId (default: its first finding).
function beginReview(queue, startId) {
  if (!queue.length) return;
  var start = queue.filter(function (e) { return e.id === startId; })[0] || queue[0];
  state.queue = queue;
  state.queueCursor = -1;
  openFinding(start.id, start.document_id);
}

// Overview "Start reviewing": everything still undecided, reports in review order. With
// nothing left it reopens every finding instead, so the button never dead-ends.
function startReviewSession() {
  fetchQueue({ review: 'unreviewed', sort: 'by_report' }).then(function (queue) {
    return queue.length ? queue : fetchQueue({ sort: 'by_report' });
  }).then(function (queue) { beginReview(queue); })
    .catch(function (err) { state.toast = err.message; render(); });
}

// A report row (Overview) or its "Review this report" button (table): just that report,
// every finding regardless of status, starting at the first one still undecided.
function openReport(documentId) {
  var slug = state.projectSlug;
  apiGet('/api/projects/' + slug + '/findings?document_id=' + documentId + '&sort=by_report&page_size=500').then(function (res) {
    if (state.projectSlug !== slug || !res.findings.length) return;
    var undecided = res.findings.filter(function (f) { return f.review_status === 'unreviewed'; })[0];
    beginReview(
      res.findings.map(function (f) { return { id: f.id, document_id: f.document_id }; }),
      (undecided || res.findings[0]).id
    );
  }).catch(function (err) { state.toast = err.message; render(); });
}

// A row in the Findings table: the queue is the whole filtered set in the table's order
// -- not just the 50-row page on screen -- so Next keeps going past the page boundary.
function openFromTable(id) {
  var f = findingById(id);
  fetchQueue(findingFilterParams()).then(function (queue) {
    state.queue = queue;
    state.queueCursor = -1;
    openFinding(id, f && f.document_id);
  }).catch(function (err) { state.toast = err.message; render(); });
}

function loadAutoTriagePreview() {
  return apiGet('/api/projects/' + state.projectSlug + '/findings/auto-triage').then(function (res) {
    state.autoTriageCount = res.count;
  });
}

// Re-fetches both the current page of findings and the auto-triage preview count --
// call this whenever a filter, sort, or bulk/auto-triage action might have changed
// either. Plain page-to-page navigation only needs loadFindings().
function refreshFindings() {
  return Promise.all([loadFindings(), loadAutoTriagePreview()]);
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

function loadReportSiblings(documentId) {
  var slug = state.projectSlug;
  return apiGet('/api/projects/' + slug + '/findings?document_id=' + documentId + '&page_size=500').then(function (res) {
    if (state.projectSlug !== slug) return;
    state.reportSiblings = res.findings;
  });
}

// documentId is for a finding not yet loaded anywhere (a queue entry beyond the table's
// current page, or in a report not opened yet): the report's findings arrive with its
// sibling list, and findingById() finds it there.
function openFinding(id, documentId) {
  var f = findingById(id);
  var docId = f ? f.document_id : documentId;
  if (docId === undefined || docId === null) return;
  var slug = state.projectSlug;
  // Moving to another finding in the report that's already open -- Next inside a
  // report, or the "other findings in this report" list -- needs neither the document
  // body nor the sibling list refetched, and shouldn't throw away the analyst's place
  // in the article: it scrolls to the new quote instead. A different report starts at
  // the top, where you begin reading.
  var sameDocument = !!state.activeDocument && state.activeDocument.id === docId;
  var queueIndex = state.queue.findIndex(function (e) { return e.id === id; });
  if (queueIndex !== -1) state.queueCursor = queueIndex;
  state.activeFindingId = id;
  state.reportError = null;
  state.view = 'report';
  if (!sameDocument) {
    state.activeDocument = null;
    state.reportSiblings = [];
  }
  render();
  if (sameDocument) {
    // Only when the quote actually got highlighted (a fuzzy/not-found match has no
    // <mark>); otherwise stay put rather than jumping somewhere arbitrary.
    var mark = document.getElementById('active-quote');
    if (mark) mark.scrollIntoView({ behavior: 'smooth', block: 'center' });
    return;
  }
  scrollToTop();

  apiGet('/api/projects/' + slug + '/documents/' + docId).then(function (doc) {
    if (state.projectSlug !== slug) return;
    state.activeDocument = doc;
    render();
  }).catch(function (err) {
    if (state.projectSlug !== slug) return;
    state.reportError = err.message || 'Could not load this report.';
    render();
  });
  loadReportSiblings(docId).then(render).catch(function () {
    /* the sibling list is a nice-to-have -- a failed fetch just leaves it empty */
  });
}

function backToResults() {
  state.view = 'results';
  // The Screening list is long and you'll often bounce out to read one report -- put
  // the page back where it was rather than at the top.
  var restoreY = state.resultsTab === 'screening' ? state.screeningScrollY : null;
  if (restoreY === null) scrollToTop();
  // Decisions made in the reader change every count on the way back: the Overview's
  // per-report progress and the Findings table (whose by-report order moves finished
  // reports down). Refetch both rather than showing what they looked like before the
  // review started; a failed refresh still renders what we have.
  render();
  if (restoreY !== null) { try { window.scrollTo(0, restoreY); } catch (e) { /* no-op */ } }
  var refreshes = [loadOverview()];
  if (state.resultsTab === 'findings') refreshes.push(refreshFindings());
  if (state.resultsTab === 'screening') refreshes.push(loadScreening());
  Promise.all(refreshes).then(render).catch(render);
}

function goToOffset(delta) {
  var f = findingById(state.activeFindingId);
  if (!f) { backToResults(); return; }
  var qc = queueContext(f);
  var target = delta > 0 ? qc.nextIndex : qc.prevIndex;
  var valid = delta > 0 ? qc.hasNext : qc.hasPrev;
  if (!valid) {
    backToResults();
    return;
  }
  openFinding(state.queue[target].id, state.queue[target].document_id);
}

// A finding can exist as two separate objects at once -- one in state.findings (the
// current Findings-tab page), one in state.reportSiblings (the report reader's "other
// findings" list) -- so a review change has to update every matching entry by id
// rather than mutating whichever single object findingById() happened to return.
function applyReviewLocally(id, status, note) {
  [state.findings, state.reportSiblings].forEach(function (list) {
    var match = list.filter(function (x) { return x.id === id; })[0];
    if (match) { match.review_status = status; match.review_note = note; }
  });
}

function setReview(status) {
  var f = findingById(state.activeFindingId);
  if (!f) return;
  var note = document.getElementById('review-note');
  var noteValue = note ? note.value : f.review_note;
  apiPost('/api/projects/' + state.projectSlug + '/findings/' + f.id + '/review', { status: status, note: noteValue })
    .then(function () {
      applyReviewLocally(f.id, status, noteValue);
      goToOffset(1);
    })
    .catch(function (err) { state.toast = err.message; render(); });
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
  apiPostForm('/api/projects/' + state.projectSlug + '/reports', fd).then(function (res) {
    pollJob(res.job_id, function () {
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
    var cs = q('#custom-start'), ce = q('#custom-end');
    if (cs) cs.oninput = function (e) { state.customStart = e.target.value; render(); };
    if (ce) ce.oninput = function (e) { state.customEnd = e.target.value; render(); };
    q('#btn-submit-search').onclick = submitSearch;
    var reviewWhileRunning = q('#btn-review-while-running');
    if (reviewWhileRunning) reviewWhileRunning.onclick = function () {
      loadOverview().then(function () {
        state.view = 'results';
        state.resultsTab = 'findings';
        state.findingsPage = 1;
        refreshFindings().then(render);
        scrollToTop();
      });
    };
  }

  if (state.view === 'results') {
    qa('.results-tab').forEach(function (btn) {
      btn.onclick = function () {
        state.resultsTab = btn.dataset.tab;
        scrollToTop();
        if (btn.dataset.tab === 'findings') {
          state.findingsPage = 1; refreshFindings().then(render);
        } else if (btn.dataset.tab === 'chat' && !state.chatLoaded) {
          loadChatMessages().then(render);
        } else if (btn.dataset.tab === 'screening') {
          openScreeningTab();
        } else {
          render();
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
      qa('.open-indicator').forEach(function (card) {
        var open = function () {
          state.resultsTab = 'findings';
          state.indicatorFilter = card.dataset.slug;
          state.findingsPage = 1;
          refreshFindings().then(render);
          scrollToTop();
        };
        card.onclick = open;
        card.onkeydown = function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); } };
      });
      qa('.open-source').forEach(function (row) {
        var open = function () { openReport(+row.dataset.docId); };
        row.onclick = open;
        row.onkeydown = function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); } };
      });
      var startBtn = q('#btn-start-reviewing');
      if (startBtn) startBtn.onclick = startReviewSession;
      var openScreeningBtn = q('#btn-open-screening');
      if (openScreeningBtn) openScreeningBtn.onclick = openScreeningTab;
    }

    if (state.resultsTab === 'findings') {
      qa('.status-chip').forEach(function (btn) { btn.onclick = function () { state.statusFilter = btn.dataset.value; state.findingsPage = 1; refreshFindings().then(render); }; });
      qa('.indicator-chip').forEach(function (btn) { btn.onclick = function () { state.indicatorFilter = btn.dataset.value; state.findingsPage = 1; refreshFindings().then(render); }; });
      qa('.review-chip').forEach(function (btn) { btn.onclick = function () { state.reviewFilter = btn.dataset.value; state.findingsPage = 1; refreshFindings().then(render); }; });
      qa('.sort-chip').forEach(function (btn) { btn.onclick = function () { state.findingsSort = btn.dataset.value; state.findingsPage = 1; loadFindings().then(render); }; });
      qa('.finding-row').forEach(function (tr) {
        var open = function () { openFromTable(+tr.dataset.id); };
        tr.onclick = open;
        tr.onkeydown = function (e) {
          if (e.target !== tr) return; // let the row-select checkbox handle its own Space
          if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); }
        };
      });
      qa('.review-report-btn').forEach(function (btn) {
        btn.onclick = function (e) { e.stopPropagation(); openReport(+btn.dataset.docId); };
      });

      qa('.row-select').forEach(function (cb) {
        cb.onclick = function (e) { e.stopPropagation(); };
        cb.onchange = function () {
          var id = +cb.dataset.id;
          var idx = state.selectedFindingIds.indexOf(id);
          if (cb.checked && idx === -1) state.selectedFindingIds.push(id);
          if (!cb.checked && idx !== -1) state.selectedFindingIds.splice(idx, 1);
          render();
        };
      });
      var selectAll = q('#select-all-page');
      if (selectAll) {
        selectAll.onclick = function (e) { e.stopPropagation(); };
        selectAll.onchange = function () {
          state.findings.forEach(function (f) {
            var idx = state.selectedFindingIds.indexOf(f.id);
            if (selectAll.checked && idx === -1) state.selectedFindingIds.push(f.id);
            if (!selectAll.checked && idx !== -1) state.selectedFindingIds.splice(idx, 1);
          });
          render();
        };
      }

      var bulkConfirm = q('#btn-bulk-confirm'), bulkDismiss = q('#btn-bulk-dismiss'), bulkClear = q('#btn-bulk-clear');
      if (bulkConfirm) bulkConfirm.onclick = function () { bulkSetReview('confirmed'); };
      if (bulkDismiss) bulkDismiss.onclick = function () { bulkSetReview('dismissed'); };
      if (bulkClear) bulkClear.onclick = function () { state.selectedFindingIds = []; render(); };

      var autoTriageBtn = q('#btn-auto-triage');
      if (autoTriageBtn) autoTriageBtn.onclick = applyAutoTriage;

      var prevPage = q('#btn-findings-prev-page');
      if (prevPage) prevPage.onclick = function () { if (state.findingsPage > 1) { state.findingsPage -= 1; loadFindings().then(render); } };
      var nextPage = q('#btn-findings-next-page');
      if (nextPage) nextPage.onclick = function () {
        var totalPages = Math.max(1, Math.ceil(state.findingsTotal / state.findingsPageSize));
        if (state.findingsPage < totalPages) { state.findingsPage += 1; loadFindings().then(render); }
      };

      var uploadInput = q('#upload-input');
      if (uploadInput) uploadInput.onchange = function (e) { uploadFiles(e.target.files); };
    }

    if (state.resultsTab === 'screening') {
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
      qa('.screening-read').forEach(function (btn) {
        btn.onclick = function () {
          state.screeningScrollY = window.scrollY;
          openDocument(+btn.dataset.docId);
        };
      });
      qa('.screening-review').forEach(function (btn) {
        btn.onclick = function () { state.screeningScrollY = window.scrollY; openReport(+btn.dataset.docId); };
      });
      qa('.screening-recheck').forEach(function (btn) {
        btn.onclick = function () { runRecheck(btn.dataset.action, [+btn.dataset.docId]); };
      });
      var bulkBtn = q('#btn-screening-bulk');
      if (bulkBtn) bulkBtn.onclick = function () { runRecheck('ask_model', JSON.parse(bulkBtn.dataset.ids)); };
      var indicatorsBtn = q('#btn-screening-indicators');
      if (indicatorsBtn) indicatorsBtn.onclick = function () {
        state.screeningIndicatorsOpen = !state.screeningIndicatorsOpen;
        render();
      };
    }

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

  if (state.view === 'report') {
    var backBtn = q('#btn-back-results');
    if (backBtn) backBtn.onclick = backToResults;
    var prevBtn = q('#btn-prev'), nextBtn = q('#btn-next');
    if (prevBtn) prevBtn.onclick = function () { goToOffset(-1); };
    if (nextBtn) nextBtn.onclick = function () { goToOffset(1); };
    var confirmBtn = q('#btn-confirm'), dismissBtn = q('#btn-dismiss');
    if (confirmBtn) confirmBtn.onclick = function () { setReview('confirmed'); };
    if (dismissBtn) dismissBtn.onclick = function () { setReview('dismissed'); };
    qa('.sibling-finding-row').forEach(function (btn) {
      btn.onclick = function () { openFinding(+btn.dataset.id); };
    });
    var jumpToQuoteBtn = q('#btn-jump-to-quote');
    if (jumpToQuoteBtn) jumpToQuoteBtn.onclick = function () {
      var mark = document.getElementById('active-quote');
      if (mark) mark.scrollIntoView({ behavior: 'smooth', block: 'center' });
    };
  }

  if (state.view === 'document') {
    var docBackBtn = q('#btn-back-results');
    if (docBackBtn) docBackBtn.onclick = backToResults;
  }
}

function bulkSetReview(status) {
  var ids = state.selectedFindingIds.slice();
  if (!ids.length) return;
  apiPost('/api/projects/' + state.projectSlug + '/findings/bulk-review', { ids: ids, status: status, note: '' })
    .then(function () { return refreshFindings(); })
    .then(render)
    .catch(function (err) { state.toast = err.message; render(); });
}

function applyAutoTriage() {
  state.autoTriageBusy = true;
  render();
  apiPost('/api/projects/' + state.projectSlug + '/findings/auto-triage')
    .then(function (res) {
      state.autoTriageBusy = false;
      state.toast = 'Auto-confirmed ' + res.count + ' finding' + (res.count === 1 ? '' : 's') + '.';
      return refreshFindings();
    })
    .then(render)
    .catch(function (err) {
      state.autoTriageBusy = false;
      state.toast = err.message;
      render();
    });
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
  if (state.view !== 'report') return;
  var tag = (e.target && e.target.tagName || '').toLowerCase();
  if (tag === 'textarea' || tag === 'input') return;
  if (e.key === 'j' || e.key === 'ArrowRight') { e.preventDefault(); goToOffset(1); }
  else if (e.key === 'k' || e.key === 'ArrowLeft') { e.preventDefault(); goToOffset(-1); }
  else if (e.key === 'c' || e.key === 'C') { e.preventDefault(); setReview('confirmed'); }
  else if (e.key === 'd' || e.key === 'D') { e.preventDefault(); setReview('dismissed'); }
  else if (e.key === 'Escape') { e.preventDefault(); backToResults(); }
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

function boot() {
  loadProjects().then(render);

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
