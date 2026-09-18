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
  unreviewed: { bg: 'var(--unreviewed-bg)', fg: 'var(--unreviewed-fg)' }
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
  findingsSort: 'needs_review_first',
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
  uploadBusy: false,
  projects: [],
  projectsLoaded: false,
  expandedProjectSlug: null,
  expandedRuns: null,
  sidebarOpen: false,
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
  var mainHtml = renderTopBar();
  if (state.view === 'search') mainHtml += renderSearchView();
  else if (state.view === 'results') mainHtml += renderResultsView();
  else if (state.view === 'report') mainHtml += renderReportView();
  else if (state.view === 'document') mainHtml += renderDocumentView();

  var html =
    '<div class="app-shell">' +
      renderSidebar() +
      (state.sidebarOpen ? '<div class="sidebar-scrim" id="sidebar-scrim"></div>' : '') +
      '<div class="app-main">' + mainHtml + '</div>' +
    '</div>';
  if (state.toast) html += '<div class="toast" role="status" aria-live="polite">' + esc(state.toast) + '</div>';
  app.innerHTML = html;
  bindSidebarEvents();
  bindEvents();
}

/* ---------- top bar ---------- */

function renderTopBar() {
  return (
    '<div class="topbar">' +
      '<div style="display:flex;align-items:baseline;">' +
        '<span class="wordmark">TRIAGE</span><span class="tagline">Press reporting analysis</span>' +
      '</div>' +
      '<button id="btn-toggle-sidebar" class="icon-btn sidebar-toggle-btn" aria-label="Tracked entities">' + icon('menu') + '</button>' +
    '</div>'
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
    rows = '<p class="sidebar-empty">Loading…</p>';
  } else if (!state.projects.length) {
    rows = '<p class="sidebar-empty">No entities yet.</p>';
  } else {
    rows = state.projects.map(function (p) {
      var active = p.slug === state.projectSlug;
      var expanded = p.slug === state.expandedProjectSlug;
      var history = '';
      if (expanded) {
        if (!state.expandedRuns) {
          history = '<div class="sidebar-run-history"><p class="sidebar-run-meta">Loading…</p></div>';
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
    '<div class="sidebar' + (state.sidebarOpen ? ' open' : '') + '">' +
      '<button id="btn-new-search" class="sidebar-new-search">' + icon('plus') + ' New search</button>' +
      '<p class="sidebar-section-label">Tracked entities</p>' +
      '<div class="sidebar-entity-list">' + rows + '</div>' +
    '</div>'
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
      esc(a) + '<button class="icon-btn remove-alias" data-index="' + i + '" aria-label="Remove alias ' + esc(a) + '" style="width:20px;height:20px;">' + icon('x') + '</button></span>';
  }).join('');

  var indicatorRows = state.indicators.map(function (ind, i) {
    return '<div style="position:relative;background:var(--surface);border:1px solid var(--border);border-radius:6px;padding:16px 44px 16px 16px;">' +
      '<button class="icon-btn remove-indicator" data-index="' + i + '" aria-label="Remove indicator ' + (i + 1) + '" style="position:absolute;top:12px;right:12px;width:24px;height:24px;">' + icon('x') + '</button>' +
      '<input type="text" class="indicator-name" data-index="' + i + '" value="' + esc(ind.name) + '" placeholder="Indicator name, e.g. Leadership" style="margin-bottom:8px;font-size:15px;font-weight:600;background:#FDFBF6;">' +
      '<textarea class="indicator-desc" data-index="' + i + '" rows="2" placeholder="What counts as evidence for this indicator?" style="background:#FDFBF6;">' + esc(ind.description) + '</textarea>' +
    '</div>';
  }).join('');

  var timeframeChips = TIMEFRAME_PRESETS.map(function (p) {
    var active = state.timeframeMode === 'preset' && state.timeframePreset === p.value;
    return '<button class="chip timeframe-preset' + (active ? ' active' : '') + '" data-value="' + p.value + '" style="padding:9px 16px;border-radius:6px;">' + esc(p.label) + '</button>';
  }).join('');
  var customActive = state.timeframeMode === 'custom';

  var customBlock = customActive ? (
    '<div style="display:flex;gap:12px;margin-bottom:8px;">' +
      '<div style="flex:1;"><label style="display:block;font-size:12px;color:var(--ink-muted);margin-bottom:6px;">Start date</label>' +
        '<input type="date" id="custom-start" value="' + esc(state.customStart) + '"></div>' +
      '<div style="flex:1;"><label style="display:block;font-size:12px;color:var(--ink-muted);margin-bottom:6px;">End date</label>' +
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

      '<div style="margin-bottom:28px;"><label class="field-label">Group</label>' +
        '<input type="text" id="group-name" value="' + esc(state.groupName) + '" placeholder="e.g. Sinaloa Cartel"></div>' +

      '<div style="margin-bottom:36px;"><label class="field-label">Also known as <span style="text-transform:none;font-weight:400;color:var(--ink-faint);">(optional)</span></label>' +
        '<div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px;">' + aliasChips + '</div>' +
        '<div style="display:flex;gap:8px;"><input type="text" id="alias-input" value="' + esc(state.aliasInput) + '" placeholder="Add an alias and press Enter">' +
        '<button id="btn-add-alias" class="secondary-btn" style="border-color:#D9CFBC;color:var(--ink);">Add</button></div></div>' +

      '<div style="margin-bottom:12px;"><label class="field-label" style="margin-bottom:4px;">Indicators</label>' +
        '<p style="margin:0;font-size:13px;color:var(--ink-muted);">What do you want to know about this group? Add as many as you need.</p></div>' +
      '<div style="display:flex;flex-direction:column;gap:12px;margin-bottom:14px;">' + indicatorRows + '</div>' +
      (!hasValidIndicators()
        ? '<p style="font-size:13px;color:var(--overstated-fg);margin:0 0 14px;">Add at least one indicator with a name and description to continue.</p>'
        : '') +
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
  if (!ov) return '<div class="page"><p>Loading…</p></div>';

  var TAB_LABELS = { overview: 'Overview', findings: 'Findings', chat: 'Chat' };
  var tabs = ['overview', 'findings', 'chat'].map(function (t) {
    var active = state.resultsTab === t;
    return '<button class="results-tab" data-tab="' + t + '" style="padding:10px 18px;font-size:14px;font-weight:600;border:none;border-radius:6px 6px 0 0;cursor:pointer;background:' +
      (active ? 'var(--accent)' : 'transparent') + ';color:' + (active ? '#fff' : 'var(--ink-muted)') + ';">' +
      TAB_LABELS[t] + '</button>';
  }).join('');

  var stats = ov.stats;

  var body = state.resultsTab === 'overview' ? renderOverviewTab(ov)
    : state.resultsTab === 'findings' ? renderFindingsTab()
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
        stats.documents_ok + ' reports reviewed &middot; ' + stats.datapoints_total + ' findings extracted' +
      '</p>' +
      '<div style="display:flex;gap:4px;border-bottom:1px solid var(--border);margin-bottom:28px;">' + tabs + '</div>' +
      body +
      (state.searchCriteriaOpen ? renderSearchCriteriaModal(ov) : '') +
    '</div>'
  );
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
    '<div class="modal" role="dialog" aria-label="Search criteria">' +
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

function renderOverviewTab(ov) {
  var cards = ov.indicators.map(function (card) {
    return '<div class="indicator-card open-indicator" data-slug="' + esc(card.slug) + '">' +
      '<p class="name">' + esc(card.name) + '</p>' +
      '<p class="summary">' + (card.summary ? esc(card.summary) : '<em style="color:var(--ink-faint);">Summary not generated yet.</em>') + '</p>' +
      '<p class="stats">' + card.count + ' findings &middot; ' + card.supported + ' supported &middot; ' + card.overstated + ' overstated</p>' +
      '<p class="reviewed">' + card.reviewed + ' of ' + card.count + ' reviewed</p>' +
    '</div>';
  }).join('');

  var sources = ov.sources.map(function (src) {
    return '<div class="source-row open-source" data-filename="' + esc(src.filename) + '">' +
      '<div><p class="outlet">' + esc(src.outlet || src.title) + '</p><p class="title">' + esc(src.title) + '</p></div>' +
      '<div class="meta"><p style="margin:0 0 3px;">' + esc(src.published || '') + '</p><p style="margin:0;">' + src.count + (src.count === 1 ? ' finding' : ' findings') + '</p></div>' +
    '</div>';
  }).join('');

  return (
    '<p class="section-label">By indicator</p>' +
    '<div class="card-grid">' + cards + '</div>' +
    '<p class="section-label">Reports returned</p>' +
    '<div class="source-list">' + (sources || '<p style="padding:14px 18px;color:var(--ink-faint);font-size:13px;">No reports yet.</p>') + '</div>' +
    '<button id="btn-start-reviewing" class="primary-btn" style="width:100%;text-align:left;">Start reviewing →</button>'
  );
}

function reviewLabelFor(f) {
  if (f.review_status === 'confirmed' && f.review_source === 'auto_rule') return 'Confirmed (auto)';
  return f.review_status.charAt(0).toUpperCase() + f.review_status.slice(1);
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
    { value: 'needs_review_first', label: 'Needs review first' },
    { value: 'default', label: 'Default order' }
  ];

  var allOnPageSelected = state.findings.length > 0 &&
    state.findings.every(function (f) { return state.selectedFindingIds.indexOf(f.id) !== -1; });

  var rows = state.findings.map(function (f) {
    var sc = STATUS_COLORS[f.verification_status] || STATUS_COLORS.supported;
    var rc = REVIEW_COLORS[f.review_status] || REVIEW_COLORS.unreviewed;
    var checked = state.selectedFindingIds.indexOf(f.id) !== -1;
    return '<tr class="finding-row" data-id="' + f.id + '">' +
      '<td style="width:22px;"><input type="checkbox" class="row-select" data-id="' + f.id + '" aria-label="Select finding"' + (checked ? ' checked' : '') + '></td>' +
      '<td style="width:150px;font-size:13px;color:var(--ink-muted);">' + esc(f.indicator) + '</td>' +
      '<td><p class="finding-assessment">' + esc(f.assessment) + '</p><p class="finding-quote">&ldquo;' + esc(f.evidence_quote.slice(0, 110)) + (f.evidence_quote.length > 110 ? '…' : '') + '&rdquo;</p></td>' +
      '<td style="width:110px;"><span class="status-pill" style="background:' + sc.bg + ';color:' + sc.fg + ';">' + f.verification_status.charAt(0).toUpperCase() + f.verification_status.slice(1) + '</span></td>' +
      '<td style="width:140px;"><span class="status-pill" style="background:' + rc.bg + ';color:' + rc.fg + ';">' + esc(reviewLabelFor(f)) + '</span></td>' +
      '<td style="width:190px;font-size:13px;color:var(--accent);text-decoration:underline;">' + esc(f.filename) + '</td>' +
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
      '<label class="field-label" style="display:inline-block;margin-right:8px;">Add your own reports</label>' +
      '<input type="file" id="upload-input" multiple accept=".pdf,.txt,.md" style="font-size:13px;">' +
      (state.uploadBusy ? '<span style="font-size:13px;color:var(--ink-muted);margin-left:8px;">Processing…</span>' : '') +
    '</div>' +
    '<table class="findings"><thead><tr><th><input type="checkbox" id="select-all-page" aria-label="Select all on this page"' + (allOnPageSelected ? ' checked' : '') + '></th><th>Indicator</th><th>Finding</th><th>Verification</th><th>Review</th><th>Source</th></tr></thead>' +
    '<tbody>' + (rows || '<tr><td colspan="6" style="padding:20px;color:var(--ink-faint);">No findings match these filters.</td></tr>') + '</tbody></table>' +
    pagination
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

function renderChatMessageHtml(content, citations) {
  var html = '';
  var lastIndex = 0;
  var match;
  CHAT_CITATION_RE.lastIndex = 0;
  while ((match = CHAT_CITATION_RE.exec(content))) {
    html += esc(content.slice(lastIndex, match.index));
    html += renderCitationBracket(match[1], citations);
    lastIndex = CHAT_CITATION_RE.lastIndex;
  }
  html += esc(content.slice(lastIndex));
  return html;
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
        '<textarea id="chat-input" rows="2" placeholder="Ask about these reports…"' + (state.chatBusy ? ' disabled' : '') + '>' + esc(state.chatInput) + '</textarea>' +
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
  if (!doc) return '<div class="page"><p>Loading…</p></div>';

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

function filteredFindingIds() {
  return state.findings.map(function (f) { return f.id; });
}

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
  if (!f || !doc) return '<div class="page"><p>Loading…</p></div>';

  var ids = filteredFindingIds();
  var pos = ids.indexOf(f.id);
  var hasPrev = pos > 0;
  var hasNext = pos !== -1 && pos < ids.length - 1;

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
  var nextLabel = hasNext ? 'next' : 'finish';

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
          '<span style="font-size:13px;color:var(--ink-muted);padding:0 4px;">Finding ' + (pos + 1) + ' of ' + ids.length + '</span>' +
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
            '<p style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:0.05em;color:var(--ink-faint);margin:0 0 10px;">Your review</p>' +
            '<textarea id="review-note" rows="3" placeholder="Add a note for your own review (optional)" style="margin-bottom:12px;font-size:13px;background:#FDFBF6;">' + esc(f.review_note) + '</textarea>' +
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
        onDone();
      } else if (job.status === 'error') {
        clearInterval(handle);
        state.jobActive = false;
        state.jobProgress = null;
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

function loadFindings() {
  var params = new URLSearchParams();
  if (state.statusFilter !== 'all') params.set('verification', state.statusFilter);
  if (state.indicatorFilter !== 'all') params.set('indicator', state.indicatorFilter);
  if (state.reviewFilter !== 'all') params.set('review', state.reviewFilter);
  params.set('sort', state.findingsSort);
  params.set('page', state.findingsPage);
  params.set('page_size', state.findingsPageSize);
  return apiGet('/api/projects/' + state.projectSlug + '/findings?' + params.toString()).then(function (res) {
    state.findings = res.findings;
    state.findingsTotal = res.total;
    state.selectedFindingIds = [];
  });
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

function openDocumentFromChat(documentId) {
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

function openFinding(id) {
  var f = findingById(id);
  if (!f) return;
  var slug = state.projectSlug;
  // Jumping to another finding from the same already-open report (via the "other
  // findings in this report" list) needs neither the document body nor the sibling
  // list refetched -- both are already correct for this document.
  var sameDocument = state.activeDocument && state.activeDocument.id === f.document_id;
  state.activeFindingId = id;
  state.reportError = null;
  state.view = 'report';
  if (!sameDocument) {
    state.activeDocument = null;
    state.reportSiblings = [];
  }
  render();
  scrollToTop();
  if (sameDocument) return;

  apiGet('/api/projects/' + slug + '/documents/' + f.document_id).then(function (doc) {
    if (state.projectSlug !== slug) return;
    state.activeDocument = doc;
    render();
  }).catch(function (err) {
    if (state.projectSlug !== slug) return;
    state.reportError = err.message || 'Could not load this report.';
    render();
  });
  loadReportSiblings(f.document_id).then(render).catch(function () {
    /* the sibling list is a nice-to-have -- a failed fetch just leaves it empty */
  });
}

function backToResults() {
  state.view = 'results';
  scrollToTop();
  // The findings tab may have been left showing an unpaginated/stale list (e.g. a
  // source-row jump loads every finding to locate one by filename) -- always refetch
  // the properly paginated/filtered/sorted page on the way back in.
  if (state.resultsTab === 'findings') { refreshFindings().then(render); } else { render(); }
}

function goToOffset(delta) {
  var ids = filteredFindingIds();
  var pos = ids.indexOf(state.activeFindingId);
  var next = pos + delta;
  if (next < 0 || next >= ids.length) {
    backToResults();
    return;
  }
  openFinding(ids[next]);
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
      el.oninput = function () { state.indicators[+el.dataset.index].name = el.value; };
    });
    qa('.indicator-desc').forEach(function (el) {
      el.oninput = function () { state.indicators[+el.dataset.index].description = el.value; };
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
        } else {
          render();
        }
      };
    });
    // #btn-export only exists once renderResultsView() has real overview data --
    // while it's still showing the bare "Loading…" placeholder, this element (and
    // everything below it) isn't in the DOM yet.
    var exportBtn = q('#btn-export');
    if (exportBtn) exportBtn.onclick = doExport;
    var criteriaBtn = q('#btn-search-criteria');
    if (criteriaBtn) criteriaBtn.onclick = function () { state.searchCriteriaOpen = true; render(); };
    var closeCriteriaBtn = q('#btn-close-criteria');
    if (closeCriteriaBtn) closeCriteriaBtn.onclick = function () { state.searchCriteriaOpen = false; render(); };
    var criteriaScrim = q('#search-criteria-scrim');
    if (criteriaScrim) criteriaScrim.onclick = function () { state.searchCriteriaOpen = false; render(); };

    if (state.resultsTab === 'overview') {
      qa('.open-indicator').forEach(function (card) {
        card.onclick = function () {
          state.resultsTab = 'findings';
          state.indicatorFilter = card.dataset.slug;
          state.findingsPage = 1;
          refreshFindings().then(render);
          scrollToTop();
        };
      });
      qa('.open-source').forEach(function (row) {
        row.onclick = function () {
          // Deliberately unpaginated: this looks up one finding by filename across
          // the whole project, not a page of results.
          apiGet('/api/projects/' + state.projectSlug + '/findings?page_size=1000000').then(function (res) {
            var match = res.findings.find(function (f) { return f.filename === row.dataset.filename; });
            state.findings = res.findings;
            state.findingsTotal = res.total;
            if (match) openFinding(match.id);
          });
        };
      });
      var startBtn = q('#btn-start-reviewing');
      if (startBtn) startBtn.onclick = function () {
        state.statusFilter = 'all'; state.indicatorFilter = 'all'; state.reviewFilter = 'all'; state.findingsPage = 1;
        loadFindings().then(function () {
          var unreviewed = state.findings.find(function (f) { return f.review_status === 'unreviewed'; });
          openFinding(unreviewed ? unreviewed.id : (state.findings[0] && state.findings[0].id));
        });
      };
    }

    if (state.resultsTab === 'findings') {
      qa('.status-chip').forEach(function (btn) { btn.onclick = function () { state.statusFilter = btn.dataset.value; state.findingsPage = 1; refreshFindings().then(render); }; });
      qa('.indicator-chip').forEach(function (btn) { btn.onclick = function () { state.indicatorFilter = btn.dataset.value; state.findingsPage = 1; refreshFindings().then(render); }; });
      qa('.review-chip').forEach(function (btn) { btn.onclick = function () { state.reviewFilter = btn.dataset.value; state.findingsPage = 1; refreshFindings().then(render); }; });
      qa('.sort-chip').forEach(function (btn) { btn.onclick = function () { state.findingsSort = btn.dataset.value; state.findingsPage = 1; loadFindings().then(render); }; });
      qa('.finding-row').forEach(function (tr) { tr.onclick = function () { openFinding(+tr.dataset.id); }; });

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
        btn.onclick = function () { openDocumentFromChat(+btn.dataset.docId); };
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
  if (state.searchCriteriaOpen && e.key === 'Escape') {
    e.preventDefault();
    state.searchCriteriaOpen = false;
    render();
    return;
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
