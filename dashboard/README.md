# Dashboard

A static site (no build step) that shows what our experiment found: random sampling against
risk-based review of an AI advisor assistant, measured on our synthetic runs.

    python -m http.server --directory dashboard      # then open http://localhost:8000

## What is measured, what is assumed

Everything comes from our generated runs: which runs carry an error and which failure mode, every
run's risk score, per-check precision and recall, the stress set, the stale-snapshot incidents and
the daily series. The one assumption is the experiment's own (docs/decisions.md, 2026-11-13): at
review capacity K, the reviewer catches every error in the reviewed set. There is no reviewer model.
The only randomness is random sampling and the tie-breaking among equal risk scores, simulated 500
times with a fixed seed. Results are on the test split; train and validation are shown for comparison.

## Tabs

| Tab | Shows |
|---|---|
| Summary | Verdict, errors in the reviewed set against capacity, risk-score separation, results by error prevalence (5/10/20%), all three splits |
| Strategy comparison | Per group (error type, family, high-impact, Lopa's modes) at the chosen K, and severity captured |
| Checks | Per-mode recall on the stress set, recall by wording, per-check precision and recall, false alarms on clean runs |
| Snowball | The four stale-snapshot incidents in our runs: who gets reviewed, how fast, how many answers go out first |
| Quality over time | Daily error share over 180 days and a label-free monitor on the flagged share |
| Failure-mode register | The 31 modes with RPN, check, run counts and stress recall |
| Method & definitions | The experiment, definitions and limits |

## Files

| Path | Role |
|---|---|
| `index.html`, `styles.css`, `js/app.js` | The page and its charts; `js/dash-shim.js` loads the data files |
| `data/*.json` | `meta`, `capture`, `scores`, `sensitivity`, `checks`, `register`, `snowball`, `quality`; generated |
| `tools/build_dashboard_data.py` | Regenerates the data from `data/synthetic/` (about 3 minutes) |

Regenerate after changing the runs or the checks. The prevalence figure needs the 5% and 20% runs
(`pipeline.generate --rate-scale 0.0742 / 0.3125` into `runs_p05` / `runs_p20`, then `eval.evaluate`
into `eval_p05` / `eval_p20`).
