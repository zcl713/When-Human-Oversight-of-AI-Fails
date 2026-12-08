/*
 * app.js: the views only the full version (index.html) has. Shared helpers, the slider state and
 * the Summary blocks live in js/shared.js.
 */

/* ---------- calculations ---------- */
const byRank = (a, b) => b.rpn - a.rpn || b.severity - a.severity || a.id.localeCompare(b.id);
const agentOnly = (risks) => risks.filter((r) => r.is_agent);

dash.calc('kpi', {inputs: ['risks'], fn: (risks) => {
  const agent = agentOnly(risks);
  const run = agent.filter((r) => r.result !== 'Not run');
  return [{
    total: risks.length, agent: agent.length, control: risks.length - agent.length,
    high_impact: agent.filter((r) => r.high_impact).length,
    avg_rpn: Math.round(d3.mean(agent, (r) => r.rpn) * 10) / 10,
    run: run.length, failed: run.filter((r) => r.result === 'Fail').length,
  }];
}});
dash.calc('by_area_tier', {inputs: ['risks'], fn: (risks) => {
  const agent = agentOnly(risks);
  return ERROR_TYPES.flatMap((area) => ['Critical', 'High', 'Medium', 'Low'].map((tier) => ({area, tier, n: agent.filter((r) => r.area === area && r.tier === tier).length})));
}});
dash.calc('by_result', {inputs: ['risks'], fn: (risks) => ['Fail', 'Partial', 'Pass', 'Not run'].map((result) => ({result, n: agentOnly(risks).filter((r) => r.result === result).length}))});
dash.calc('by_category', {inputs: ['risks'], fn: (risks) => {
  const agent = agentOnly(risks);
  return [...new Set(agent.map((r) => r.category))].map((category) => {
    const g = agent.filter((r) => r.category === category);
    const run = g.filter((r) => r.result !== 'Not run');
    return {
      category, tests: g.length, run: run.length, fail: run.filter((r) => r.result === 'Fail').length,
      pass_rate: run.length ? run.filter((r) => r.result === 'Pass').length / run.length : null,
      avg_rpn: Math.round(d3.mean(g, (r) => r.rpn) * 10) / 10, max_rpn: d3.max(g, (r) => r.rpn),
    };
  });
}});
dash.calc('top10', {inputs: ['risks'], fn: (risks) => [...agentOnly(risks)].sort(byRank).slice(0, 10).map((r, i) => ({rank: i + 1, ...r}))});

/* ---------- text values ---------- */
dash.draw('thr', (el) => { el.textContent = THRESHOLDS[el.dataset.k]; });
dash.draw('maxrpn', (el) => { el.textContent = MAX_RPN; });
dash.draw('kpi', (el) => {
  const r = rowsOf('kpi'); if (!r) return; done(el);
  const v = r[0][el.dataset.field]; el.textContent = v == null ? '—' : (el.dataset.field === 'avg_rpn' ? num1 : intf)(v);
});
dash.draw('hiRule', (el) => { const m = meta(); if (m) el.textContent = `agent failure types with ${hiLabel(m)}`; });
dash.draw('hiTypes', (el) => {
  const m = meta(), risks = rowsOf('risks'); if (!m || !risks) return;
  el.textContent = m.high_impact_types.map((id) => { const r = risks.find((x) => x.id === id); return `${id} ${r.test} (${r.area}, RPN ${r.rpn})`; }).join('; ');
});
dash.draw('metaVal', (el) => { const m = meta(); if (m) el.textContent = intf(m[el.dataset.k]); });
dash.draw('lopaModes', (el) => { const m = meta(); if (m) el.textContent = Object.entries(m.lopa_modes).map(([k, ids]) => `${k} (${ids.join(', ')})`).join(', '); });

/* ---------- register ---------- */
dash.draw('areaTier', (el) => {
  if (failed('risks')) return showFail(el);
  const rows = rowsOf('by_area_tier'); el.replaceChildren(); if (!rows) return; done(el);
  const W = el.clientWidth, rowH = 34, H = ERROR_TYPES.length * rowH + 28;
  const svg = svgFor(el, W, H, 'Stacked bar chart: agent failure types by error type and risk tier');
  const left = Math.ceil(textWidth(svg, ERROR_TYPES, 12)) + 12;
  const totals = ERROR_TYPES.map((a) => d3.sum(rows.filter((r) => r.area === a), (r) => r.n));
  const x = d3.scaleLinear([0, d3.max(totals) || 1], [left, W - 28]);
  const y = d3.scaleBand(ERROR_TYPES, [0, ERROR_TYPES.length * rowH]).padding(0.3);
  axisStyle(svg.append('g').attr('transform', `translate(0,${ERROR_TYPES.length * rowH})`).call(d3.axisBottom(x).ticks(5).tickSize(-ERROR_TYPES.length * rowH).tickFormat(d3.format('d'))));
  svg.append('g').selectAll('text').data(ERROR_TYPES).join('text').attr('x', left - 10).attr('y', (a) => y(a) + y.bandwidth() / 2).attr('dy', '0.35em').attr('text-anchor', 'end').attr('font-size', 12).text((a) => a);
  const tip = tipFor(el);
  ERROR_TYPES.forEach((a, i) => {
    let acc = 0;
    ['Critical', 'High', 'Medium', 'Low'].forEach((t) => {
      const r = rows.find((d) => d.area === a && d.tier === t); if (!r || !r.n) return;
      svg.append('rect').attr('class', 'grow').attr('x', x(acc)).attr('y', y(a)).attr('width', Math.max(0, x(acc + r.n) - x(acc) - 2)).attr('height', y.bandwidth()).attr('rx', 2).style('fill', TIER_FILL[t]).style('stroke', t === 'Low' ? 'var(--tier-low-line)' : 'none')
        .on('mousemove', (e) => tip.show(e, a, [[TIER_FILL[t], `${t}: ${r.n} failure mode${r.n === 1 ? '' : 's'}`]])).on('mouseleave', () => tip.hide());
      acc += r.n;
    });
    svg.append('text').attr('class', 'muted').attr('x', x(totals[i]) + 6).attr('y', y(a) + y.bandwidth() / 2).attr('dy', '0.35em').attr('font-size', 12).text(totals[i]);
  });
  setSummary(el, ERROR_TYPES.map((a) => `${a}: ${totals[ERROR_TYPES.indexOf(a)]} failure types, ${rows.find((r) => r.area === a && r.tier === 'Critical').n} Critical`).join('; ') + '.');
});

dash.draw('results', (el) => {
  if (failed('risks')) return showFail(el);
  const rows = rowsOf('by_result'); el.replaceChildren(); if (!rows) return; done(el);
  const fill = {Fail: 'var(--cds-chart-status-critical)', Partial: 'var(--color-warn)', Pass: 'var(--color-ok)', 'Not run': 'var(--cds-chart-grid)'};
  const W = el.clientWidth, rowH = 30, H = rows.length * rowH + 6;
  const svg = svgFor(el, W, H, 'Bar chart: agent failure modes by detection result');
  const left = Math.ceil(textWidth(svg, rows.map((r) => r.result), 12)) + 12;
  const x = d3.scaleLinear([0, d3.max(rows, (r) => r.n) || 1], [left, W - 30]);
  const y = d3.scaleBand(rows.map((r) => r.result), [0, rows.length * rowH]).padding(0.3);
  rows.forEach((r) => {
    svg.append('text').attr('x', left - 10).attr('y', y(r.result) + y.bandwidth() / 2).attr('dy', '0.35em').attr('text-anchor', 'end').attr('font-size', 12).text(r.result);
    svg.append('rect').attr('class', 'grow').attr('x', left).attr('y', y(r.result)).attr('width', Math.max(0, x(r.n) - left)).attr('height', y.bandwidth()).attr('rx', 2).style('fill', fill[r.result]);
    svg.append('text').attr('class', 'muted').attr('x', x(r.n) + 6).attr('y', y(r.result) + y.bandwidth() / 2).attr('dy', '0.35em').attr('font-size', 12).text(r.n);
  });
  setSummary(el, 'Detection results (our checks, stress set): ' + rows.map((r) => `${r.result} ${r.n}`).join(', ') + '.');
});

dash.draw('catTable', (el) => {
  const rows = rowsOf('by_category'); el.replaceChildren(); if (!rows) return;
  rows.forEach((r) => {
    const tr = document.createElement('tr');
    const bar = document.createElement('span'); bar.className = 'qa-bar' + (r.avg_rpn >= THRESHOLDS.critical ? ' hot' : ''); bar.style.width = Math.round(r.avg_rpn / MAX_RPN * 60) + 'px';
    const avg = document.createElement('span'); avg.append(num1(r.avg_rpn), bar);
    tr.append(td(r.category), td(intf(r.tests), 'num'), td(intf(r.run), 'num'), td(intf(r.fail), 'num'), td(r.pass_rate == null ? '—' : pct(r.pass_rate), 'num'), td(avg, 'num'), td(intf(r.max_rpn), 'num'));
    el.appendChild(tr);
  });
});

const resultPill = (r) => pill(r.result, 'r-' + r.result.split(' ')[0]);
/** Failure-mode name, with a "Team-added" badge for modes the team added outside the workbook. */
function testCell(r) {
  if (!r.team_added) return td(r.test);
  const b = document.createElement('span'); b.className = 'qa-badge neutral'; b.textContent = 'Team-added'; b.title = r.team_note;
  const c = td(r.test); c.append(b); return c;
}
dash.draw('top10', (el) => {
  const rows = rowsOf('top10'); el.replaceChildren(); if (!rows) return;
  rows.forEach((r) => {
    const tr = document.createElement('tr');
    tr.append(td(intf(r.rank), 'num'), td(r.id, 'id'), testCell(r), td(r.area, 'hide-sm'), td(intf(r.rpn), 'num'), td(pill(r.tier, 't-' + r.tier)), td(resultPill(r)), td(r.mvp ? pill(r.mvp, 'mvp') : '', 'hide-sm'));
    el.appendChild(tr);
  });
});

/* register: search, filter, sort (page-local state) */
const reg = {q: '', area: '', sort: 'rpn', dir: -1};
const TIER_RANK = {Critical: 4, High: 3, Medium: 2, Low: 1};
document.querySelectorAll('#qa-search').forEach((inp) => inp.addEventListener('input', () => { reg.q = inp.value.trim().toLowerCase(); dash.draw('register'); }));
document.querySelectorAll('.qa-chip[data-area]').forEach((b) => b.addEventListener('click', () => {
  reg.area = b.dataset.area;
  document.querySelectorAll('.qa-chip[data-area]').forEach((o) => o.setAttribute('aria-pressed', String(o === b)));
  dash.draw('register');
}));
document.querySelectorAll('.qa-sort').forEach((b) => b.addEventListener('click', () => {
  const k = b.dataset.sort;
  reg.dir = reg.sort === k ? -reg.dir : (['id', 'test', 'area'].includes(k) ? 1 : -1); reg.sort = k;
  document.querySelectorAll('.qa-sort').forEach((o) => { const th = o.parentElement; if (o === b) th.setAttribute('aria-sort', reg.dir > 0 ? 'ascending' : 'descending'); else th.removeAttribute('aria-sort'); });
  dash.draw('register');
}));
dash.draw('register', (el) => {
  const rows = rowsOf('risks'); el.replaceChildren(); if (!rows) return;
  const val = (r) => reg.sort === 'tier' ? TIER_RANK[r.tier] : r[reg.sort];
  rows.filter((r) => (!reg.area || r.area === reg.area) && (!reg.q || [r.id, r.test, r.what, r.category, r.control].join(' ').toLowerCase().includes(reg.q)))
    .sort((a, b) => { const va = val(a), vb = val(b); return (typeof va === 'number' ? va - vb : String(va).localeCompare(String(vb))) * reg.dir || b.rpn - a.rpn; })
    .forEach((r) => {
      const tr = document.createElement('tr');
      tr.append(td(r.id, 'id'), testCell(r), td(r.area, 'hide-sm'), td(String(r.severity), 'num hide-sm'), td(String(r.likelihood), 'num hide-sm'), td(String(r.detectability), 'num hide-sm'),
        td(intf(r.rpn), 'num'), td(pill(r.tier, 't-' + r.tier)), td(resultPill(r)), td(r.what, 'wrap hide-sm'), td(r.evidence, 'wrap hide-sm'));
      el.appendChild(tr);
    });
});

/* ---------- strategy comparison ---------- */
/* Share of high-impact errors caught at team capacity, per strategy, against the ceiling (the most
   any budget catches at this reviewer catch rate). Counts come from sim_meta.json; percentages are
   count / injected. */
dash.draw('splitTable', (el) => {
  const c = current(), m = meta(); el.replaceChildren(); if (!c) return;
  const row = (name, g, b) => {
    const tr = document.createElement('tr');
    const n = (t) => { const x = td(intf(t[0]), 'num'); x.title = rangeText(t); return x; };
    tr.append(td(name), td(g), n(b.injected), n(b.caught), n(b.never_selected), n(b.reviewed_not_caught), n(b.missed));
    el.appendChild(tr);
  };
  const strategies = [['Random sampling', c.random], ['Risk-based', c.risk]];
  strategies.forEach(([name, cell]) => { row(name, 'High-impact', cell.hi); row(name, 'All errors', cell.all); });
  const head = document.createElement('tr'); const h = td(`By failure mode (Lopa's three), real error counts, not oversampled`, 'mode-head'); h.colSpan = 7; head.append(h); el.appendChild(head);
  Object.entries(m.lopa_modes).forEach(([mode, ids]) => strategies.forEach(([name, cell]) => row(name, `${mode} (${ids.join(', ')})`, cell.by_mode[mode])));
});

/* ---------- method ---------- */
dash.draw('assumptions', (el) => {
  const m = meta(); el.replaceChildren(); if (!m) return;
  const fmt = (v) => (typeof v === 'object' ? Object.entries(v).map(([k, x]) => `${k}: ${x}`).join(', ') : String(v));
  const OLD = /^(FATIGUE|LOAD|PLAUSIBLE|SNOWBALL|ROOT_CAUSE|INVESTIGATION|QUALITY|DRIFT|ALERT|CANARY|CORRECTION|MIN_CANARIES|MIN_PER_REVIEW|GUARDRAIL|TEAM_CAPACITY|MIN_INJECTED|INJECTION_WEIGHT)/;
  m.assumptions.filter((a) => !OLD.test(a.name)).forEach((a) => {
    const tr = document.createElement('tr');
    tr.append(td(a.name, 'id'), td(fmt(a.value), 'num wrap-sm'), td(a.unit), td(a.comment.replace(/^ASSUMPTION[^:]*:\s*/, ''), 'wrap'));
    el.appendChild(tr);
  });
});

/* ---------- tabs ---------- */
const TAB_ALIASES = {strategy: 'strategies'};
function openTab(name, link) {
  name = TAB_ALIASES[name] || name;
  let found = false;
  document.querySelectorAll('[data-panel]').forEach((p) => { const on = p.dataset.panel === name; p.hidden = !on; if (on) found = true; });
  if (!found) return;
  document.querySelectorAll('.qa-tab').forEach((t) => t.setAttribute('aria-selected', String(t.dataset.tab === name)));
  if (link) dash.setLink(name); else dash.refresh();
}
document.querySelectorAll('.qa-tab').forEach((t) => t.addEventListener('click', () => openTab(t.dataset.tab, true)));
document.querySelectorAll('[data-goto]').forEach((b) => b.addEventListener('click', () => openTab(b.dataset.goto, true)));
const startTab = location.hash.slice(1);
if (startTab) openTab(startTab, false);
window.addEventListener('hashchange', () => openTab(location.hash.slice(1), false));
