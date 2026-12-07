"""The stress set forces each mode on questions it applies to, in every split."""

from pathlib import Path

from advisor_qa.eval.stress_report import render, table
from advisor_qa.inject.modes import MODE_BY_ID
from advisor_qa.pipeline.generate import write_dataset
from advisor_qa.pipeline.stress import generate_stress
from advisor_qa.world.instruments import load_instruments
from tests.pipeline_world import config, prices, tables


def test_each_mode_is_forced_on_its_own_runs(tmp_path: Path) -> None:
    seed, pipe, inj = config()
    t = tables()
    ds = generate_stress(t.households, t.accounts, t.holdings, load_instruments(), prices(), pipe,
                         inj, seed, per_mode=2, max_days=60)  # fmt: skip
    labels = [lb for s in ds.labels.values() for lb in s]
    forced = {lb.run_id.rsplit("-", 1)[1] for lb in labels}
    assert forced <= set(MODE_BY_ID) and len(forced) >= 25  # most modes apply in a small world
    ids = [lb.run_id for lb in labels]
    assert len(ids) == len(set(ids))
    for lb in labels:
        mode = lb.run_id.rsplit("-", 1)[1]
        assert lb.error_present and mode in {m.value for m in lb.error_type}, (mode, lb)
        assert lb.effective is not None and mode in {m.value for m in lb.effective}
    per = {m: sum(lb.run_id.endswith(f"-{m}") for lb in labels) for m in forced}
    assert max(per.values()) <= 2 * 3  # per mode and split

    # the report reads the written set: one row per forced mode, recall over effective runs
    write_dataset(ds, tmp_path, seed)
    df = table(tmp_path, "train")
    assert set(df["mode"]) <= set(MODE_BY_ID) and (df["own"] <= df["effective"]).all()
    assert (df["effective"] <= df["forced"]).all() and (df["any"] >= df["own"] * 0).all()
    assert "| mode | check | forced |" in render(df, df.iloc[0:0].assign(style=[]), "train")
