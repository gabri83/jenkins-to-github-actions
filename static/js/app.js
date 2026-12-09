'use strict';

// ── State ──────────────────────────────────────────────────────────────────
let currentResult = null;

// ── DOM refs ───────────────────────────────────────────────────────────────
const sourceInput     = document.getElementById('source-input');
const btnConvert      = document.getElementById('btn-convert');
const btnClear        = document.getElementById('btn-clear');
const resultsEl       = document.getElementById('results');
const loadingEl       = document.getElementById('loading');
const errorBanner     = document.getElementById('error-banner');

// Tabs
const tabs       = document.querySelectorAll('.tab');
const tabPanels  = document.querySelectorAll('.tab-panel');

// YAML tab
const yamlOutput      = document.getElementById('yaml-output');
const actionlintBadge = document.getElementById('actionlint-badge');
const btnCopyYaml     = document.getElementById('btn-copy-yaml');
const btnDownloadYaml = document.getElementById('btn-download-yaml');

// Side-by-side tab
const sbsLeft     = document.getElementById('sbs-left');
const sbsRight    = document.getElementById('sbs-right');
const sbsLeftTitle = document.getElementById('sbs-left-title');
const btnCopySbs  = document.getElementById('btn-copy-sbs');

// Plugin cards
const pluginCards = document.getElementById('plugin-cards');
const noPlugins   = document.getElementById('no-plugins');

// Secrets
const secretsChecklist = document.getElementById('secrets-checklist');
const noSecrets        = document.getElementById('no-secrets');

// Readiness
const ringFill     = document.getElementById('ring-fill');
const scoreLabel   = document.getElementById('score-label');
const readinessDesc = document.getElementById('readiness-desc');
const readinessTable = document.getElementById('readiness-table').querySelector('tbody');

// PR
const prRepo         = document.getElementById('pr-repo');
const prBranch       = document.getElementById('pr-branch');
const prWorkflowName = document.getElementById('pr-workflow-name');
const btnOpenPr      = document.getElementById('btn-open-pr');
const prResult       = document.getElementById('pr-result');


// ── Tabs ───────────────────────────────────────────────────────────────────
tabs.forEach(tab => {
  tab.addEventListener('click', () => {
    tabs.forEach(t => t.classList.remove('active'));
    tabPanels.forEach(p => p.classList.add('hidden'));
    tab.classList.add('active');
    const target = document.getElementById('tab-' + tab.dataset.tab);
    if (target) target.classList.remove('hidden');
  });
});


// ── Samples ────────────────────────────────────────────────────────────────
document.querySelectorAll('.btn-sample').forEach(btn => {
  btn.addEventListener('click', async () => {
    const name = btn.dataset.sample;
    try {
      const res = await fetch('/api/samples');
      const samples = await res.json();
      if (samples[name]) {
        sourceInput.value = samples[name];
      }
    } catch (e) {
      showError('Could not load sample: ' + e.message);
    }
  });
});


// ── Clear ──────────────────────────────────────────────────────────────────
btnClear.addEventListener('click', () => {
  sourceInput.value = '';
  resultsEl.classList.add('hidden');
  errorBanner.classList.add('hidden');
  currentResult = null;
});


// ── Convert ────────────────────────────────────────────────────────────────
btnConvert.addEventListener('click', doConvert);
sourceInput.addEventListener('keydown', e => {
  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') doConvert();
});

async function doConvert() {
  const source = sourceInput.value.trim();
  if (!source) { showError('Please paste a Jenkinsfile or config.xml first.'); return; }

  hideError();
  resultsEl.classList.add('hidden');
  loadingEl.classList.remove('hidden');
  btnConvert.disabled = true;

  try {
    const res = await fetch('/api/convert', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ source, filename: '' }),
    });
    const data = await res.json();
    if (!res.ok || data.error) throw new Error(data.error || 'Conversion failed');

    currentResult = data;
    renderResults(data);
    resultsEl.classList.remove('hidden');

    // Switch to side-by-side tab
    tabs.forEach(t => t.classList.remove('active'));
    tabPanels.forEach(p => p.classList.add('hidden'));
    document.querySelector('[data-tab="side-by-side"]').classList.add('active');
    document.getElementById('tab-side-by-side').classList.remove('hidden');

  } catch (err) {
    showError('Error: ' + err.message);
  } finally {
    loadingEl.classList.add('hidden');
    btnConvert.disabled = false;
  }
}


// ── Render ─────────────────────────────────────────────────────────────────
function renderResults(data) {
  renderYaml(data);
  renderSideBySide(data);
  renderPlugins(data.plugins);
  renderSecrets(data.secrets, data.secrets_checklist);
  renderReadiness(data);
}


// ── YAML tab ───────────────────────────────────────────────────────────────
function renderYaml(data) {
  yamlOutput.textContent = data.yaml_text;

  if (data.actionlint_ok) {
    actionlintBadge.textContent = '✓ actionlint passed';
    actionlintBadge.className = 'actionlint-badge ok';
    if (data.actionlint_output && data.actionlint_output !== '(actionlint not found — skipped)') {
      actionlintBadge.setAttribute('data-tooltip', data.actionlint_output || '');
    }
  } else {
    actionlintBadge.textContent = '⚠ actionlint warnings';
    actionlintBadge.className = 'actionlint-badge err';
    actionlintBadge.setAttribute('data-tooltip', data.actionlint_output || '');
  }

  // Download link
  const blob = new Blob([data.yaml_text], { type: 'text/yaml' });
  btnDownloadYaml.href = URL.createObjectURL(blob);
}

btnCopyYaml.addEventListener('click', () => copyText(currentResult?.yaml_text, btnCopyYaml));
btnCopySbs.addEventListener('click', () => copyText(currentResult?.yaml_text, btnCopySbs));


// ── Side-by-side ───────────────────────────────────────────────────────────
function renderSideBySide(data) {
  // Left: original input
  sbsLeft.textContent = data.raw_input;
  sbsLeftTitle.textContent = data.input_type === 'xml' ? 'config.xml' : 'Jenkinsfile';

  // Right: YAML with per-step confidence highlighting
  // Build HTML from steps — wrap each step name occurrence
  let yamlHtml = escapeHtml(data.yaml_text);

  data.steps.forEach((step, idx) => {
    if (!step.name || step.name.startsWith('#')) return;
    const safeName = escapeHtml(step.name).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const tooltip  = step.comment
      ? `${step.confidence.toUpperCase()}: ${step.comment}`
      : `Confidence: ${step.confidence.toUpperCase()}`;
    // Wrap lines containing this step name
    yamlHtml = yamlHtml.replace(
      new RegExp(`(- name: ${safeName}[^\\n]*)`, 'g'),
      `<span class="step-line ${step.confidence}" data-step="${idx}" data-tooltip="${escapeAttr(tooltip)}">$1</span>`
    );
  });

  sbsRight.innerHTML = yamlHtml;

  // Click sync: highlight matching lines on both sides
  sbsRight.querySelectorAll('.step-line').forEach(span => {
    span.addEventListener('click', () => {
      sbsRight.querySelectorAll('.step-line').forEach(s => s.classList.remove('active'));
      span.classList.add('active');
      // Try to highlight corresponding original text
      const idx  = parseInt(span.dataset.step, 10);
      const step = data.steps[idx];
      if (step?.original) highlightOriginal(step.original);
    });
  });
}

function highlightOriginal(text) {
  // Clear previous highlights
  const existing = sbsLeft.querySelectorAll('.step-line');
  existing.forEach(e => e.classList.remove('active'));

  const content = sbsLeft.textContent;
  const start   = content.indexOf(text.slice(0, 40));
  if (start < 0) return;

  // Scroll left side to position (approximate line)
  const lines = content.slice(0, start).split('\n').length;
  const lineHeight = 19.2; // px
  sbsLeft.scrollTop = Math.max(0, (lines - 3) * lineHeight);
}


// ── Plugins ────────────────────────────────────────────────────────────────
function renderPlugins(plugins) {
  pluginCards.innerHTML = '';
  if (!plugins || plugins.length === 0) {
    noPlugins.classList.remove('hidden');
    return;
  }
  noPlugins.classList.add('hidden');

  plugins.forEach(p => {
    const card = document.createElement('div');
    card.className = 'plugin-card';

    const flagClass = `flag-${p.flag}`;
    const flagLabel = { matched: '✓ Mapped', partial: '~ Partial', no_match: '✗ No match' }[p.flag] || p.flag;

    card.innerHTML = `
      <div class="plugin-card-header">
        <span class="plugin-id">${escapeHtml(p.plugin_id)}</span>
        <span class="flag-badge ${flagClass}">${flagLabel}</span>
      </div>
      <div class="plugin-desc">${escapeHtml(p.description)}</div>
      ${p.action ? `<div class="plugin-action">→ ${escapeHtml(p.action)}</div>` : ''}
      ${p.suggestion ? `<div class="plugin-suggestion">${escapeHtml(p.suggestion)}</div>` : ''}
    `;
    pluginCards.appendChild(card);
  });
}


// ── Secrets ────────────────────────────────────────────────────────────────
function renderSecrets(secrets, checklistMd) {
  secretsChecklist.innerHTML = '';
  if (!secrets || secrets.length === 0) {
    noSecrets.classList.remove('hidden');
    return;
  }
  noSecrets.classList.add('hidden');

  const header = document.createElement('h3');
  header.textContent = 'Secrets to create in GitHub (Settings → Secrets and variables → Actions)';
  secretsChecklist.appendChild(header);

  secrets.forEach(s => {
    const row = document.createElement('div');
    row.className = 'secret-row';
    row.innerHTML = `
      <span class="secret-name">${escapeHtml(s.secret_name)}</span>
      <span class="secret-type-badge">${escapeHtml(s.secret_type)}</span>
      <div class="secret-meta">
        Original: <code>${escapeHtml(s.original)}</code> · via <em>${escapeHtml(s.location)}</em>
        ${s.description ? `<br>${escapeHtml(s.description)}` : ''}
      </div>
    `;
    secretsChecklist.appendChild(row);
  });
}


// ── Readiness ──────────────────────────────────────────────────────────────
function renderReadiness(data) {
  const score = data.readiness_score;
  scoreLabel.textContent = score;

  // Ring
  ringFill.setAttribute('stroke-dasharray', `${score}, 100`);
  ringFill.style.stroke = score >= 75 ? 'var(--green)' : score >= 40 ? 'var(--amber)' : 'var(--red)';

  // Description
  if (score >= 75) readinessDesc.textContent = `Score ${score}/100 — this pipeline converts cleanly. Review amber items before merging.`;
  else if (score >= 40) readinessDesc.textContent = `Score ${score}/100 — several steps need manual attention. See the items below.`;
  else readinessDesc.textContent = `Score ${score}/100 — significant manual work required. Focus on the red items first.`;

  // Table
  readinessTable.innerHTML = '';
  data.readiness_items.forEach(item => {
    const tr = document.createElement('tr');
    const statusClass = `status-${item.status}`;
    const statusLabel = { green: 'Converted', amber: 'Needs review', red: 'Manual work' }[item.status] || item.status;
    tr.innerHTML = `
      <td>${escapeHtml(item.label)}</td>
      <td><span class="status-dot ${statusClass}">${statusLabel}</span></td>
      <td>${escapeHtml(item.reason)}</td>
    `;
    readinessTable.appendChild(tr);
  });
}


// ── PR ─────────────────────────────────────────────────────────────────────
btnOpenPr.addEventListener('click', async () => {
  if (!currentResult) return;
  const repo         = prRepo.value.trim();
  const branch       = prBranch.value.trim();
  const workflowName = prWorkflowName.value.trim() || 'converted-workflow';

  if (!repo || !branch) {
    showPrResult('error', 'Please fill in repo and branch name.');
    return;
  }

  btnOpenPr.disabled = true;
  btnOpenPr.textContent = 'Opening…';

  // Build readiness report markdown
  const reportLines = ['| Item | Status | Reason |', '|------|--------|--------|'];
  currentResult.readiness_items.forEach(i => {
    reportLines.push(`| ${i.label} | ${i.status.toUpperCase()} | ${i.reason} |`);
  });
  const readinessReport = `**Score: ${currentResult.readiness_score}/100**\n\n${reportLines.join('\n')}`;

  try {
    const res = await fetch('/api/open_pr', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        repo,
        branch,
        yaml_text:         currentResult.yaml_text,
        workflow_name:     workflowName,
        readiness_report:  readinessReport,
        secrets_checklist: currentResult.secrets_checklist,
      }),
    });
    const data = await res.json();
    if (!res.ok || data.error) throw new Error(data.error);
    showPrResult('ok', `✓ PR opened: <a href="${escapeHtml(data.pr_url)}" target="_blank" rel="noopener">#${data.pr_number} on ${repo}</a>`);
  } catch (err) {
    showPrResult('error', 'Failed: ' + err.message);
  } finally {
    btnOpenPr.disabled = false;
    btnOpenPr.textContent = 'Open Pull Request';
  }
});

function showPrResult(type, html) {
  prResult.innerHTML = html;
  prResult.className = 'pr-result ' + (type === 'ok' ? 'ok' : 'err');
  prResult.classList.remove('hidden');
}


// ── Utilities ──────────────────────────────────────────────────────────────
function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function escapeAttr(str) {
  if (!str) return '';
  return String(str).replace(/"/g, '&quot;').replace(/\n/g, ' ');
}

function copyText(text, btn) {
  if (!text) return;
  navigator.clipboard.writeText(text).then(() => {
    const orig = btn.textContent;
    btn.textContent = '✓ Copied';
    setTimeout(() => { btn.textContent = orig; }, 1500);
  });
}

function showError(msg) {
  errorBanner.textContent = msg;
  errorBanner.classList.remove('hidden');
}

function hideError() {
  errorBanner.classList.add('hidden');
}
