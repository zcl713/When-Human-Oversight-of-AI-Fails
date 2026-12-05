"""Random review vs risk-based review at capacity K. The only step that reads hidden labels.

`uv run python -m advisor_qa.eval.evaluate --runs data/synthetic/runs --split test
    --out data/synthetic/eval`

At each capacity K (share of runs a reviewer can inspect; config `review_capacity_k`), the
reviewed set is either a random K or the top K by risk score (ties broken by a seeded draw per
run). The reviewer is assumed to catch every error they see (decisions.md, 2026-11-13), so the
comparison is which errors land in the reviewed set. Random review is reported as its expectation
and a 5-95% band over seeded draws.
"""

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

from advisor_qa.checks.rules import CHECKS, CrmDirectory, run_checks
from advisor_qa.pipeline.params import load_pipeline_config
from advisor_qa.qa.view import derive_view
from advisor_qa.scoring.weighted import FlagCount, Scorer, WeightedSum
from advisor_qa.store.labels import read_labels
from advisor_qa.store.runs import DIRECTORY_FILE, read_manifest, read_runs
from advisor_qa.world.params import DEFAULT_CONFIG, REPO_ROOT
from advisor_qa.world.streams import stream

RANDOM_DRAWS = 1000


def flag_table(root: Path, split: str) -> pd.DataFrame:
    """One row per run (index run_id), one bool column per check. Each run's OpenTelemetry trace
    is turned into the QA view first; checks see the view and the raw tool results."""
    directory = CrmDirectory.read(root / DIRECTORY_FILE)
    params = load_pipeline_config()[1]
    rows = {}
    for trace in read_runs(root, split):
        view = derive_view(trace, params)
        rows[view.run_id] = run_checks(view, trace, directory)
    return pd.DataFrame.from_dict(rows, orient="index")[list(CHECKS)].astype(bool)


def label_table(root: Path, split: str) -> pd.DataFrame:
    labels = read_labels(root, split)
    return pd.DataFrame(
        {
            "error": [lb.error_present for lb in labels.values()],
            "modes": [[m.value for m in lb.error_type] for lb in labels.values()],
            "severity": [lb.severity for lb in labels.values()],
            "effective_modes": [
                None
                if lb.effective is None
                else [m.value for m, hit in lb.effective.items() if hit]
                for lb in labels.values()
            ],
            "decoy": [lb.decoy for lb in labels.values()],
        },
        index=list(labels),
    )


def risk_order(scores: pd.Series, seed: int) -> list[str]:
    tie = {r: float(stream(seed, "review_tiebreak", r).random()) for r in scores.index}
    return sorted(scores.index, key=lambda r: (-scores[r], tie[r], r))


def _capture(sel: list[str], lab: pd.DataFrame) -> dict[str, float]:
    s = lab.loc[sel]
    errors = int(lab["error"].sum())
    return {
        "reviewed": len(sel),
        "errors_caught": int(s["error"].sum()),
        "recall": float(s["error"].sum() / errors) if errors else 0.0,
        "precision": float(s["error"].mean()) if len(sel) else 0.0,
        "severity_capture": float(s["severity"].sum() / lab["severity"].sum())
        if lab["severity"].sum()
        else 0.0,
    }


def _mode_recall(sel: list[str], lab: pd.DataFrame) -> dict[str, float]:
    out: dict[str, float] = {}
    exploded = lab.explode("modes").dropna(subset=["modes"])
    in_sel = exploded.index.isin(sel)
    for mode, grp in exploded.groupby("modes"):
        out[str(mode)] = float(in_sel[exploded["modes"] == mode].mean()) if len(grp) else 0.0
    return out


def _family_recall(selected: list[str], modes: pd.Series) -> dict[str, float]:
    families = modes.map(lambda ms: sorted({m[0] for m in ms})).explode()
    return {
        str(key): float(group.index.isin(selected).mean())
        for key, group in families.groupby(families)
    }


def _effective_metrics(
    selected: list[str], modes: pd.Series, random_recall: float
) -> dict[str, Any]:
    """Run-level recall/lift and family recall, using only recorded effective modes."""
    detected = modes.index.isin(selected)
    recall = float(detected.mean()) if len(modes) else None
    return {
        "errors_caught": int(detected.sum()),
        "recall": recall,
        "random_recall_expected": random_recall if len(modes) else None,
        "lift_recall": recall / random_recall if recall is not None and random_recall else None,
        "family_recall": _family_recall(selected, modes),
    }


def _decoy_metrics(flags: pd.DataFrame, lab: pd.DataFrame) -> dict[str, Any]:
    cohort = lab["decoy"].eq(True)
    clean_control = lab["decoy"].eq(False) & ~lab["error"]
    flagged = flags.any(axis=1)
    n = int(cohort.sum())
    fp = int((cohort & flagged).sum())
    return {
        "runs": n,
        "false_positives": fp,
        "false_positive_rate": fp / n if n else None,
        "precision": 0.0 if fp else None,
        "ordinary_clean_runs": int(clean_control.sum()),
        "ordinary_clean_false_positive_rate": (
            float(flagged[clean_control].mean()) if clean_control.any() else None
        ),
        "false_positives_by_check": {
            str(name): int(count) for name, count in flags.loc[cohort].sum().items()
        },
    }


def evaluate(
    flags: pd.DataFrame, lab: pd.DataFrame, capacities: list[float], seed: int, scorer: Scorer
) -> dict[str, Any]:
    lab = lab.loc[flags.index]
    scores = flags.apply(lambda row: scorer.score(row.to_dict()), axis=1)
    order = risk_order(scores, seed)
    n = len(flags)
    rng = np.random.default_rng([seed, 99])
    ids = np.array(flags.index)
    result: dict[str, Any] = {
        "runs": n,
        "runs_with_error": int(lab["error"].sum()),
        "prevalence": float(lab["error"].mean()),
        "flagged_any": float(flags.any(axis=1).mean()),
        "capacities": {},
    }
    has_effective = "effective_modes" in lab and lab["effective_modes"].notna().any()
    if has_effective:
        known = lab["effective_modes"].dropna()
        effective = known[known.map(bool)]
        result["runs_with_effective_labels"] = len(known)
        result["runs_with_effective_error"] = len(effective)
    if "decoy" in lab and lab["decoy"].notna().any():
        result["decoys"] = _decoy_metrics(flags, lab)
    for k_share in capacities:
        k = math.ceil(k_share * n)
        risk = order[:k]
        draws = [_capture(list(rng.choice(ids, size=k, replace=False)), lab)
                 for _ in range(RANDOM_DRAWS)]  # fmt: skip
        rand = {key: float(np.mean([d[key] for d in draws])) for key in draws[0]}
        band = {key: [float(np.percentile([d[key] for d in draws], q)) for q in (5, 95)]
                for key in ("errors_caught", "recall", "severity_capture")}  # fmt: skip
        rc = _capture(risk, lab)
        result["capacities"][f"{k_share:g}"] = {
            "k": k,
            "risk": rc,
            "random_mean": rand,
            "random_band_5_95": band,
            "lift_recall": rc["recall"] / rand["recall"] if rand["recall"] else None,
            "mode_recall_risk": _mode_recall(risk, lab),
            "mode_recall_random_expected": k / n,
            "mode_family_recall_risk": _effective_metrics(risk, lab["modes"][lab["error"]], k / n)[
                "family_recall"
            ],
        }
        if has_effective:
            result["capacities"][f"{k_share:g}"]["effective"] = _effective_metrics(
                risk, effective, k / n
            )
    return result


def check_diagnostics(flags: pd.DataFrame, lab: pd.DataFrame) -> pd.DataFrame:
    """Per mapped check: how often it fires, and its precision / recall for its own mode."""
    lab = lab.loc[flags.index]
    rows = []
    for name, (_, mode) in CHECKS.items():
        fired = flags[name]
        has = lab["modes"].apply(lambda ms, m=mode: m in ms) if mode else lab["error"]
        tp = int((fired & has).sum())
        rows.append(
            {
                "check": name,
                "mode": mode or "(any error)",
                "fires": int(fired.sum()),
                "mode_runs": int(has.sum()),
                "precision": tp / fired.sum() if fired.sum() else float("nan"),
                "recall": tp / has.sum() if has.sum() else float("nan"),
            }
        )
    return pd.DataFrame(rows)


def _metric(value: float | None, spec: str, suffix: str = "") -> str:
    return "n/a" if value is None else format(value, spec) + suffix


def _family_summary(recall: dict[str, float]) -> str:
    return ", ".join(f"{name} {value:.1%}" for name, value in sorted(recall.items())) or "n/a"


def _markdown(rep: dict[str, Any], diag: pd.DataFrame, split: str, scorer_name: str) -> str:
    lines = [
        f"# Review at capacity K: {split} split (SYNTHETIC data)",
        "",
        f"- runs: {rep['runs']}, with an injected error: {rep['runs_with_error']} "
        f"({rep['prevalence']:.1%}); flagged by at least one check: {rep['flagged_any']:.1%}",
        f"- risk score: {scorer_name}; the reviewer catches every error in the reviewed set",
        "",
        "| K | reviewed | risk: errors caught | random: errors caught (5-95%) | risk recall | "
        "random recall | lift | risk severity capture | random severity capture |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for k, c in rep["capacities"].items():
        r, m, b = c["risk"], c["random_mean"], c["random_band_5_95"]
        lift = _metric(c["lift_recall"], ".2f", "x")
        lines.append(
            f"| {float(k):.0%} | {c['k']} | {r['errors_caught']} | {m['errors_caught']:.0f} "
            f"({b['errors_caught'][0]:.0f}-{b['errors_caught'][1]:.0f}) | {r['recall']:.1%} | "
            f"{m['recall']:.1%} | {lift} | {r['severity_capture']:.1%} | "
            f"{m['severity_capture']:.1%} |"
        )
    if "decoys" in rep:
        d = rep["decoys"]
        lines += [
            "",
            "## Clean decoys",
            "",
            f"- Runs: {d['runs']}. Flagged: {d['false_positives']}. "
            f"False-positive rate: {_metric(d['false_positive_rate'], '.1%')}.",
            f"- Alert precision within the clean decoy cohort: {_metric(d['precision'], '.1%')}. "
            "All alerts in this cohort are false positives.",
            f"- Other clean runs: {d['ordinary_clean_runs']}. False-positive rate: "
            f"{_metric(d['ordinary_clean_false_positive_rate'], '.1%')}.",
        ]
        counts = ", ".join(f"{name} ({count})"
                           for name, count in d["false_positives_by_check"].items()
                           if count)  # fmt: skip
        if counts:
            lines.append(f"- Checks that flagged decoys: {counts}.")
    if "runs_with_effective_error" in rep:
        lines += [
            "",
            "## Effective errors",
            "",
            f"- Runs with an effective error: {rep['runs_with_effective_error']} "
            f"of {rep['runs_with_effective_labels']} runs with measured labels.",
            "",
            "| K | risk recall | random expected recall | lift | risk recall by mode family |",
            "|---|---|---|---|---|",
        ]
        for k, c in rep["capacities"].items():
            e = c["effective"]
            family = _family_summary(e["family_recall"])
            lines.append(
                f"| {float(k):.0%} | {_metric(e['recall'], '.1%')} | "
                f"{_metric(e['random_recall_expected'], '.1%')} | "
                f"{_metric(e['lift_recall'], '.2f', 'x')} | "
                f"{family} |"
            )
    first = next(iter(rep["capacities"].values()))
    lines += ["", f"Share of each mode's runs in the risk-reviewed set at K = "
                  f"{float(next(iter(rep['capacities']))):.0%} (random: "
                  f"{first['mode_recall_random_expected']:.1%}):", ""]  # fmt: skip
    lines.append(
        f"- By configured mode family: {_family_summary(first['mode_family_recall_risk'])}"
    )
    lines += [f"- {m}: {v:.0%}" for m, v in sorted(first["mode_recall_risk"].items())]
    lines += [
        "",
        "## Checks (precision / recall for the mode each is mapped to)",
        "",
        "| check | mode | fires | mode runs | precision | recall |",
        "|---|---|---|---|---|---|",
    ]
    for r in diag.itertuples(index=False):
        lines.append(f"| {r.check} | {r.mode} | {r.fires} | {r.mode_runs} | "
                     f"{r.precision:.2f} | {r.recall:.2f} |")  # fmt: skip
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--runs", type=Path, default=REPO_ROOT / "data/synthetic/runs")
    ap.add_argument("--split", default="test", choices=["train", "val", "test"])
    ap.add_argument("--out", type=Path, default=REPO_ROOT / "data/synthetic/eval")
    ap.add_argument("--scorer", default="weighted", choices=["weighted", "count"])
    args = ap.parse_args()

    cfg = yaml.safe_load(DEFAULT_CONFIG.read_text(encoding="utf-8"))
    capacities = [float(x) for x in cfg["review_capacity_k"]]
    seed = read_manifest(args.runs).seed
    scorer: Scorer = WeightedSum.from_catalogue() if args.scorer == "weighted" else FlagCount()
    flags = flag_table(args.runs, args.split)
    lab = label_table(args.runs, args.split)
    rep = evaluate(flags, lab, capacities, seed, scorer)
    diag = check_diagnostics(flags, lab)
    out = args.out / args.split
    out.mkdir(parents=True, exist_ok=True)
    flags.to_csv(out / "flags.csv", index_label="run_id")
    (out / "report.json").write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
    md = _markdown(rep, diag, args.split, args.scorer)
    (out / "report.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
