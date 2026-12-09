# Roadmap: what is done and what is left

Last updated 2026-12-08. Decisions behind the finished work are in `decisions.md`; unresolved
questions are in `open_questions.md`.

## Status

| Piece | Where | Status |
|---|---|---|
| Trace schema (39 fields, 7 groups) and hidden `RunLabel` | `src/advisor_qa/schema/` | Done |
| Test catalogue (30 workbook modes D/C/I/O/S + team-added T1) | `data/reference/test_catalogue.csv` | **Done** (scores, `mapped_mutation`, `mapped_check`, `origin`) |
| Households, accounts, holdings, instruments | `src/advisor_qa/world/`, `data/reference/instruments.csv` | **Done** (SCF sampler, fixture HH-004217, checks, build command) |
| Calendar, market days, prices | `src/advisor_qa/world/prices.py`, `config/default.yaml` (`prices:`) | **Done** (synthetic prices, 180 trading days, fixture day pinned; spec in `price_simulator_spec.md`) |
| Date split (train / validation / test) | `calendar.csv` from the price layer | **Done** (contiguous blocks, test last, each with at least 5 stress days) |
| Household split | `src/advisor_qa/world/split.py`, `split_households.csv` | **Done** (60/20/20 seeded, fixture in train, diagonal with the date split) |
| Ground-truth portfolio impact | `src/advisor_qa/truth/` | **Done** (`Truth.impact`; fixture -$21,700 from the price layer) |
| Questions, mock tools, correct agent, clean traces | `src/advisor_qa/pipeline/` | **Done** (12 question kinds; our 15-tool inventory; funds estimated from proxies; `clean_run.json` is the generated fixture run) |
| Error injection and hidden labels | `src/advisor_qa/inject/` (one `modes_*.py` per family) | **Done** (30 workbook modes + team-added T1; setups follow the client workbook; placeholder rates and severity) |
| Run and label storage | `src/advisor_qa/store/` | **Done** (per-split JSONL of OTLP traces, labels, manifest) |
| OpenTelemetry traces and the QA view | `src/advisor_qa/otel/`, `src/advisor_qa/qa/` | **Done** (GenAI semconv v0.1.0, content capture on; the 39-field RunTrace is derived from spans) |
| Checks, risk score, evaluation at capacity K | `src/advisor_qa/checks/` (one `rules_*.py` per family; `disclosure.py`, `claims.py`), `scoring/`, `eval/` | **Done** (38 checks, weighted sum with the test suite's severities; disclosure, claim and feed-to-CRM reconciliation checks that work on any wording) |
| Base case and calibration | `pipeline/calibrate.py`, `config/default.yaml` (`injection:`) | **Done** (10% of runs carry an error; `rate_scale` found by bisection) |
| Stress set for per-mode recall | `pipeline/stress.py`, `eval/stress_report.py` | **Done** (40 forced runs per mode and split) |
| Dashboard | `dashboard/` | **Done** (everything from our runs: review at K = 5% and 10%, assuming the reviewer catches what they see, with no reviewer model; per-check definitions and results, the pipeline, glossary and caveats; `tools/build_dashboard_data.py`) |

## The work in brief
- **Data.** 750 households from the 2025 Survey of Consumer Finances, synthetic prices for 180
  trading days, and a ground-truth impact function checked by hand (weekends, leveraged compounding).
- **Pipeline.** Questions, 15 mock tools and a correct agent write OpenTelemetry traces; the 39-field
  QA view is derived from them. Clean runs carry benign noise, decoy wording and reworded disclosures.
- **Errors.** 31 failure modes (30 from LPL's workbook plus a wrong-tool mode) with varied size,
  partial application, varied wording and a hidden label that records whether the error took effect.
  10% of runs carry one: the base case from published error rates, set with `pipeline.calibrate`.
- **Checks.** 38, weighted by the workbook's severities. The ones that read wording were rebuilt to
  work on any wording: term-overlap disclosure, a claim detector (advice, forecast, tax, reassurance)
  and a feed-to-CRM reconciliation. A stress set gives per-mode recall. The dashboard shows the
  results (`dashboard/`).
- **Result.** On the test split risk review catches 207 of 213 errors at K = 10% (random: 21). The
  disclosure, claim and reconciliation checks flag none of 1,947 clean runs; two supporting signals
  flag about 5% of them. Read it as closer to an upper bound: we wrote both the errors and the
  checks, and no independent review is planned.
- **Decided against.** Asking Lopa for error rates or a tool inventory sign-off, severity tuning, an
  independent review, held-out mutation variants, a trained classifier (all in `decisions.md`).

## What the household layer gives you
`uv run python -m advisor_qa.world.build --n 750 --out data/synthetic/households` writes four CSVs
(`households`, `accounts`, `holdings`, `instruments`). Every holding has `account_id` and
`instrument_id`. Accounts have `type` (`taxable`, `ira`, `trust`, `401k_held_away`), `in_crm` and
`held_away`. Mutual funds are flagged `is_mutual_fund` and priced end-of-day (`end_of_day_nav`);
each has a `proxy_ticker` for an intraday estimate. Prices are **not** in this layer:
`reference_price` is a nominal number used only to turn dollars into share counts.
The fixture household HH-004217 is always included (known true impact -$21,700, -1.8%).
It needs the SCF file; see `data/README.md`.

## What the price layer gives you
`uv run python -m advisor_qa.world.prices --out data/synthetic/prices [--fred-dir data/raw/fred]`
writes `calendar.csv`, `prices_daily.csv`, `prices_published.csv`, `prices_latent.csv` (and an empty
`events.csv` hook for D4). **All prices are synthetic.** Every CSV starts with a `#` notice line, so
read them with `comment="#"` (`advisor_qa.world.prices.read_price_table`). In Python,
`build_prices(...)` returns a `PriceWorld` with `published_price`, `latent_value` and `prior_close`.
Mutual funds publish the previous day's NAV all day (the D1 setup); `latent_value` and
`prices_latent.csv` are for the truth function and injectors only, never checks or scoring (a test
enforces it). Without `--fred-dir` the bond yields are simulated. On the fixture day at 14:05 the
latent values give HH-004217 a true impact of exactly -$21,700.

## Run everything
```
uv run python -m advisor_qa.world.build --n 750 --out data/synthetic/households           # needs the SCF file
uv run python -m advisor_qa.pipeline.calibrate     # finds rate_scale for target_error_share (about 2 min)
uv run python -m advisor_qa.pipeline.generate      # about 4 minutes; 10,800 runs, about 340 MB
uv run python -m advisor_qa.eval.evaluate --split test                                     # report.md
uv run python -m advisor_qa.pipeline.stress        # 40 forced runs per mode and split, about 3 minutes
uv run python -m advisor_qa.eval.stress_report --split train      # per-mode recall
```
Add `--fred-dir data/raw/fred` to `generate` and `calibrate` to use real Treasury yields (otherwise
they are simulated). The SCF file is `SCFP2025.csv` in `data/raw/` (see `data/README.md`).
`injection.target_error_share` (10%) is the quantity to set; `injection.rate_scale` is what the
calibration finds (0.1426 now; 0.0742 gives 5%, 0.3125 gives 20%; the literal placeholders at
1.0 give 52%). Re-run `calibrate` after changing the households, questions, modes or exposure.

## Interfaces (settled 2026-11-20, see decisions.md)
1. **Price table**: `instrument_id`, date (and time for intraday), price. Mutual funds have one NAV
   per day. `PriceWorld` in Python; CSVs in `data/synthetic/prices/`.
2. **Truth function**: `Truth.impact(household_id, as_of, scope, since=None)` returns dollars and
   percent. `scope` is a list of account_ids; `since` gives week / month / year windows.
3. **Runs and labels**: `runs/{split}.jsonl` (one `RunTrace` per line), `labels/{split}.jsonl`
   (one `RunLabel` per line, keyed by `run_id`), `answers/{split}.jsonl`, `manifest.json`.

## What the runs give you
`advisor_qa.pipeline.generate` writes 10,800 runs (180 days x 60 questions) to
`data/synthetic/runs/`. Each day's questions use households from the same split as the date. The
fixture run (HH-004217, 2026-03-10 14:05) is always clean and equals `tests/fixtures/clean_run.json`.
`advisor_qa.eval.evaluate` writes `report.md`, `report.json` and `flags.csv` per split to
`data/synthetic/eval/<split>/`. Base case on the test split (2026-12-07; 2,160 runs, 213 with an
injected error = 9.9%; 13.8% of all runs flagged by at least one check). Read it as closer to an
upper bound than a neutral measurement (see "Known gaps" in open_questions.md):

| K | risk review catches | random review catches | lift |
|---|---|---|---|
| 5% (108 runs) | 108 of 213 (50.7%) | 11 (5.0%) | 10.1x |
| 10% (216 runs) | 207 of 213 (97.2%) | 21 (10.0%) | 9.7x |

At K = 5% review is at the ceiling (108 of 213). Of 1,425 clean decoy runs (benign wording, noise,
retries, reworded disclosures) 4.8% are flagged, all by two supporting signals
(`ambiguous_surname`, `pct_consistency`) and none by a disclosure, reconciliation or claim check;
of other clean runs 4.6%. The 2026-12-06 numbers (141 caught at K = 10%, 13.8% of decoys flagged)
are not comparable: most of the gain is that `tool_failure` no longer fires on retried requests
that succeeded, and the rest is the disclosure, claim and reconciliation checks (decisions.md,
2026-12-07).

## What is left
Roughly in order. Anyone can pick up any item.

1. ~~**Show Lopa (LPL) the team-added T1 and our tool inventory**~~ Dropped 2026-12-06 (decisions.md).
2. ~~**Per-mode failure rates and severity**~~ Dropped 2026-12-06: the overall share is set (10%,
   calibrated with `pipeline.calibrate`) and the split across modes and the severity formula stay
   as placeholders; a target error rate and feed error rates from LPL are not being pursued
   (decisions.md).
3. ~~**Hand-calculated tests for the truth function**~~ Done 2026-12-04 (`test_truth_hand.py`;
   weekend and holiday `as_of` now snap to the last close, see decisions.md). The simulator's
   leveraged compounding is checked too (`test_leveraged_compounding.py`).
4. **Make the evaluation honest** (the biggest gap): done so far are benign noise and decoys in
   clean runs and the `effective` flag (decisions.md, 2026-12-05), errors of varying size
   (2026-12-04, magnitudes), varied wording with pattern detection (2026-12-04, wording pools),
   disclosure checks and a claim detector that work on any wording, and a stress set for per-mode
   recall (2026-12-07). Still open: the weak spots the stress set shows that sentence structure cannot fix (implicit
   advice, tax and safety wording, the small C7 rounding slip; decisions.md, 2026-12-07). The
   largest, D2 partial drops, is fixed by reconciling the feed with the CRM. Held-out mutation
   variants are skipped. No independent review of the wording pools or the checks is planned
   (2026-12-06), so the results stay closer to an upper bound than a neutral measurement.
5. ~~**Risk score**~~ Closed 2026-12-06: the weights stay the severities of the client's test suite
   (the catalogue), and a trained scorer stays out of scope.
6. ~~**Rare modes**~~ Closed 2026-12-07: per-mode recall comes from the stress set, not from
   asking more questions (decisions.md).
7. ~~**Dashboard**~~ Done 2026-12-07: it reads our test split and stress set (decisions.md).
8. *Optional:* a language-model judge for the wording that sentence structure cannot catch
   (implicit advice, tax and safety claims).

## Definition of done for the dataset
- [x] About 750 households, ~180 market days, ~60 questions a day (`config/default.yaml`).
- [x] Every run has a trace and a label; the same seed gives identical output
  (`tests/integration/test_determinism.py`).
- [x] All 31 failure modes (30 from the workbook + T1) have a mutation and a label (each is
  tested to change its run and to be caught by its check).
- [x] The date and household splits are fixed before any checks are tuned (checks were tuned on
  train; the test split was used only for the report).
- [x] Failure rates: the overall share is 10%, from published rates; the split across modes and
  the severity formula stay as placeholders (decisions.md, 2026-12-06).
