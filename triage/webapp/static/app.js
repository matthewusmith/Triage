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
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line>'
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
  groupName: 'Sinaloa Cartel',
  aliases: ['Cártel de Sinaloa', 'Federación'],
  aliasInput: '',
  indicators: DEFAULT_INDICATORS.map(function (d) { return { name: d.name, description: d.description }; }),
  timeframeMode: 'preset',
  timeframePreset: 'month',
  customStart: '',
  customEnd: '',
  submitError: null,
  jobActive: false,
  jobMessage: '',
  jobPollHandle: null,
  overview: null,
  findings: [],
  statusFilter: 'all',
  indicatorFilter: 'all',
  reviewFilter: 'all',
  activeFindingId: null,
  activeDocument: null,
  reportError: null,
  toast: null,
  uploadBusy: false
};

function isTimeframeValid() {
  if (state.timeframeMode === 'preset') return true;
  return !!(state.customStart && state.customEnd && state.customStart <= state.customEnd);
}

function currentTimeframePayload() {
  if (state.timeframeMode === 'preset') return { time_range: state.timeframePreset };
  return { start_date: state.customStart, end_date: state.customEnd };
}

/* ---------- app root ---------- */

var app = document.getElementById('app');

function render() {
  var html = renderTopBar();
  if (state.view === 'search') html += renderSearchView();
  else if (state.view === 'results') html += renderResultsView();
  else if (state.view === 'report') html += renderReportView();
  if (state.toast) html += '<div class="toast">' + esc(state.toast) + '</div>';
  app.innerHTML = html;
  bindEvents();
}

/* ---------- top bar ---------- */

function renderTopBar() {
  var back = state.view !== 'search'
    ? '<button id="btn-new-search" class="ghost-btn">' + icon('back') + ' New search</button>'
    : '<span></span>';
  return (
    '<div class="topbar">' +
      '<div style="display:flex;align-items:baseline;">' +
        '<span class="wordmark">TRIAGE</span><span class="tagline">Press reporting analysis</span>' +
      '</div>' +
      back +
    '</div>'
  );
}

/* ---------- search view ---------- */

function renderSearchView() {
  var aliasChips = state.aliases.map(function (a, i) {
    return '<span style="display:inline-flex;align-items:center;gap:6px;background:var(--surface-alt);border:1px solid var(--border);border-radius:999px;padding:6px 8px 6px 14px;font-size:14px;">' +
      esc(a) + '<button class="icon-btn remove-alias" data-index="' + i + '" style="width:20px;height:20px;">' + icon('x') + '</button></span>';
  }).join('');

  var indicatorRows = state.indicators.map(function (ind, i) {
    return '<div style="position:relative;background:var(--surface);border:1px solid var(--border);border-radius:6px;padding:16px 44px 16px 16px;">' +
      '<button class="icon-btn remove-indicator" data-index="' + i + '" style="position:absolute;top:12px;right:12px;width:24px;height:24px;">' + icon('x') + '</button>' +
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

  var valid = isTimeframeValid();
  var errorBlock = state.submitError ? '<div class="error-banner">' + esc(state.submitError) + '</div>' : '';
  var jobBlock = state.jobActive ? '<p style="font-size:14px;color:var(--ink-muted);">' + esc(state.jobMessage) + '</p>' : '';

  return (
    '<div class="page narrow"><div style="width:100%;max-width:720px;">' +
      '<h1 style="font-size:34px;font-weight:700;margin:0 0 8px;">Start a new search</h1>' +
      '<p style="font-size:15px;color:var(--ink-muted);line-height:1.6;margin:0 0 32px;">Enter the group you\'re researching and the indicators you want Triage to look for. Triage will search recent press coverage, pull out grounded findings, and flag anything that overreaches.</p>' +
      errorBlock +

      '<div style="margin-bottom:28px;"><label class="field-label">Group</label>' +
        '<input type="text" id="group-name" value="' + esc(state.groupName) + '" placeholder="e.g. Sinaloa Cartel"></div>' +

      '<div style="margin-bottom:36px;"><label class="field-label">Also known as <span style="text-transform:none;font-weight:400;color:var(--ink-faint);">(optional)</span></label>' +
        '<div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px;">' + aliasChips + '</div>' +
        '<div style="display:flex;gap:8px;"><input type="text" id="alias-input" value="' + esc(state.aliasInput) + '" placeholder="Add an alias and press Enter">' +
        '<button id="btn-add-alias" class="secondary-btn" style="border-color:#D9CFBC;color:var(--ink);">Add</button></div></div>' +

      '<div style="margin-bottom:12px;"><label class="field-label" style="margin-bottom:4px;">Indicators</label>' +
        '<p style="margin:0;font-size:13px;color:var(--ink-muted);">What do you want to know about this group? Add as many as you need.</p></div>' +
      '<div style="display:flex;flex-direction:column;gap:12px;margin-bottom:14px;">' + indicatorRows + '</div>' +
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

  var tabs = ['overview', 'findings'].map(function (t) {
    var active = state.resultsTab === t;
    return '<button class="results-tab" data-tab="' + t + '" style="padding:10px 18px;font-size:14px;font-weight:600;border:none;border-radius:6px 6px 0 0;cursor:pointer;background:' +
      (active ? 'var(--accent)' : 'transparent') + ';color:' + (active ? '#fff' : 'var(--ink-muted)') + ';">' +
      (t === 'overview' ? 'Overview' : 'Findings') + '</button>';
  }).join('');

  var stats = ov.stats;

  var body = state.resultsTab === 'overview' ? renderOverviewTab(ov) : renderFindingsTab();

  return (
    '<div class="page">' +
      '<div style="display:flex;align-items:flex-start;justify-content:space-between;margin-bottom:6px;">' +
        '<h1 style="font-size:32px;font-weight:700;margin:0;">' + esc(ov.group) + '</h1>' +
        '<button id="btn-export" class="secondary-btn" style="display:flex;align-items:center;gap:8px;">' + icon('download') + ' Export results</button>' +
      '</div>' +
      '<p style="font-size:14px;color:var(--ink-muted);margin:0 0 24px;">' +
        stats.documents_ok + ' reports reviewed &middot; ' + stats.datapoints_total + ' findings extracted' +
      '</p>' +
      '<div style="display:flex;gap:4px;border-bottom:1px solid var(--border);margin-bottom:28px;">' + tabs + '</div>' +
      body +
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

function renderFindingsTab() {
  function chipRow(idPrefix, options, current, extra) {
    return '<div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:8px;">' + options.map(function (o) {
      var active = current === o.value;
      return '<button class="chip ' + idPrefix + (active ? ' active' : '') + '" data-value="' + esc(o.value) + '" style="' + (extra || '') + '">' + esc(o.label) + '</button>';
    }).join('') + '</div>';
  }

  var uniqueIndicators = [];
  state.findings.forEach(function (f) { if (uniqueIndicators.indexOf(f.indicator) === -1) uniqueIndicators.push(f.indicator); });
  var indicatorOptions = [{ value: 'all', label: 'All indicators' }].concat(
    uniqueIndicators.map(function (n) { return { value: n, label: n }; })
  );

  var statusOptions = [
    { value: 'all', label: 'All (' + state.findings.length + ')' },
    { value: 'supported', label: 'Supported (' + state.findings.filter(function (f) { return f.verification_status === 'supported'; }).length + ')' },
    { value: 'overstated', label: 'Overstated (' + state.findings.filter(function (f) { return f.verification_status === 'overstated'; }).length + ')' },
    { value: 'unsupported', label: 'Unsupported (' + state.findings.filter(function (f) { return f.verification_status === 'unsupported'; }).length + ')' }
  ];
  var reviewOptions = [
    { value: 'all', label: 'All' }, { value: 'unreviewed', label: 'Unreviewed' },
    { value: 'confirmed', label: 'Confirmed' }, { value: 'dismissed', label: 'Dismissed' }
  ];

  var rows = state.findings.map(function (f) {
    var sc = STATUS_COLORS[f.verification_status] || STATUS_COLORS.supported;
    var rc = REVIEW_COLORS[f.review_status] || REVIEW_COLORS.unreviewed;
    return '<tr class="finding-row" data-id="' + f.id + '">' +
      '<td style="width:18px;"><span class="review-dot" style="background:' + rc.fg + ';"></span></td>' +
      '<td style="width:150px;font-size:13px;color:var(--ink-muted);">' + esc(f.indicator) + '</td>' +
      '<td><p class="finding-assessment">' + esc(f.assessment) + '</p><p class="finding-quote">&ldquo;' + esc(f.evidence_quote.slice(0, 110)) + (f.evidence_quote.length > 110 ? '…' : '') + '&rdquo;</p></td>' +
      '<td style="width:110px;"><span class="status-pill" style="background:' + sc.bg + ';color:' + sc.fg + ';">' + f.verification_status.charAt(0).toUpperCase() + f.verification_status.slice(1) + '</span></td>' +
      '<td style="width:190px;font-size:13px;color:var(--accent);text-decoration:underline;">' + esc(f.filename) + '</td>' +
    '</tr>';
  }).join('');

  return (
    chipRow('status-chip', statusOptions, state.statusFilter) +
    chipRow('indicator-chip', indicatorOptions, state.indicatorFilter) +
    chipRow('review-chip', reviewOptions, state.reviewFilter) +
    '<p style="font-size:12px;font-style:italic;color:var(--ink-faint);margin:0 0 22px;">Showing ' + state.findings.length + ' finding' + (state.findings.length === 1 ? '' : 's') + '.</p>' +
    '<div style="margin-bottom:20px;">' +
      '<label class="field-label" style="display:inline-block;margin-right:8px;">Add your own reports</label>' +
      '<input type="file" id="upload-input" multiple accept=".pdf,.txt,.md" style="font-size:13px;">' +
      (state.uploadBusy ? '<span style="font-size:13px;color:var(--ink-muted);margin-left:8px;">Processing…</span>' : '') +
    '</div>' +
    '<table class="findings"><thead><tr><th></th><th>Indicator</th><th>Finding</th><th>Verification</th><th>Source</th></tr></thead>' +
    '<tbody>' + (rows || '<tr><td colspan="5" style="padding:20px;color:var(--ink-faint);">No findings match these filters.</td></tr>') + '</tbody></table>'
  );
}

/* ---------- report view ---------- */

function filteredFindingIds() {
  return state.findings.map(function (f) { return f.id; });
}

function findingById(id) {
  for (var i = 0; i < state.findings.length; i++) if (state.findings[i].id === id) return state.findings[i];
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
    return '<p>' + esc(p.slice(0, i)) + '<mark>' + esc(f.evidence_quote) + '</mark>' + esc(p.slice(i + f.evidence_quote.length)) + '</p>';
  }).join('');

  var sc = STATUS_COLORS[f.verification_status] || STATUS_COLORS.supported;
  var rc = REVIEW_COLORS[f.review_status] || REVIEW_COLORS.unreviewed;
  var confirmActive = f.review_status === 'confirmed';
  var dismissActive = f.review_status === 'dismissed';
  var nextLabel = hasNext ? 'next' : 'finish';

  return (
    '<div class="page">' +
      '<div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:24px;">' +
        '<button id="btn-back-results" class="ghost-btn" style="padding:0;">' + icon('back') + ' Back to results</button>' +
        '<div class="pager">' +
          '<button id="btn-prev" class="icon-btn" style="opacity:' + (hasPrev ? '1' : '0.4') + ';cursor:' + (hasPrev ? 'pointer' : 'default') + ';">' + icon('back') + '</button>' +
          '<span style="font-size:13px;color:var(--ink-muted);padding:0 4px;">Finding ' + (pos + 1) + ' of ' + ids.length + '</span>' +
          '<button id="btn-next" class="icon-btn" style="cursor:pointer;">' + icon('forward') + '</button>' +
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
          '<div style="display:flex;align-items:center;gap:6px;font-size:13px;color:var(--supported-fg);margin-bottom:12px;">' + icon('check') + ' Quote ' + esc(f.grounding_status) + ' in source</div>' +
          '<span class="status-pill" style="background:' + sc.bg + ';color:' + sc.fg + ';margin-bottom:12px;">' + f.verification_status.charAt(0).toUpperCase() + f.verification_status.slice(1) + '</span>' +
          (f.verification_note ? '<p style="font-size:13px;line-height:1.5;color:var(--ink-muted);margin:0 0 16px;padding-top:12px;border-top:1px solid var(--border-soft);">' + esc(f.verification_note) + '</p>' : '') +
          '<div style="padding-top:16px;border-top:1px solid var(--border-soft);">' +
            '<p style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:0.05em;color:var(--ink-faint);margin:0 0 10px;">Your review</p>' +
            '<textarea id="review-note" rows="3" placeholder="Add a note for your own review (optional)" style="margin-bottom:12px;font-size:13px;background:#FDFBF6;">' + esc(f.review_note) + '</textarea>' +
            '<div style="display:flex;gap:8px;">' +
              '<button id="btn-confirm" style="flex:1;display:flex;align-items:center;justify-content:center;gap:6px;padding:9px 10px;font-size:13px;font-weight:600;border-radius:4px;cursor:pointer;border:1px solid ' + (confirmActive ? REVIEW_COLORS.confirmed.fg : '#D9CFBC') + ';background:' + (confirmActive ? REVIEW_COLORS.confirmed.bg : '#fff') + ';color:' + (confirmActive ? REVIEW_COLORS.confirmed.fg : 'var(--ink-muted)') + ';">' + icon('check') + ' Confirm &amp; ' + nextLabel + '</button>' +
              '<button id="btn-dismiss" style="flex:1;display:flex;align-items:center;justify-content:center;gap:6px;padding:9px 10px;font-size:13px;font-weight:600;border-radius:4px;cursor:pointer;border:1px solid ' + (dismissActive ? REVIEW_COLORS.dismissed.fg : '#D9CFBC') + ';background:' + (dismissActive ? REVIEW_COLORS.dismissed.bg : '#fff') + ';color:' + (dismissActive ? REVIEW_COLORS.dismissed.fg : 'var(--ink-muted)') + ';">' + icon('x') + ' Dismiss &amp; ' + nextLabel + '</button>' +
            '</div>' +
          '</div>' +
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
    try { localStorage.setItem(LAST_PROJECT_KEY, res.project); } catch (e) { /* private mode etc. */ }
    pollJob(res.job_id, function () {
      state.jobActive = false;
      loadOverview().then(function () {
        state.view = 'results';
        state.resultsTab = 'overview';
        render();
        scrollToTop();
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
      if (job.status === 'done') {
        clearInterval(handle);
        onDone();
      } else if (job.status === 'error') {
        clearInterval(handle);
        state.jobActive = false;
        state.submitError = job.error || 'The search failed.';
        render();
      } else {
        render();
      }
    }).catch(function () { /* transient poll failure -- try again next tick */ });
  }, 1200);
}

function loadOverview() {
  return apiGet('/api/projects/' + state.projectSlug + '/overview').then(function (ov) {
    state.overview = ov;
  });
}

function loadFindings() {
  var params = new URLSearchParams();
  if (state.statusFilter !== 'all') params.set('verification', state.statusFilter);
  if (state.indicatorFilter !== 'all') params.set('indicator', state.indicatorFilter);
  if (state.reviewFilter !== 'all') params.set('review', state.reviewFilter);
  return apiGet('/api/projects/' + state.projectSlug + '/findings?' + params.toString()).then(function (res) {
    state.findings = res.findings;
  });
}

function openFinding(id) {
  var f = findingById(id);
  if (!f) return;
  state.activeFindingId = id;
  state.activeDocument = null;
  state.reportError = null;
  state.view = 'report';
  render();
  scrollToTop();
  apiGet('/api/projects/' + state.projectSlug + '/documents/' + f.document_id).then(function (doc) {
    state.activeDocument = doc;
    render();
  }).catch(function (err) {
    state.reportError = err.message || 'Could not load this report.';
    render();
  });
}

function goToOffset(delta) {
  var ids = filteredFindingIds();
  var pos = ids.indexOf(state.activeFindingId);
  var next = pos + delta;
  if (next < 0 || next >= ids.length) {
    state.view = 'results';
    render();
    scrollToTop();
    return;
  }
  openFinding(ids[next]);
}

function setReview(status) {
  var f = findingById(state.activeFindingId);
  if (!f) return;
  var note = document.getElementById('review-note');
  var noteValue = note ? note.value : f.review_note;
  apiPost('/api/projects/' + state.projectSlug + '/findings/' + f.id + '/review', { status: status, note: noteValue })
    .then(function () {
      f.review_status = status;
      f.review_note = noteValue;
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
      Promise.all([loadOverview(), loadFindings()]).then(render);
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

  var newSearchBtn = q('#btn-new-search');
  if (newSearchBtn) newSearchBtn.onclick = function () {
    state.view = 'search';
    render();
    scrollToTop();
  };

  if (state.view === 'search') {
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
  }

  if (state.view === 'results') {
    qa('.results-tab').forEach(function (btn) {
      btn.onclick = function () {
        state.resultsTab = btn.dataset.tab;
        scrollToTop();
        if (btn.dataset.tab === 'findings') { loadFindings().then(render); } else { render(); }
      };
    });
    q('#btn-export').onclick = doExport;

    if (state.resultsTab === 'overview') {
      qa('.open-indicator').forEach(function (card) {
        card.onclick = function () {
          state.resultsTab = 'findings';
          state.indicatorFilter = card.dataset.slug;
          loadFindings().then(render);
          scrollToTop();
        };
      });
      qa('.open-source').forEach(function (row) {
        row.onclick = function () {
          apiGet('/api/projects/' + state.projectSlug + '/findings').then(function (res) {
            var match = res.findings.find(function (f) { return f.filename === row.dataset.filename; });
            state.findings = res.findings;
            if (match) openFinding(match.id);
          });
        };
      });
      var startBtn = q('#btn-start-reviewing');
      if (startBtn) startBtn.onclick = function () {
        state.statusFilter = 'all'; state.indicatorFilter = 'all'; state.reviewFilter = 'all';
        loadFindings().then(function () {
          var unreviewed = state.findings.find(function (f) { return f.review_status === 'unreviewed'; });
          openFinding(unreviewed ? unreviewed.id : (state.findings[0] && state.findings[0].id));
        });
      };
    }

    if (state.resultsTab === 'findings') {
      qa('.status-chip').forEach(function (btn) { btn.onclick = function () { state.statusFilter = btn.dataset.value; loadFindings().then(render); }; });
      qa('.indicator-chip').forEach(function (btn) { btn.onclick = function () { state.indicatorFilter = btn.dataset.value; loadFindings().then(render); }; });
      qa('.review-chip').forEach(function (btn) { btn.onclick = function () { state.reviewFilter = btn.dataset.value; loadFindings().then(render); }; });
      qa('.finding-row').forEach(function (tr) { tr.onclick = function () { openFinding(+tr.dataset.id); }; });
      var uploadInput = q('#upload-input');
      if (uploadInput) uploadInput.onchange = function (e) { uploadFiles(e.target.files); };
    }
  }

  if (state.view === 'report') {
    var backBtn = q('#btn-back-results');
    if (backBtn) backBtn.onclick = function () { state.view = 'results'; render(); scrollToTop(); };
    var prevBtn = q('#btn-prev'), nextBtn = q('#btn-next');
    if (prevBtn) prevBtn.onclick = function () { goToOffset(-1); };
    if (nextBtn) nextBtn.onclick = function () { goToOffset(1); };
    var confirmBtn = q('#btn-confirm'), dismissBtn = q('#btn-dismiss');
    if (confirmBtn) confirmBtn.onclick = function () { setReview('confirmed'); };
    if (dismissBtn) dismissBtn.onclick = function () { setReview('dismissed'); };
  }
}

function addAlias() {
  var text = state.aliasInput.trim();
  if (!text) return;
  state.aliases.push(text);
  state.aliasInput = '';
  render();
}

/* ---------- boot ---------- */

var LAST_PROJECT_KEY = 'triage_last_project';

function boot() {
  var lastSlug = null;
  try { lastSlug = localStorage.getItem(LAST_PROJECT_KEY); } catch (e) { /* private mode etc. */ }

  if (!lastSlug) { render(); return; }

  state.projectSlug = lastSlug;
  loadOverview().then(function () {
    state.view = 'results';
    state.resultsTab = 'overview';
    render();
  }).catch(function () {
    // Stale/missing project (e.g. deleted on disk) -- fall back to a fresh search
    // rather than getting stuck.
    try { localStorage.removeItem(LAST_PROJECT_KEY); } catch (e) { /* no-op */ }
    state.projectSlug = null;
    render();
  });
}

boot();
