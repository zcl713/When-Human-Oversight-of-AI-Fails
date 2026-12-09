/* app.js: draws every block of index.html from data/*.json (made by tools/build_dashboard_data.py).
   Nothing here hard-codes a result. The one assumption is the experiment's: a reviewer catches
   every error in the reviewed set. */
const pct = d3.format('.0%'), pct1 = d3.format('.1%'), intf = d3.format(','), n1 = d3.format(',.1f');
const share = (c, d) => (d ? pct(c / d) : '—');
const REPORT = 'test';
const state = {k: 10, group: 'all'};
const rows = (id) => { const d = dash.data(id); return d.status === 'ok' ? d.data : null; };
const failed = (id) => dash.data(id).status === 'error';
const GROUPS = {all: 'All errors', hi: 'High-impact errors'};
const GROUP_LABELS = {all: 'All errors', hi: 'High-impact (RPN ≥ 60)', 'type:Reasoning': 'Reasoning', 'type:Planning': 'Planning',
  'type:System execution': 'System execution', 'hi:Reasoning': 'High-impact, reasoning', 'hi:Planning': 'High-impact, planning',
  'hi:System execution': 'High-impact, system execution', 'lopa:Calculation': 'Calculation (C1, C2, C6)', 'lopa:Intent': 'Intent (I1, I2)', 'lopa:Wrong tool': 'Wrong tool (T1)'};

function fail(el) { el.innerHTML = '<div class="qa-fail">Failed to load</div>'; }
function setSummary(el, t) { const s = el.closest('.qa-card')?.querySelector('.qa-chart-summary'); if (s) s.textContent = t; }
function svgFor(el, W, H, label) { el.replaceChildren(); return d3.select(el).append('svg').attr('width', '100%').attr('viewBox', `0 0 ${W} ${H}`).attr('role', 'img').attr('aria-label', label); }
function cell(tr, v, cls) { const c = document.createElement('td'); if (cls) c.className = cls; c.textContent = v; tr.appendChild(c); return c; }
function fillRows(el, list, cols) { el.replaceChildren(); list.forEach((r) => { const tr = document.createElement('tr'); cols.forEach(([f, cls]) => cell(tr, f(r), cls)); el.appendChild(tr); }); }
const colorRisk = 'var(--series-1)', colorRand = 'var(--cds-chart-muted)';
const kIdx = (c, k) => c.ks.indexOf(k);
const rng = (t, u = '') => `${n1(t[1])}–${n1(t[2])}${u}`;

function barChart(el, items, {label, W = 600, max}) {
  const rh = 24, m = {l: 190, r: 70, t: 6}, H = m.t + items.length * rh + 8;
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

dash.draw('draws', (el) => { const m = rows('meta'); if (m) el.textContent = m.draws; });
dash.draw('verdict', (el) => {
  const c = capOf(); if (!c) return failed('capture') ? fail(el) : null;
  const a = stats(c, 'all', state.k), h = stats(c, 'hi', state.k);
  el.textContent = `Reviewing ${state.k}% of the ${intf(c.n)} test runs, risk-based review puts ${a.risk[0]} of the ${a.inj} errors in front of the reviewer (${share(a.risk[0], a.inj)}); random sampling puts ${n1(a.rand[0])} (${share(Math.round(a.rand[0]), a.inj)}). For high-impact errors: ${h.risk[0]} of ${h.inj} against ${n1(h.rand[0])}. The reviewer is assumed to catch what they see.`;
});
dash.draw('tiles', (el) => {
  const c = capOf(); if (!c) return failed('capture') ? fail(el) : null;
  const a = stats(c, state.group, state.k), g = GROUPS[state.group].toLowerCase();
  const tile = (l, v, s) => `<div class="qa-kpi"><div class="qa-kpi-label">${l}</div><div class="qa-kpi-value">${v}</div><div class="qa-kpi-sub">${s}</div></div>`;
  el.innerHTML = tile('Risk-based', share(Math.round(a.risk[0]), a.inj), `${n1(a.risk[0])} of ${a.inj} ${g}`) +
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
  svg.append('g').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).tickValues([0, 5, 20, 100, 500, 1500]).tickFormat(intf));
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
    [(s) => { const a = stats(cap[s], 'all', state.k); return `${n1(a.risk[0])} (${share(Math.round(a.risk[0]), a.inj)})`; }, 'num'],
    [(s) => { const a = stats(cap[s], 'all', state.k); return `${n1(a.rand[0])} (${share(Math.round(a.rand[0]), a.inj)})`; }, 'num']]);
});

/* ---------- strategies ---------- */
dash.draw('groups', (el) => {
  const c = capOf(); if (!c) return failed('capture') ? fail(el) : null;
  const names = Object.keys(c.injected).filter((g) => c.injected[g] > 0 && (GROUP_LABELS[g] || g.startsWith('family:')));
  fillRows(el, names, [[(g) => GROUP_LABELS[g] || 'Family ' + g.slice(7), ''], [(g) => c.injected[g], 'num'],
    [(g) => n1(stats(c, g, state.k).risk[0]), 'num'], [(g) => { const a = stats(c, g, state.k); return `${n1(a.rand[0])} (${rng(a.rand)})`; }, 'num'],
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
  barChart(el, items, {label: 'Recall of each mode’s own check on forced runs', max: 1, W: 640});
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
dash.draw('diag', (el) => {
  const ch = rows('checks'); if (!ch) return;
  const f = (v) => (v == null ? '—' : pct(v));
  fillRows(el, ch.diagnostics, [[(r) => r.check, ''], [(r) => r.mode, ''], [(r) => r.weight, 'num'], [(r) => r.fires, 'num'], [(r) => r.mode_runs, 'num'], [(r) => f(r.precision), 'num'], [(r) => f(r.recall), 'num']]);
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

/* ---------- tabs and sliders ---------- */
function openTab(name, link) {
  let found = false;
  document.querySelectorAll('[data-panel]').forEach((p) => { const on = p.dataset.panel === name; p.hidden = !on; if (on) found = true; });
  if (!found) return;
  document.querySelectorAll('.qa-tab').forEach((t) => t.setAttribute('aria-selected', String(t.dataset.tab === name)));
  if (link) dash.setLink(name); else dash.refresh();
}
document.querySelectorAll('.qa-tab').forEach((t) => t.addEventListener('click', () => openTab(t.dataset.tab, true)));
document.querySelectorAll('select[data-k]').forEach((s) => s.addEventListener('change', () => {
  state.k = +s.value; document.querySelectorAll('select[data-k]').forEach((o) => { o.value = s.value; }); dash.refresh(); }));
document.querySelectorAll('select[data-group]').forEach((s) => s.addEventListener('change', () => { state.group = s.value; dash.refresh(); }));
if (location.hash.slice(1)) openTab(location.hash.slice(1), false);
window.addEventListener('hashchange', () => openTab(location.hash.slice(1), false));
