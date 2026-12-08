/*
 * shared.js
 * Everything both drafts use: number formatting, Wilson intervals, chart helpers, the slider
 * state, and the Summary blocks (verdict, headline tiles, budget curve, misses by error type,
 * snowball over time, quality over time). Draft A (lean/index.html) is the Summary on its own;
 * Draft B (index.html) shows the same blocks, condensed, on its first tab. Because both pages draw
 * from these functions, their numbers cannot drift apart.
 *
 * Definitions such as the high-impact threshold come from data/sim_meta.json, which the generator
 * writes (tools/generate_sample_data.py). Nothing here hard-codes a result.
 *
 * Percentages: every displayed percentage is a displayed integer count / the displayed denominator
 * (share()). Plotted curves may use unrounded means; text quoting them uses the counts.
 */

/* ---------- formatting ---------- */
const pct = d3.format('.0%');
const pct1 = d3.format('.1%');
const num1 = d3.format(',.1f');
const intf = d3.format(',');
/** The one way to show a percentage of counts: displayed count / displayed denominator. */
function share(count, den) { return den ? pct(count / den) : '—'; }
const METHODS = ['Random sampling', 'Risk-based'];
const ERROR_TYPES = ['Reasoning', 'Planning', 'System execution'];

/* RPN tiers for the register. The high-impact threshold is separate and comes from sim_meta.json. */
const THRESHOLDS = {critical: 60, high: 36, medium: 18};
const MAX_RPN = 125;

/** Wilson score interval for k successes in n trials (95% by default). Never the normal/CLT one. */
function wilson(k, n, z = 1.959964) {
  if (!n) return [0, 1];
  const p = k / n, den = 1 + z * z / n;
  const mid = (p + z * z / (2 * n)) / den;
  const half = z * Math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den;
  return [Math.max(0, mid - half), Math.min(1, mid + half)];
}
/** "95% range 3–9" for a [mean, lo, hi] triple from the simulation. */
function rangeText(t, unit = '') {
  if (!t) return '';
  const hi = t[2] == null ? 'no upper bound' : intf(t[2]) + unit;
  return `95% range ${intf(t[1])}${unit}–${hi}`;
}

/* ---------- colors ---------- */
const TIER_FILL = {Critical: 'var(--tier-critical)', High: 'var(--tier-high)', Medium: 'var(--tier-medium)', Low: 'var(--tier-low)'};
const METHOD_FILL = {'Risk-based': 'var(--series-1)', 'Random sampling': 'var(--cds-chart-muted)'};
const METHOD_DASH = {'Risk-based': null, 'Random sampling': '6 4'};
const OUTCOME_FILL = {caught: 'var(--outcome-caught)', reviewed_not_caught: 'var(--outcome-rnc)', never_selected: 'var(--outcome-never)'};
const OUTCOME_SW = {caught: 'o-caught', reviewed_not_caught: 'o-rnc', never_selected: 'o-never'};
const OUTCOME_LABEL = {caught: 'Caught', reviewed_not_caught: 'Reviewed but not caught', never_selected: 'Never selected for review'};
const AREA_FILL = {'System execution': 'var(--series-1)', 'Reasoning': 'var(--series-2)', 'Planning': 'var(--series-3)', 'Control layer (human review)': 'var(--series-4)'};

/* ---------- DOM and chart helpers ---------- */
function rowsOf(id) { const d = dash.data(id); return d.status === 'ok' ? d.data : null; }
function failed(id) { return dash.data(id).status === 'error'; }
function showFail(el) { const f = document.createElement('div'); f.className = 'qa-fail'; f.textContent = 'Failed to load'; el.replaceChildren(f); }
function done(el) { el.classList.remove('dash-skeleton'); }
function textWidth(svg, strings, size) {
  const t = svg.append('text').attr('font-size', size || 12).style('visibility', 'hidden');
  let w = 0; strings.forEach((s) => { t.text(s); w = Math.max(w, t.node().getComputedTextLength()); });
  t.remove(); return w;
}
function tipFor(el) {
  const tip = document.createElement('div'); tip.className = 'qa-tip'; tip.hidden = true; el.appendChild(tip);
  return {
    show(event, head, lines) {
      const h = document.createElement('div'); h.className = 't-head'; h.textContent = head;
      const rows = lines.map(([sw, text]) => { const r = document.createElement('div'); r.className = 't-row';
        if (sw) { const s = document.createElement('i'); s.className = 'qa-sw'; s.style.background = sw; r.appendChild(s); }
        r.appendChild(document.createTextNode(text)); return r; });
      tip.replaceChildren(h, ...rows); tip.hidden = false;
      const box = el.getBoundingClientRect(); const tw = tip.offsetWidth, th = tip.offsetHeight;
      let x = event.clientX - box.left + 12, y = event.clientY - box.top + 12;
      if (x + tw > el.clientWidth) x = Math.max(0, event.clientX - box.left - tw - 12);
      if (y + th > el.clientHeight + 40) y = Math.max(0, event.clientY - box.top - th - 12);
      tip.style.left = x + 'px'; tip.style.top = y + 'px';
    },
    hide() { tip.hidden = true; },
  };
}
function pill(text, cls) { const s = document.createElement('span'); s.className = 'qa-pill ' + cls; s.textContent = text; return s; }
function badge() { const s = document.createElement('span'); s.className = 'qa-badge'; s.textContent = 'Illustrative'; return s; }
function td(content, cls) { const c = document.createElement('td'); if (cls) c.className = cls; if (content instanceof Node) c.appendChild(content); else c.textContent = content; return c; }
function svgFor(el, W, H, label) {
  return d3.select(el).append('svg').attr('width', '100%').attr('viewBox', `0 0 ${W} ${H}`).attr('role', 'img').attr('aria-label', label);
}
/** Writes the plain-language text summary that sits under each chart. */
function setSummary(el, text) {
  const card = el.closest('.qa-card'); const s = card && card.querySelector('.qa-chart-summary');
  if (s) s.textContent = text;
}
function axisStyle(g) { return g.attr('font-size', null).attr('font-family', null); }
/** Shows the card's fallback legend only when the chart is too narrow for its direct labels. */
function fallbackLegend(el, show) {
  const lg = el.closest('.qa-card') && el.closest('.qa-card').querySelector('.qa-legend[data-fallback]');
  if (lg) lg.hidden = !show;
}

/* "i" info popovers are native <details>: click, Enter or Space toggles them. Escape or a click
   elsewhere closes them, and focus returns to the "i" button. */
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape') return;
  document.querySelectorAll('details.qa-info[open]').forEach((d) => {
    const had = d.contains(document.activeElement); d.open = false; if (had) d.querySelector('summary').focus();
  });
});
document.addEventListener('click', (e) => {
  document.querySelectorAll('details.qa-info[open]').forEach((d) => { if (!d.contains(e.target)) d.open = false; });
});

/* ---------- data access and the slider state ---------- */
dash.calc('grid_index', {inputs: ['sim_grid'], fn: (grid) => new Map(grid.map((c) => [`${c.method}|${c.budget}|${c.catch_rate}`, c]))});

const view = {budget: null, catch: null};
function meta() { return rowsOf('sim_meta'); }
function settings() {
  const m = meta(); if (!m) return null;
  if (view.budget == null) { view.budget = m.default_budget; view.catch = m.default_catch_rate; }
  return view;
}
function cellFor(method, budget, rate) { const idx = rowsOf('grid_index'); return idx ? idx.get(`${method}|${budget}|${rate}`) : null; }
function current() {
  const s = settings(); if (!s) return null;
  const r = cellFor('Random sampling', s.budget, s.catch), k = cellFor('Risk-based', s.budget, s.catch);
  return r && k ? {random: r, risk: k, budget: s.budget, catch: s.catch} : null;
}
function hiLabel(m) {
  const tierNote = m.high_impact_rpn === THRESHOLDS.critical ? ', the Critical tier' : '';
  return `RPN ≥ ${m.high_impact_rpn}${tierNote}`;
}
/** Error type with the largest share of high-impact errors missed under risk-based review. */
function weakSpot(cell) {
  return ERROR_TYPES.map((t) => { const b = cell.by_type[t].hi; return {type: t, missed: b.missed[0], injected: b.injected[0], share: b.injected[0] ? b.missed[0] / b.injected[0] : 0}; })
    .sort((a, b) => b.share - a.share)[0];
}

/* Sliders: every [data-slider] input on the page shares one state. Budget is 2–30%; the catch rate
   steps through the rates precomputed in sim_grid.json. */
document.addEventListener('input', (e) => {
  const inp = e.target.closest && e.target.closest('[data-slider]'); if (!inp) return;
  const m = meta(); if (!m) return;
  if (inp.dataset.slider === 'budget') view.budget = Number(inp.value);
  else view.catch = m.catch_rates[Number(inp.value)];
  dash.refresh();
});
document.addEventListener('click', (e) => {
  const b = e.target.closest && e.target.closest('[data-reset]'); if (!b) return;
  const m = meta(); if (!m) return;
  view.budget = m.default_budget; view.catch = m.default_catch_rate; dash.refresh();
});
dash.draw('slider', (el) => {
  const m = meta(), s = settings(); if (!m) return;
  const out = el.closest('label').querySelector('output');
  if (el.dataset.slider === 'budget') {
    el.min = m.budgets[0]; el.max = m.budgets[m.budgets.length - 1]; el.step = 1; el.value = s.budget;
        out.textContent = `${s.budget}% of runs`;
    el.setAttribute('aria-valuetext', `${s.budget} percent of runs reviewed`);
  } else {
    el.min = 0; el.max = m.catch_rates.length - 1; el.step = 1; el.value = m.catch_rates.indexOf(s.catch);
    out.textContent = pct(s.catch);
    el.setAttribute('aria-valuetext', `${pct(s.catch)} reviewer catch rate`);
  }
  el.disabled = false;
});
dash.draw('hiRuleText', (el) => { const m = meta(); if (m) el.textContent = hiLabel(m); });

/* ---------- verdict ---------- */
/* One sentence, at most 25 words. The weak spot and the snowball result are shown by their own blocks. */
dash.draw('verdict', (el) => {
  const c = current(); if (!c) return;
  done(el);
  const n = c.risk.hi.injected[0], rk = c.risk.hi.caught[0], rr = c.random.hi.caught[0];
  const most = c.risk.hi.missed[0] > n / 2 ? 'both miss most' : 'risk-based misses fewer than half';
  el.textContent = `At a ${c.budget}% review budget, risk-based review catches ${share(rk, n)} of high-impact errors versus ${share(rr, n)} for random sampling; ${most}. The reviewer is assumed to catch every error they see.`;
});

/* ---------- headline tiles ---------- */
const TILE = {
  caught: (cell) => ({v: cell.hi.caught[0], p: share(cell.hi.caught[0], cell.hi.injected[0]), r: rangeText(cell.hi.caught)}),
  missed: (cell) => ({v: cell.hi.missed[0], p: share(cell.hi.missed[0], cell.hi.injected[0]), r: `${cell.hi.never_selected[0]} never selected, ${cell.hi.reviewed_not_caught[0]} reviewed but not caught · ${rangeText(cell.hi.missed)}`}),
  precision: (cell) => ({v: Math.round(100 * cell.all.caught[0] / cell.reviewed), p: '', r: `${cell.all.caught[0]} errors in ${intf(cell.reviewed)} reviews`}),
  allcaught: (cell) => ({v: cell.all.caught[0], p: share(cell.all.caught[0], cell.all.injected[0]), r: rangeText(cell.all.caught)}),
};
dash.draw('tile', (el) => {
  const c = current(); if (!c) return;
  const method = el.dataset.m, cell = method === 'Risk-based' ? c.risk : c.random;
  let v, p, r;
  {
    ({v, p, r} = TILE[el.dataset.tile](cell));
  }
  done(el);
  el.querySelector('.v').textContent = v == null ? '—' : intf(v);
  el.querySelector('.p').textContent = p;
  el.querySelector('.r').textContent = r;
  el.title = `${method}: ${r}`;
});
/* Tile sub-lines: at most 5 words; the longer description is in the title (hover) text. */
dash.draw('hiN', (el) => {
  const c = current(), m = meta(); if (!c) return;
  el.textContent = `of ${c.risk.hi.injected[0]} injected`;
  el.title = `of ${c.risk.hi.injected[0]} injected high-impact errors (${hiLabel(m)})`;
});
dash.draw('precN', (el) => { el.textContent = 'out of every 100 reviewed'; });
dash.draw('allN', (el) => {
  const c = current(); if (!c) return;
  el.textContent = `of ${c.risk.all.injected[0]} injected`;
  el.title = `of ${c.risk.all.injected[0]} injected errors, all failure types`;
});

/* ---------- detection vs budget ---------- */
dash.draw('curve', (el) => {
  if (failed('sim_grid')) return showFail(el);
  const s = settings(), m = meta(), idx = rowsOf('grid_index'); el.replaceChildren(); if (!idx || !m) return; done(el);
  const W = el.clientWidth, H = el.classList.contains('tall') ? 300 : 260, top = 22, bottom = 30;
  const series = ['Risk-based', 'Random sampling'].map((name) => ({name, color: METHOD_FILL[name], dash: METHOD_DASH[name],
    pts: m.budgets.map((b) => { const c = idx.get(`${name}|${b}|${s.catch}`); return {budget: b, v: c.hi.share_caught[0], lo: c.hi.share_caught[1], hi: c.hi.share_caught[2], caught: c.hi.caught, n: c.hi.injected[0]}; })}));
  const svg = svgFor(el, W, H, 'Line chart: share of high-impact errors caught by review budget, for each strategy');
  const ymax = Math.min(1, Math.ceil((d3.max(series, (x) => d3.max(x.pts, (p) => p.hi)) || 0.1) * 10) / 10);
  const left = Math.ceil(textWidth(svg, [pct(ymax), '0%'], 11)) + 10;
  const right = W < 480 ? 12 : Math.ceil(textWidth(svg, ['Random sampling', 'Risk-based'], 12)) + 14;
  fallbackLegend(el, W < 480);
  const x = d3.scaleLinear([m.budgets[0], m.budgets[m.budgets.length - 1]], [left, W - right]);
  const y = d3.scaleLinear([0, ymax], [H - bottom, top]);
  axisStyle(svg.append('g').attr('transform', `translate(0,${H - bottom})`).call(d3.axisBottom(x).tickValues([2, 10, 20, 30]).tickFormat((d) => d + '%').tickSize(0).tickPadding(8)));
  axisStyle(svg.append('g').attr('transform', `translate(${left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(pct).tickSize(-(W - right - left))));
  // team capacity
  const capB = m.team_capacity / m.outputs_per_day * 100;
  if (capB <= x.domain()[1]) {
    svg.append('line').attr('x1', x(capB)).attr('x2', x(capB)).attr('y1', top).attr('y2', H - bottom).style('stroke', 'var(--cds-chart-reference)').attr('stroke-dasharray', '2 3');
    svg.append('text').attr('class', 'muted').attr('x', x(capB) + 4).attr('y', H - bottom - 6).attr('font-size', 11).text(`team capacity (${m.team_capacity}/day)`);
  }
  const area = d3.area().x((d) => x(d.budget)).y0((d) => y(d.lo)).y1((d) => y(d.hi));
  const line = d3.line().x((d) => x(d.budget)).y((d) => y(d.v));
  series.forEach((sr) => {
    svg.append('path').datum(sr.pts).attr('d', area).style('fill', sr.color).style('fill-opacity', 0.13);
    svg.append('path').datum(sr.pts).attr('d', line).style('fill', 'none').style('stroke', sr.color).attr('stroke-width', 2).attr('stroke-dasharray', sr.dash).attr('stroke-linecap', 'round');
  });
  // current budget marker
  svg.append('line').attr('x1', x(s.budget)).attr('x2', x(s.budget)).attr('y1', top).attr('y2', H - bottom).style('stroke', 'var(--color-fg)').attr('stroke-width', 1);
  svg.append('text').attr('x', x(s.budget)).attr('y', top - 8).attr('text-anchor', x(s.budget) > W - 120 ? 'end' : 'middle').attr('font-size', 11).text(`current: ${s.budget}%`);
  series.forEach((sr) => { const p = sr.pts.find((q) => q.budget === s.budget);
    svg.append('circle').attr('cx', x(s.budget)).attr('cy', y(p.v)).attr('r', 4.5).style('fill', sr.color).style('stroke', 'var(--color-panel)').attr('stroke-width', 2); });
  if (W >= 480) {
    const ends = series.map((sr) => ({y: y(sr.pts[sr.pts.length - 1].v), text: sr.name}));
    if (Math.abs(ends[0].y - ends[1].y) < 16) ends[1].y = ends[0].y + 16;
    ends.forEach((e) => svg.append('text').attr('x', W - right + 8).attr('y', e.y).attr('dy', '0.35em').attr('font-size', 12).text(e.text));
  }
  const tip = tipFor(el);
  const dots = series.map((sr) => svg.append('circle').attr('r', 4).style('fill', sr.color).style('display', 'none'));
  svg.append('rect').attr('x', left).attr('y', top).attr('width', W - right - left).attr('height', H - bottom - top).style('fill', 'transparent')
    .on('mousemove', (e) => {
      const [mx] = d3.pointer(e); const b = Math.round(Math.max(x.domain()[0], Math.min(x.domain()[1], x.invert(mx))));
      series.forEach((sr, i) => { const p = sr.pts.find((q) => q.budget === b); dots[i].attr('cx', x(b)).attr('cy', y(p.v)).style('display', null); });
      tip.show(e, `Review ${b}% of answers (${Math.round(m.outputs_per_day * b / 100)} a day)`, series.map((sr) => { const p = sr.pts.find((q) => q.budget === b);
        return [sr.color, `${sr.name}: ${share(p.caught[0], p.n)} (${p.caught[0]} of ${p.n}; 95% range ${pct(p.lo)}–${pct(p.hi)})`]; }));
    })
    .on('mouseleave', () => { tip.hide(); dots.forEach((d) => d.style('display', 'none')); });
  const at = (name) => series.find((q) => q.name === name).pts.find((q) => q.budget === s.budget);
  const peak = series[0].pts.reduce((a, b) => (b.caught[0] > a.caught[0] ? b : a));
  const atS = (name) => { const p = at(name); return `${share(p.caught[0], p.n)} (${p.caught[0]} of ${p.n})`; };
  setSummary(el, `At ${s.budget}% budget, risk-based review catches ${atS('Risk-based')} of high-impact errors and random sampling ${atS('Random sampling')}. ` +
    `Risk-based review peaks at ${share(peak.caught[0], peak.n)} (${peak.caught[0]} of ${peak.n}) near ${peak.budget}%; above the team's capacity of ${m.team_capacity} reviews a day (${num1(capB)}% budget) each review gets less careful, so more budget stops helping. Shaded bands are the middle 95% of ${m.n_runs} simulated runs.`);
});

/* ---------- misses by error type ---------- */
let hatchSeq = 0;
dash.draw('byType', (el) => {
  const c = current(); el.replaceChildren(); if (!c) return; done(el);
  const ws = weakSpot(c.risk);
  const segs = ['caught', 'reviewed_not_caught', 'never_selected'];
  const W = el.clientWidth, barH = 18, gap = 4, headH = 22, groupGap = 18;
  const groupH = headH + 2 * barH + gap;
  const H = ERROR_TYPES.length * (groupH + groupGap) + 4;
  const svg = svgFor(el, W, H, 'Stacked bar chart: high-impact errors by error type, split into caught, reviewed but not caught, and never selected, for each strategy');
  const left = Math.ceil(textWidth(svg, METHODS, 12)) + 10;
  const right = Math.ceil(textWidth(svg, ['missed 00 of 00'], 12)) + 10;
  // diagonal hatch for "reviewed, not caught" (id unique per drawing: hidden tabs keep their SVGs)
  const hatchId = `qa-hatch-${++hatchSeq}`;
  const pat = svg.append('defs').append('pattern').attr('id', hatchId).attr('patternUnits', 'userSpaceOnUse').attr('width', 6).attr('height', 6).attr('patternTransform', 'rotate(45)');
  pat.append('rect').attr('width', 6).attr('height', 6).style('fill', OUTCOME_FILL.reviewed_not_caught);
  pat.append('line').attr('x1', 0).attr('y1', 0).attr('x2', 0).attr('y2', 6).style('stroke', 'var(--outcome-hatch)').attr('stroke-width', 2.5);
  const segFill = (sg) => (sg === 'reviewed_not_caught' ? `url(#${hatchId})` : OUTCOME_FILL[sg]);
  const maxN = d3.max(ERROR_TYPES, (t) => c.risk.by_type[t].hi.injected[0]) || 1;
  const x = d3.scaleLinear([0, maxN], [left, W - right]);
  const tip = tipFor(el);
  ERROR_TYPES.forEach((t, gi) => {
    const gy = gi * (groupH + groupGap);
    const isWeak = t === ws.type;
    if (isWeak) svg.append('rect').attr('x', 0.5).attr('y', gy - 4).attr('width', W - 1).attr('height', groupH + 8).attr('rx', 6).style('fill', 'none').style('stroke', 'var(--color-weak)').attr('stroke-width', 1.5);
    const head = svg.append('text').attr('x', 6).attr('y', gy + 14).attr('font-size', 13).attr('font-weight', 600).text(t);
    if (isWeak) head.append('tspan').style('fill', 'var(--color-weak)').attr('font-weight', 600).text('  ⚠ Weak spot');
    METHODS.forEach((mth, mi) => {
      const b = (mth === 'Risk-based' ? c.risk : c.random).by_type[t].hi;
      const yy = gy + headH + mi * (barH + gap);
      svg.append('text').attr('x', left - 8).attr('y', yy + barH / 2).attr('dy', '0.35em').attr('text-anchor', 'end').attr('font-size', 12).text(mth);
      let acc = 0;
      segs.forEach((sg) => {
        const v = b[sg][0]; if (!v) return;
        svg.append('rect').attr('class', 'grow').attr('x', x(acc)).attr('y', yy).attr('width', Math.max(0, x(acc + v) - x(acc) - 2)).attr('height', barH).attr('rx', 3).style('fill', segFill(sg))
          .on('mousemove', (e) => tip.show(e, `${t} · ${mth}`, segs.map((q) => [OUTCOME_FILL[q], `${OUTCOME_LABEL[q]}: ${b[q][0]} (${rangeText(b[q])})`]))).on('mouseleave', () => tip.hide());
        acc += v;
      });
      svg.append('text').attr('class', 'muted').attr('x', x(acc) + 6).attr('y', yy + barH / 2).attr('dy', '0.35em').attr('font-size', 12).text(`missed ${b.missed[0]} of ${b.injected[0]}`);
    });
  });
  const lines = ERROR_TYPES.map((t) => { const r = c.random.by_type[t].hi, k = c.risk.by_type[t].hi;
    return `${t}: risk-based misses ${k.missed[0]} of ${k.injected[0]} (${k.never_selected[0]} never selected, ${k.reviewed_not_caught[0]} reviewed but not caught); random misses ${r.missed[0]}.`; });
  setSummary(el, `${ws.type} is the weak spot. ` + lines.join(' '));
});

/* ---------- the Summary markup (static text only; every number is filled in by the draws above) ---------- */
/** "i" button that opens the method and caveat text for one chart. */
function infoHTML(title, html) {
  return `<details class="qa-info"><summary aria-label="How to read this: ${title}" title="How to read this">i</summary><div class="qa-info-pop">${html}</div></details>`;
}
const QUALITY_INFO = `<p>Each day <b data-draw="qVal" data-k="slice">—</b> answers are reviewed at random. <b data-draw="qVal" data-k="canary_per_day">—</b> of them are seeded known errors (canaries), drawn from the same error mix and reviewed the same way, so reviewers cannot tell them apart.</p>
    <p>The estimate is corrected for reviewer misses: the error rate in the other <b data-draw="qVal" data-k="real_per_day">—</b> reviews divided by the share of canaries caught so far, capped at 100%. Lines are 95% intervals; early-day intervals are wide because few canaries have been seen. Hollow dots are the raw observed rate.</p>
    <p>Trade-off: this many canaries is more than the suite's 1 in 50, so the reviewer catch rate can be estimated, but fewer real answers get reviewed.</p>
    <p>Alert rule: once at least <b data-draw="qVal" data-k="min_canaries_for_alert">—</b> canaries have been seen, errors found over the last <b data-draw="qVal" data-k="window_days">—</b> days are pooled and corrected the same way (thin line). An alert fires on any day this pooled estimate is above the calibrated limit. The dashed line is the true error rate, known only in the simulation.</p>
    <p>The chart shows one illustrative run (fixed seed). <span data-draw="qEval">—</span></p>`;
const SUMMARY_INFO = {
  curve: `<p>Share of injected high-impact errors that reviewers catch. High-impact means <b data-draw="hiRuleText">—</b>.</p>
    <p>Bands show the middle 95% of simulated runs; the vertical line marks the budget set above.</p>
    <p>The thin dotted line is the team's daily capacity; past it, reviews get less careful, so more budget stops helping.</p>`,
  byType: `<p>Each bar splits the high-impact errors of one type into caught, reviewed but not caught, and never selected for review. Errors missed = never selected + reviewed but not caught.</p>
    <p>The weak spot (red outline) is the type risk-based review misses most often.</p>`,
  snowTime: `<p>One stale fund price (test D1) feeds every answer about that fund. Both strategies act at about the same time. Random sampling fixes each catch as a one-off; only risk-based review links the clustered freshness flags to the feed, identifies the root cause and blocks later answers.</p>
    <p>The stale feed starts at 0h. Lines are averages over simulated days; bands are the middle 95%.</p>`,
  quality: QUALITY_INFO,
};
const OUTCOME_LEGEND = `<div class="qa-legend">${['caught', 'reviewed_not_caught', 'never_selected'].map((k) => `<span><i class="qa-sw ${OUTCOME_SW[k]}"></i>${{caught: 'Caught', reviewed_not_caught: 'Reviewed, not caught', never_selected: 'Never selected'}[k]}</span>`).join('')}</div>`;
function summaryHTML(mode) {
  const lean = mode === 'lean';
  const tile = (label, key, sub) => `
    <div class="qa-kpi qa-tile">
      <span class="qa-kpi-label">${label}</span>
      <dl class="qa-tile-vals">
        ${METHODS.map((m) => `<div class="qa-tile-row dash-skeleton" data-draw="tile" data-tile="${key}" data-m="${m}"><dt><i class="qa-sw thin" style="background:${METHOD_FILL[m]}"></i>${m === 'Random sampling' ? 'Random' : m}</dt><dd class="v">—</dd><dd class="p"></dd><dd class="r sr-only"></dd></div>`).join('')}
      </dl>
      <span class="qa-kpi-sub" data-draw="${sub}">—</span>
    </div>`;
  const sliders = `
    <div class="qa-sliders" role="group" aria-label="What-if settings">
      <label class="qa-slider"><span>Review budget <output>—</output></span><input type="range" data-draw="slider" data-slider="budget" disabled></label>
      <label class="qa-slider"><span>Reviewer catch rate <output>—</output></span><input type="range" data-draw="slider" data-slider="catch" disabled></label>
      <button class="qa-chip" type="button" data-reset>Reset</button>
    </div>`;
  const card = (id, title, draw, legend = '', tall = lean) => `
    <div class="qa-card" id="${id}">
      <div class="qa-titlerow"><h2>${title}</h2>${infoHTML(title, SUMMARY_INFO[draw])}</div>
      ${legend}
      <div class="qa-chart dash-skeleton${tall ? ' tall' : ''}" data-draw="${draw}"${draw === 'byType' ? ' style="min-height:0"' : ''}></div>
      <p class="qa-chart-summary"></p>
      ${draw === 'quality' ? `<div class="sr-only"><table><caption>Daily quality estimate</caption>${QUALITY_HEAD}<tbody data-draw="qualityTable"></tbody></table></div>` : ''}
    </div>`;
  // Fallback legends appear only when the chart is too narrow for its direct labels.
  const legendM = `<div class="qa-legend" data-fallback hidden><span><i class="qa-sw thin" style="background:${METHOD_FILL['Risk-based']}"></i>Risk-based (solid)</span><span><i class="qa-sw thin" style="background:${METHOD_FILL['Random sampling']}"></i>Random sampling (dashed)</span></div>`;
  const legendO = OUTCOME_LEGEND;
  const legendS = `<div class="qa-legend" data-fallback hidden><span><i class="qa-sw thin" style="background:var(--color-fg-muted)"></i>Affected answers so far</span><span><i class="qa-sw thin" style="background:${METHOD_FILL['Risk-based']}"></i>Risk-based finds it</span><span><i class="qa-sw thin" style="background:${METHOD_FILL['Random sampling']}"></i>Random finds it</span></div>`;
  const legendQ = `<div class="qa-legend" data-fallback hidden><span><i class="qa-sw" style="background:var(--series-4);border-radius:50%"></i>Day with a stale-price incident</span></div>`;
  return `
    <p class="qa-verdict dash-skeleton" data-draw="verdict">—</p>
    ${sliders}
    <div class="qa-kpis qa-tiles">
      ${tile('High-impact errors caught', 'caught', 'hiN')}
      ${tile('High-impact errors missed', 'missed', 'hiN')}
      ${tile('Errors found per 100 reviews', 'precision', 'precN')}
      ${tile('All errors caught', 'allcaught', 'allN')}
    </div>
    <div class="${lean ? 'qa-stack' : 'qa-grid'}">
      ${card('s-curve', 'High-impact errors caught vs budget', 'curve', legendM)}
      ${card('s-type', 'Missed high-impact errors by type', 'byType', legendO, false)}
    </div>
    <div class="${lean ? 'qa-stack' : 'qa-grid'}">
      ${card('s-snow', 'A real stale-price incident in our runs', 'incChart', legendS)}
      ${card('s-quality', 'Share of runs with an error, each day', 'dailyRate', legendQ)}
    </div>`;
}
document.querySelectorAll('[data-summary-root]').forEach((root) => { root.innerHTML = summaryHTML(root.dataset.mode); });
