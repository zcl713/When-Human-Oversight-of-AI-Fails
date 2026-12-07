"""Find the `injection.rate_scale` that gives a target share of runs with an injected error.

`uv run python -m advisor_qa.pipeline.calibrate --households data/synthetic/households
    [--target 0.10] [--fred-dir data/raw/fred]`

The overall share is the quantity to set (docs/decisions.md, 2026-12-06): the per-mode rates are
placeholders scaled by one factor, so the factor is tuned to hit the share. A run has an injected
error when the planner keeps at least one mode after resolving conflicts, which is exactly the
label's `error_present`, so no agent runs are needed and a pass over all 10,800 questions takes
seconds. The share rises with the scale (the draws are fixed by the seed), so a bisection finds it.
Re-run after changing the households, the questions, the modes or their exposure rules.
"""

import argparse
from pathlib import Path

import pandas as pd

from advisor_qa.inject.plan import Injector, load_catalogue
from advisor_qa.pipeline.directory import build_directory
from advisor_qa.pipeline.params import InjectionParams, load_pipeline_config
from advisor_qa.pipeline.questions import Question, QuestionGenerator
from advisor_qa.pipeline.tools import World, estimate_rules
from advisor_qa.store.runs import SPLIT_FILE
from advisor_qa.world.instruments import load_instruments
from advisor_qa.world.params import REPO_ROOT
from advisor_qa.world.price_params import load_price_config
from advisor_qa.world.prices import build_prices
from advisor_qa.world.split import assign_households, load_split_params


class Calibration:
    """The questions and the world, built once; `share(scale)` plans every question."""

    def __init__(self, households_dir: Path, fred_dir: Path | None = None) -> None:
        seed, pipe, inj = load_pipeline_config()
        price_seed, pp = load_price_config()
        hh, acc, hold = (
            pd.read_csv(households_dir / f"{n}.csv") for n in ("households", "accounts", "holdings")
        )
        instruments = load_instruments()
        prices = build_prices(instruments, pp, price_seed, fred_dir)
        split_file = households_dir / SPLIT_FILE
        split = (
            pd.read_csv(split_file)
            if split_file.exists()
            else assign_households(list(hh["household_id"]), seed, load_split_params())
        )
        directory = build_directory(hh, seed)
        self.seed, self.inj = seed, inj
        self.world = World(hh, acc, hold, instruments, prices, seed, pipe.same_day_flow_rate,
                           estimate_rules(instruments, pp), directory)  # fmt: skip
        self.directory = directory
        self.catalogue = load_catalogue()
        generator = QuestionGenerator(acc, hold, instruments, directory, pipe, seed)
        by_split = split.groupby("split")["household_id"].apply(list).to_dict()
        cal = prices.calendar
        self.questions: list[Question] = [
            q
            for i, (d, s) in enumerate(zip(cal.days, cal.split, strict=True))
            for q in generator.day(d, by_split[s], fixture_day=(i == cal.fixture_index))
        ]

    def share(self, scale: float) -> float:
        """Share of all runs with an injected error at this rate scale."""
        params: InjectionParams = self.inj.model_copy(update={"rate_scale": scale})
        injector = Injector(self.world, self.directory, params, self.seed, self.catalogue)
        hit = sum(bool(injector.plan(q).modes) for q in self.questions)
        return hit / len(self.questions)


def calibrate(cal: Calibration, target: float, tol: float = 0.001) -> tuple[float, float]:
    """(rate_scale, share) with the share within `tol` of the target, by bisection."""
    lo, hi = 0.0, 1.0
    while cal.share(hi) < target:
        lo, hi = hi, hi * 2
    scale, got = hi, cal.share(hi)
    for _ in range(30):
        scale = (lo + hi) / 2
        got = cal.share(scale)
        if abs(got - target) <= tol:
            break
        lo, hi = (scale, hi) if got < target else (lo, scale)
    return scale, got


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--households", type=Path, default=REPO_ROOT / "data/synthetic/households")
    ap.add_argument("--fred-dir", type=Path, default=None)
    ap.add_argument(
        "--target", type=float, default=None, help="default: injection.target_error_share"
    )
    args = ap.parse_args()
    cal = Calibration(args.households, args.fred_dir)
    target = args.target if args.target is not None else cal.inj.target_error_share
    scale, got = calibrate(cal, target)
    print(f"{len(cal.questions)} questions; target {target:.1%}")
    print(f"rate_scale {scale:.4f} gives {got:.2%} of runs with an injected error")
    print(f"configured rate_scale {cal.inj.rate_scale} gives {cal.share(cal.inj.rate_scale):.2%}")


if __name__ == "__main__":
    main()
