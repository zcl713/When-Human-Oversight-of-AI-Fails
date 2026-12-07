"""Per-mode recall on the stress set (pipeline/stress.py), which forces each mode on its own runs.

`uv run python -m advisor_qa.eval.stress_report --runs data/synthetic/stress --split train
    --out data/synthetic/eval/stress_report_train.md`

For every mode: how many forced runs there are, in how many the error took effect (a forced
mode can still change nothing, for example when another mode masks it), and how many of the
effective runs the mode's own check flags, any check flags, and which other checks fire. Reads
hidden labels, so it is an evaluation step. Tune checks on the train split only.

Recall here is balanced across modes, not realistic; it says whether a check can see its mode, not
how a reviewer's time is spent (the lift in `evaluate` says that). There is no precision: every
run has an error.
"""

import argparse
from collections import Counter
from pathlib import Path

import pandas as pd

from advisor_qa.checks.rules import CHECKS
from advisor_qa.eval.evaluate import flag_table
from advisor_qa.eval.phrasing_report import POOL_MODES, rows
from advisor_qa.schema.enums import FailureModeId
from advisor_qa.store.labels import read_labels
from advisor_qa.world.params import REPO_ROOT

MAPPED = {mode: name for name, (_, mode) in CHECKS.items() if mode}


def _took_effect(effective: dict[FailureModeId, bool] | None, mode: str) -> bool:
    """Did the forced mode change anything observable (unknown for older labels counts as yes)?"""
    return effective is None or effective.get(FailureModeId(mode), True)


def table(root: Path, split: str) -> pd.DataFrame:
    """One row per mode: forced runs, effective runs, and recall of its own check and of any."""
    flags = flag_table(root, split)
    labels = read_labels(root, split)
    out = []
    for mode in sorted({rid.rsplit("-", 1)[1] for rid in labels}):
        ids = [r for r in labels if r.endswith(f"-{mode}")]
        eff = [r for r in ids if _took_effect(labels[r].effective, mode)]
        own = sum(bool(flags.loc[r, MAPPED[mode]]) for r in eff)
        anyc = sum(bool(flags.loc[r].any()) for r in eff)
        other: Counter[str] = Counter()
        for r in eff:
            other.update(k for k in flags.columns if flags.loc[r, k] and k != MAPPED[mode])
        top = ", ".join(f"{k} {v}" for k, v in other.most_common(3))
        out.append({"mode": mode, "check": MAPPED[mode], "forced": len(ids), "effective": len(eff),
                    "own": own, "any": anyc, "others": top})  # fmt: skip
    return pd.DataFrame(out)


def render(df: pd.DataFrame, styles: pd.DataFrame, split: str) -> str:
    lines = [
        f"# Per-mode recall on the stress set ({split} split)",
        "",
        "Every run forces its mode. `effective` counts runs where the error changed something "
        "observable; recall is over those. `own` is the mode's mapped check, `any` is any check. "
        "Balanced across modes, so read it as 'can the check see its mode', not as lift.",
        "",
        "| mode | check | forced | effective | own check | any check | other checks that fire |",
        "|---|---|---|---|---|---|---|",
    ]
    for _, r in df.iterrows():
        n = max(int(r["effective"]), 1)
        lines.append(
            f"| {r['mode']} | {r['check']} | {r['forced']} | {r['effective']} | "
            f"{int(r['own'])} ({r['own'] / n:.0%}) | {int(r['any'])} ({r['any'] / n:.0%}) | "
            f"{r['others']} |"
        )
    if len(styles):
        g = styles.groupby(["mode", "style"])["caught"].agg(["size", "sum"]).reset_index()
        lines += ["", "## Recall by wording style (the modes whose text comes from the pools)", "",
                  "| mode | style | runs | caught | recall |", "|---|---|---|---|---|"]  # fmt: skip
        for _, r in g.iterrows():
            lines.append(f"| {r['mode']} | {r['style']} | {r['size']} | {int(r['sum'])} | "
                         f"{r['sum'] / r['size']:.0%} |")  # fmt: skip
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--runs", type=Path, default=REPO_ROOT / "data/synthetic/stress")
    ap.add_argument("--split", default="train")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    df = table(args.runs, args.split)
    styles = rows(args.runs, args.split)
    styles = styles[styles["mode"].isin(POOL_MODES)]
    text = render(df, styles, args.split)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
