# AI Oversight QA Dashboard

Interactive dashboard for the capstone on human oversight of AI in wealth management. It compares
random sampling with risk-based review for catching high-impact errors from an AI advisor assistant.
**What is measured and what is assumed.** Measured on our generated runs: which runs carry an error
and which failure modes, every run's risk score (the weighted sum of the checks that fire), each
check's precision and recall, per-mode recall on the stress set, the four stale-price incidents and the
daily series. Assumed: the experiment's own assumption, that the reviewer catches every error in the
reviewed set (the catch-rate slider shows what-ifs below 100%). The only randomness is random sampling
and the tie-breaking among equal risk scores, simulated 500 times with a fixed seed. There is no
reviewer data.

Two drafts share the same data, code and styles:

| Draft | URL | What it is |
|---|---|---|
| A, lean | `lean/` | One page: verdict, four headline tiles, budget curve, misses by error type, a real incident, daily error share |
| B, full | `/` (root) | Seven tabs. The first, Summary, shows the same blocks as Draft A; the rest go deeper |

Old links keep working: `#register` opens the Failure-mode register tab, `#strategies` the Strategy comparison.

## Run it

- **On GitHub Pages:** Settings → Pages → Deploy from a branch → `main` / root. The full version is at
  `https://<your-username>.github.io/<repo>/`, the lean one at `.../lean/`.
- **Locally:** the pages load their data with `fetch`, so serve the folder rather than double-clicking
  the file: `python3 -m http.server`, then open http://localhost:8000 (or /lean/).

## What is where

| Path | What it is |
|---|---|
| `index.html` | Draft B: tabs and all fixed text |
| `lean/index.html` | Draft A: the one-page summary |
| `styles.css` | Theme colors (light and dark) and layout, shared by both drafts |
| `js/shared.js` | Shared by both drafts: formatting, Wilson intervals, sliders, verdict sentence, the Summary blocks |
| `js/app.js` | Draft B only: register, strategy detail, snowball graph, method tab, tabs |
| `js/dash-shim.js` | Loads `data/*.json` (listed in its script tag) and redraws on data, tab, slider or width change |
| `data/*.json` | The data behind every number and chart, written by the generator |
| `lib/d3.min.js` | d3 v7.9.0, included so the site works offline |
| `tools/build_dashboard_data.py` | Rebuilds `data/` from our generated runs (fixed random seed) |

## Definitions

- **High-impact error:** an injected error whose failure type has RPN ≥ `HIGH_IMPACT_RPN` (60, the
  Critical tier). Change it in one place, the generator, then regenerate.
- **Error type:** Reasoning, Planning or System execution, the step of the agent's workflow where
  the failure starts. Human review is not an error type; it is the control layer.
- **Errors missed:** never selected for review + reviewed but not caught.
- **Lopa's priority failure modes** (`LOPA_MODES`): calculation (C1, C2, C6), intent (I1, I2) and
  wrong tool (T1). Their counts are the real ones in the test split (not oversampled), so they are
  small: 46, 12 and 5 errors.
- **Team-added failure modes** (`TEAM_ADDED`): test cases the team added without editing the
  workbook. T1 "Wrong tool selected" (Planning, S4 L3 D4, RPN 48) is our own addition. It is
  injected but not high-impact while its RPN is below `HIGH_IMPACT_RPN`.
- **Percentages:** every displayed percentage is a displayed count ÷ its displayed denominator
  (`share()` in `js/shared.js`). Curves may plot unrounded means; text quoting them uses counts.

## The data

`tools/build_dashboard_data.py` reads the test split of `data/synthetic/runs` (errors, labels, risk
scores) and the stress set, then runs a seeded Monte Carlo (500 runs) with two stages: runs are
selected for review (at random, or best risk score first with ties broken at random) and reviewers
review them. Both strategies use the same reviewer model: a base catch rate lowered by fatigue, load
above team capacity, and plausible-looking answers. The errors and the scores never change between
runs; only the draws do, so the ranges come from random sampling, tie-breaking and the reviewer
model. Our 2,160 runs stand in for 5.4 days of LPL volume at 400 answers a day; that only sets the
reviewer's load and fatigue. Every assumption is a named constant at the top of the file, marked
`MEASURED` or `ASSUMPTION`; the Method tab lists them all.

| File | What it holds |
|---|---|
| `risks.json` | The test suite: scores, RPN, tier, error type or control layer; for agent failure modes the detection result measured on the stress set (H1 to H8 are illustrative) |
| `sim_grid.json` | Results for every review budget (2–30%) × reviewer catch rate (40–90%) × strategy, overall, by error type and by Lopa's mode; drives the sliders |
| `sim_meta.json` | Definitions, defaults, team capacity, Lopa's modes, share caught at team capacity (`at_capacity`), the best achievable share (`ceiling`) per catch rate, and the assumptions list |
| `snowball.json` | Stale-price case: outcome per strategy, time series, dependency graph |
| `quality.json` | 14 days of the random review slice (one fixed-seed run): raw rate, canaries caught / seen to date, reviewer sensitivity, the daily and 3-day pooled corrected estimates with 95% intervals, true rate, alert days under the current and old rule, and the 500-run evaluation of both rules |

Counts are whole-number means over the runs, with the middle 95% of runs as the range; by-type
counts are apportioned so they add up to the totals. Proportions measured from a sample use Wilson
intervals (`wilson()` in `js/shared.js`), never the normal approximation.

**Quality correction.** Each day `CANARY_PER_DAY` (4) of the 40 random reviews are seeded known errors.
Reviewer sensitivity = canaries caught ÷ canaries seen to date. Corrected error rate = raw rate in the
other 36 reviews ÷ sensitivity, capped at 100%; its 95% interval comes from `CORRECTION_DRAWS` (2,000)
draws of the two Beta posteriors.

**Quality alert rule.** No alert until `MIN_CANARIES_FOR_ALERT` (20) canaries have been seen. From then
on, errors found and reviews are pooled over a trailing `ALERT_WINDOW_DAYS` (3) window, corrected with
the cumulative sensitivity, and an alert fires on every day this pooled estimate is above a calibrated
limit T. An initial fixed 8% limit (`ALERT_LIMIT`) sat too close to the 6.5% baseline and produced about
58% false alarms before drift, so the limit was recalibrated to a stated false-alarm budget
(`ALERT_FALSE_ALARM_BUDGET`, 5%): T is the smallest limit at which at most 5% of 500 simulated runs
without drift raise any alert after the warm-up. T is evaluated on a separate set of 500 fresh runs with
drift (false alarms before drift, median days from drift start to the first alert after it, runs with
no such alert) and checked on a second fresh no-drift set; the drift runs are never used to choose T.
`quality.json` keeps the previous rules (pooled at 8%, and `ALERT_DAYS` days in a row at 8%) and their
numbers for comparison. The chart shows one fixed-seed run. All these runs are drawn after every other
output, so they change nothing else.

## Editing

- **Change a score:** edit `data/reference/test_catalogue.csv` and regenerate.
- **Change an assumption or the high-impact threshold:** edit the constants at the top of the
  generator, then regenerate.
- **Add or rescore a team-added failure mode:** edit `TEAM_ADDED` in the generator (and
  `LOPA_MODES` if it is a priority mode), then regenerate. Do not edit the workbook for these.
- **Change RPN tier thresholds:** `THRESHOLDS` in `js/shared.js` (the generator's `tier()` uses the same values).
- **Change wording:** `index.html`, `lean/index.html`, and the summary text in `js/shared.js`.
- **Regenerate the data** (from the repository root, after `generate`, `stress` and `evaluate`):
  `uv run python dashboard/tools/build_dashboard_data.py` (about 90 seconds).

## Regenerating the data

    uv run python dashboard/tools/build_dashboard_data.py      # strategy grid and register
    uv run python dashboard/tools/build_experiment_data.py     # checks, incidents, daily series, error-rate figure

The second needs the 5% and 20% runs for the error-rate figure (`pipeline.generate --rate-scale
0.0742` / `0.3125` into `runs_p05` / `runs_p20`, then `eval.evaluate` into `eval_p05` / `eval_p20`).
