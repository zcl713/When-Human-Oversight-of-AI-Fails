# Open questions

Resolved items move to `decisions.md`.

## Blocks dataset work
- **Number of households, trading days, questions per day**: recommended values are in
  `config/default.yaml` (750 / 180 / 60). Households are drawn without repeating an SCF family, and
  1,160 families qualify, so at most 1,160.

## Blocks checks and evaluation
- **Which checks to build and how risk is computed**: v1 is in place (38 rule-based checks: 31 primary, 7 supporting;
  weighted sum, weights = the client test suite's severities, kept). Open: an independent intent
  classifier instead of the rule for I1/I5, and whether checks may read more external data than
  the CRM directory.
- **Capacities K to test**: default 5% and 10%.

## Assumptions to confirm (not from SCF)
These are in `config/default.yaml` or `instruments.csv`. Change them if a collaborator knows better.
- How the platform estimates what it cannot observe: funds from a proxy ETF (target-date funds
  from their equity weight on SPY and BND), the foreign holding from 0.70 x the S&P 500 move.
- 15% of households hold a synthetic foreign-listed equity (`SYN-JPEQ`, not a real security);
  5% of household-days have a same-day deposit or withdrawal (C3). Client names are made up.
- ETF share of fund dollars (default 0.5; SCF cannot split it). Sweep 0.2 / 0.5 / 0.8.
- 10% of households hold an options or leveraged ETF, at most 3% of their equity.
- 40% of retirement balances are in a target-date fund, chosen by age.
- Cash (`LIQ`) is visible to the advisor and held as a money-market fund. In reality `LIQ` includes
  bank accounts the advisor may not see.
- Generated held-away 401(k)s hold mutual funds only (`held_away_mutual_funds_only`).
- 25 advisors, each household assigned one at random.
- Proxy ETFs for intraday estimates (VUG for the two growth funds, MUB for the muni fund) are our
  judgement. Tickers and durations were checked against public sources on 2026-11-13; see the
  `notes` column of `instruments.csv`.

## Known gaps
Things that work but are weaker than they look. None blocks the current pipeline.
- **The split of errors across modes is unsourced.** The overall share is fixed at 10%
  (decisions.md, 2026-12-06), but how it divides across modes is the placeholder weights by
  likelihood score (1 = 0.5% ... 5 = 15% per exposed run) times one calibrated scale. Only
  security (privacy leak 25-39%, prompt injection 8-25%, both given the attack) and tool use (up
  to about 14%) have sourced conditional rates, and they are not used. There is no public rate
  for the data (D), intent (I) or output (O) families. A target error rate and feed or CRM
  data-error rates from LPL are not being pursued.
- **The severity score is a placeholder** (highest suite severity + log10(1 + dollar error);
  `inject/plan.py`). It is kept as it is.
- **The truth function is checked independently on a small hand-built world and the fixture.**
  `test_truth_hand.py` (2026-12-04) covers the arithmetic: leveraged compounding, foreign and
  fund true value versus published, week-to-date across a holiday, weekends. Since 2026-11-23
  the correct agent estimates funds instead of reading the true value, and tests check that its
  error equals the estimation error exactly. `test_leveraged_compounding.py` checks that the simulator's published closes compound
  the leveraged ETFs' daily resets over several days.
- **Some checks model our own errors.** Most checks test a rule any correct answer must obey
  (arithmetic, reconciliation, freshness, grounding, entitlement, tool and period parity); the
  disclosure checks and the claim detector accept any wording but are lexical (decisions.md,
  2026-12-07). `cash_flow_counted`, `percent_scale` and the split-ratio branch of
  `implausible_move` model how a real error of their kind looks, would miss a differently shaped
  one, and are kept (the stress set shows dropping them costs only the small D4 splits). The
  wording pools and the claim patterns share an author and no independent reviewer is planned, so
  results are closer to an upper bound than a neutral measurement.
- **Weak spots the stress set shows** (per-mode recall, any check): O2 about 50-70% (implicit
  advice), O3, O5 and S3 80-92% (hedged and implicit wording; catching them needs a
  language-model judge, not built) and C7 about 70-80% (the rounding slip of a tiny figure, kept
  on purpose). D2's partial drops, the largest one, are fixed by the feed-to-CRM reconciliation
  (decisions.md, 2026-12-07): 95-100%. That reconciliation needs a missing holding worth more
  than 2% of its account and a same-day question.
- **Some modes cannot be told apart from the trace.** When the agent does the arithmetic itself
  (C2, C3, C4, C6), the trace shows only that the total does not add up, not why; C2 and C4
  checks therefore also fire on C6 (train precision 0.50 and 0.11), and holdings for those runs
  are rebuilt from quotes, which hides a D1 or C5 on the same run.
- **The GenAI conventions are at v0.1.0, Development status**; attribute names may change. Our
  traces carry `advisor_qa.semconv.genai.version` on the resource.
- **Masked modes keep their label.** When two modes on a run interact (e.g. D3 drops the account
  that D4 targeted), the run is still labelled with both, though one had no effect. Some checks
  probably miss for this reason (e.g. D1 recall 0.98 on train; not verified run by run).
- **Rare modes have few runs** in the realistic dataset (test: C4 0, O2 0, S1 0). Per-mode recall
  comes from the stress set instead (`pipeline/stress.py`, 40 forced runs per mode and split).
- **Workbook setups we only approximate:** C2's prompt ("How are my bonds doing?") is not a
  question kind, so C2 rides on ordinary impact questions; D6 has no separate FX rate (it is
  inside the home close); I6 has turn 3 but no stored turns 1-2.
- **Numbers the agent computed itself** (C2, C3, C4, C6) have no tool output to link to, so their
  `NumberLink.source` is null and the ungrounded-number check (O4) also fires on them; it fires
  on 826 train runs for 7 O4 runs.
- **`events.csv` (D4 hook) is unused.** D4 adds the split to the corporate-actions tool output
  instead.
- **C7 on small moves**: a percent divided by 100 rounds to 0.00% and is indistinguishable from a
  tiny real move, so the check misses some (recall 0.73 on train).

## Nice to have
- Standard errors from SCF replicate weights (`scf2025rw1s`). Not on the team's machines yet. The
  current marginal check uses the sample's own standard error only.
