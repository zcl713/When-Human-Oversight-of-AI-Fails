"""A stress set: runs that force one failure mode each, for per-mode recall.

`uv run python -m advisor_qa.pipeline.stress --households data/synthetic/households
    --out data/synthetic/stress [--per-mode 40] [--fred-dir data/raw/fred]`

At a realistic prevalence (10% of runs, 31 modes) a rare mode has a handful of runs, and asking
more questions does not help: the chance that an exposed run carries the error is small, so even
hundreds of exposed questions give almost no errors. So for every mode and every split this takes
`per-mode` questions the mode applies to (its exposure rule, chosen with a seeded draw) and forces
the mode on each. Everything else is as in the main dataset: the same agent, the benign wording and
tool variations, the hidden label with its `effective` flag. A run's id is the question's id plus
`-<mode>`, so the forced mode can be read from the id.

Use it for recall per mode and per wording style (`eval.stress_report`). Never for lift, precision
or the share of runs flagged: every run here carries an error, and the modes are balanced, not
realistic.
"""

import argparse
from dataclasses import replace
from pathlib import Path

import pandas as pd

from advisor_qa.inject.modes import MODE_BY_ID
from advisor_qa.inject.plan import (
    Injector,
    effective_modes,
    load_catalogue,
    make_label,
)
from advisor_qa.pipeline.agent import Agent
from advisor_qa.pipeline.directory import build_directory
from advisor_qa.pipeline.generate import Dataset, write_dataset
from advisor_qa.pipeline.params import InjectionParams, PipelineParams, load_pipeline_config
from advisor_qa.pipeline.questions import Question, QuestionGenerator
from advisor_qa.pipeline.tools import World, estimate_rules
from advisor_qa.store.runs import SPLIT_FILE, SPLITS
from advisor_qa.world.instruments import load_instruments
from advisor_qa.world.params import REPO_ROOT
from advisor_qa.world.price_params import PriceParams, load_price_config
from advisor_qa.world.prices import PriceWorld, build_prices
from advisor_qa.world.split import assign_households, load_split_params
from advisor_qa.world.streams import stream

D5_INCIDENT = "D5-stress"  # a stale-snapshot incident id, so D5 applies to any run


def generate_stress(
    households: pd.DataFrame,
    accounts: pd.DataFrame,
    holdings: pd.DataFrame,
    instruments: pd.DataFrame,
    prices: PriceWorld,
    pipe: PipelineParams,
    inj: InjectionParams,
    seed: int,
    split: pd.DataFrame | None = None,
    per_mode: int = 40,
    max_days: int | None = None,
    price_params: PriceParams | None = None,
) -> Dataset:
    """`per_mode` forced runs of every mode in every split (fewer where too few questions apply)."""
    if split is None:
        split = assign_households(list(households["household_id"]), seed, load_split_params())
    pp = price_params or load_price_config()[1]
    directory = build_directory(households, seed)
    world = World(households, accounts, holdings, instruments, prices, seed,
                  pipe.same_day_flow_rate, estimate_rules(instruments, pp), directory)  # fmt: skip
    generator = QuestionGenerator(accounts, holdings, instruments, directory, pipe, seed)
    agent = Agent(world, directory, pipe)
    catalogue = load_catalogue()
    injector = Injector(world, directory, inj, seed, catalogue)
    by_split = split.groupby("split")["household_id"].apply(list).to_dict()
    cal = prices.calendar
    pools: dict[str, list[Question]] = {s: [] for s in SPLITS}
    for i, (d, s) in enumerate(list(zip(cal.days, cal.split, strict=True))[:max_days]):
        pools[s] += [q for q in generator.day(d, by_split[s], fixture_day=(i == cal.fixture_index))
                     if not q.pinned_clean]  # fmt: skip
    out = Dataset(split=split, directory=directory)
    for s in SPLITS:
        exposed = [(q, set(injector.exposure(q)), set(injector.exposure(q, D5_INCIDENT)))
                   for q in pools[s]]  # fmt: skip
        for mode in MODE_BY_ID:
            incident = D5_INCIDENT if mode == "D5" else None
            chosen = ["D1", "O1"] if mode == "O1" else [mode]  # O1 needs a data mode beside it
            eligible = [
                q for q, plain, with_d5 in exposed
                if mode in (with_d5 if incident else plain) and (mode != "O1" or "D1" in plain)
            ]  # fmt: skip
            order = stream(seed, "stress", s, mode).permutation(len(eligible))
            for k in order[:per_mode]:
                q = replace(eligible[int(k)], run_id=f"{eligible[int(k)].run_id}-{mode}")
                planned = injector.build(q, chosen, incident)
                result = agent.run(planned.question, planned.faults, with_variation=True)
                clean = agent.run(planned.question, with_variation=True)
                effective = effective_modes(planned, result, agent, clean, with_variation=True)
                out.runs[s].append(result.otel)
                out.labels[s].append(make_label(planned, result, clean, catalogue,
                                                effective=effective))  # fmt: skip
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--households", type=Path, default=REPO_ROOT / "data/synthetic/households")
    ap.add_argument("--out", type=Path, default=REPO_ROOT / "data/synthetic/stress")
    ap.add_argument("--fred-dir", type=Path, default=None)
    ap.add_argument("--per-mode", type=int, default=40, help="forced runs per mode and split")
    args = ap.parse_args()

    seed, pipe, inj = load_pipeline_config()
    price_seed, pp = load_price_config()
    h = args.households
    hh, acc, hold = (pd.read_csv(h / f"{n}.csv") for n in ("households", "accounts", "holdings"))
    instruments = load_instruments()
    prices = build_prices(instruments, pp, price_seed, args.fred_dir)
    split = pd.read_csv(h / SPLIT_FILE) if (h / SPLIT_FILE).exists() else None
    ds = generate_stress(hh, acc, hold, instruments, prices, pipe, inj, seed, split,
                         args.per_mode, price_params=pp)  # fmt: skip
    write_dataset(ds, args.out, seed)
    for s in SPLITS:
        print(f"{s}: {len(ds.runs.get(s, []))} forced runs")
    print(f"SYNTHETIC stress set written to {args.out} (yields: {prices.yield_source})")


if __name__ == "__main__":
    main()
