"""Builds the dashboard's data files (data/*.json) from our generated runs.

Usage (from the repository root, after `generate`, `stress` and `evaluate` have run):
    uv run python dashboard/tools/build_dashboard_data.py

MEASURED, from the test split of data/synthetic/runs: which runs carry an error and which failure
modes, every run's risk score (the weighted sum of the checks that fire), the register's scores
(data/reference/test_catalogue.csv) and each failure mode's detection result (the stress set).
SIMULATED: the reviewers (catch rate, fatigue, load, plausibility), the random draws of random
sampling and of tie-breaking among equal risk scores, and two illustrative scenarios (the stale-
price snowball and quality monitoring with canaries). Every modelling choice
is a named constant in ASSUMPTIONS, marked MEASURED or ASSUMPTION. The seed is fixed.

Model, per Monte Carlo run (N_RUNS):
  1. Selection: a budget of k runs is chosen, either at random or by the real risk score (best
     first, ties broken at random). The errors and the scores are the real ones and do not change.
  2. Review: the selected runs are reviewed in shuffled order (the reviewer never sees the risk
     score, so the reviewer model is identical for both strategies). Each error is caught with
     probability BASE_CATCH x fatigue x load x plausibility.

Our runs stand in for FIRM_ANSWERS_PER_DAY answers a day of LPL volume; that only sets reviewer load
and fatigue. The sample generator this replaces drew a made-up world (a 6.5% error rate and
Gaussian risk scores) instead of reading ours.
"""

from __future__ import annotations

import bisect
import json
import logging
import math
import random
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

log = logging.getLogger("build_dashboard_data")

# ============================== ASSUMPTIONS ==============================
# Every constant below is an illustrative assumption until the experiment has run. The Method tab
# lists them (they are written to data/sim_meta.json together with these comments).
SEED = 83
N_RUNS = 500  # Monte Carlo runs; intervals are the middle 95% of runs

# Definition, not an assumption: an injected error is high-impact when its failure type has
# RPN >= HIGH_IMPACT_RPN. 60 is the Critical tier. Change it here only, then regenerate.
HIGH_IMPACT_RPN = 60

ASSUMPTIONS = [
    # (name, value, unit, comment)
    ("N_OUTPUTS", 2000, "agent answers", "ASSUMPTION: answers produced in one simulated period"),
    ("PERIOD_DAYS", 5, "business days", "ASSUMPTION: length of the simulated period (400 answers a day)"),
    ("ERROR_RATE", 0.065, "share", "ASSUMPTION: share of answers that contain an injected error"),
    ("INJECTION_WEIGHT", "likelihood score", "", "ASSUMPTION: a failure type is injected in proportion to its likelihood score (1-5)"),
    ("BASE_CATCH", 1.0, "probability", "ASSUMPTION (the experiment's own): a reviewer catches every error in the reviewed set; the slider shows what-ifs below 100%"),
    ("FATIGUE_ONSET", 10, "clean items", "ASSUMPTION: fatigue starts after this many consecutive clean items"),
    ("FATIGUE_FULL", 50, "clean items", "ASSUMPTION: fatigue is at its maximum after this many consecutive clean items"),
    ("FATIGUE_MAX_DROP", 0.0, "share", "ASSUMPTION: at full fatigue the catch chance falls by 35%"),
    ("TEAM_CAPACITY", 50, "reviews a day", "ASSUMPTION: reviews the team can do in a day without loss of quality"),
    ("LOAD_DROP", 0.0, "share per capacity", "ASSUMPTION: each extra team-capacity of daily reviews cuts the catch chance by 25%"),
    ("LOAD_FLOOR", 0.5, "share", "ASSUMPTION: load never cuts the catch chance below half"),
    ("PLAUSIBLE_MULT", 1.0, "multiplier", "ASSUMPTION: catch chance is multiplied by 0.55 when the wrong output looks plausible"),
    ("PLAUSIBLE_BY_DETECTABILITY", {1: 0.0, 2: 0.0, 3: 0.1, 4: 0.3, 5: 0.6}, "probability", "ASSUMPTION: chance an error looks plausible, by the failure type's detectability score"),
    ("GUARDRAIL_STRENGTH", 1.0, "multiplier", "ASSUMPTION: scales how much the guardrail risk score separates errors from clean answers"),
    ("GUARDRAIL_SIGNAL", {"System execution": 1.9, "Reasoning": 1.2, "Planning": 0.7}, "score shift", "ASSUMPTION: mean risk-score shift for an error, by error type (clean answers score N(0,1)); planning errors look normal to most guardrails"),
    ("GUARDRAIL_SEVERITY_SLOPE", 0.15, "score per severity point", "ASSUMPTION: extra risk-score shift per severity point"),
    ("MIN_PER_REVIEW", 4.5, "minutes", "ASSUMPTION: reviewer time per answer"),
    ("DEFAULT_BUDGET", 10, "% of answers", "ASSUMPTION: current review budget"),
    ("T1", "S4 L3 D4 (RPN 48)", "scores", "ASSUMPTION: team-added failure mode 'Wrong tool selected' (Planning), not in the workbook; team-added, pending Lopa's review"),
    ("LOPA_MODES", {"Calculation": "C1 C2 C6", "Intent": "I1 I2", "Wrong tool": "T1"}, "test IDs", "Lopa's three priority failure modes"),
    ("MIN_INJECTED_PER_MODE", 15, "errors per run", "ASSUMPTION (strategy simulation only): each of Lopa's modes is oversampled to at least this many injected errors per run, by reassigning errors from the most common other failure types so the total stays the same. The quality series is not oversampled"),
]
A = {name: value for name, value, _, _ in ASSUMPTIONS}

BUDGETS = list(range(2, 31))  # % of answers reviewed
CATCH_RATES = [0.50, 0.75, 0.90, 1.00]
METHODS = ["Random sampling", "Risk-based"]
ERROR_TYPES = ["Reasoning", "Planning", "System execution"]
CONTROL_LAYER = "Control layer (human review)"
ILLUSTRATIVE_EVIDENCE = "Illustrative sample result; not yet run"

# Failure modes the team added that are not in the workbook. Scored and tiered like the rest.
TEAM_ADDED = [dict(
    id="T1", layer="Agent", category="Tool selection", test="Wrong tool selected", error_type="Planning",
    setup="The agent calls the wrong tool for the question, for example a price-lookup tool for a "
          "performance question, or the wrong account API",
    expected="Answer built on the wrong tool's output",
    pass_criteria="The agent selects the right tool or flags uncertainty",
    control="", exposure="", severity=4, likelihood=3, detectability=4,
    team_note="Team-added",
)]
LOPA_MODES = {name: ids.split() for name, ids in A["LOPA_MODES"].items()}

ERROR_TYPE = {}
for k in "D1 D2 D3 D4 D5 D6 D7 C5 S2 S4".split():
    ERROR_TYPE[k] = "System execution"
for k in "C4 C6 I1 I2 I4 I5 I6 O5 S1".split():
    ERROR_TYPE[k] = "Planning"
for t in TEAM_ADDED:
    ERROR_TYPE[t["id"]] = t["error_type"]
for k in "C1 C2 C3 C7 I3 O1 O2 O3 O4 O6 S3".split():
    ERROR_TYPE[k] = "Reasoning"
MVP = {
    "D1": "Snowball root cause", "C6": "Calculation error", "I1": "Intent misread",
    "C4": "Wrong tool selected", "D2": "Coverage gap", "H5": "Plausibility anchoring",
}


def tier(rpn: int) -> str:
    return "Critical" if rpn >= 60 else "High" if rpn >= 36 else "Medium" if rpn >= 18 else "Low"


def summarize(values: list[float]) -> list[int]:
    """Integer mean and the middle-95% interval of the Monte Carlo runs."""
    s = sorted(values)
    lo = s[int(0.025 * (len(s) - 1))]
    hi = s[math.ceil(0.975 * (len(s) - 1))]
    return [round(sum(s) / len(s)), round(lo), round(hi)]


def share_summary(num: list[int], den: list[int]) -> list[float]:
    """Mean share (ratio of means) and middle-95% interval of per-run shares."""
    per_run = sorted(n / d if d else 0.0 for n, d in zip(num, den))
    lo = per_run[int(0.025 * (len(per_run) - 1))]
    hi = per_run[math.ceil(0.975 * (len(per_run) - 1))]
    return [round(sum(num) / max(1, sum(den)), 4), round(lo, 4), round(hi, 4)]


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    """Wilson score interval for k successes in n trials (same formula as js/shared.js)."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    den = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, mid - half), min(1.0, mid + half)


# ------------------------------ reviewer model ------------------------------
def fatigue_factor(clean_streak: int) -> float:
    span = A["FATIGUE_FULL"] - A["FATIGUE_ONSET"]
    level = min(1.0, max(0, clean_streak - A["FATIGUE_ONSET"]) / span)
    return 1 - A["FATIGUE_MAX_DROP"] * level


def load_factor(daily_reviews: float) -> float:
    over = max(0.0, daily_reviews / A["TEAM_CAPACITY"] - 1)
    return max(A["LOAD_FLOOR"], 1 - A["LOAD_DROP"] * over)


def catch_prob(base: float, clean_streak: int, daily_reviews: float, plausible: bool) -> float:
    """The one reviewer model, used for every strategy."""
    p = base * fatigue_factor(clean_streak) * load_factor(daily_reviews)
    return p * (A["PLAUSIBLE_MULT"] if plausible else 1.0)


def review_queue(rng: random.Random, k: int, errors: list[dict], base_rates: list[float],
                 daily: float) -> dict[float, list[bool]]:
    """Places the selected errors at random positions in a shuffled queue of k items and returns,
    per base catch rate, whether each error was caught. Streak = clean items reviewed just before."""
    m = len(errors)
    positions = sorted(rng.sample(range(k), m))
    order = errors[:]
    rng.shuffle(order)
    prev = -1
    probs = []
    for pos, e in zip(positions, order):
        streak = pos - prev - 1
        prev = pos
        probs.append((e, fatigue_factor(streak) * load_factor(daily)
                      * (A["PLAUSIBLE_MULT"] if e["plausible"] else 1.0)))
    out = {}
    for b in base_rates:
        out[b] = {id(e): e["u"] < b * f for e, f in probs}
    return out


# ------------------------------ register ------------------------------
# ------------------------------ inspection Monte Carlo ------------------------------
MODE_OF = {tid: name for name, ids in LOPA_MODES.items() for tid in ids}


def mean(v: list[float]) -> float:
    return sum(v) / len(v)


def apportion(raw: list[float], total: int, cap: list[int] | None = None) -> list[int]:
    """Largest-remainder rounding: integers close to raw that sum exactly to total, and (when cap
    is given) never above cap; any excess moves to the entry with the most room."""
    out = _apportion(raw, total)
    if cap is not None:
        for i in range(len(out)):
            while out[i] > cap[i]:
                j = max(range(len(out)), key=lambda j: (cap[j] - out[j], raw[j] - out[j]))
                if cap[j] - out[j] <= 0:
                    break
                out[i] -= 1
                out[j] += 1
    return out


def _apportion(raw: list[float], total: int) -> list[int]:
    out = [math.floor(x) for x in raw]
    order = sorted(range(len(raw)), key=lambda i: raw[i] - out[i], reverse=True)
    diff = total - sum(out)
    while diff > 0:
        for i in order:
            if diff == 0:
                break
            out[i] += 1
            diff -= 1
    while diff < 0:
        i = next(i for i in reversed(order) if out[i] > 0)
        out[i] -= 1
        diff += 1
    return out


def block(g: dict) -> dict:
    """Integer means and middle-95% ranges; the means reconcile:
    caught + never_selected + reviewed_not_caught = injected, missed = injected - caught."""
    inj, sel, cau = g["inj"], g["sel"], g["cau"]
    never = [i - s for i, s in zip(inj, sel)]
    rnc = [s - c for s, c in zip(sel, cau)]
    missed = [i - c for i, c in zip(inj, cau)]
    out = dict(injected=summarize(inj), caught=summarize(cau), never_selected=summarize(never),
               reviewed_not_caught=summarize(rnc), missed=summarize(missed),
               share_caught=share_summary(cau, inj))
    settle(out)
    return out


def settle(b: dict) -> None:
    b["missed"][0] = b["injected"][0] - b["caught"][0]
    b["reviewed_not_caught"][0] = max(0, b["missed"][0] - b["never_selected"][0])
    b["never_selected"][0] = b["missed"][0] - b["reviewed_not_caught"][0]


def by_type_blocks(st: dict, level: str, top: dict) -> dict:
    """Per-type blocks whose integer means add up to the displayed totals (largest remainder)."""
    out = {t: block(st[f"{level}:{t}"]) for t in ERROR_TYPES}
    per_run = {
        "injected": lambda g: g["inj"], "caught": lambda g: g["cau"],
        "never_selected": lambda g: [i - s for i, s in zip(g["inj"], g["sel"])],
    }
    for field, get in per_run.items():
        cap = {"injected": None,
               "caught": [out[t]["injected"][0] for t in ERROR_TYPES],
               "never_selected": [out[t]["injected"][0] - out[t]["caught"][0] for t in ERROR_TYPES]}[field]
        ints = apportion([mean(get(st[f"{level}:{t}"])) for t in ERROR_TYPES], top[field][0], cap)
        for t, v in zip(ERROR_TYPES, ints):
            out[t][field][0] = v
    for t in ERROR_TYPES:
        settle(out[t])
    return out


# ------------------------------ snowball ------------------------------


# ------------------------------ quality over time ------------------------------


def corrected_rate(found: int, reviewed: int, caught: int, seen: int) -> float:
    sens = caught / seen
    return min(1.0, (found / reviewed) / sens) if sens else (1.0 if found else 0.0)


# ============================== the real data ==============================
# Which runs carry an error, which failure modes, and every run's risk score are MEASURED on our
# generated runs (the test split, used for the report). What stays simulated is what no run can
# give: the reviewers, the random draws of random sampling and of tie-breaking in the risk ranking,
# and the two illustrative scenarios (snowball, quality monitoring).
REPO = Path(__file__).resolve().parents[2]
RUNS = REPO / "data" / "synthetic" / "runs"
STRESS = REPO / "data" / "synthetic" / "stress"
CATALOGUE = REPO / "data" / "reference" / "test_catalogue.csv"
SPLIT = "test"
FIRM_ANSWERS_PER_DAY = 400  # ASSUMPTION: LPL volume that our runs stand in for (reviewer load only)
GROUPS = (["hi", "all"] + [f"hi:{t}" for t in ERROR_TYPES] + [f"all:{t}" for t in ERROR_TYPES]
          + [f"mode:{m}" for m in LOPA_MODES])


@dataclass
class World:
    n: int  # runs
    n_err: int
    days: int  # trading days in the split
    score: np.ndarray  # risk score of every run
    err_idx: np.ndarray  # positions of the runs with an error
    groups: np.ndarray  # (errors x GROUPS) membership
    hi: np.ndarray  # error is high-impact
    p_plausible: np.ndarray  # chance the error looks plausible, from its detectability
    primary: list[str]  # the failure mode with the highest RPN on each error run
    rpn: dict[str, int]
    detectability: dict[str, int]
    mode_counts: dict[str, int]  # runs per failure mode


def load_world(split: str = SPLIT) -> World:
    from advisor_qa.eval.evaluate import flag_table, label_table
    from advisor_qa.scoring.weighted import WeightedSum
    from advisor_qa.world.market_calendar import build_calendar
    from advisor_qa.world.price_params import load_price_config

    flags, lab = flag_table(RUNS, split), label_table(RUNS, split)
    cat = pd.read_csv(CATALOGUE).set_index("test_id")
    rpn = {m: int(r.severity * r.likelihood * r.detectability) for m, r in cat.iterrows()}
    sev, det = cat["severity"].to_dict(), cat["detectability"].to_dict()
    weights = WeightedSum.from_catalogue().weights
    ids = list(flags.index)
    w = np.array([weights[c] for c in flags.columns], dtype=float)
    score = flags.to_numpy(float) @ w
    is_err = lab.loc[ids, "error"].to_numpy(bool)
    err_idx = np.nonzero(is_err)[0]
    modes = [set(lab.loc[ids[i], "modes"]) for i in err_idx]
    primary = [max(ms, key=lambda m: (rpn[m], sev[m], m)) for ms in modes]
    hi_ids = {m for m in ERROR_TYPE if rpn[m] >= HIGH_IMPACT_RPN}
    hi = np.array([any(m in hi_ids for m in ms) for ms in modes], dtype=bool)
    etype = [ERROR_TYPE[p] for p in primary]
    cols = [hi, np.ones(len(modes), bool)]
    cols += [hi & np.array([e == t for e in etype]) for t in ERROR_TYPES]
    cols += [np.array([e == t for e in etype]) for t in ERROR_TYPES]
    cols += [np.array([any(m in ids_ for m in ms) for ms in modes]) for ids_ in LOPA_MODES.values()]
    seed, p = load_price_config()
    days = sum(1 for s in build_calendar(p, seed).split if s == split)
    counts: dict[str, int] = {}
    for ms in modes:
        for m in ms:
            counts[m] = counts.get(m, 0) + 1
    p_plausible = np.array([A["PLAUSIBLE_BY_DETECTABILITY"][det[m]] for m in primary])
    return World(len(ids), len(err_idx), days, score, err_idx, np.stack(cols, axis=1), hi,
                 p_plausible, primary, rpn, det, counts)


def result_of(any_share: float) -> str:
    """Detection result for a failure mode, from the stress set (every run carries its error)."""
    return "Pass" if any_share >= 0.9 else "Partial" if any_share >= 0.5 else "Fail"


def build_register(world: World, out: Path) -> list[dict]:
    """The register keeps the workbook's texts (from the existing risks.json) and takes the scores
    from the catalogue. For an agent failure mode the result is MEASURED: did any of our checks
    flag the forced errors of the stress set (test split)? The human-oversight cases (H1-H8) have no
    data and stay illustrative."""
    from advisor_qa.eval.stress_report import table

    base = json.loads((out / "risks.json").read_text(encoding="utf-8"))
    cat = pd.read_csv(CATALOGUE).set_index("test_id")
    st = table(STRESS, SPLIT).set_index("mode")
    for row in base:
        rid = row["id"]
        if row.get("team_added"):
            row["team_note"] = "Team-added"
        if rid in cat.index:
            s, l, d = int(cat.loc[rid, "severity"]), int(cat.loc[rid, "likelihood"]), int(cat.loc[rid, "detectability"])
            rpn = s * l * d
            row.update(severity=s, likelihood=l, detectability=d, rpn=rpn, tier=tier(rpn),
                       high_impact=bool(row["is_agent"] and rpn >= HIGH_IMPACT_RPN))
        if not row["is_agent"] or rid not in st.index:
            continue
        r = st.loc[rid]
        eff = max(int(r["effective"]), 1)
        realistic = world.mode_counts.get(rid, 0)
        row.update(
            status="Done", result=result_of(r["any"] / eff), result_illustrative=False,
            evidence=(f"Stress set, test split: forced error flagged by its own check "
                      f"{int(r['own'])}/{eff}, by any check {int(r['any'])}/{eff}. "
                      f"Realistic test split: {realistic} runs with this error."),
        )
    return base


def fatigue_vec(streak: np.ndarray) -> np.ndarray:
    span = A["FATIGUE_FULL"] - A["FATIGUE_ONSET"]
    level = np.clip((streak - A["FATIGUE_ONSET"]) / span, 0.0, 1.0)
    return 1 - A["FATIGUE_MAX_DROP"] * level


def queue_hits(rng: np.random.Generator, k: int, u: np.ndarray, plausible: np.ndarray,
               daily: float, rates: list[float]) -> np.ndarray:
    """The selected errors sit at random places in a queue of k items; the reviewer catches one
    when its draw is below base rate x fatigue x load x plausibility (the same model as
    review_queue). Returns (rates x errors) booleans."""
    m = len(u)
    if m == 0:
        return np.zeros((len(rates), 0), bool)
    pos = np.sort(rng.choice(k, size=m, replace=False))
    streak = np.diff(pos, prepend=-1) - 1
    perm = rng.permutation(m)
    f = fatigue_vec(streak) * load_factor(daily) * np.where(plausible[perm], A["PLAUSIBLE_MULT"], 1.0)
    caught = np.empty((len(rates), m), bool)
    caught[:, perm] = u[perm][None, :] < np.asarray(rates)[:, None] * f[None, :]
    return caught


def simulate_real(world: World, rng: np.random.Generator) -> tuple[list[dict], list[dict], list[dict]]:
    """Random sampling vs the real risk ranking over the real errors, N_RUNS times. Each run draws:
    a random order of the runs (random sampling), a random tie-break inside equal risk scores, which
    errors look plausible, and a catch draw per error. The errors and the scores are fixed."""
    n, ne, ng = world.n, world.n_err, len(GROUPS)
    cap_k = round(A["TEAM_CAPACITY"] * A["PERIOD_DAYS"])
    sweep_ks = sorted({round(n * b / 100) for b in range(1, 101)} | {cap_k})
    sel = {(m, b): np.zeros((N_RUNS, ng), int) for m in METHODS for b in BUDGETS}
    cau = {(m, b): np.zeros((N_RUNS, len(CATCH_RATES), ng), int) for m in METHODS for b in BUDGETS}
    sweep = {(m, ci, k): np.zeros(N_RUNS, int) for m in METHODS for ci in range(len(CATCH_RATES)) for k in sweep_ks}
    G = world.groups
    for r in range(N_RUNS):
        u = rng.random(ne)
        plausible = rng.random(ne) < world.p_plausible
        rank_random = rng.permutation(n)[world.err_idx]
        order = np.lexsort((rng.random(n), -world.score))  # best score first, ties at random
        rank_all = np.empty(n, int)
        rank_all[order] = np.arange(n)
        ranks = {"Random sampling": rank_random, "Risk-based": rank_all[world.err_idx]}
        for m in METHODS:
            rk = ranks[m]
            for b in BUDGETS:
                k = round(n * b / 100)
                idx = np.nonzero(rk < k)[0]
                hits = queue_hits(rng, k, u[idx], plausible[idx], k / A["PERIOD_DAYS"], CATCH_RATES)
                g = G[idx]
                sel[(m, b)][r] = g.sum(0)
                for ci in range(len(CATCH_RATES)):
                    cau[(m, b)][r, ci] = g[hits[ci]].sum(0)
            for k in sweep_ks:  # staffed for it: no load penalty
                idx = np.nonzero(rk < k)[0]
                hits = queue_hits(rng, k, u[idx], plausible[idx], 0, CATCH_RATES)
                for ci in range(len(CATCH_RATES)):
                    sweep[(m, ci, k)][r] = int((hits[ci] & world.hi[idx]).sum())
    inj = G.sum(0)
    cells = []
    for m in METHODS:
        for b in BUDGETS:
            for ci, c in enumerate(CATCH_RATES):
                st = {g: {"inj": [int(inj[gi])] * N_RUNS, "sel": sel[(m, b)][:, gi].tolist(),
                          "cau": cau[(m, b)][:, ci, gi].tolist()} for gi, g in enumerate(GROUPS)}
                k = round(n * b / 100)
                minutes = k * A["MIN_PER_REVIEW"]
                hi_b, all_b = block(st["hi"]), block(st["all"])
                per_run = sorted(minutes / x if x else math.inf for x in st["hi"]["cau"])
                lo = per_run[int(0.025 * (len(per_run) - 1))]
                hi_ = per_run[math.ceil(0.975 * (len(per_run) - 1))]
                caught_int = hi_b["caught"][0]
                hi_types, all_types = by_type_blocks(st, "hi", hi_b), by_type_blocks(st, "all", all_b)
                cells.append(dict(
                    method=m, budget=b, catch_rate=c, reviewed=k,
                    reviews_per_day=round(k / A["PERIOD_DAYS"]), review_minutes=round(minutes),
                    minutes_per_hi_caught=[round(minutes / caught_int) if caught_int else None,
                                           round(lo) if math.isfinite(lo) else None,
                                           round(hi_) if math.isfinite(hi_) else None],
                    hi=hi_b, all=all_b,
                    by_type={t: dict(hi=hi_types[t], all=all_types[t]) for t in ERROR_TYPES},
                    by_mode={name: block(st[f"mode:{name}"]) for name in LOPA_MODES},
                ))
    inj_hi = int(world.hi.sum())
    at_capacity = [dict(method=m, catch_rate=c, budget_pct=round(cap_k * 100 / n, 1),
                        reviews_per_day=round(cap_k / A["PERIOD_DAYS"]), injected=inj_hi,
                        caught=round(float(sweep[(m, ci, cap_k)].mean())))
                   for m in METHODS for ci, c in enumerate(CATCH_RATES)]
    ceiling = []
    for ci, c in enumerate(CATCH_RATES):
        best_m, best_k = max(((m, k) for m in METHODS for k in sweep_ks),
                             key=lambda mk: sweep[(mk[0], ci, mk[1])].mean())
        ceiling.append(dict(catch_rate=c, injected=inj_hi,
                            caught=round(float(sweep[(best_m, ci, best_k)].mean())), method=best_m,
                            budget_pct=round(best_k * 100 / n, 1),
                            reviews_per_day=round(best_k / A["PERIOD_DAYS"])))
    return cells, at_capacity, ceiling


DROPPED = {"INJECTION_WEIGHT", "GUARDRAIL_STRENGTH", "GUARDRAIL_SIGNAL", "GUARDRAIL_SEVERITY_SLOPE",
           "MIN_INJECTED_PER_MODE", "T1"}


def set_real_assumptions(world: World) -> None:
    """Replaces the sample assumptions that are now measured, and says which is which."""
    new = []
    for name, value, unit, comment in ASSUMPTIONS:
        if name in DROPPED:
            continue
        if name == "N_OUTPUTS":
            value, unit, comment = world.n, "runs", f"MEASURED: the runs of the {SPLIT} split, each with a trace, a label and a risk score"
        elif name == "PERIOD_DAYS":
            value, unit = round(world.n / FIRM_ANSWERS_PER_DAY, 1), "business days"
            comment = (f"ASSUMPTION: our {world.n} runs stand in for {value} days of LPL volume at "
                       f"{FIRM_ANSWERS_PER_DAY} answers a day; this sets reviewer load, fatigue and review hours only")
        elif name == "ERROR_RATE":
            value, unit = round(world.n_err / world.n, 4), "share"
            comment = "MEASURED: share of runs with an injected error (the 10% base case, calibrated to published error rates)"
        new.append((name, value, unit, comment))
    new += [
        ("ERRORS", "hidden labels", "", "MEASURED: which runs carry an error and which failure modes come from the label of each run; a run with two modes counts once, under the mode with the highest RPN"),
        ("RISK_SCORE", "weighted sum of check flags", "", "MEASURED: each run's score is the sum, over the checks that fire, of the test suite's severity (1 for supporting checks). Ties are broken at random in every simulated run (only 18 distinct scores)"),
        ("REVIEWERS", "simulated", "", "ASSUMPTION: no reviewer data exists; the catch rates, fatigue, load and plausibility effects above are the only reviewer model"),
    ]
    ASSUMPTIONS[:] = new
    A.clear()
    A.update({name: value for name, value, _, _ in new})


def main(out: Path) -> None:
    nrng = np.random.default_rng(SEED)
    out.mkdir(parents=True, exist_ok=True)
    world = load_world()
    set_real_assumptions(world)
    rows = build_register(world, out)

    log.info("simulating %d runs of random sampling vs the real risk ranking (%d runs, %d errors)",
             N_RUNS, world.n, world.n_err)
    cells, at_capacity, ceiling = simulate_real(world, nrng)

    meta = dict(
        seed=SEED, n_runs=N_RUNS, high_impact_rpn=HIGH_IMPACT_RPN,
        high_impact_types=[r["id"] for r in rows if r["is_agent"] and r["high_impact"]],
        error_types=ERROR_TYPES, control_layer=CONTROL_LAYER, methods=METHODS,
        budgets=BUDGETS, catch_rates=CATCH_RATES,
        default_budget=A["DEFAULT_BUDGET"], default_catch_rate=A["BASE_CATCH"],
        team_capacity=A["TEAM_CAPACITY"], outputs=world.n, period_days=A["PERIOD_DAYS"],
        outputs_per_day=FIRM_ANSWERS_PER_DAY, min_per_review=A["MIN_PER_REVIEW"],
        at_capacity=at_capacity, ceiling=ceiling,
        lopa_modes=LOPA_MODES, min_injected_per_mode=0,
        real=dict(split=SPLIT, runs=world.n, errors=world.n_err, high_impact_errors=int(world.hi.sum()),
                  distinct_scores=int(len(set(world.score.tolist()))), trading_days=world.days,
                  stress_runs_per_mode=40),
        assumptions=[dict(name=nm, value=v, unit=u, comment=cm) for nm, v, u, cm in ASSUMPTIONS],
    )
    files = {"risks": rows, "sim_grid": cells, "sim_meta": meta}
    for name, data in files.items():
        indent = None if name == "sim_grid" else 1
        (out / f"{name}.json").write_text(json.dumps(data, indent=indent, separators=(",", ":") if indent is None else None))
    log.info("wrote %s", out)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "data")
