# Dashboard

A static site (no build step) that shows what our experiment found: random sampling against
risk-based review of an AI advisor assistant, measured on our synthetic runs. It also explains the
experiment for someone new to it (an about block on Summary, a "How we built it" section, glossary and limitations).
The layout is a left sidebar of sections with the review-capacity selector under it; charts are drawn
at their real pixel width so text stays one size at any window width.

    python -m http.server --directory dashboard      # then open http://localhost:8000

## What is measured, what is assumed

Everything comes from our generated runs: which runs carry an error and which failure mode, every
run's risk score, per-check precision and recall, the stress set, the stale-snapshot incidents and
the daily series. The one assumption is the experiment's own (docs/decisions.md, 2026-11-13): at
review capacity K, the reviewer catches every error in the reviewed set. There is no reviewer model.
The only randomness is random sampling and the tie-breaking among equal risk scores, simulated 500
times with a fixed seed. Results are on the test split; train and validation are shown for comparison.

No count is typed into the page: the text reads them from `data/meta.json` (`pipeline` block) and
the other data files, and the K selector's options come from `meta.capacities`.

## Sections (sidebar)

The dashboard presents the design of the QA and telemetry layer (decisions.md, 2026-12-09); the
risk-based vs random results are kept as a supporting evaluation on synthetic data.

| Section | Shows |
|---|---|
| Summary | The layer as a flow (run, trace, QA view, checks, risk score, queue and monitor) and six takeaways |
| What we log | The trace's spans (from the worked example), what to log beyond the defaults, the 39-field QA view with example values, what monitoring needs from client data (checks left at each logging level), and the worked D2 example |
| From the test suite to checks | How checks were derived, and every check with its mode, role, general rule vs fitted to our test errors, data needed and weight |
| Coverage and gaps | Wording-based modes that need a judge or a human; stress-set recall per mode, recall by wording, per-check diagnostics, false alarms |
| QA console (prototype) | An operator view of the test period: key figures, daily flagged share against the alert limit, top checks, flagged runs ranked by risk score with filters, and a run detail (question, answer, checks fired, tool calls). No hidden labels |
| Does prioritising work? | Risk-based vs random review at K = 5% and 10%, risk-score separation, prevalence sensitivity |
| Incidents | The stale-snapshot incidents and how the daily monitor did on them |
| Recommendations | Three statements for LPL |
| Failure-mode register, How we built the test data, Method & definitions | Reference; the test-data page shows the worked example from the generator's side |

## Files

| Path | Role |
|---|---|
| `index.html`, `styles.css`, `js/app.js` | The page and its charts; `js/dash-shim.js` loads the data files |
| `data/*.json` | `meta` (with the `pipeline` facts), `capture`, `scores`, `sensitivity`, `checks` (with check definitions, `fitted` and `data_level`), `register`, `snowball`, `quality`, `console` (flagged test runs for the console), `example` (the worked D2 run); generated |
| `tools/build_dashboard_data.py` | Regenerates the data from `data/synthetic/` (under a minute) |

## Regenerate

From the repository root, after the "Run everything" commands in `docs/roadmap.md` (households,
`generate`, `evaluate` for each split, `stress`):

    uv run python -m advisor_qa.pipeline.generate --rate-scale 0.0742 --out data/synthetic/runs_p05
    uv run python -m advisor_qa.eval.evaluate --runs data/synthetic/runs_p05 --out data/synthetic/eval_p05 --split test
    uv run python -m advisor_qa.pipeline.generate --rate-scale 0.3125 --out data/synthetic/runs_p20
    uv run python -m advisor_qa.eval.evaluate --runs data/synthetic/runs_p20 --out data/synthetic/eval_p20 --split test
    uv run python dashboard/tools/build_dashboard_data.py

The generator replaces every `*.json` in `dashboard/data/`; pass a folder as its argument to write
elsewhere. Generation is deterministic: regenerating from a fresh checkout reproduces the committed
files byte for byte. If you change a rate scale, update `SENSITIVITY_RATE_SCALES` in the generator
(the run manifests do not record it).
