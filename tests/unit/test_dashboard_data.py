"""The dashboard's data files (dashboard/data) agree with the catalogue and with each other."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "dashboard" / "data"
CATALOGUE = ROOT / "data" / "reference" / "test_catalogue.csv"
BUILDER = ROOT / "dashboard" / "tools" / "build_dashboard_data.py"


def load(name: str):  # type: ignore[no-untyped-def]
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


def builder() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_dashboard_data", BUILDER)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_flag_frame_keeps_each_runs_flags() -> None:
    # Run ids are strings and the frame has a default 0..n-1 index, as in the generator.
    df = pd.DataFrame({"run": ["r-1", "r-2", "r-3"], "fired": [["a"], [], ["a", "b"]]})
    flags = builder().flag_frame(df, ["a", "b"])
    assert list(flags.index) == ["r-1", "r-2", "r-3"]
    assert flags["a"].tolist() == [True, False, True]
    assert flags["b"].tolist() == [False, False, True]
    assert flags.dtypes.eq(bool).all()


def test_check_table_counts_real_fires() -> None:
    diag = load("checks")["diagnostics"]
    assert sum(r["fires"] for r in diag) > 0
    # A primary check whose mode has runs on the test split and a perfect stress-set record
    # (D1, 40 of 40) must fire on the realistic split too.
    d1 = next(r for r in diag if r["mode"] == "D1")
    assert d1["mode_runs"] > 0 and d1["fires"] > 0 and d1["recall"] > 0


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


def test_check_definitions_cover_every_check() -> None:
    from advisor_qa.checks.rules import CHECKS

    diag = load("checks")["diagnostics"]
    assert [r["check"] for r in diag] == list(CHECKS)
    for r in diag:
        mode = CHECKS[r["check"]][1]
        assert r["definition"] and r["definition"][0].isupper()
        assert r["role"] == ("primary" if mode else "supporting")
        assert r["family"] in load("meta")["families"]


def test_pipeline_facts_agree_with_the_data() -> None:
    meta, diag, reg = load("meta"), load("checks")["diagnostics"], load("register")
    p = meta["pipeline"]
    assert p["world"]["runs"] == sum(meta["runs"].values())
    assert p["world"]["runs"] == p["world"]["days"] * p["world"]["questions_per_day"]
    assert p["injection"]["errors"] == sum(meta["errors"].values())
    assert p["checks"]["total"] == len(diag) == p["checks"]["primary"] + p["checks"]["supporting"]
    assert p["catalogue"]["modes"] == len(reg)
    assert set(p["catalogue"]["high_impact"]) == {r["id"] for r in reg if r["high_impact"]}
    assert p["stress"]["runs_per_mode"] * p["catalogue"]["modes"] == p["stress"]["runs_per_split"]
    eff = p["effective"]
    assert eff["runs_with_error"] == meta["errors"]["test"]
    for k, c in eff["capacities"].items():
        assert int(k) in meta["capacities"] and c["errors_caught"] <= eff["runs_with_error"]


def test_console_shows_flagged_runs_without_labels() -> None:
    c, checks = load("console"), {d["check"] for d in load("checks")["diagnostics"]}
    assert c["meta"]["flagged"] == len(c["runs"]) > 0
    assert sum(d["runs"] for d in c["meta"]["days"]) == c["meta"]["runs"]
    for r in c["runs"]:
        assert r["score"] > 0 and r["fired"] and set(r["fired"]) <= checks
        assert not {"err", "modes", "error_present", "label", "severity"} & set(r)
    scores = [r["score"] for r in c["runs"]]
    assert scores == sorted(scores, reverse=True)


def test_worked_example_is_a_caught_whole_account_gap() -> None:
    e = load("example")
    assert e["label"]["modes"] == ["D2"] and e["label"]["error_present"]
    assert "unreported_account_gap" in e["fired"]
    assert set(e["accounts_in_crm"]) - set(e["accounts_in_feed"])
    assert e["spans"][0]["parent"] is False
    assert len(e["fields"]) == load("meta")["pipeline"]["world"]["trace_fields"]


def test_every_check_has_a_kind_and_a_data_level() -> None:
    d = load("checks")["diagnostics"]
    assert all(isinstance(x["fitted"], bool) and x["data_level"] in (0, 1, 2, 3) for x in d)
    assert sum(x["fitted"] for x in d) == len(builder().FITTED)
