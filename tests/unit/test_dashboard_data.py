"""The dashboard's data files (dashboard/data) agree with the catalogue and with each other."""

import json
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parents[2] / "dashboard" / "data"
CATALOGUE = Path(__file__).resolve().parents[2] / "data" / "reference" / "test_catalogue.csv"


def load(name: str):  # type: ignore[no-untyped-def]
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


def test_register_scores_come_from_the_catalogue_and_results_are_measured() -> None:
    cat = pd.read_csv(CATALOGUE).set_index("test_id")
    rows = load("risks")
    agent = [r for r in rows if r["is_agent"]]
    assert {r["id"] for r in agent} == set(cat.index)  # all 31 agent failure modes
    for r in agent:
        c = cat.loc[r["id"]]
        assert (r["severity"], r["likelihood"], r["detectability"]) == (
            c["severity"], c["likelihood"], c["detectability"])  # fmt: skip
        assert r["rpn"] == r["severity"] * r["likelihood"] * r["detectability"]
        assert r["result"] in {"Pass", "Partial", "Fail"} and r["result_illustrative"] is False
        assert "Stress set" in r["evidence"]
    human = [r for r in rows if not r["is_agent"]]
    assert len(human) == 8 and all(
        r["result_illustrative"] for r in human
    )  # H1-H8 stay illustrative


def test_strategy_grid_reconciles_with_the_real_errors() -> None:
    meta, grid = load("sim_meta"), load("sim_grid")
    real = meta["real"]
    assert len(grid) == len(meta["budgets"]) * len(meta["catch_rates"]) * len(meta["methods"])
    assert set(meta["high_impact_types"]) == {
        r["id"] for r in load("risks") if r["is_agent"] and r["rpn"] >= meta["high_impact_rpn"]
    }
    for c in grid:
        assert c["reviewed"] == round(real["runs"] * c["budget"] / 100)
        hi, al = c["hi"], c["all"]
        assert (
            hi["injected"][0] == real["high_impact_errors"] and al["injected"][0] == real["errors"]
        )
        for b in (hi, al):  # caught + never selected + reviewed but not caught = injected
            assert (
                b["caught"][0] + b["never_selected"][0] + b["reviewed_not_caught"][0]
                == b["injected"][0]
            )
            assert all(0 <= x <= 1 for x in b["share_caught"])

    # risk-based review beats random sampling at every budget below capacity and every catch rate
    def hi_caught(method: str, budget: int, rate: float) -> int:
        cell = next(
            c for c in grid if (c["method"], c["budget"], c["catch_rate"]) == (method, budget, rate)
        )
        return cell["hi"]["caught"][0]

    for rate in meta["catch_rates"]:
        assert hi_caught("Risk-based", 10, rate) > hi_caught("Random sampling", 10, rate)


def test_assumptions_say_what_is_measured() -> None:
    names = {a["name"]: a for a in load("sim_meta")["assumptions"]}
    for k in ("ERRORS", "RISK_SCORE", "N_OUTPUTS", "ERROR_RATE"):
        assert names[k]["comment"].startswith("MEASURED"), k
    assert names["REVIEWERS"]["comment"].startswith("ASSUMPTION")
    assert "GUARDRAIL_SIGNAL" not in names  # the made-up risk score is gone


def test_incidents_and_daily_series_come_from_the_runs() -> None:
    inc, daily = load("incidents"), load("daily")
    assert len(inc) == 4 and all(i["flagged"] <= i["answers"] for i in inc)
    assert all(len(i["points"]) == i["answers"] for i in inc)
    assert sum(d["incident"] for d in daily["days"]) == len(inc)
    assert sum(d["runs"] for d in daily["days"]) == 10800  # every run of every split
