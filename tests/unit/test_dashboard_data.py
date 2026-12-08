"""The dashboard's data files (dashboard/data) agree with the catalogue and with each other."""

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "dashboard" / "data"
CATALOGUE = ROOT / "data" / "reference" / "test_catalogue.csv"


def load(name: str):  # type: ignore[no-untyped-def]
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


def test_register_comes_from_the_catalogue() -> None:
    cat = pd.read_csv(CATALOGUE).set_index("test_id")
    rows = load("register")
    assert {r["id"] for r in rows} == set(cat.index)
    for r in rows:
        c = cat.loc[r["id"]]
        assert (r["severity"], r["likelihood"], r["detectability"]) == (
            c["severity"], c["likelihood"], c["detectability"])  # fmt: skip
        assert r["rpn"] == r["severity"] * r["likelihood"] * r["detectability"]
        assert r["high_impact"] == (r["rpn"] >= load("meta")["high_impact_rpn"])


def test_capture_reconciles_with_the_runs() -> None:
    meta, cap = load("meta"), load("capture")
    for s in ("train", "val", "test"):
        c = cap[s]
        assert c["n"] == meta["runs"][s] and c["errors"] == meta["errors"][s]
        assert c["injected"]["all"] == c["errors"]
        for m in ("risk", "random"):
            for g, pts in c[m].items():
                assert all(
                    0 <= lo <= hi <= c["injected"][g] and lo - 1 <= mean <= hi + 1
                    for mean, lo, hi in pts)  # fmt: skip
        assert c["ks"] == meta["capacities"] == [5, 10]  # only the capacities we evaluate
        assert all(r[0] > m[0] for r, m in zip(c["risk"]["all"], c["random"]["all"], strict=True))


def test_snowball_and_quality_come_from_the_runs() -> None:
    snow, q, cap = load("snowball"), load("quality"), load("capture")
    assert len(snow) == 4 and all(i["flagged"] <= i["answers"] for i in snow)
    assert sum(d["errors"] for d in q["days"]) == sum(c["errors"] for c in cap.values())
    assert sum(d["runs"] for d in q["days"]) == sum(c["n"] for c in cap.values())
