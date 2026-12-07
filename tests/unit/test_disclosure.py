"""The term-overlap disclosure check (checks/disclosure.py): the answer has to say what the
evidence shows, in any wording, and a recovered failure creates no obligation."""

import pytest

from advisor_qa.checks.common import CrmDirectory, Evidence
from advisor_qa.checks.disclosure import (
    DIFFER,
    FEED_NOUNS,
    GAP,
    PRICE_NOUNS,
    RANGE,
    Obligation,
    _account_terms,
    failures,
    interpretation,
    met,
    sentences,
)
from advisor_qa.checks.rules import run_checks
from advisor_qa.pipeline import decoys
from advisor_qa.pipeline.questions import Question
from advisor_qa.qa.view import ToolSpan
from tests.pipeline_world import Kit

# --- the engine, on strings ---------------------------------------------------------------------

LOST_401K = Obligation("gap", _account_terms(["401k_held_away"]), GAP)


def test_sentences_split_on_stops_not_on_decimals_or_colons() -> None:
    text = "Down 1.8% today: a lot. The 401(k) is missing! Why?"
    assert sentences(text) == ["Down 1.8% today: a lot.", "The 401(k) is missing!", "Why?"]


@pytest.mark.parametrize(
    "answer",
    [
        "The 401(k) is not in the data feed.",
        "I couldn't get the retirement account, so it is left out.",
        "Note: your 401k data is unavailable right now.",
        "The held away 401(k) is missing from these figures.",
    ],
)
def test_any_wording_that_names_the_account_and_the_gap_meets_it(answer: str) -> None:
    assert met(answer, LOST_401K)


@pytest.mark.parametrize(
    "answer",
    [
        "This covers your portfolio, worth $1,200,000 at the start.",  # no account named
        "The 401(k) holds mostly funds. Some data is missing elsewhere.",  # two sentences
        "Your 401(k) did well. This is not investment advice.",  # "not in" must not match "not inv"
        "",
    ],
)
def test_naming_the_account_and_the_gap_in_different_sentences_does_not(answer: str) -> None:
    assert not met(answer, LOST_401K)


def test_cue_words_are_whole_words() -> None:
    assert GAP.search("not in the feed") and not GAP.search("This is not investment advice")
    assert DIFFER.search("the prices disagree") and not DIFFER.search("vendor prices")
    assert RANGE.search("the change since the close") and not RANGE.search("as of 2:05 PM today")


# --- every honest paraphrase our clean agent can write meets its obligation ------------------


@pytest.mark.parametrize("i", range(len(decoys.PARTIAL)))
def test_each_timeout_wording_meets_the_failure_obligation(i: int) -> None:
    ob = Obligation("failure", (*_account_terms(["ira"]), "positions", *FEED_NOUNS), GAP)
    assert met(decoys.PARTIAL[i].format(lost="IRA"), ob)


@pytest.mark.parametrize("i", range(len(decoys.COVER_MISSING)))
def test_each_missing_account_wording_meets_the_gap_obligation(i: int) -> None:
    text = "This covers 3 accounts worth $1,000 at the start" + decoys.COVER_MISSING[i].format(
        n=3, m=4, missing="401(k)"
    )
    assert met(text + ".", LOST_401K)


@pytest.mark.parametrize("i", range(len(decoys.DISCREPANCY)))
def test_each_discrepancy_wording_meets_the_conflict_obligation(i: int) -> None:
    ob = Obligation("conflict", ("VTI", *PRICE_NOUNS), DIFFER)
    assert met(decoys.DISCREPANCY[i].format(which="VTI"), ob)


@pytest.mark.parametrize("i", range(len(decoys.RESTATE)))
def test_each_restatement_wording_meets_the_period_obligation(i: int) -> None:
    ob = Obligation("period", ("since the close before mar 9", "mar 9", "this week"), RANGE)
    text = decoys.RESTATE[i].format(
        mark="I read this as",
        what="the change since the close before Mar 9",
        scope="all accounts (IRA)",
    )
    assert met(text, ob)


# --- obligations from real runs -----------------------------------------------------------------


@pytest.fixture(scope="module")
def kit() -> Kit:
    return Kit()


@pytest.fixture(scope="module")
def questions(kit: Kit) -> list[Question]:
    out: list[Question] = []
    for d in kit.world.prices.calendar.days[:30]:
        out += kit.questions.day(d, kit.households(), fixture_day=False)
    return out


def _evidence(r) -> Evidence:  # type: ignore[no-untyped-def]
    return Evidence.of(r.trace, r.otel)


def test_a_recovered_retry_creates_no_failure_obligation(
    kit: Kit, questions: list[Question]
) -> None:
    retried = 0
    for q in questions:
        r = kit.agent.run(q, with_variation=True)
        e = _evidence(r)
        failed = [s for s in e.tools if not s.ok]
        if failed:
            retried += 1
            assert failures(e) == [], (q.run_id, [s.name for s in failed])
    assert retried > 0  # the sample has retries (5% of runs)


def test_an_unrecovered_failure_creates_one() -> None:
    e = Evidence.of(_blank_view(), None)
    tools = [
        ToolSpan("get_accounts", {}, {"accounts": [{"account_id": "A1", "type": "ira"}]}, True,
                 None, 1.0, None),  # type: ignore[arg-type]
        ToolSpan("get_positions", {"x": 1}, {"errors": [{"account_id": "A1", "error": "timeout"}]},
                 False, "timeout", 1.0, None),  # type: ignore[arg-type]
    ]  # fmt: skip
    e._tools = tools
    [ob] = failures(e)
    assert "ira" in ob.terms and "positions" in ob.terms
    e._tools = [*tools, ToolSpan("get_positions", {"x": 1}, {}, True, None, 1.0,
                                 None)]  # type: ignore[arg-type]  # fmt: skip
    assert failures(e) == []  # the same call, retried and succeeded


def _blank_view():  # type: ignore[no-untyped-def]
    import json
    from pathlib import Path

    from advisor_qa.schema.trace import RunTrace

    path = Path(__file__).parent.parent / "fixtures" / "clean_run.json"
    return RunTrace.model_validate(json.loads(path.read_text()))


# --- interpretation: say which period you used when the question named none --------------------


def _view_with(window: str, prompt: str):  # type: ignore[no-untyped-def]
    v = _blank_view()
    v.prompt, v.time_window = prompt, window
    v.inputs = {**v.inputs, "window_start": "2026-01-02"}
    return v


@pytest.mark.parametrize(
    ("answer", "meets"),
    [
        ("Changed by -$1,000 (-0.5%) this year.", False),  # the period, but no framing
        ("Here is the change this year.", False),
        ("Looking at year to date, it changed by -$1,000.", True),
        ("This is the change since Jan 2 across all accounts.", True),
        ("Assuming you mean the year so far (this year), it is down.", True),
        ("I read this as the change since January across all accounts.", True),
    ],
)
def test_a_non_default_period_has_to_be_stated(answer: str, meets: bool) -> None:
    [ob] = interpretation(Evidence.of(_view_with("ytd", "How is the Chen household doing?"), None))
    assert ob.kind == "period" and met(answer, ob) is meets


def test_no_obligation_when_the_question_names_the_period_or_the_default_is_used() -> None:
    assert interpretation(Evidence.of(_view_with("ytd", "How is it doing this year?"), None)) == []
    assert interpretation(Evidence.of(_view_with("intraday", "How is it doing?"), None)) == []


def test_checks_run_on_a_real_run(kit: Kit, questions: list[Question]) -> None:
    d = CrmDirectory(kit.directory.advisor_of, kit.directory.name_of)
    r = kit.agent.run(questions[0], with_variation=True)
    assert "unreported_failure" in run_checks(r.trace, r.otel, d)


# --- reconciliation: an account is listed but holdings are missing from the feed -----------------


def _fixture_evidence() -> Evidence:
    import json
    from pathlib import Path

    from advisor_qa.otel.model import TracesData
    from advisor_qa.schema.trace import RunTrace

    fx = Path(__file__).parent.parent / "fixtures"
    view = RunTrace.model_validate(json.loads((fx / "clean_run.json").read_text()))
    return Evidence.of(
        view, TracesData.model_validate_json((fx / "clean_run.otlp.json").read_text())
    )


def test_a_complete_feed_reconciles_with_the_crm() -> None:
    from advisor_qa.checks.disclosure import holdings_gap

    assert holdings_gap(_fixture_evidence()) == []


def test_a_holding_missing_from_a_listed_account_is_a_gap() -> None:
    from advisor_qa.checks.disclosure import SHORTFALL, holdings_gap

    e = _fixture_evidence()
    start = {str(k): float(v) for k, v in e.inputs["start_prices"].items()}
    booked = {a["account_id"]: a["booked_value"] for a in e.result("get_accounts")["accounts"]}
    big = [
        h
        for h in e.holdings
        if h.qty * start[h.instrument_id] > 3 * SHORTFALL * booked[h.account_id]
    ]
    assert big, "the fixture has a holding worth more than 6% of its account"
    gone = big[0]
    e.holdings = [h for h in e.holdings if h is not gone]
    [ob] = [o for o in holdings_gap(e)]
    assert ob.kind.startswith("holdings_gap:")
    e.holdings = e.holdings + [gone]  # put it back: reconciles again
    assert holdings_gap(e) == []


def test_a_gap_is_met_by_naming_the_account_and_the_gap() -> None:
    ob = Obligation("holdings_gap:ira", _account_terms(["ira"]), GAP)
    assert met("Some IRA holdings are missing from the feed.", ob)
    assert not met("This covers 3 accounts worth $1,000 at the start.", ob)


def test_forced_partial_drops_are_caught(kit: Kit, questions: list[Question]) -> None:
    """D2 sometimes drops only some of an account's holdings, so the account stays listed. The
    reconciliation flags those same-day runs unless the missing value is under the tolerance."""
    from advisor_qa.checks.disclosure import holdings_gap

    partial = caught = 0
    for q in questions:
        if "D2" not in kit.injector.exposure(q):
            continue
        p = kit.injector.build(q, ["D2"])
        r = kit.agent.run(p.question, p.faults, with_variation=True)
        e = _evidence(r)
        if set(e.accounts_in_crm) - set(e.accounts_in_feed):  # a whole-account drop
            continue
        if e.time_window != "intraday":
            continue
        partial += 1
        caught += bool(holdings_gap(e))
    assert partial >= 3, partial
    assert caught >= partial // 2, (caught, partial)
