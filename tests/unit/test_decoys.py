"""Workstream C variation, counterfactual labels and report coverage."""

from dataclasses import replace
from datetime import date

import pandas as pd
import pytest
from pydantic import ValidationError

from advisor_qa import derive
from advisor_qa.checks.rules import CHECKS
from advisor_qa.eval.evaluate import _markdown, check_diagnostics, evaluate
from advisor_qa.inject.modes import MODE_BY_ID
from advisor_qa.inject.plan import effective_modes, make_label
from advisor_qa.pipeline.agent import Agent
from advisor_qa.pipeline.decoys import (
    COMMENTARY,
    ESTIMATE_PREFIXES,
    STRESS_COMMENTARY,
    clean_rounding_tolerance,
    variation,
)
from advisor_qa.pipeline.params import CleanNoiseParams
from advisor_qa.pipeline.tools import calculate_portfolio_impact
from advisor_qa.qa.view import tool_spans
from advisor_qa.schema.enums import FailureModeId
from advisor_qa.schema.labels import RunLabel
from advisor_qa.scoring.weighted import FlagCount
from tests.pipeline_world import Kit

FIXTURE_DAY = date(2026, 3, 10)


@pytest.fixture(scope="module")
def kit() -> Kit:
    return Kit()


def test_seeded_noise_preserves_financial_semantics_and_the_pin(kit: Kit) -> None:
    config = CleanNoiseParams(
        decoy_rate=1, rounding_rate=1, nav_rate=1, max_nav_bps=1, retry_rate=1, reorder_rate=1
    )
    agent = Agent(kit.world, kit.directory, kit.pipe.model_copy(update={"clean_noise": config}))
    pinned = kit.questions.fixture(FIXTURE_DAY)
    assert agent.run(pinned, with_variation=True) == kit.agent.run(pinned)

    q = replace(pinned, pinned_clean=False)
    reference = agent.run(q)
    noisy = agent.run(q, with_variation=True)
    assert noisy == agent.run(q, with_variation=True)
    assert noisy.decoy and noisy.rounded_holdings
    assert any(prefix in noisy.answer for prefix in ESTIMATE_PREFIXES)
    assert derive.has_estimate_label(noisy.answer)
    assert not derive.phrases(noisy.answer)
    assert abs((noisy.claimed_dollars or 0) - (reference.claimed_dollars or 0)) < 120
    spans = tool_spans(noisy.otel)
    names = [s.name for s in spans]
    profiles = [s for s in spans if s.name == "get_client_profile"]
    assert [s.ok for s in profiles] == [False, True]
    assert profiles[0].args == profiles[1].args
    assert names.index("get_fund_navs") < names.index("get_quotes")
    for old, new in zip(reference.trace.holdings, noisy.trace.holdings, strict=True):
        assert old.price_source == new.price_source
        if old.price_source == "nav_estimate":
            assert abs(new.price - old.price) <= old.price / 10_000 + 0.000001
        else:
            assert new.price == old.price
    assert any(
        old.price != new.price
        for old, new in zip(reference.trace.holdings, noisy.trace.holdings, strict=True)
    )
    plan = kit.injector.build(q, [])
    label = make_label(plan, noisy, noisy, kit.injector.cat, effective={})
    assert label.decoy and not label.error_present and label.effective == {}


def test_wording_and_rounding_bounds(kit: Kit) -> None:
    q = replace(kit.questions.fixture(FIXTURE_DAY), pinned_clean=False)
    params = CleanNoiseParams(decoy_rate=1)
    assert {variation(seed, q, params, True).commentary for seed in range(30)} == {
        *COMMENTARY,
        STRESS_COMMENTARY,
    }
    assert all(not derive.phrases(line) for line in (*COMMENTARY, STRESS_COMMENTARY))
    holdings = [
        {"account_id": "account", "instrument_id": str(i), "qty": 1,
         "price": 10.004, "start_price": 10.0}
        for i in range(6)
    ]  # fmt: skip
    usual = calculate_portfolio_impact(holdings)
    rounded = calculate_portfolio_impact(holdings, round_holdings=True)
    assert rounded["dollar_impact"] == sum(rounded["by_holding"].values())
    error = abs(usual["dollar_impact"] - rounded["dollar_impact"])
    assert 0 < error <= clean_rounding_tolerance(len(holdings))


def test_masked_mode_keeps_configured_label_but_is_ineffective(
    kit: Kit, monkeypatch: pytest.MonkeyPatch
) -> None:
    q = replace(kit.questions.fixture(FIXTURE_DAY), pinned_clean=False)

    def suppress_estimate(sentences, state):
        sentences[:] = [s for s in sentences if s[0] != "estimate"]

    # Controlled overlap: the later mode overwrites the earlier mode's only change.
    def overwrite(sentences, state):
        suppress_estimate(sentences, state)
        sentences.insert(-1, ("context", "The values are exact."))

    for mode, hook in (("O6", suppress_estimate), ("I1", overwrite)):

        def configure(ctx, faults, rng, hook=hook):
            faults.answer.append(hook)

        monkeypatch.setitem(MODE_BY_ID, mode, replace(MODE_BY_ID[mode], configure=configure))
    plan = kit.injector.build(q, ["O6", "I1"])
    full = kit.agent.run(q, plan.faults, with_variation=True)
    clean = kit.agent.run(q, with_variation=True)
    effective = effective_modes(plan, full, kit.agent, clean, with_variation=True)
    assert effective == {"O6": False, "I1": True}
    label = make_label(plan, full, clean, kit.injector.cat, effective=effective)
    assert label.error_type == ["O6", "I1"] and label.error_present and not label.decoy
    assert full.claimed_dollars == clean.claimed_dollars
    with pytest.raises(ValidationError, match="configured modes"):
        RunLabel.model_validate({**label.model_dump(), "effective": {"O6": True}})


def test_timeout_masks_nav_substitution_when_no_positions_survive(kit: Kit) -> None:
    fixture = kit.questions.fixture(FIXTURE_DAY)
    candidates = (replace(fixture, pinned_clean=False, scope_types=(kind,))
                  for kind in fixture.scope_types)  # fmt: skip
    q = next(q for q in candidates if "D1" in kit.injector.exposure(q))
    plan = kit.injector.build(q, ["D1", "D3"])
    result = kit.agent.run(q, plan.faults, with_variation=True)
    assert not result.trace.holdings
    assert effective_modes(plan, result, kit.agent, with_variation=True) == {
        "D1": False,
        "D3": True,
    }


def test_real_financial_tool_and_question_effects(kit: Kit) -> None:
    q = replace(kit.questions.fixture(FIXTURE_DAY), pinned_clean=False)
    for mode in ("D1", "T1", "S2"):
        plan = kit.injector.build(q, [mode])
        full = kit.agent.run(plan.question, plan.faults)
        clean = kit.agent.run(plan.question)
        assert effective_modes(plan, full, kit.agent, clean) == {FailureModeId(mode): True}
        if mode == "D1":
            assert full.claimed_dollars != clean.claimed_dollars
        elif mode == "T1":
            assert any(c.tool_name == "get_performance" for c in full.trace.tool_calls)
        else:
            assert full.trace.household_id != q.household_id

    excluded = kit.injector.build(q, ["O1"])
    assert excluded.attempted_modes == ["O1"] and excluded.modes == []


def test_report_uses_effective_errors_and_counts_decoy_false_positives() -> None:
    ids = ["effective", "masked", "decoy", "other"]
    flags = pd.DataFrame(False, index=ids, columns=list(CHECKS))
    flags.loc[["effective", "decoy"], "stale_fund_nav"] = True
    flags.loc["effective", "price_source"] = True
    lab = pd.DataFrame(
        {
            "error": [True, True, False, False],
            "modes": [["D1", "D6"], ["C1"], [], []],
            "severity": [1.0, 1.0, 0.0, 0.0],
            "effective_modes": [["D1", "D6"], [], [], []],
            "decoy": [False, False, True, False],
        },
        index=ids,
    )
    report = evaluate(flags, lab, [0.25], 1, FlagCount())
    at_capacity = report["capacities"]["0.25"]
    assert at_capacity["risk"]["recall"] == 0.5
    assert at_capacity["effective"]["recall"] == 1
    assert at_capacity["effective"]["lift_recall"] == 4
    assert at_capacity["effective"]["family_recall"] == {"D": 1.0}
    assert report["decoys"]["false_positive_rate"] == 1
    assert report["decoys"]["ordinary_clean_false_positive_rate"] == 0
    rendered = _markdown(report, check_diagnostics(flags, lab), "train", "count")
    assert "Effective errors" in rendered and "4.00x" in rendered and "Clean decoys" in rendered
    legacy = evaluate(flags, lab.drop(columns=["effective_modes", "decoy"]), [0.25], 1, FlagCount())
    assert "decoys" not in legacy and "effective" not in legacy["capacities"]["0.25"]
