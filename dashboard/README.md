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

| Section | Shows |
|---|---|
| Summary | Verdict; errors in the reviewed set at K = 5% and 10%; risk-score separation; results by error prevalence (5/10/20%); all three splits; the effective-error result; an about block at the top and a "Reading the numbers" card at the bottom |
| Strategy comparison | Per group (error type, family, high-impact, client priority modes) at the chosen K, and severity captured |
| Checks | Per-mode recall on the stress set, recall by wording, and one table of every check: its definition (docstring), mode, role, weight, fires, precision and recall; false alarms on clean runs |
| Snowball | The four stale-snapshot incidents in our runs: who gets reviewed, how fast, how many answers go out first |
| Quality over time | Daily error share over 180 days and a label-free monitor on the flagged share |
| Failure-mode register | The 31 modes with RPN, check, run counts and stress recall |
| How we built it | The pipeline as a diagram (stage, one line, module) and a short section per stage |
| Method & definitions | The experiment, a glossary and the caveats |

## Files

| Path | Role |
|---|---|
| `index.html`, `styles.css`, `js/app.js` | The page and its charts; `js/dash-shim.js` loads the data files |
| `data/*.json` | `meta` (with the `pipeline` facts), `capture`, `scores`, `sensitivity`, `checks` (with check definitions), `register`, `snowball`, `quality`; generated |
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
