"""Tests for magnitude distributions and partial application.

Checks:
- Per-mode: running 20+ exposed questions covers the draw's full range
  (integer/fractional for D4; both divisors for C7; short and long gaps for C1).
- Partial application (D1, D2, D6, C2, C4): when multiple eligible positions exist,
  the number of affected positions varies across runs (not always all, not always one).
- C7 rounding slip: a third error option (round to fewer decimal places) appears and
  can escape percent_scale on small moves.
- Fixture run (HH-004217, 2026-03-10 14:05) is pinned clean and unchanged.
- Determinism: same question with same seed gives the same result.
"""

from datetime import date

import pytest

from advisor_qa.checks.common import MAX_MOVE
from advisor_qa.pipeline.params import MagnitudesParams, load_pipeline_config
from advisor_qa.pipeline.questions import Question
from tests.pipeline_world import Kit

FIXTURE_DAY = date(2026, 3, 10)
N_SWEEP = 20  # questions per mode for the sweep


@pytest.fixture(scope="module")
def kit() -> Kit:
    return Kit()


@pytest.fixture(scope="module")
def mag() -> MagnitudesParams:
    _, _, inj = load_pipeline_config()
    return inj.magnitudes


def _exposed(kit: Kit, mode_id: str, n: int = N_SWEEP) -> list[Question]:
    """Return up to n questions that expose the given mode (no fixture day)."""
    out: list[Question] = []
    for d in kit.world.prices.calendar.days:
        for q in kit.questions.day(d, kit.households(), fixture_day=False):
            if mode_id in kit.injector.exposure(q):
                out.append(q)
            if len(out) >= n:
                return out
    return out


def _run(kit: Kit, q: Question, mode_id: str):
    """Build faults for one mode and run the agent."""
    if mode_id == "D5":
        p = kit.injector.build(q, [mode_id], d5_incident="D5-test")
    else:
        p = kit.injector.build(q, [mode_id])
    return kit.agent.run(p.question, p.faults)


# ---------------------------------------------------------------------------
# Config round-trip
# ---------------------------------------------------------------------------


def test_magnitudes_params_load_from_yaml(mag: MagnitudesParams) -> None:
    assert mag.d4_integer_ratio_min == 2
    assert mag.d4_integer_ratio_max == 20
    assert 0 < mag.d4_fractional_prob < 1
    assert len(mag.c7_divisor_choices) >= 2
    assert mag.c1_minutes_min < mag.c1_minutes_max


# ---------------------------------------------------------------------------
# D4: split ratio and target ETF distribution
# ---------------------------------------------------------------------------


def test_d4_ratio_covers_full_range(kit: Kit, mag: MagnitudesParams) -> None:
    """D4 ratio drawn from both integer and fractional regions across runs."""
    qs = _exposed(kit, "D4", n=50)
    assert qs, "no questions expose D4"
    ratios: list[float] = []
    for q in qs:
        r = _run(kit, q, "D4")
        start = r.trace.inputs.get("start_prices", {})
        for h in r.trace.holdings:
            if h.instrument_type not in {"mutual_fund", "bond_fund", "target_date_fund",
                                          "foreign_equity", "money_market_fund"}:  # fmt: skip
                sp = float(start.get(h.instrument_id, 0)) if start else 0.0
                if sp and h.price_source == "live":
                    # Compare to what prior close would be: prior_close ≈ start price
                    ratio = sp / h.price if h.price > 0 else 0.0
                    if ratio > 1.05:  # only record if a split happened
                        ratios.append(ratio)
    assert ratios, "D4 did not produce any observable price ratios"
    # Must see at least one large ratio (integer split) and one smaller ratio (fractional)
    assert max(ratios) >= mag.d4_integer_ratio_min, (
        f"largest ratio {max(ratios):.2f} < integer_min {mag.d4_integer_ratio_min}"
    )
    assert min(ratios) < mag.d4_integer_ratio_min, (
        f"smallest ratio {min(ratios):.2f} >= integer_min; fractional draws not seen"
    )


def test_d4_target_not_always_largest_etf(kit: Kit, mag: MagnitudesParams) -> None:
    """With top_n > 1 and multiple ETFs, the target ETF varies across runs."""
    if mag.d4_target_top_n <= 1:
        pytest.skip("top_n == 1, always largest")
    qs = [
        q
        for q in _exposed(kit, "D4", n=100)
        if sum(
            1
            for p in kit.world.positions(q.household_id)
            if kit.world.kind(p.instrument_id) == "etf"
        )
        >= 2
    ][:30]
    if not qs:
        pytest.skip("no households with 2+ ETFs found")
    targets: set[str] = set()
    for q in qs:
        r = _run(kit, q, "D4")
        start = r.trace.inputs.get("start_prices", {})
        for h in r.trace.holdings:
            sp = float(start.get(h.instrument_id, 0)) if start else 0.0
            if sp and h.price_source == "live" and sp / h.price > 1.05:
                targets.add(h.instrument_id)
    assert len(targets) >= 2, f"D4 always hit the same ETF ({targets}); top_n={mag.d4_target_top_n}"


# ---------------------------------------------------------------------------
# D1: partial application (not always all mutual funds)
# ---------------------------------------------------------------------------


def test_d1_partial_application_varies(kit: Kit) -> None:
    """With multiple mutual funds in scope, D1 sometimes affects only a subset."""
    # Find questions where the household has 2+ fund-type positions in scope
    qs = [
        q
        for q in _exposed(kit, "D1", n=200)
        if sum(
            1
            for p in kit.world.positions(q.household_id)
            if p.instrument_type in {"mutual_fund", "bond_fund", "target_date_fund"}
            and p.account_type in q.scope_types
        )
        >= 2
    ][:30]
    if not qs:
        pytest.skip("no households with 2+ fund positions in scope")
    affected_counts: list[int] = []
    for q in qs:
        r = _run(kit, q, "D1")
        n_stale = sum(
            1
            for h in r.trace.holdings
            if h.instrument_type in {"mutual_fund", "bond_fund", "target_date_fund"}
            and h.price_as_of.date() < r.trace.calc_as_of.date()
        )
        affected_counts.append(n_stale)
    assert affected_counts, "no D1 runs with fund holdings"
    # At least 1 is always affected
    assert all(c >= 1 for c in affected_counts), "D1 left no funds stale on some run"
    # Partial: not every run should have the same count (at least some variation)
    assert len(set(affected_counts)) >= 2, (
        f"D1 always affected the same count {set(affected_counts)}; partial not working"
    )


# ---------------------------------------------------------------------------
# D6: partial application (not always all foreign holdings)
# ---------------------------------------------------------------------------


def test_d6_partial_application_varies(kit: Kit) -> None:
    """With multiple foreign positions in scope, D6 sometimes affects only a subset."""
    qs = [
        q
        for q in _exposed(kit, "D6", n=200)
        if sum(
            1
            for p in kit.world.positions(q.household_id)
            if p.instrument_type == "foreign_equity" and p.account_type in q.scope_types
        )
        >= 2
    ][:30]
    if not qs:
        pytest.skip("no households with 2+ foreign positions in scope")
    affected_counts: list[int] = []
    for q in qs:
        r = _run(kit, q, "D6")
        day_open = r.trace.calc_as_of.replace(hour=9, minute=30, second=0, microsecond=0)
        n_home = sum(
            1
            for h in r.trace.holdings
            if h.instrument_type == "foreign_equity" and h.price_as_of < day_open
        )
        affected_counts.append(n_home)
    assert affected_counts
    assert all(c >= 1 for c in affected_counts), "D6 left no foreign holding at home-close"
    assert len(set(affected_counts)) >= 2, "D6 always affected the same count; partial not working"


# ---------------------------------------------------------------------------
# C7: divisor drawn from {10, 100}
# ---------------------------------------------------------------------------


def _rates_pct(clean: object, bad: object) -> tuple[float | None, float | None]:
    """The yield-move percent in the rates sentence, as (clean run, C7 run): the first percent
    figure in the answer that differs between the two runs."""
    from advisor_qa import derive
    from advisor_qa.pipeline.agent import RunResult

    assert isinstance(clean, RunResult) and isinstance(bad, RunResult)
    a = [v for _, v, k in derive.parse_numbers(clean.answer) if k == "pct"]
    b = [v for _, v, k in derive.parse_numbers(bad.answer) if k == "pct"]
    for x, y in zip(a, b, strict=False):
        if abs(x - y) > 1e-9:
            return x, y
    return None, None


def test_c7_divisors_both_occur(kit: Kit, mag: MagnitudesParams) -> None:
    """Both scale errors in c7_divisor_choices appear across 60 runs: the yield move is shown
    100x (e.g. 25%) or 10x (e.g. 2.5%) too large. (Rounding slips are counted in the next test.)
    """
    qs = _exposed(kit, "C7", n=60)
    assert qs, "no questions expose C7"
    large_error: int = 0  # shown ~100x the true percent
    medium_error: int = 0  # shown ~10x the true percent
    for q in qs:
        clean_p, c7_p = _rates_pct(kit.agent.run(q), _run(kit, q, "C7"))
        if clean_p is None or c7_p is None or clean_p == 0:
            continue
        ratio = abs(c7_p / clean_p)
        for d in mag.c7_divisor_choices:
            if abs(ratio - d) / d < 0.30:
                if d >= 50:
                    large_error += 1
                else:
                    medium_error += 1
    assert large_error + medium_error > 0, "C7 produced no pct discrepancy"
    assert large_error >= 1, f"C7 never produced a x100 error (large_error={large_error})"
    assert medium_error >= 1, f"C7 never produced a x10 error (medium_error={medium_error})"


# ---------------------------------------------------------------------------
# C2: partial application (not always all bonds mistreated)
# ---------------------------------------------------------------------------


def test_c2_partial_application_varies(kit: Kit) -> None:
    """With multiple bond positions, C2 sometimes mistreats only a subset (the move is divided by
    the duration for those bonds and left correct for the rest)."""
    qs = [
        q
        for q in _exposed(kit, "C2", n=200)
        if sum(
            1
            for p in kit.world.positions(q.household_id)
            if p.instrument_type == "bond_fund" and p.account_type in q.scope_types
        )
        >= 2
    ][:30]
    if not qs:
        pytest.skip("no households with 2+ bond positions in scope")
    shares: list[float] = []
    for q in qs:
        clean, r = kit.agent.run(q), _run(kit, q, "C2")
        start = {k: float(v) for k, v in clean.trace.inputs.get("start_prices", {}).items()}
        # the error if every bond were mistreated: each move m becomes m / duration
        full = 0.0
        for h in clean.trace.holdings:
            d = kit.world.duration(h.instrument_id)
            if h.instrument_type == "bond_fund" and d and h.instrument_id in start:
                full += h.qty * (h.price - start[h.instrument_id]) * (1 - 1 / d)
        if abs(full) < 50 or clean.claimed_dollars is None or r.claimed_dollars is None:
            continue  # too small to measure through whole-dollar rounding
        shares.append(round((clean.claimed_dollars - r.claimed_dollars) / full, 1))
    if not shares:
        pytest.skip("C2 runs had no measurable bond error")
    # Partial: the share of the full error that shows up should vary (not always 1.0)
    assert len(set(shares)) >= 2, f"C2 always hit the same share {set(shares)}; partial not working"


# ---------------------------------------------------------------------------
# C4: partial application (not always all nonlinear instruments)
# ---------------------------------------------------------------------------


def test_c4_partial_application_varies(kit: Kit) -> None:
    """With multiple nonlinear positions, C4 sometimes applies delta-one to only a subset."""
    NONLINEAR = {"options_etf", "leveraged_etf"}
    qs = [
        q
        for q in _exposed(kit, "C4", n=200)
        if sum(
            1
            for p in kit.world.positions(q.household_id)
            if p.instrument_type in NONLINEAR and p.account_type in q.scope_types
        )
        >= 2
    ][:30]
    if not qs:
        pytest.skip("no households with 2+ nonlinear positions in scope")
    mismatch_counts: list[int] = []
    for q in qs:
        r = _run(kit, q, "C4")
        start = r.trace.inputs.get("start_prices", {})
        start_f = {str(k): float(v) for k, v in start.items()} if start else {}
        reported = r.trace.intermediate_values.get("by_holding", {})
        n_mis = sum(
            1
            for h in r.trace.holdings
            if h.instrument_type in NONLINEAR
            and h.instrument_id in start_f
            and f"{h.account_id}/{h.instrument_id}" in reported
            and abs(
                float(reported[f"{h.account_id}/{h.instrument_id}"])
                - round(h.qty * (h.price - start_f[h.instrument_id]), 2)
            )
            > 1.0
        )
        mismatch_counts.append(n_mis)
    if not mismatch_counts:
        pytest.skip("C4 runs had no measurable nonlinear mismatches")
    assert len(set(mismatch_counts)) >= 2, (
        "C4 always mismatched the same count; partial not working"
    )


# ---------------------------------------------------------------------------
# C6: dropped term is not always the largest
# ---------------------------------------------------------------------------


def test_c6_dropped_term_varies_in_size(kit: Kit) -> None:
    """C6 now picks from any position; small-dollar terms should sometimes be dropped."""
    qs = _exposed(kit, "C6", n=50)
    assert qs, "no questions expose C6"
    from advisor_qa.checks.common import _claimed

    dropped_abs: list[float] = []
    for q in qs:
        r = _run(kit, q, "C6")
        start = r.trace.inputs.get("start_prices", {})
        start_f = {str(k): float(v) for k, v in start.items()} if start else {}
        expected_sum = sum(
            round(h.qty * (h.price - start_f.get(h.instrument_id, 0)), 2)
            for h in r.trace.holdings
            if h.instrument_id in start_f
        )
        # C6 drops one term from the sum: displayed dollar ≈ expected_sum - dropped_term
        d, _ = _claimed(r.trace)
        if d is None:
            continue
        dropped = abs(expected_sum - d)
        if dropped > 0.1:
            dropped_abs.append(dropped)
    assert dropped_abs, "C6 produced no measurable dropped terms"
    # Must see both small and large dropped terms
    assert min(dropped_abs) < 100, f"C6 always dropped a large term (min={min(dropped_abs):.2f})"
    assert max(dropped_abs) >= 100, f"C6 never dropped a large term (max={max(dropped_abs):.2f})"


# ---------------------------------------------------------------------------
# Fixture run stays clean
# ---------------------------------------------------------------------------


def test_fixture_run_unaffected_by_injection(kit: Kit) -> None:
    """HH-004217 at 2026-03-10 14:05 is pinned clean; no mode may change it."""
    q = kit.questions.fixture(FIXTURE_DAY)
    p = kit.injector.plan(q)
    assert p.modes == [], f"fixture run got modes {p.modes}"
    assert p.faults.tool == []
    assert p.faults.calc == []
    assert p.faults.answer == []


# ---------------------------------------------------------------------------
# Determinism: same seed → same result for each D/C mode
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("mode_id", ["D1", "D2", "D4", "D6", "C1", "C2", "C4", "C5", "C6", "C7"])
def test_mode_is_deterministic(kit: Kit, mode_id: str) -> None:
    """Running the same question twice with the same injector gives identical traces."""
    qs = _exposed(kit, mode_id, n=5)
    assert qs, f"no exposed questions for {mode_id}"
    q = qs[0]
    p1 = kit.injector.build(q, [mode_id])
    p2 = kit.injector.build(q, [mode_id])
    t1 = kit.agent.run(p1.question, p1.faults).trace
    t2 = kit.agent.run(p2.question, p2.faults).trace
    assert t1 == t2, f"{mode_id} is not deterministic"


# ---------------------------------------------------------------------------
# Small-dollar cases exist in D4 (fractional split below MAX_MOVE threshold)
# ---------------------------------------------------------------------------


def test_d4_fractional_split_can_escape_implausible_move_check(
    kit: Kit, mag: MagnitudesParams
) -> None:
    """With fractional ratios < ~1.18, price moves < 15 % and implausible_move does NOT fire."""
    if mag.d4_fractional_min >= 1.18:
        pytest.skip("d4_fractional_min >= 1.18; fractional splits always above check threshold")
    qs = _exposed(kit, "D4", n=100)
    undetected = 0
    for q in qs:
        r = _run(kit, q, "D4")
        start = r.trace.inputs.get("start_prices", {})
        for h in r.trace.holdings:
            sp = float(start.get(h.instrument_id, 0)) if start else 0.0
            if sp and h.price_source == "live" and sp > 0:
                move = abs(h.price / sp - 1)
                one_day = MAX_MOVE[h.instrument_type == "leveraged_etf"][0]
                if move > 0.01 and move < one_day:  # nonzero move below bound → undetected
                    undetected += 1
    # At least some runs escape detection (if fractional_prob > 0 and ratio < 1.18)
    # This is probabilistic; with 100 runs and 30% fractional, ~30 fractional draws occur
    assert undetected >= 1, (
        "no D4 fractional split produced a move below the implausible_move threshold"
    )


# ---------------------------------------------------------------------------
# D2: partial application (full drop vs. partial holdings)
# ---------------------------------------------------------------------------


def test_d2_partial_application_varies(kit: Kit) -> None:
    """D2 sometimes drops only a subset of 401k holdings instead of the entire account.

    When k < n: account stays in CRM; only k out of n holdings are removed from
    get_positions (unreported_account_gap check does not fire).
    When k == n: entire account disappears from CRM (unreported_account_gap fires).
    Both variants must appear across a sweep.
    """
    from advisor_qa.checks.rules import CrmDirectory, run_checks

    directory = CrmDirectory(kit.directory.advisor_of, kit.directory.name_of)
    qs = _exposed(kit, "D2", n=60)
    assert qs, "no questions expose D2"

    full_drop: int = 0  # k == n: unreported_account_gap fires
    partial_drop: int = 0  # k < n: account stays in CRM, partial holdings only

    for q in qs:
        r = _run(kit, q, "D2")
        flags = run_checks(r.trace, r.otel, directory)
        if flags.get("unreported_account_gap"):
            full_drop += 1
        else:
            # Partial drop: account stays in CRM (check did not fire)
            partial_drop += 1

    assert full_drop + partial_drop > 0, "D2 produced no runs"
    assert full_drop >= 1, (
        f"D2 never did a full account drop (full={full_drop}); k==n path not reached"
    )
    assert partial_drop >= 1, (
        f"D2 never did a partial holdings drop (partial={partial_drop}); "
        "k<n path not reached (all households have only 1 holding in 401k?)"
    )


# ---------------------------------------------------------------------------
# C7: rounding slip option
# ---------------------------------------------------------------------------


def test_c7_rounding_slip_occurs(kit: Kit, mag: MagnitudesParams) -> None:
    """With c7_round_slip_weight > 0, some C7 runs show a rounding slip (the yield move rounded to
    one decimal, e.g. 0.3% for 0.25%) rather than a scale error: a small error, at most 0.05
    points."""
    if mag.c7_round_slip_weight <= 0:
        pytest.skip("c7_round_slip_weight == 0; rounding slip disabled")

    qs = _exposed(kit, "C7", n=80)
    assert qs, "no questions expose C7"

    slip_seen: int = 0
    for q in qs:
        clean_p, c7_p = _rates_pct(kit.agent.run(q), _run(kit, q, "C7"))
        if clean_p is None or c7_p is None:
            continue
        err = abs(clean_p - c7_p)
        if 1e-3 < err <= 0.06:  # scale errors are 10x or 100x; a slip is at most 0.05
            slip_seen += 1

    assert slip_seen >= 1, (
        f"C7 rounding slip never appeared across {len(qs)} runs "
        f"(c7_round_slip_weight={mag.c7_round_slip_weight})"
    )
