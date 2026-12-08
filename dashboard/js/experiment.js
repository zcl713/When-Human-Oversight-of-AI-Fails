/*
 * experiment.js
 * The blocks built from our experiment's own results (data/incidents, daily, checks, sensitivity,
 * scores.json, written by tools/build_experiment_data.py): the real stale-price incidents, the daily
 * series, the checks and the effect of the error rate. Used by the Summary and by their own tabs.
 */
const incView = {i: null};
function incidents() { return rowsOf('incidents'); }
function incNow() { const l = incidents(); if (!l) return null; if (incView.i == null) incView.i = Math.max(0, l.findIndex((x) => x.split === 'test')); return l[incView.i]; }
function budgetKey() { const b = view.budget; return String([5, 10, 20].reduce((a, k) => (Math.abs(k - b) < Math.abs(a - b) ? k : a), 10)); }
document.addEventListener('click', (e) => {
  const b = e.target.closest && e.target.closest('[data-inc]'); if (!b) return;
  incView.i = Number(b.dataset.inc); dash.refresh();
});
const INC_LABEL = {train: 'train split', val: 'validation split', test: 'test split'};

dash.draw('incSeg', (el) => {
  const l = incidents(); if (!l) return; incNow();
  el.replaceChildren();
  l.forEach((x, i) => { const b = document.createElement('button'); b.dataset.inc = i; b.setAttribute('aria-pressed', String(i === incView.i)); b.textContent = `${x.day} (${INC_LABEL[x.split]})`; el.appendChild(b); });
});
dash.draw('incLede', (el) => {
  const x = incNow(); if (!x) return; const k = budgetKey(), o = x.outcomes[k];
  done(el);
  el.textContent = `Stale holdings affected ${x.answers} answers for ${x.households} households in ${x.window_min} minutes. Reviewing ${k}% of that day's answers, risk-based review finds it ${pct(o.risk.found_share)} of the time and identifies the root cause ${pct(o.risk.root_cause_share)} of the time; random sampling ${pct(o.random.found_share)} and ${pct(o.random.root_cause_share)}.`;
});
dash.draw('incChart', (el) => {
  const x = incNow(); if (!x) return failed('incidents') ? showFail(el) : null;
  done(el); el.replaceChildren();
  const k = budgetKey(), o = x.outcomes[k], pts = [...x.points].sort((a, b) => a.t - b.t);
  const W = 900, H = 300, m = {l: 48, r: 200, t: 16, b: 40};
  const svg = svgFor(el, W, H, `Affected answers over the incident and when each strategy finds it, ${k}% review`);
  const xs = d3.scaleLinear([0, x.window_min * 1.02], [m.l, W - m.r]), ys = d3.scaleLinear([0, x.answers], [H - m.b, m.t]);
  axisStyle(svg.append('g').attr('transform', `translate(0,${H - m.b})`).call(d3.axisBottom(xs).ticks(6)));
  axisStyle(svg.append('g').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(ys).ticks(5)));
  svg.append('text').attr('x', (m.l + W - m.r) / 2).attr('y', H - 6).attr('text-anchor', 'middle').attr('font-size', 11).text('Minutes since the first affected answer');
  svg.append('text').attr('transform', `translate(12,${H / 2}) rotate(-90)`).attr('text-anchor', 'middle').attr('font-size', 11).text('Affected answers so far');
  const steps = pts.map((p, i) => [p.t, i + 1]);
  svg.append('path').attr('fill', 'none').attr('stroke', 'var(--color-fg-muted)').attr('stroke-dasharray', '2 3').attr('stroke-width', 2)
    .attr('d', d3.line().curve(d3.curveStepAfter).x((d) => xs(d[0])).y((d) => ys(d[1]))([[0, 0], ...steps]));
  [['Risk-based', o.risk, 'var(--series-1)'], ['Random sampling', o.random, 'var(--cds-chart-muted)']].forEach(([name, v, col], j) => {
    if (v.first_min == null) return;
    const xx = xs(v.first_min);
    svg.append('line').attr('x1', xx).attr('x2', xx).attr('y1', m.t).attr('y2', H - m.b).attr('stroke', col).attr('stroke-width', 2).attr('stroke-dasharray', j ? '6 4' : null);
    svg.append('text').attr('x', xx + 5).attr('y', m.t + 12 + j * 14).attr('font-size', 11).attr('fill', 'currentColor').text(`${name}: first found at ${v.first_min} min`);
  });
  setSummary(el, `${x.answers} answers used the stale snapshot over ${x.window_min} minutes. At ${k}% review, risk-based review first reviews an affected answer after about ${o.risk.first_min} minutes, random sampling after about ${o.random.first_min} minutes.`);
});
dash.draw('incTable', (el) => {
  const x = incNow(); if (!x) return; el.replaceChildren();
  ['5', '10', '20'].forEach((k) => ['Risk-based', 'Random sampling'].forEach((name) => {
    const o = x.outcomes[k][name === 'Risk-based' ? 'risk' : 'random'], tr = document.createElement('tr');
    tr.append(td(`${k}% (${Math.round(x.day_runs * Number(k) / 100)} of ${x.day_runs} answers)`), td(name), td(o.reviewed.toFixed(1), 'num'), td(pct(o.found_share), 'num'),
      td(o.first_min == null ? '—' : `${o.first_min} min`, 'num'), td(o.reached_before_first.toFixed(1), 'num'), td(pct(o.root_cause_share), 'num'));
    el.appendChild(tr);
  }));
});

/* ---------- the daily series ---------- */
const parseDay = d3.timeParse('%Y-%m-%d');
function dailyChart(el, key, label, yl, extra) {
  const q = rowsOf('daily'); if (!q) return failed('daily') ? showFail(el) : null;
  done(el); el.replaceChildren();
  const W = 900, H = 290, m = {l: 48, r: 16, t: 14, b: 32};
  const svg = svgFor(el, W, H, label);
  const days = q.days.map((d) => ({...d, t: parseDay(d.day), v: key(d)}));
  const xs = d3.scaleTime(d3.extent(days, (d) => d.t), [m.l, W - m.r]), ys = d3.scaleLinear([0, d3.max(days, (d) => d.v) * 1.15], [H - m.b, m.t]);
  axisStyle(svg.append('g').attr('transform', `translate(0,${H - m.b})`).call(d3.axisBottom(xs).ticks(9)));
  axisStyle(svg.append('g').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(ys).ticks(5).tickFormat(pct)));
  svg.append('text').attr('transform', `translate(12,${H / 2}) rotate(-90)`).attr('text-anchor', 'middle').attr('font-size', 11).text(yl);
  svg.append('path').attr('fill', 'none').attr('stroke', 'var(--series-1)').attr('stroke-width', 1.5).attr('d', d3.line().x((d) => xs(d.t)).y((d) => ys(d.v))(days));
  const tip = tipFor(el);
  svg.selectAll('circle').data(days.filter((d) => d.incident)).join('circle').attr('cx', (d) => xs(d.t)).attr('cy', (d) => ys(d.v)).attr('r', 5).attr('fill', 'var(--series-4)')
    .on('mousemove', (e, d) => tip.show(e, d.day, [[null, 'Stale-price incident day'], [null, `${pct1(d.v)}`]])).on('mouseleave', () => tip.hide());
  if (extra) extra(svg, xs, ys, q);
  return {days, q};
}
dash.draw('dailyRate', (el) => {
  const r = dailyChart(el, (d) => d.errors / d.runs, 'Share of runs with an injected error, each day', 'Share of the day’s runs with an error');
  if (r) setSummary(el, `Over ${r.days.length} days the daily error share ranges from ${pct1(d3.min(r.days, (d) => d.v))} to ${pct1(d3.max(r.days, (d) => d.v))}; orange dots are stale-price incident days.`);
});
dash.draw('flagRate', (el) => {
  const r = dailyChart(el, (d) => d.flag_share, 'Share of runs flagged by any check, each day', 'Share of the day’s runs flagged', (svg, xs, ys, q) =>
    svg.append('line').attr('x1', xs.range()[0]).attr('x2', xs.range()[1]).attr('y1', ys(q.limit)).attr('y2', ys(q.limit)).attr('stroke', 'var(--series-4)').attr('stroke-dasharray', '5 4'));
  if (r) setSummary(el, `Alert limit ${pct1(r.q.limit)}, set from the training days only.`);
});
dash.draw('dailyLede', (el) => {
  const q = rowsOf('daily'); if (!q) return;
  el.textContent = `Over ${q.days.length} trading days, ${pct1(q.regimes.calm.error_rate)} of runs carry an error on calm days and ${pct1(q.regimes.stress.error_rate)} on market-stress days: errors are injected at the same rate in both, so the daily share moves only by chance and by incident days.`;
});
dash.draw('monitorText', (el) => {
  const q = rowsOf('daily'); if (!q) return; const m = q.monitor;
  el.textContent = `A monitor that needs no labels: alert when the day's flagged share exceeds ${pct1(q.limit)} (the training-day median plus four robust deviations). On the ${m.eval_days} validation and test days it fires on ${m.alerted_incident_days} of ${m.incident_days} incident days and on ${m.false_alarm_days} other days. With only ${m.incident_days} incidents this is a sketch, not a calibrated alert.`;
});

/* ---------- checks ---------- */
function bars(el, items, label, max, W = 720) {
  const rh = 24, m = {l: 230, r: 120, t: 6}, H = m.t + items.length * rh + 8, svg = svgFor(el, W, H, label), xs = d3.scaleLinear([0, max], [m.l, W - m.r]);
  items.forEach((d, i) => { const y = m.t + i * rh;
    svg.append('text').attr('x', m.l - 8).attr('y', y + 15).attr('text-anchor', 'end').attr('font-size', 12).attr('fill', 'currentColor').text(d.label);
    svg.append('rect').attr('x', m.l).attr('y', y + 3).attr('width', Math.max(1, xs(d.value) - m.l)).attr('height', rh - 8).attr('fill', d.color || 'var(--series-1)');
    svg.append('text').attr('class', 'muted').attr('x', xs(d.value) + 6).attr('y', y + 15).attr('font-size', 12).text(d.text); });
}
dash.draw('stressBars', (el) => {
  const ch = rowsOf('checks'); if (!ch) return failed('checks') ? showFail(el) : null; done(el); el.replaceChildren();
  const d = ch.stress.test.filter((r) => r.effective > 0);
  bars(el, d.map((r) => ({label: `${r.mode} ${r.check.replace(/_/g, ' ')}`, value: r.own / r.effective, text: `${r.own} of ${r.effective}`,
    color: r.own / r.effective >= 0.9 ? 'var(--series-1)' : r.own / r.effective >= 0.5 ? 'var(--series-3)' : 'var(--series-4)'})), 'Share of forced errors the mode’s own check flags', 1);
  const weak = d.filter((r) => r.own / r.effective < 0.9).map((r) => `${r.mode} ${pct(r.own / r.effective)}`);
  setSummary(el, `Failure modes whose own check sees under 90% of forced errors: ${weak.join(', ') || 'none'}.`);
});
dash.draw('styleTable', (el) => {
  const ch = rowsOf('checks'); if (!ch) return; const sty = ch.styles.test, names = [...new Set(sty.map((r) => r.style))], modes = [...new Set(sty.map((r) => r.mode))];
  const head = el.closest('table').querySelector('thead tr'); head.replaceChildren();
  ['Failure mode', ...names].forEach((n, i) => { const th = document.createElement('th'); if (i) th.className = 'num'; th.textContent = n; head.appendChild(th); });
  el.replaceChildren(); modes.forEach((mo) => { const tr = document.createElement('tr'); tr.append(td(mo));
    names.forEach((n) => { const r = sty.find((q) => q.mode === mo && q.style === n); tr.append(td(r ? `${pct(r.caught / r.runs)} (${r.caught}/${r.runs})` : '—', 'num')); }); el.appendChild(tr); });
});
dash.draw('checkTable', (el) => {
  const ch = rowsOf('checks'); if (!ch) return; el.replaceChildren(); const f = (v) => (v == null ? '—' : pct(v));
  ch.diagnostics.forEach((r) => { const tr = document.createElement('tr'); tr.append(td(r.check.replace(/_/g, ' ')), td(r.mode), td(String(r.weight), 'num'), td(intf(r.fires), 'num'), td(intf(r.mode_runs), 'num'), td(f(r.precision), 'num'), td(f(r.recall), 'num')); el.appendChild(tr); });
});
dash.draw('decoyText', (el) => {
  const ch = rowsOf('checks'); if (!ch) return; const d = ch.decoys;
  el.textContent = `False alarms: ${d.false_positives} of ${d.runs} clean decoy runs (built to look like errors) are flagged by some check (${pct1(d.false_positive_rate)}); on ordinary clean runs, ${pct1(d.ordinary_clean_false_positive_rate)}.`;
});

/* ---------- effect of the error rate and risk-score separation ---------- */
dash.draw('prevalence', (el) => {
  const s = rowsOf('sensitivity'); if (!s) return failed('sensitivity') ? showFail(el) : null; done(el); el.replaceChildren();
  const key = budgetKey() === '5' ? '5%' : '10%', items = [];
  s.forEach((r) => { items.push({label: `${r.prevalence} of runs have an error, risk-based`, value: r[key].risk / r.errors, text: `${r[key].risk} of ${r.errors}`});
    items.push({label: `${r.prevalence} of runs have an error, random`, value: r[key].random / r.errors, text: `${r[key].random} of ${r.errors}`, color: 'var(--cds-chart-muted)'}); });
  bars(el, items, `Share of errors in the reviewed set at ${key} review, by error rate`, 1, 760);
  setSummary(el, `At ${key} review: ` + s.map((r) => `${r.prevalence} error rate, risk-based ${r[key].risk} of ${r.errors}, random ${r[key].random}`).join('; ') + '.');
});
dash.draw('scoreHist', (el) => {
  const s = rowsOf('scores'); if (!s) return failed('scores') ? showFail(el) : null; done(el); el.replaceChildren();
  const W = 640, H = 300, m = {l: 52, r: 12, t: 16, b: 52}, svg = svgFor(el, W, H, 'Number of runs at each risk score, errors and clean runs');
  const xs = d3.scaleBand(s.scores.map(String), [m.l, W - m.r]).padding(0.15), ys = d3.scaleSymlog([0, d3.max(s.clean) * 1.1], [H - m.b, m.t]).constant(5);
  axisStyle(svg.append('g').attr('transform', `translate(0,${H - m.b})`).call(d3.axisBottom(xs)));
  axisStyle(svg.append('g').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(ys).tickValues([0, 5, 20, 100, 500, 1500]).tickFormat(intf)));
  svg.append('text').attr('x', W / 2).attr('y', H - 8).attr('text-anchor', 'middle').attr('font-size', 11).text('Risk score (sum of the severities of the checks that fire)');
  const bw = xs.bandwidth() / 2;
  s.scores.forEach((v, i) => [[s.clean[i], 0, 'var(--cds-chart-muted)'], [s.errors[i], bw, 'var(--series-1)']].forEach(([n, off, col]) =>
    svg.append('rect').attr('x', xs(String(v)) + off).attr('width', bw).attr('y', ys(n)).attr('height', ys(0) - ys(n)).attr('fill', col)));
  svg.append('text').attr('x', m.l + 8).attr('y', m.t).attr('font-size', 11).attr('fill', 'var(--series-1)').text('■ runs with an error');
  svg.append('text').attr('x', m.l + 150).attr('y', m.t).attr('font-size', 11).attr('class', 'muted').text('■ clean runs');
  setSummary(el, 'Most clean runs score 0; runs with errors are spread over higher scores (log-like scale).');
});
