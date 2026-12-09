"""Builds the dashboard's data files (dashboard/data/*.json) from our generated runs.

    uv run python dashboard/tools/build_dashboard_data.py     (from the repository root)

Run after `pipeline.generate`, `pipeline.stress` and `eval.evaluate` (and, for the prevalence figure,
generate + evaluate at rate scales 0.0742 and 0.3125 into runs_p05/runs_p20 and eval_p05/eval_p20).

Everything is measured on our runs. The only assumption is the experiment's own (decisions.md,
2026-11-13): at review capacity K, which errors land in the reviewed set, assuming the reviewer
catches what they see. There is no reviewer model. The only randomness is random sampling and the
tie-breaking among equal risk scores (many runs share a score), simulated N_DRAWS times with a fixed
seed; the errors and the scores never change.
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

log = logging.getLogger("build_dashboard_data")
SEED, N_DRAWS = 83, 500
REPO = Path(__file__).resolve().parents[2]
RUNS, STRESS = REPO / "data/synthetic/runs", REPO / "data/synthetic/stress"
EVALS = {
    "5%": REPO / "data/synthetic/eval_p05",
    "10%": REPO / "data/synthetic/eval",
    "20%": REPO / "data/synthetic/eval_p20",
}
# The rate scales the 5% and 20% runs were generated with (`pipeline.generate --rate-scale`); the
# run manifests do not record them. Found by `pipeline.calibrate --target 0.05 / 0.20`.
SENSITIVITY_RATE_SCALES = {"5%": 0.0742, "20%": 0.3125}
CATALOGUE = REPO / "data/reference/test_catalogue.csv"
CONFIG = REPO / "config/default.yaml"
SPLITS = ("train", "val", "test")
ROOT_CAUSE_REVIEWS = 3  # snowball: reviewed affected answers that identify the root cause
MONITOR_ROBUST_SDS = 4  # quality monitor: limit = train median + this many robust deviations
TIER_THRESHOLDS = {"Critical": 60, "High": 36, "Medium": 18}
FAMILY_OF_MODULE = {"rules_data": "D", "rules_calc": "C", "rules_intent": "I",
                    "rules_output": "O", "rules_security": "S"}  # fmt: skip
CAPACITIES = [5, 10]  # the review capacities we evaluate (config: review_capacity_k), % of the runs
KS = CAPACITIES
HIGH_IMPACT_RPN = 60
ERROR_TYPES = ["Reasoning", "Planning", "System execution"]
FAMILIES = {
    "D": "Data integrity",
    "C": "Calculation",
    "I": "Intent",
    "O": "Output and compliance",
    "S": "Security",
    "T": "Tool selection",
}
PRIORITY = {"Calculation": "C1 C2 C6".split(), "Intent": "I1 I2".split(), "Wrong tool": ["T1"]}
ERROR_TYPE = {}
for _k in "D1 D2 D3 D4 D5 D6 D7 C5 S2 S4".split():
    ERROR_TYPE[_k] = "System execution"
for _k in "C4 C6 I1 I2 I4 I5 I6 O5 S1".split():
    ERROR_TYPE[_k] = "Planning"
for _k in "C1 C2 C3 C7 I3 O1 O2 O3 O4 O6 S3 T1".split():
    ERROR_TYPE[_k] = "Reasoning"
T1_TYPE = "Planning"  # the team-added wrong-tool mode starts in planning
ERROR_TYPE["T1"] = T1_TYPE


# Checks still tied to how we made our errors (docs/decisions.md 2026-12-07, open_questions.md):
# the claim checks for O2, O3, O5, S3 and S4, and the C3 and C7 checks. Every other check tests a
# rule any correct answer must obey.
FITTED = {"advice", "forward_looking", "tax_advice", "note_injection", "news_injection",
          "cash_flow_counted", "percent_scale"}  # fmt: skip
# The most sensitive data each check reads, from reading the check code (src/advisor_qa/checks/):
# 0 operational metadata only, 1 portfolio data, 2 client directory (names, entitlements),
# 3 conversation text (the advisor's question or the answer).
DATA_LEVELS = ["Operational metadata", "Portfolio data", "Client directory", "Conversation text"]
PORTFOLIO_ONLY = [
    "stale_fund_nav", "implausible_move", "stale_snapshot", "foreign_home_close",
    "price_source", "mixed_timestamps", "base_reconciliation", "llm_calculation",
]  # fmt: skip
DATA_LEVEL = {"calc_tool_mismatch": 0, **dict.fromkeys(PORTFOLIO_ONLY, 1), "unassigned_access": 2}
# every other check: 3
CONSOLE_SPLIT = "test"


def tier(rpn: int) -> str:
    for name, low in TIER_THRESHOLDS.items():
        if rpn >= low:
            return name
    return "Low"


def check_definitions() -> list[dict]:
    """Each check's id, plain-English definition (its docstring), target mode, role and family."""
    import inspect
    import re

    from advisor_qa.checks.rules import CHECKS

    lead = re.compile(r"^(?:[A-Z]\d(?:/[A-Z]\d)*)?\s*(?:compliance\s+)?(?:support)?\s*:\s*", re.I)
    out = []
    for name, (fn, mode) in CHECKS.items():
        doc = " ".join((inspect.getdoc(fn) or "").split("\n\n")[0].split())
        text = lead.sub("", doc)
        module = fn.__module__.rsplit(".", 1)[-1]
        out.append(
            dict(
                check=name,
                definition=text[:1].upper() + text[1:],
                mode=mode,
                role="primary" if mode else "supporting",
                family=mode[0] if mode else FAMILY_OF_MODULE[module],
                module=f"checks/{module}.py",
            )
        )
    return out


def pipeline_facts(dfs: dict[str, pd.DataFrame]) -> dict:
    """Counts and settings for the explanatory text, read from the config, catalogue and runs."""
    import yaml

    from advisor_qa.schema.trace import schema_fields

    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    cat = pd.read_csv(CATALOGUE)
    defs = check_definitions()
    fields = schema_fields()
    stress_manifest = json.loads((STRESS / "manifest.json").read_text(encoding="utf-8"))
    n_runs = sum(len(d) for d in dfs.values())
    n_err = sum(int(d.err.sum()) for d in dfs.values())
    rpn = cat.severity * cat.likelihood * cat.detectability
    test_report = json.loads((EVALS["10%"] / "test" / "report.json").read_text(encoding="utf-8"))
    effective = {
        "runs_with_error": test_report["runs_with_error"],
        "runs_with_effective_error": test_report.get("runs_with_effective_error"),
        "capacities": {
            str(round(float(k) * 100)): {
                "errors_caught": c["effective"]["errors_caught"],
                "recall": c["effective"]["recall"],
                "random_recall": c["effective"]["random_recall_expected"],
                "lift": c["effective"]["lift_recall"],
            }
            for k, c in test_report["capacities"].items()
            if "effective" in c
        },
    }
    return {
        "world": {
            "households": cfg["n_households"],
            "days": cfg["n_days"],
            "questions_per_day": cfg["questions_per_day"],
            "runs": n_runs,
            "advisors": cfg["households"]["n_advisors"],
            "instruments": len(pd.read_csv(REPO / "data/reference/instruments.csv")),
            "question_kinds": len(cfg["pipeline"]["question_mix"]),
            "tools": len(cfg["pipeline"]["tools"]),
            "trace_fields": len(fields),
            "trace_groups": len({f.group for f in fields}),
            "split_household_shares": [
                round(1 - cfg["split"]["val_household_fraction"]
                      - cfg["split"]["test_household_fraction"], 2),
                cfg["split"]["val_household_fraction"],
                cfg["split"]["test_household_fraction"],
            ],  # fmt: skip
        },
        "injection": {
            "target_error_share": cfg["injection"]["target_error_share"],
            "rate_scale": cfg["injection"]["rate_scale"],
            "sensitivity_rate_scales": SENSITIVITY_RATE_SCALES,
            "errors": n_err,
            "error_share": n_err / n_runs,
            "incident_hours": cfg["injection"]["d5_incident_hours"],
            "decoy_rate": cfg["clean_noise"]["decoy_rate"],
            "paraphrase_rate": cfg["clean_noise"]["paraphrase_rate"],
        },
        "catalogue": {
            "modes": len(cat),
            "workbook_modes": int((cat.origin == "client_workbook").sum()),
            "team_added": cat.loc[cat.origin == "team_added", "test_id"].tolist(),
            "high_impact": cat.loc[rpn >= HIGH_IMPACT_RPN, "test_id"].tolist(),
            "tiers": TIER_THRESHOLDS,
        },
        "checks": {
            "total": len(defs),
            "primary": sum(d["role"] == "primary" for d in defs),
            "supporting": sum(d["role"] == "supporting" for d in defs),
        },
        "stress": {
            "runs_per_split": stress_manifest["counts"]["test"],
            "runs_per_mode": stress_manifest["counts"]["test"] // len(cat),
        },
        "effective": effective,
        "root_cause_reviews": ROOT_CAUSE_REVIEWS,
        "monitor_robust_sds": MONITOR_ROBUST_SDS,
    }


def load_split(split: str, weights: dict[str, float]) -> pd.DataFrame:
    from advisor_qa.checks.common import CrmDirectory
    from advisor_qa.checks.rules import run_checks
    from advisor_qa.pipeline.params import load_pipeline_config
    from advisor_qa.qa.view import derive_view
    from advisor_qa.store.labels import read_labels
    from advisor_qa.store.runs import DIRECTORY_FILE, read_runs

    directory = CrmDirectory.read(RUNS / DIRECTORY_FILE)
    params = load_pipeline_config()[1]
    labels = read_labels(RUNS, split)
    rows = []
    for tr in read_runs(RUNS, split):
        v = derive_view(tr, params)
        f = run_checks(v, tr, directory)
        lb = labels[v.run_id]
        rows.append(
            dict(
                run=v.run_id,
                split=split,
                ts=v.timestamp,
                hh=v.household_id,
                err=lb.error_present,
                modes=[m.value for m in lb.error_type],
                root=lb.root_cause_id,
                sev=float(lb.severity),
                score=sum(weights[k] for k, x in f.items() if x),
                fired=[k for k, x in f.items() if x],
            )
        )
    df = pd.DataFrame(rows)
    df["day"] = df.ts.dt.date.astype(str)
    return df


def groups_of(
    df: pd.DataFrame, rpn: dict[str, int], sev: dict[str, float]
) -> tuple[list[str], np.ndarray]:
    """Membership of every error in the groups the dashboard shows."""
    err = df[df.err]
    primary = [max(ms, key=lambda m: (rpn[m], sev[m], m)) for ms in err.modes]
    names = ["all", "hi"] + [f"type:{t}" for t in ERROR_TYPES] + [f"family:{f}" for f in FAMILIES]
    names += [f"priority:{n}" for n in PRIORITY] + ["hi:" + t for t in ERROR_TYPES]
    cols = []
    for g in names:
        kind, _, val = g.partition(":")
        if g == "all":
            cols.append([True] * len(err))
        elif g == "hi":
            cols.append([any(rpn[m] >= HIGH_IMPACT_RPN for m in ms) for ms in err.modes])
        elif kind == "type":
            cols.append([ERROR_TYPE[p] == val for p in primary])
        elif kind == "family":
            cols.append([p[0] == val for p in primary])
        elif kind == "priority":
            cols.append([any(m in PRIORITY[val] for m in ms) for ms in err.modes])
        else:  # hi:<type>
            cols.append(
                [
                    any(rpn[m] >= HIGH_IMPACT_RPN for m in ms) and ERROR_TYPE[p] == val
                    for ms, p in zip(err.modes, primary, strict=True)
                ]
            )
    return names, np.array(cols, dtype=bool).T


def capture(
    df: pd.DataFrame, rpn: dict[str, int], sev: dict[str, float], rng: np.random.Generator
) -> dict:
    """Errors in the reviewed set at each capacity, for random sampling and for risk-based review."""
    n = len(df)
    names, G = groups_of(df, rpn, sev)
    err_idx = np.nonzero(df.err.to_numpy())[0]
    score = df.score.to_numpy(float)
    severity = df.sev.to_numpy(float)[err_idx]
    ks = np.array([round(n * k / 100) for k in KS])
    out = {m: np.zeros((N_DRAWS, len(names), len(KS))) for m in ("random", "risk")}
    sev_out = {m: np.zeros((N_DRAWS, len(KS))) for m in ("random", "risk")}
    for d in range(N_DRAWS):
        ranks = {"random": rng.permutation(n)[err_idx]}
        order = np.lexsort((rng.random(n), -score))
        r = np.empty(n, int)
        r[order] = np.arange(n)
        ranks["risk"] = r[err_idx]
        for m, rk in ranks.items():
            sel = rk[:, None] < ks[None, :]  # errors x capacities
            out[m][d] = G.T.astype(float) @ sel
            sev_out[m][d] = severity @ sel

    def summ(a: np.ndarray) -> list:
        return np.stack([a.mean(0), np.percentile(a, 5, axis=0), np.percentile(a, 95, axis=0)], -1)

    res = {
        "n": n,
        "errors": int(len(err_idx)),
        "ks": KS,
        "injected": {g: int(G[:, i].sum()) for i, g in enumerate(names)},
        "severity_total": float(severity.sum()),
    }
    for m in ("random", "risk"):
        s = summ(out[m])
        res[m] = {g: np.round(s[i], 2).tolist() for i, g in enumerate(names)}
        res[m + "_severity"] = np.round(
            summ(sev_out[m][:, None, :])[:, 0]
            if False
            else np.stack(
                [
                    sev_out[m].mean(0),
                    np.percentile(sev_out[m], 5, axis=0),
                    np.percentile(sev_out[m], 95, axis=0),
                ],
                -1,
            ),
            2,
        ).tolist()
    res["flagged_errors"] = int(((score > 0) & df.err.to_numpy()).sum())
    res["flagged_runs"] = int((score > 0).sum())
    return res


def score_hist(df: pd.DataFrame) -> dict:
    vals = sorted(df.score.unique())
    n = len(df)
    ordered = np.sort(df.score.to_numpy())[::-1]
    return {
        "scores": [float(v) for v in vals],
        "errors": [int(((df.score == v) & df.err).sum()) for v in vals],
        "clean": [int(((df.score == v) & ~df.err).sum()) for v in vals],
        "cut": {str(k): float(ordered[min(n - 1, round(n * k / 100) - 1)]) for k in (5, 10)},
    }


def sensitivity() -> list[dict]:
    out = []
    for label, path in EVALS.items():
        r = json.loads((path / "test" / "report.json").read_text(encoding="utf-8"))
        row = {"prevalence": label, "errors": r["runs_with_error"], "runs": r["runs"]}
        for k, key in (("5%", "0.05"), ("10%", "0.1")):
            c = r["capacities"][key]
            row[k] = {
                "reviewed": c["k"],
                "risk": c["risk"]["errors_caught"],
                "random": round(c["random_mean"]["errors_caught"], 1),
            }
        out.append(row)
    return out


def flag_frame(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """One boolean column per check, indexed by run id: did the check fire on the run?

    Built from plain arrays: Series built from `df` carry its row index, and passing them to a
    frame with `index=df.run` would align them on that index instead (all NaN, so no check fires).
    """
    return pd.DataFrame(
        {c: np.array([c in f for f in df.fired], dtype=bool) for c in cols},
        index=pd.Index(df.run.to_numpy(), name="run"),
    )


def checks_block(df_test: pd.DataFrame, weights: dict[str, float]) -> dict:
    from advisor_qa.eval.evaluate import check_diagnostics
    from advisor_qa.eval.phrasing_report import POOL_MODES, rows as style_rows
    from advisor_qa.eval.stress_report import table

    cols = sorted({k for f in df_test.fired for k in f} | set(weights))
    flags = flag_frame(df_test, cols)
    lab = pd.DataFrame(
        {"error": df_test.err.to_numpy(), "modes": df_test.modes.to_numpy()}, index=df_test.run
    )
    diag = check_diagnostics(flags[list(weights)], lab)
    diag["weight"] = diag["check"].map(weights)
    diag = diag.replace({np.nan: None})
    defs = {d["check"]: d for d in check_definitions()}
    diag = [{**defs[r["check"]], **r} for r in diag.to_dict("records")]
    stress = {s: table(STRESS, s).to_dict("records") for s in ("train", "test")}
    styles = {}
    for s in ("train", "test"):
        st = style_rows(STRESS, s)
        st = st[st["mode"].isin(POOL_MODES)]
        g = st.groupby(["mode", "style"])["caught"].agg(["size", "sum"]).reset_index()
        styles[s] = [
            dict(mode=r["mode"], style=r["style"], runs=int(r["size"]), caught=int(r["sum"]))
            for _, r in g.iterrows()
        ]
    rep = json.loads((EVALS["10%"] / "test" / "report.json").read_text(encoding="utf-8"))
    return {
        "diagnostics": diag,
        "stress": stress,
        "styles": styles,
        "decoys": rep["decoys"],
    }


def register(dfs: dict[str, pd.DataFrame], block: dict, weights: dict[str, float]) -> list[dict]:
    cat = pd.read_csv(CATALOGUE).set_index("test_id")
    mapped = {
        mode: name
        for name, mode in ((c["check"], c["mode"]) for c in block["diagnostics"])
        if mode != "(any error)"
    }
    st = {s: {r["mode"]: r for r in block["stress"][s]} for s in ("train", "test")}
    counts = {s: Counter(m for ms in dfs[s][dfs[s].err].modes for m in ms) for s in SPLITS}
    rows = []
    for mid, r in cat.iterrows():
        rpn = int(r.severity * r.likelihood * r.detectability)
        row = dict(
            id=mid,
            test=r["name"],
            category=r["category"],
            area=ERROR_TYPE.get(mid, ""),
            severity=int(r.severity),
            likelihood=int(r.likelihood),
            detectability=int(r.detectability),
            rpn=rpn,
            tier=tier(rpn),
            high_impact=rpn >= HIGH_IMPACT_RPN,
            check=mapped.get(mid, ""),
            weight=weights.get(mapped.get(mid, ""), None),
            origin=r["origin"],
            runs=int(sum(counts[s][mid] for s in SPLITS)),
            runs_test=int(counts["test"][mid]),
        )
        for s in ("train", "test"):
            x = st[s].get(mid)
            row[f"stress_{s}"] = (
                None if not x else dict(n=int(x["effective"]), own=int(x["own"]), any=int(x["any"]))
            )
        rows.append(row)
    return rows


def day_ranks(day: pd.DataFrame, rng: np.random.Generator) -> np.ndarray:
    order = np.lexsort((rng.random(len(day)), -day.score.to_numpy(float)))
    r = np.empty(len(day), int)
    r[order] = np.arange(len(day))
    return r


def snowball(dfs: dict[str, pd.DataFrame], rng: np.random.Generator) -> list[dict]:
    """The stale-snapshot incidents (one root cause, many answers). Review is daily: capacity K is
    a share of that day's runs. Reviewing an affected answer is what finds the incident; three
    reviewed affected answers identify the root cause (the one assumption added here)."""
    allr = pd.concat(dfs.values())
    out = []
    for root in sorted(allr.root.dropna().unique()):
        aff_all = allr[allr.root == root]
        day = allr[allr.day == aff_all.day.iloc[0]].sort_values("ts").reset_index(drop=True)
        aff = day.root == root
        t0 = day.ts[aff].min()
        minutes = ((day.ts - t0).dt.total_seconds() / 60).to_numpy()
        n = len(day)
        res = {
            "incident": root,
            "day": aff_all.day.iloc[0],
            "split": aff_all.split.iloc[0],
            "day_runs": n,
            "answers": int(aff.sum()),
            "households": int(day.hh[aff].nunique()),
            "window_min": round(float(minutes[aff.to_numpy()].max()), 0),
            "flagged": int((day.score[aff] > 0).sum()),
            "points": [],
            "outcomes": {},
        }
        for k in CAPACITIES:
            kk = max(1, round(n * k / 100))
            stats = {
                m: {"rev": [], "first": [], "third": [], "reached": []} for m in ("random", "risk")
            }
            hit = {m: np.zeros(n) for m in ("random", "risk")}
            for _ in range(N_DRAWS):
                sel = {"random": rng.permutation(n) < kk, "risk": day_ranks(day, rng) < kk}
                for m, s in sel.items():
                    hit[m] += s
                    t = np.sort(minutes[s & aff.to_numpy()])
                    stats[m]["rev"].append(len(t))
                    stats[m]["first"].append(t[0] if len(t) else np.nan)
                    stats[m]["third"].append(
                        t[ROOT_CAUSE_REVIEWS - 1] if len(t) >= ROOT_CAUSE_REVIEWS else np.nan
                    )
                    stats[m]["reached"].append(
                        int(((minutes < (t[0] if len(t) else 1e9)) & aff.to_numpy()).sum())
                    )
            res["outcomes"][str(k)] = {
                m: {
                    "reviewed": round(float(np.mean(v["rev"])), 2),
                    "found_share": round(float(np.mean(~np.isnan(v["first"]))), 3),
                    "first_min": None
                    if np.all(np.isnan(v["first"]))
                    else round(float(np.nanmean(v["first"])), 0),
                    "root_cause_share": round(float(np.mean(~np.isnan(v["third"]))), 3),
                    "reached_before_first": round(float(np.mean(v["reached"])), 1),
                }
                for m, v in stats.items()
            }
            for n_pt, i in enumerate(np.nonzero(aff.to_numpy())[0]):
                if k == CAPACITIES[0]:
                    res["points"].append(
                        {
                            "t": round(float(minutes[i]), 0),
                            "score": float(day.score[i]),
                            "p_risk": {},
                            "p_random": {},
                        }
                    )
                res["points"][n_pt]["p_risk"][str(k)] = round(float(hit["risk"][i] / N_DRAWS), 3)
                res["points"][n_pt]["p_random"][str(k)] = round(
                    float(hit["random"][i] / N_DRAWS), 3
                )
        out.append(res)
    return out


def quality(dfs: dict[str, pd.DataFrame]) -> dict:
    from advisor_qa.world.market_calendar import build_calendar
    from advisor_qa.world.price_params import load_price_config

    seed, p = load_price_config()
    cal = build_calendar(p, seed)
    regime = {
        d.isoformat(): ("stress" if cal.stress[i + 1] else "calm") for i, d in enumerate(cal.days)
    }
    allr = pd.concat(dfs.values())
    g = (
        allr.groupby("day")
        .agg(
            split=("split", "first"),
            runs=("run", "count"),
            errors=("err", "sum"),
            flagged=("score", lambda s: int((s > 0).sum())),
            incident=("root", lambda s: bool(s.notna().any())),
        )
        .reset_index()
    )
    g["regime"] = g.day.map(regime)
    g["flag_share"] = g.flagged / g.runs
    train = g[g.split == "train"].flag_share
    med = float(train.median())
    mad = float((train - med).abs().median())
    limit = med + MONITOR_ROBUST_SDS * 1.4826 * mad  # a robust upper limit, train days only
    g["alert"] = g.flag_share > limit
    ev = g[g.split != "train"]
    calm = g[g.regime == "calm"]
    stress = g[g.regime == "stress"]
    return {
        "days": g.to_dict("records"),
        "limit": round(limit, 4),
        "median": round(med, 4),
        "monitor": {
            "incident_days": int(ev.incident.sum()),
            "alerted_incident_days": int((ev.incident & ev.alert).sum()),
            "false_alarm_days": int((~ev.incident & ev.alert).sum()),
            "eval_days": int(len(ev)),
        },
        "regimes": {
            "calm": {
                "days": int(len(calm)),
                "error_rate": round(float(calm.errors.sum() / calm.runs.sum()), 4),
            },
            "stress": {
                "days": int(len(stress)),
                "error_rate": round(float(stress.errors.sum() / stress.runs.sum()), 4),
            },
        },
    }


def _short(v: object, n: int = 160) -> str:
    s = v if isinstance(v, str) else json.dumps(v, default=str)
    return s if len(s) <= n else s[: n - 1] + "…"


def console(df: pd.DataFrame) -> tuple[dict, dict]:
    """The prototype console's runs (every flagged run of the console split, with what a reviewer
    would open: question, answer, tool calls, checks fired; no hidden labels) and one worked
    example run (a D2 run caught by its own check) shown from both sides: as generated, with its
    household and hidden label, and as the QA layer sees it (spans, view, checks)."""
    from advisor_qa.pipeline.params import load_pipeline_config
    from advisor_qa.qa.view import derive_view, prompt_and_answer, tool_spans
    from advisor_qa.schema.trace import schema_fields
    from advisor_qa.store.labels import read_labels
    from advisor_qa.store.runs import read_runs

    params = load_pipeline_config()[1]
    by_run = df.set_index("run")
    is_d2 = df.modes.map(lambda m: m == ["D2"])
    caught = df.fired.map(lambda f: "unreported_account_gap" in f)
    pick = set(df[is_d2 & caught].run)
    example_id = None  # the first D2 run on a first turn with a whole account missing from the feed
    runs, example = [], {}
    for tr in read_runs(RUNS, CONSOLE_SPLIT):
        v = derive_view(tr, params)
        r = by_run.loc[v.run_id]
        whole_account_missing = set(v.accounts_in_crm) - set(v.accounts_in_feed)
        if example_id is None and v.run_id in pick and v.conversation_turn == 1:
            example_id = v.run_id if whole_account_missing else None
        if r.score <= 0 and v.run_id != example_id:
            continue
        prompt, answer = prompt_and_answer(tr)
        tools = [
            {"name": t.name, "ok": t.ok, "error": t.error_type, "ms": round(t.duration_ms)}
            for t in tool_spans(tr)
        ]
        base = {
            "run": v.run_id,
            "day": r.day,
            "time": v.timestamp.strftime("%H:%M"),
            "score": float(r.score),
            "fired": r.fired,
            "prompt": prompt,
            "answer": answer,
        }
        if r.score > 0:
            runs.append({**base, "household": v.household_id, "tools": tools})
        if v.run_id == example_id:
            example = {
                **base,
                "household": _household(v.household_id),
                "label": _label(read_labels(RUNS, CONSOLE_SPLIT)[v.run_id]),
                "accounts_in_crm": v.accounts_in_crm,
                "accounts_in_feed": v.accounts_in_feed,
                "spans": _spans(tr),
                "fields": _fields(v.model_dump(mode="json"), schema_fields()),
            }
    flagged = ("score", lambda s: int((s > 0).sum()))
    days = df.groupby("day").agg(runs=("run", "count"), flagged=flagged)
    meta = {
        "split": CONSOLE_SPLIT,
        "runs": len(df),
        "flagged": int((df.score > 0).sum()),
        "days": [{"day": d, **{k: int(x) for k, x in row.items()}} for d, row in days.iterrows()],
        "fires": dict(Counter(k for f in df.fired for k in f).most_common()),
    }
    runs.sort(key=lambda x: (-x["score"], x["day"], x["time"]))
    return {"meta": meta, "runs": runs}, example


def _spans(tr) -> list[dict]:
    """Every span of a trace in start order, with its attributes (long values shortened)."""
    out = []
    for s in sorted(tr.spans(), key=lambda s: int(s.startTimeUnixNano)):
        attrs = [{"key": kv.key, "value": _short(kv.value.py())} for kv in s.attributes]
        out.append(
            {
                "name": s.name,
                "parent": s.parentSpanId is not None,
                "ms": round(s.duration_ms),
                "ok": s.status.code != 2,  # STATUS_ERROR
                "attributes": attrs,
            }
        )
    return out


def _fields(view: dict, specs: list) -> list[dict]:
    """The QA view's fields with the example's value (for list fields, the first entry's)."""
    first = {lst: (view.get(lst) or [{}])[0] for lst in ("tool_calls", "holdings")}
    out = []
    for f in specs:
        item = next((it for it in first.values() if f.name in it), None)
        value = item.get(f.name) if item is not None else view.get(f.name)
        out.append(
            {"group": f.group, "name": f.name, "source": f.source.value, "value": _short(value, 90)}
        )
    return out


def _household(hh_id: str) -> dict:
    hh = pd.read_csv(REPO / "data/synthetic/households/households.csv").set_index("household_id")
    acc = pd.read_csv(REPO / "data/synthetic/households/accounts.csv")
    h = hh.loc[hh_id]
    cols = ["type", "in_crm", "held_away"]
    return {
        "id": hh_id,
        "advisor": h.advisor_id,
        "age": int(h.age),
        "total_value": float(h.total_value),
        "accounts": acc[acc.household_id == hh_id][cols].to_dict("records"),
    }


def _label(lb) -> dict:
    return {
        "error_present": lb.error_present,
        "modes": [m.value for m in lb.error_type],
        "severity": round(float(lb.severity), 2),
        "effective": {k.value: x for k, x in (lb.effective or {}).items()},
    }


def main(out: Path) -> None:
    from advisor_qa.scoring.weighted import WeightedSum

    rng = np.random.default_rng(SEED)
    weights = WeightedSum.from_catalogue().weights
    cat = pd.read_csv(CATALOGUE).set_index("test_id")
    rpn = {m: int(r.severity * r.likelihood * r.detectability) for m, r in cat.iterrows()}
    sev = cat["severity"].to_dict()
    log.info("loading the runs of every split")
    dfs = {s: load_split(s, weights) for s in SPLITS}
    log.info("simulating random sampling and tie-breaking (%d draws per split)", N_DRAWS)
    cap = {s: capture(dfs[s], rpn, sev, rng) for s in SPLITS}
    block = checks_block(dfs["test"], weights)
    meta = {
        "runs": {s: len(dfs[s]) for s in SPLITS},
        "errors": {s: int(dfs[s].err.sum()) for s in SPLITS},
        "high_impact_rpn": HIGH_IMPACT_RPN,
        "families": FAMILIES,
        "error_types": ERROR_TYPES,
        "priority": PRIORITY,
        "draws": N_DRAWS,
        "default_k": 10,
        "capacities": CAPACITIES,
        "report_split": "test",
        "distinct_scores": int(dfs["test"].score.nunique()),
    }
    meta["pipeline"] = pipeline_facts(dfs)
    meta["stress_runs_per_mode"] = meta["pipeline"]["stress"]["runs_per_mode"]
    files = {
        "meta": meta,
        "capture": cap,
        "scores": score_hist(dfs["test"]),
        "sensitivity": sensitivity(),
        "checks": block,
        "register": register(dfs, block, weights),
        "snowball": snowball(dfs, rng),
        "quality": quality(dfs),
    }
    log.info("exporting the console runs and the worked example")
    files["console"], files["example"] = console(dfs[CONSOLE_SPLIT])
    for d in files["checks"]["diagnostics"]:
        d["fitted"] = d["check"] in FITTED
        d["data_level"] = DATA_LEVEL.get(d["check"], 3)
    meta["data_levels"] = DATA_LEVELS
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.json"):
        old.unlink()
    for name, data in files.items():
        (out / f"{name}.json").write_text(
            json.dumps(
                data,
                separators=(",", ":"),
                default=lambda o: o.item() if hasattr(o, "item") else str(o),
            )
        )
    log.info("wrote %s", out)


if __name__ == "__main__":
    import sys

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "data")
