/* app.js: draws every block of index.html from data/*.json (made by tools/build_dashboard_data.py).
   Nothing here hard-codes a result. The one assumption is the experiment's: a reviewer catches
   every error in the reviewed set. */
const pct = d3.format('.0%'), pct1 = d3.format('.1%'), intf = d3.format(','), n1 = d3.format(',.1f');
const share = (c, d) => (d ? pct(c / d) : '—');
const cnt = (v) => (Number.isInteger(v) ? intf(v) : n1(v));  /* a mean over draws: whole numbers without ".0" */
const REPORT = 'test';
const state = {k: null, group: 'all'};  /* k is set from meta.default_k when the data loads */
const rows = (id) => { const d = dash.data(id); return d.status === 'ok' ? d.data : null; };
const failed = (id) => dash.data(id).status === 'error';
const GROUPS = {all: 'All errors', hi: 'High-impact errors'};
/* Labels for the strategy table's groups; thresholds and memberships come from meta.json. */
function groupLabel(g) {
  const m = rows('meta') || {}, [kind, val] = g.includes(':') ? [g.slice(0, g.indexOf(':')), g.slice(g.indexOf(':') + 1)] : [g, ''];
  if (g === 'all') return 'All errors';
  if (g === 'hi') return `High-impact (RPN ≥ ${m.high_impact_rpn})`;
  if (kind === 'type') return val;
  if (kind === 'hi') return 'High-impact, ' + val.toLowerCase();
  if (kind === 'family') return `Family ${val}: ${(m.families || {})[val] || ''}`;
  if (kind === 'priority') return `Client priority: ${val} (${((m.priority || {})[val] || []).join(', ')})`;
  return g;
}

function fail(el) { el.innerHTML = '<div class="qa-fail">Failed to load</div>'; }
function setSummary(el, t) { const s = el.closest('.qa-card')?.querySelector('.qa-chart-summary'); if (s) s.textContent = t; }
function svgFor(el, W, H, label) { el.replaceChildren(); return d3.select(el).append('svg').attr('width', '100%').attr('viewBox', `0 0 ${W} ${H}`).attr('role', 'img').attr('aria-label', label); }
function cell(tr, v, cls) { const c = document.createElement('td'); if (cls) c.className = cls; c.textContent = v; tr.appendChild(c); return c; }
function fillRows(el, list, cols) { el.replaceChildren(); list.forEach((r) => { const tr = document.createElement('tr'); cols.forEach(([f, cls]) => cell(tr, f(r), cls)); el.appendChild(tr); }); }
const colorRisk = 'var(--series-1)', colorRand = 'var(--cds-chart-muted)';
const kIdx = (c, k) => c.ks.indexOf(k);
const rng = (t, u = '') => `${n1(t[1])}–${n1(t[2])}${u}`;

function barChart(el, items, {label, W = 600, max, r = 70}) {
  const rh = 24, m = {l: 190, r, t: 6}, H = m.t + items.length * rh + 8;
  const svg = svgFor(el, W, H, label);
  const x = d3.scaleLinear([0, max || 1], [m.l, W - m.r]);
  items.forEach((d, i) => {
    const yy = m.t + i * rh;
    svg.append('text').attr('x', m.l - 8).attr('y', yy + 15).attr('text-anchor', 'end').attr('font-size', 12).attr('fill', 'currentColor').text(d.label);
    svg.append('rect').attr('x', m.l).attr('y', yy + 3).attr('width', Math.max(1, x(d.value) - m.l)).attr('height', rh - 8).attr('fill', d.color || colorRisk);
    svg.append('text').attr('x', x(d.value) + 6).attr('y', yy + 15).attr('font-size', 12).attr('fill', 'currentColor').text(d.text);
  });
}

/* ---------- summary ---------- */
function capOf(split = REPORT) { return rows('capture')?.[split]; }
function stats(c, g, k) { const i = kIdx(c, k); return {risk: c.risk[g][i], rand: c.random[g][i], inj: c.injected[g], i}; }

/* ---------- the K selector and values for the explanatory text (all from meta.json) ---------- */
const kText = (ks) => ks.map((k) => k + '%').join(' or ');
/* The default K is set as soon as meta.json loads, before anything is drawn (any tab can open first). */
dash.calc('defaultK', {inputs: ['meta'], fn: (m) => { if (state.k == null) state.k = m.default_k; return m.default_k; }});
dash.draw('kopts', (el) => {
  const m = rows('meta'); if (!m) return;
  if (!el.options.length) m.capacities.forEach((k) => el.add(new Option(k + '%', k)));
  el.value = state.k;
});
const FMT = {int: intf, pct, pct1, list: (v) => v.join(', '), raw: (v) => String(v)};
const pick = (o, path) => path.split('.').reduce((a, k) => (a == null ? a : a[k]), o);
dash.draw('val', (el) => {
  const m = rows('meta'); if (!m) return;
  const v = pick(m, el.dataset.v);
  el.textContent = v == null ? '—' : FMT[el.dataset.f || 'raw'](v);
});
dash.draw('kList', (el) => { const m = rows('meta'); if (m) el.textContent = kText(m.capacities); });
dash.draw('tiers', (el) => {
  const m = rows('meta'); if (!m) return; const t = Object.entries(m.pipeline.catalogue.tiers);
  el.textContent = t.map(([n, v]) => `${n} ≥ ${v}`).join(', ') + `, Low below ${t[t.length - 1][1]}`;
});
dash.draw('families', (el) => { const m = rows('meta'); if (m) el.textContent = Object.entries(m.families).map(([k, v]) => `${k} ${v.toLowerCase()}`).join(', '); });
dash.draw('priority', (el) => {
  const m = rows('meta'); if (!m) return;
  const t = Object.entries(m.priority).map(([k, v]) => `${k.toLowerCase()} (${v.join(', ')})`).join(', ');
  el.textContent = t.charAt(0).toUpperCase() + t.slice(1);
});
dash.draw('splitShares', (el) => { const m = rows('meta'); if (m) el.textContent = m.pipeline.world.split_household_shares.map((v) => Math.round(v * 100)).join('/'); });
dash.draw('sensScales', (el) => {
  const m = rows('meta'); if (!m) return;
  el.textContent = Object.entries(m.pipeline.injection.sensitivity_rate_scales).map(([p, v]) => `${v} (${p})`).join(' and ');
});
dash.draw('t1', (el) => {
  const m = rows('meta'), r = rows('register'); if (!m || !r) return;
  el.textContent = m.pipeline.catalogue.team_added.map((id) => { const x = r.find((y) => y.id === id);
    return x ? `${id} "${x.test}" (the right question answered with the calculation tool for another time window; S${x.severity} L${x.likelihood} D${x.detectability}, RPN ${x.rpn}, ${x.high_impact ? 'high-impact' : 'not high-impact'})` : id; }).join('; ');
});
dash.draw('prevList', (el) => { const s = rows('sensitivity'); if (s) el.textContent = s.map((r) => r.prevalence).join(', '); });
dash.draw('prevOthers', (el) => {
  const s = rows('sensitivity'), m = rows('meta'); if (!s || !m) return;
  el.textContent = s.map((r) => r.prevalence).filter((p) => p !== pct(m.pipeline.injection.target_error_share)).join(' and ');
});
dash.draw('nIncidents', (el) => { const s = rows('snowball'); if (s) el.textContent = s.length; });
dash.draw('monitorIncidents', (el) => { const q = rows('quality'); if (q) el.textContent = q.monitor.incident_days; });
dash.draw('zeroModes', (el) => {
  const ch = rows('checks'); if (!ch) return;
  el.textContent = ch.diagnostics.filter((r) => r.role === 'primary' && r.mode_runs === 0).map((r) => r.mode).join(', ') || 'none';
});
dash.draw('effective', (el) => {
  const m = rows('meta'); if (!m || state.k == null) return; const e = m.pipeline.effective, c = e.capacities[state.k];
  if (e.runs_with_effective_error == null || !c) { el.textContent = ''; return; }
  const all = e.runs_with_effective_error === e.runs_with_error;
  el.textContent = `Effective errors: ${e.runs_with_effective_error} of the ${e.runs_with_error} test errors changed something observable in the run (the label's effective flag)` +
    (all ? ', so counting only those gives the same result' : '') + `: risk-based review reaches ${c.errors_caught} at K = ${state.k}% (recall ${pct(c.recall)}, lift ${c.lift.toFixed(1)}× over random's expected ${pct(c.random_recall)}).`;
});
dash.draw('verdict', (el) => {
  const c = capOf(); if (!c) return failed('capture') ? fail(el) : null;
  const a = stats(c, 'all', state.k), h = stats(c, 'hi', state.k);
  el.textContent = `Reviewing ${state.k}% of the ${intf(c.n)} test runs, risk-based review puts ${cnt(a.risk[0])} of the ${a.inj} errors in front of the reviewer (${share(Math.round(a.risk[0]), a.inj)}); random sampling puts ${n1(a.rand[0])} (${share(Math.round(a.rand[0]), a.inj)}). For high-impact errors: ${cnt(h.risk[0])} of ${h.inj} against ${n1(h.rand[0])}. The reviewer is assumed to catch what they see.`;
});
dash.draw('tiles', (el) => {
  const c = capOf(); if (!c) return failed('capture') ? fail(el) : null;
  const a = stats(c, state.group, state.k), g = GROUPS[state.group].toLowerCase();
  const tile = (l, v, s) => `<div class="qa-kpi"><div class="qa-kpi-label">${l}</div><div class="qa-kpi-value">${v}</div><div class="qa-kpi-sub">${s}</div></div>`;
  el.innerHTML = tile('Risk-based', share(Math.round(a.risk[0]), a.inj), `${cnt(a.risk[0])} of ${a.inj} ${g}`) +
    tile('Random sampling', share(Math.round(a.rand[0]), a.inj), `${n1(a.rand[0])} of ${a.inj} (90% range ${rng(a.rand)})`) +
    tile('Lift', a.rand[0] > 0 ? (a.risk[0] / a.rand[0]).toFixed(1) + '×' : '—', `at review capacity ${state.k}%`) +
    tile('Runs reviewed', intf(Math.round(c.n * state.k / 100)), `of ${intf(c.n)} test runs`);
});
/* grouped bars: for each tested review capacity, risk-based vs random (with the random 90% range) */
function capBars(el, get, max, label, yl) {
  const W = 560, H = 300, m = {l: 52, r: 12, t: 16, b: 52}, ks = capOf().ks;
  const svg = svgFor(el, W, H, label);
  const x0 = d3.scaleBand(ks.map(String), [m.l, W - m.r]).padding(0.3), x1 = d3.scaleBand(['risk', 'rand'], [0, x0.bandwidth()]).padding(0.1);
  const y = d3.scaleLinear([0, max], [H - m.b, m.t]);
  svg.append('g').attr('transform', `translate(0,${H - m.b})`).call(d3.axisBottom(x0).tickFormat((k) => `${k}% reviewed`));
  svg.append('g').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(pct));
  svg.append('text').attr('transform', `translate(12,${H / 2}) rotate(-90)`).attr('text-anchor', 'middle').attr('font-size', 11).text(yl);
  ks.forEach((k, i) => {
    const v = get(i);
    [['risk', v.risk, colorRisk], ['rand', v.rand, colorRand]].forEach(([key, t, col]) => {
      const bx = x0(String(k)) + x1(key);
      svg.append('rect').attr('x', bx).attr('width', x1.bandwidth()).attr('y', y(t[0])).attr('height', y(0) - y(t[0])).attr('fill', col);
      if (t[2] > t[1]) svg.append('line').attr('x1', bx + x1.bandwidth() / 2).attr('x2', bx + x1.bandwidth() / 2).attr('y1', y(t[1])).attr('y2', y(t[2])).attr('stroke', 'currentColor');
      svg.append('text').attr('x', bx + x1.bandwidth() / 2).attr('y', y(t[2]) - 4).attr('text-anchor', 'middle').attr('font-size', 11).attr('fill', 'currentColor').text(pct(t[0]));
    });
  });
  svg.append('text').attr('x', m.l + 8).attr('y', m.t - 2).attr('font-size', 11).attr('fill', colorRisk).text('■ risk-based');
  svg.append('text').attr('x', m.l + 90).attr('y', m.t - 2).attr('font-size', 11).attr('class', 'muted').text('■ random sampling (line: 90% range)');
}
dash.draw('curve', (el) => {
  const c = capOf(); if (!c) return failed('capture') ? fail(el) : null;
  const inj = c.injected[state.group], sc = (t) => t.map((v) => v / inj);
  capBars(el, (i) => ({risk: sc(c.risk[state.group][i]), rand: sc(c.random[state.group][i])}), 1, 'Share of errors in the reviewed set at each review capacity', `% of ${GROUPS[state.group].toLowerCase()} in the reviewed set`);
  setSummary(el, c.ks.map((k, i) => `At ${k}%: risk-based ${n1(c.risk[state.group][i][0])} of ${inj}, random ${n1(c.random[state.group][i][0])}`).join('. ') + '.');
});
dash.draw('hist', (el) => {
  const s = rows('scores'); if (!s) return failed('scores') ? fail(el) : null;
  const W = 560, H = 300, m = {l: 48, r: 12, t: 12, b: 50};
  const svg = svgFor(el, W, H, 'Number of runs at each risk score, errors and clean');
  const x = d3.scaleBand(s.scores.map(String), [m.l, W - m.r]).padding(0.15);
  const y = d3.scaleSymlog([0, d3.max(s.clean) * 1.1], [H - m.b, m.t]).constant(5);
  svg.append('g').attr('transform', `translate(0,${H - m.b})`).call(d3.axisBottom(x));
  svg.append('g').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).tickValues([0, 5, 20, 100, 500, 1500, 5000].filter((v) => v <= d3.max(s.clean) * 1.1)).tickFormat(intf));
  svg.append('text').attr('x', W / 2).attr('y', H - 8).attr('text-anchor', 'middle').attr('font-size', 11).text('Risk score (sum of the severities of the checks that fire)');
  const bw = x.bandwidth() / 2;
  s.scores.forEach((v, i) => {
    [[s.clean[i], 0, colorRand], [s.errors[i], bw, colorRisk]].forEach(([n, off, col]) => svg.append('rect').attr('x', x(String(v)) + off).attr('width', bw)
      .attr('y', y(n)).attr('height', y(0) - y(n)).attr('fill', col));
  });
  svg.append('text').attr('x', m.l + 8).attr('y', m.t + 10).attr('font-size', 11).attr('fill', colorRisk).text('■ errors');
  svg.append('text').attr('x', m.l + 66).attr('y', m.t + 10).attr('font-size', 11).attr('fill', 'currentColor').attr('opacity', 0.7).text('■ clean runs (grey)');
  const zero = s.scores.indexOf(0), nClean = d3.sum(s.clean), nErr = d3.sum(s.errors);
  setSummary(el, `${intf(zero < 0 ? 0 : s.clean[zero])} of ${intf(nClean)} clean runs score 0; ${intf(nErr - (zero < 0 ? 0 : s.errors[zero]))} of ${intf(nErr)} errors score above 0. The count axis is symlog (linear near 0, logarithmic above), so small bars stay visible.`);
});
dash.draw('sens', (el) => {
  const s = rows('sensitivity'); if (!s) return failed('sensitivity') ? fail(el) : null;
  const K = state.k + '%', items = []; s.forEach((r) => { items.push({label: `${r.prevalence} errors, risk`, value: r[K].risk / r.errors, text: `${r[K].risk} of ${r.errors}`});
    items.push({label: `${r.prevalence} errors, random`, value: r[K].random / r.errors, text: `${r[K].random} of ${r.errors}`, color: colorRand}); });
  barChart(el, items, {label: `Share of errors in the reviewed set at ${state.k}% capacity, by error prevalence`, max: 1});
  setSummary(el, `At ${state.k}% capacity: ` + s.map((r) => `${r.prevalence} prevalence, risk ${r[K].risk} of ${r.errors}, random ${r[K].random}`).join('; ') + '.');
});
dash.draw('splits', (el) => {
  const cap = rows('capture'); if (!cap) return;
  fillRows(el, ['train', 'val', 'test'], [[(s) => s + (s === REPORT ? ' (reported)' : ''), ''], [(s) => intf(cap[s].n), 'num'], [(s) => cap[s].errors, 'num'],
    [(s) => { const a = stats(cap[s], 'all', state.k); return `${cnt(a.risk[0])} (${share(Math.round(a.risk[0]), a.inj)})`; }, 'num'],
    [(s) => { const a = stats(cap[s], 'all', state.k); return `${n1(a.rand[0])} (${share(Math.round(a.rand[0]), a.inj)})`; }, 'num']]);
});

/* ---------- strategies ---------- */
dash.draw('groups', (el) => {
  const c = capOf(); if (!c) return failed('capture') ? fail(el) : null;
  const names = Object.keys(c.injected).filter((g) => c.injected[g] > 0);
  fillRows(el, names, [[(g) => groupLabel(g), ''], [(g) => c.injected[g], 'num'],
    [(g) => cnt(stats(c, g, state.k).risk[0]), 'num'], [(g) => { const a = stats(c, g, state.k); return `${n1(a.rand[0])} (${rng(a.rand)})`; }, 'num'],
    [(g) => share(Math.round(stats(c, g, state.k).risk[0]), c.injected[g]), 'num']]);
});
dash.draw('severity', (el) => {
  const c = capOf(); if (!c) return failed('capture') ? fail(el) : null;
  const sc = (t) => t.map((v) => v / c.severity_total);
  capBars(el, (i) => ({risk: sc(c.risk_severity[i]), rand: sc(c.random_severity[i])}), 1, 'Share of total error severity in the reviewed set', '% of the total error severity reviewed');
  setSummary(el, c.ks.map((k, i) => `At ${k}%: risk-based ${pct(c.risk_severity[i][0] / c.severity_total)} of the total severity, random ${pct(c.random_severity[i][0] / c.severity_total)}`).join('. ') + '.');
});

/* ---------- checks ---------- */
dash.draw('stress', (el) => {
  const ch = rows('checks'); if (!ch) return failed('checks') ? fail(el) : null;
  const d = ch.stress[REPORT].filter((r) => r.effective > 0);
  const items = d.map((r) => ({label: `${r.mode} ${r.check}`, value: r.own / r.effective, text: `${r.own}/${r.effective} own · any ${r.any}`,
    color: r.own / r.effective >= 0.9 ? 'var(--series-1)' : r.own / r.effective >= 0.5 ? 'var(--series-3)' : 'var(--series-4)'}));
  barChart(el, items, {label: 'Recall of each mode’s own check on forced runs', max: 1, W: 700, r: 140});
  const weak = d.filter((r) => r.own / r.effective < 0.9).map((r) => `${r.mode} ${pct(r.own / r.effective)}`);
  setSummary(el, `Modes below 90% own-check recall: ${weak.join(', ') || 'none'}.`);
});
dash.draw('styles', (el) => {
  const ch = rows('checks'); if (!ch) return;
  const sty = ch.styles[REPORT], names = [...new Set(sty.map((r) => r.style))];
  const modes = [...new Set(sty.map((r) => r.mode))];
  const head = el.closest('table').querySelector('thead tr'); head.replaceChildren();
  ['Mode', ...names].forEach((n, i) => { const th = document.createElement('th'); if (i) th.className = 'num'; th.textContent = n; head.appendChild(th); });
  fillRows(el, modes, [[(m) => m, ''], ...names.map((n) => [(m) => { const r = sty.find((x) => x.mode === m && x.style === n); return r ? `${pct(r.caught / r.runs)} (${r.caught}/${r.runs})` : '—'; }, 'num'])]);
});
/* One table: each check's definition (its docstring) with its diagnostics, grouped by family. */
dash.draw('diag', (el) => {
  const ch = rows('checks'), m = rows('meta'); if (!ch || !m) return failed('checks') ? fail(el) : null;
  const f = (v) => (v == null ? '—' : pct(v)), cols = 9;
  el.replaceChildren();
  Object.entries(m.families).forEach(([fam, name]) => {
    const list = ch.diagnostics.filter((r) => r.family === fam)
      .sort((a, b) => (a.role === b.role ? 0 : a.role === 'primary' ? -1 : 1));
    if (!list.length) return;
    const head = document.createElement('tr'), th = cell(head, `${fam}: ${name}`, 'mode-head');
    th.colSpan = cols; el.appendChild(head);
    list.forEach((r) => {
      const tr = document.createElement('tr');
      cell(tr, r.check, 'id'); cell(tr, r.definition, 'wrap'); cell(tr, r.role === 'primary' ? r.mode : 'any error', '');
      cell(tr, r.role, ''); cell(tr, r.weight, 'num'); cell(tr, intf(r.fires), 'num'); cell(tr, intf(r.mode_runs), 'num');
      cell(tr, f(r.precision), 'num'); cell(tr, f(r.recall), 'num');
      el.appendChild(tr);
    });
  });
});
dash.draw('decoys', (el) => {
  const ch = rows('checks'); if (!ch) return; const d = ch.decoys;
  el.textContent = `False alarms: ${d.false_positives} of ${d.runs} clean decoy runs (built to look like errors) are flagged by some check (${pct1(d.false_positive_rate)}); on ordinary clean runs ${pct1(d.ordinary_clean_false_positive_rate)}.`;
});

/* ---------- snowball ---------- */
dash.draw('snow', (el) => {
  const s = rows('snowball'); if (!s) return failed('snowball') ? fail(el) : null;
  const inc = s.find((i) => i.split === REPORT) || s[0];
  const W = 560, H = 300, m = {l: 48, r: 12, t: 12, b: 40};
  const svg = svgFor(el, W, H, 'Each affected answer: minute of the incident and chance it is reviewed at K=' + state.k + '%');
  const x = d3.scaleLinear([0, Math.max(...inc.points.map((p) => p.t)) + 10], [m.l, W - m.r]), y = d3.scaleLinear([0, 1], [H - m.b, m.t]);
  svg.append('g').attr('transform', `translate(0,${H - m.b})`).call(d3.axisBottom(x).ticks(6));
  svg.append('g').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(pct));
  svg.append('text').attr('x', W / 2).attr('y', H - 6).attr('text-anchor', 'middle').attr('font-size', 11).text(`Minutes since the first affected answer (${inc.incident}, ${inc.answers} answers, ${inc.households} households)`);
  svg.append('text').attr('transform', `translate(12,${H / 2}) rotate(-90)`).attr('text-anchor', 'middle').attr('font-size', 11).text('Chance the answer is reviewed');
  [['p_risk', colorRisk, 'risk-based'], ['p_random', colorRand, 'random']].forEach(([f, col], j) => {
    inc.points.forEach((p) => svg.append('circle').attr('cx', x(p.t)).attr('cy', y(p[f][state.k])).attr('r', 5).attr('fill', col).attr('opacity', 0.8));
    svg.append('text').attr('x', m.l + 8 + j * 110).attr('y', m.t + 12).attr('font-size', 11).attr('fill', col).text('● ' + ['risk-based', 'random'][j]);
  });
  const o = inc.outcomes[state.k], all = inc.flagged === inc.answers;
  setSummary(el, `Incident ${inc.incident}: ${inc.flagged} of ${inc.answers} affected answers are flagged by at least one check${all ? ' (all of them)' : ''}. At K=${state.k}%, risk-based review reviews ${n1(o.risk.reviewed)} of them on average and random review ${n1(o.random.reviewed)}.`);
});
dash.draw('snowTable', (el) => {
  const s = rows('snowball'); if (!s) return;
  const list = []; s.forEach((i) => Object.keys(i.outcomes).forEach((k) => ['risk', 'random'].forEach((m) => list.push({i, k, m, o: i.outcomes[k][m]}))));
  fillRows(el, list, [[(r) => r.i.incident, ''], [(r) => r.i.split, ''], [(r) => r.i.answers, 'num'], [(r) => r.i.households, 'num'], [(r) => r.k + '%', ''],
    [(r) => (r.m === 'risk' ? 'Risk-based' : 'Random'), ''], [(r) => n1(r.o.reviewed), 'num'], [(r) => pct(r.o.found_share), 'num'],
    [(r) => (r.o.first_min == null ? '—' : r.o.first_min), 'num'], [(r) => n1(r.o.reached_before_first), 'num'], [(r) => pct(r.o.root_cause_share), 'num']]);
});

/* ---------- quality over time ---------- */
const parse = d3.timeParse('%Y-%m-%d');
function dailyChart(el, key, label, yl, extra) {
  const q = rows('quality'); if (!q) return failed('quality') ? fail(el) : null;
  const W = 900, H = 280, m = {l: 48, r: 12, t: 12, b: 32};
  const svg = svgFor(el, W, H, label);
  const days = q.days.map((d) => ({...d, t: parse(d.day), v: key(d)}));
  const x = d3.scaleTime(d3.extent(days, (d) => d.t), [m.l, W - m.r]), y = d3.scaleLinear([0, d3.max(days, (d) => d.v) * 1.1], [H - m.b, m.t]);
  svg.append('g').attr('transform', `translate(0,${H - m.b})`).call(d3.axisBottom(x).ticks(9));
  svg.append('g').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(pct));
  svg.append('text').attr('transform', `translate(12,${H / 2}) rotate(-90)`).attr('text-anchor', 'middle').attr('font-size', 11).text(yl);
  svg.append('path').attr('fill', 'none').attr('stroke', colorRisk).attr('stroke-width', 1.5).attr('d', d3.line().x((d) => x(d.t)).y((d) => y(d.v))(days));
  days.filter((d) => d.incident).forEach((d) => svg.append('circle').attr('cx', x(d.t)).attr('cy', y(d.v)).attr('r', 5).attr('fill', 'var(--series-4)'));
  if (extra) extra(svg, x, y);
  return days;
}
dash.draw('qualityLede', (el) => {
  const q = rows('quality'); if (!q) return;
  el.textContent = `Over ${q.days.length} trading days the share of runs with an injected error averages ${pct1(q.regimes.calm.error_rate)} on calm days and ${pct1(q.regimes.stress.error_rate)} on market-stress days (${q.regimes.stress.days} days): errors are not injected more in stress, so the daily share only moves by chance and by incidents. Orange dots mark the days with a stale-snapshot incident.`;
});
dash.draw('daily', (el) => {
  const days = dailyChart(el, (d) => d.errors / d.runs, 'Share of runs with an error, each day', 'Share of the day’s runs with an error');
  if (days) setSummary(el, `Daily error share ranges from ${pct1(d3.min(days, (d) => d.v))} to ${pct1(d3.max(days, (d) => d.v))}.`);
});
dash.draw('flagged', (el) => {
  const q = rows('quality'); if (!q) return;
  const days = dailyChart(el, (d) => d.flag_share, 'Share of runs flagged by any check, each day', 'Share of the day’s runs flagged', (svg, x, y) =>
    svg.append('line').attr('x1', x.range()[0]).attr('x2', x.range()[1]).attr('y1', y(q.limit)).attr('y2', y(q.limit)).attr('stroke', 'var(--series-4)').attr('stroke-dasharray', '5 4'));
  if (days) setSummary(el, `Alert limit ${pct1(q.limit)}, set from the train days only.`);
});
dash.draw('monitor', (el) => {
  const q = rows('quality'); if (!q) return; const m = q.monitor;
  el.textContent = `Alert when the day's flagged share exceeds the limit (median plus four robust deviations of the train days, ${pct1(q.limit)}). On the ${m.eval_days} validation and test days it fires on ${m.alerted_incident_days} of ${m.incident_days} incident days and ${m.false_alarm_days} other days. Two incidents is too few to call this calibrated.`;
});

/* ---------- register ---------- */
dash.draw('registerHead', (el) => { if (el.children.length) return; ['ID', 'Failure mode', 'Category', 'Type', 'RPN', 'Tier', 'Check', 'Runs (all)', 'Stress recall (test)'].forEach((h) => { const th = document.createElement('th'); th.textContent = h; el.appendChild(th); }); });
dash.draw('register', (el) => {
  const r = rows('register'); if (!r) return failed('register') ? fail(el) : null;
  fillRows(el, [...r].sort((a, b) => b.rpn - a.rpn), [[(x) => x.id, ''], [(x) => x.test, ''], [(x) => x.category, ''], [(x) => x.area, ''], [(x) => `${x.rpn} (${x.severity}×${x.likelihood}×${x.detectability})`, 'num'],
    [(x) => x.tier + (x.high_impact ? ' · high-impact' : ''), ''], [(x) => x.check || '—', ''], [(x) => intf(x.runs), 'num'],
    [(x) => (x.stress_test && x.stress_test.n ? `${pct(x.stress_test.own / x.stress_test.n)} (${x.stress_test.own}/${x.stress_test.n})` : '—'), 'num']]);
});

/* ---------- how we built it: the pipeline diagram ---------- */
/* Stage names, one-line descriptions and modules; every count in them comes from meta.json. */
function stages(m) {
  const w = m.pipeline.world, c = m.pipeline.checks, inj = m.pipeline.injection;
  return [
    {g: 0, name: 'Synthetic world', line: `${intf(w.households)} SCF households, ${w.days} days of synthetic prices, ground truth`, mod: 'world/, truth/'},
    {g: 0, name: 'Questions', line: `${w.questions_per_day} a day, ${w.question_kinds} kinds, some ambiguous`, mod: 'pipeline/questions.py'},
    {g: 0, name: 'Mock tools', line: `${w.tools} tools over the synthetic data`, mod: 'pipeline/tools.py'},
    {g: 0, name: 'Correct agent', line: 'Answers from tool outputs, with benign noise and decoys', mod: 'pipeline/agent.py, decoys.py'},
    {g: 1, name: 'Error injection', line: `${m.pipeline.catalogue.modes} failure modes in ${pct(inj.target_error_share)} of runs; hidden labels`, mod: 'inject/'},
    {g: 2, name: 'OpenTelemetry trace', line: 'One trace per run: agent, model and tool-call spans', mod: 'otel/, store/'},
    {g: 2, name: 'QA view', line: `${w.trace_fields} fields derived from the spans`, mod: 'qa/view.py'},
    {g: 3, name: 'Checks', line: `${c.total} deterministic checks (${c.primary} primary, ${c.supporting} supporting)`, mod: 'checks/'},
    {g: 3, name: 'Risk score', line: 'Sum of the severities of the checks that fire', mod: 'scoring/weighted.py'},
    {g: 3, name: 'Review at K', line: `Random K% vs top K% by risk score (K = ${kText(m.capacities)})`, mod: 'eval/evaluate.py'},
  ];
}
const STAGE_GROUPS = [['Synthetic data', 'var(--series-6)'], ['Errors', 'var(--series-4)'], ['Telemetry', 'var(--series-5)'], ['QA layer and evaluation', 'var(--series-1)']];
function wrapText(text, maxChars) {
  const lines = []; let cur = '';
  text.split(' ').forEach((w) => { if ((cur + ' ' + w).trim().length > maxChars && cur) { lines.push(cur); cur = w; } else cur = (cur + ' ' + w).trim(); });
  if (cur) lines.push(cur); return lines;
}
dash.draw('pipeline', (el) => {
  const m = rows('meta'); if (!m) return failed('meta') ? fail(el) : null;
  const st = stages(m), W = Math.max(300, Math.round(el.clientWidth || 900)), gx = 34, gy = 44, bh = 104, top = 30;
  const cols = Math.max(1, Math.min(st.length, Math.floor((W + gx) / (190 + gx))));
  const bw = Math.min(260, (W - gx * (cols - 1)) / cols), nrows = Math.ceil(st.length / cols);
  const H = top + nrows * bh + (nrows - 1) * gy + 4;
  const svg = svgFor(el, W, H, 'Pipeline: ' + st.map((d) => d.name).join(', then '));
  svg.attr('width', W).attr('height', H);
  svg.append('defs').append('marker').attr('id', 'qa-arrow').attr('viewBox', '0 0 10 10').attr('refX', 9).attr('refY', 5)
    .attr('markerWidth', 7).attr('markerHeight', 7).attr('orient', 'auto-start-reverse')
    .append('path').attr('d', 'M0,0 L10,5 L0,10 z').attr('fill', 'var(--color-fg-muted)');
  STAGE_GROUPS.forEach(([n, col], i) => {
    const g = svg.append('g').attr('transform', `translate(${i * Math.min(190, W / 4)},8)`);
    g.append('rect').attr('width', 10).attr('height', 10).attr('rx', 2).attr('fill', col);
    g.append('text').attr('x', 15).attr('y', 9).attr('class', 'muted').attr('font-size', 11).text(n);
  });
  const pos = st.map((d, i) => ({x: (i % cols) * (bw + gx), y: top + Math.floor(i / cols) * (bh + gy)}));
  pos.forEach((p, i) => {
    if (i === 0) return; const q = pos[i - 1];
    const d = p.y === q.y ? `M${q.x + bw},${q.y + bh / 2} H${p.x - 2}`
      : `M${q.x + bw / 2},${q.y + bh} V${q.y + bh + gy / 2} H${p.x + bw / 2} V${p.y - 2}`;
    svg.append('path').attr('d', d).attr('fill', 'none').attr('stroke', 'var(--color-fg-muted)').attr('stroke-width', 1.3).attr('marker-end', 'url(#qa-arrow)');
  });
  const chars = Math.max(18, Math.floor((bw - 20) / 6.4));
  st.forEach((d, i) => {
    const g = svg.append('g').attr('transform', `translate(${pos[i].x},${pos[i].y})`);
    g.append('rect').attr('width', bw).attr('height', bh).attr('rx', 6).attr('fill', 'var(--color-bg)').attr('stroke', 'var(--color-border-line)');
    g.append('rect').attr('width', 4).attr('height', bh).attr('rx', 2).attr('fill', STAGE_GROUPS[d.g][1]);
    g.append('text').attr('x', 12).attr('y', 19).attr('font-size', 13).attr('font-weight', 600).text(`${i + 1}. ${d.name}`);
    wrapText(d.line, chars).slice(0, 3).forEach((t, j) => g.append('text').attr('x', 12).attr('y', 38 + j * 15).attr('font-size', 12).text(t));
    g.append('text').attr('x', 12).attr('y', bh - 9).attr('class', 'muted').attr('font-size', 11).attr('font-family', 'ui-monospace, Menlo, monospace').text(d.mod);
  });
  setSummary(el, st.map((d, i) => `${i + 1}. ${d.name}: ${d.line} (${d.mod})`).join('. ') + '.');
});

/* ---------- tabs and sliders ---------- */
function openTab(name, link) {
  let found = false;
  document.querySelectorAll('[data-panel]').forEach((p) => { const on = p.dataset.panel === name; p.hidden = !on; if (on) found = true; });
  if (!found) return;
  document.querySelectorAll('.qa-tab').forEach((t) => t.setAttribute('aria-selected', String(t.dataset.tab === name)));
  if (link) dash.setLink(name); else dash.refresh();
}
document.querySelectorAll('.qa-tab').forEach((t) => t.addEventListener('click', () => openTab(t.dataset.tab, true)));
document.querySelectorAll('[data-goto]').forEach((b) => b.addEventListener('click', () => { openTab(b.dataset.goto, true); window.scrollTo(0, 0); }));
document.querySelectorAll('select[data-k]').forEach((s) => s.addEventListener('change', () => {
  state.k = +s.value; document.querySelectorAll('select[data-k]').forEach((o) => { o.value = s.value; }); dash.refresh(); }));
document.querySelectorAll('select[data-group]').forEach((s) => s.addEventListener('change', () => { state.group = s.value; dash.refresh(); }));
if (location.hash.slice(1)) openTab(location.hash.slice(1), false);
window.addEventListener('hashchange', () => openTab(location.hash.slice(1), false));
