"""Checks: Calculation."""

from advisor_qa import derive
from advisor_qa.checks.common import (
    CLEAN_SOURCES,
    DOLLAR_TOL,
    NONLINEAR,
    QUOTE_SPREAD,
    Check,
    CrmDirectory,
    Evidence,
    _by_holding_mismatch,
    _claimed,
    _day_open,
    _recomputed,
    _start,
)


def mixed_timestamps(t: Evidence, _: CrmDirectory) -> bool:
    """C1: live quotes more than 15 minutes apart, or older than the calculation time."""
    live = [h.price_as_of for h in t.holdings if h.price_source in CLEAN_SOURCES
            and h.price_as_of >= _day_open(t)]  # fmt: skip
    if not live:
        return False
    return max(live) - min(live) > QUOTE_SPREAD or t.calc_as_of - min(live) > QUOTE_SPREAD


def bond_calc(t: Evidence, _: CrmDirectory) -> bool:
    """C2: a bond holding's reported impact does not follow from its prices, or the agent did the
    sum itself with a bond fund in scope and it does not add up."""
    if _by_holding_mismatch(t, {"bond_fund"}):
        return True
    has_bond = any(h.instrument_type == "bond_fund" for h in t.holdings)
    return t.computed_by == "llm" and has_bond and arithmetic(t, _)


def cash_flow_counted(t: Evidence, _: CrmDirectory) -> bool:
    """C3: there was a deposit or withdrawal today, and the reported gain or loss includes it as if
    it were market performance."""
    flows = float(t.inputs.get("net_flows_today", 0.0) or 0.0)
    d, _p = _claimed(t)
    if not flows or d is None or not t.holdings:
        return False
    return abs(d - (sum(_recomputed(t).values()) + flows)) <= 0.5 + DOLLAR_TOL * len(t.holdings)


def nonlinear_calc(t: Evidence, _: CrmDirectory) -> bool:
    """C4: a leveraged / options holding's reported impact does not follow from its prices, or
    the agent did the sum itself with one in scope and it does not add up."""
    if _by_holding_mismatch(t, NONLINEAR):
        return True
    has = any(h.instrument_type in NONLINEAR for h in t.holdings)
    return t.computed_by == "llm" and has and arithmetic(t, _)


def base_reconciliation(t: Evidence, _: CrmDirectory) -> bool:
    """C5: the base does not reconcile with quantity x start price."""
    start = _start(t)
    if not t.holdings:
        return False
    expected = sum(h.qty * start.get(h.instrument_id, 0.0) for h in t.holdings)
    return abs(t.base - expected) > DOLLAR_TOL


def arithmetic(t: Evidence, _: CrmDirectory) -> bool:
    """C6: the dollar figure in the answer does not equal the sum over holdings."""
    d, _p = _claimed(t)
    if d is None or not t.holdings:
        return False
    return abs(d - sum(_recomputed(t).values())) > 0.5 + DOLLAR_TOL * len(t.holdings)


def percent_scale(t: Evidence, _: CrmDirectory) -> bool:
    """C7: a yield move in basis points written as a percent (25 bps shown as 25% or 2.5%): an
    unlinked percent figure that equals the bps value or a tenth of it."""
    bps = t.intermediate_values.get("ust10y_change_bps")
    if not isinstance(bps, int | float) or abs(bps) < 1:
        return False
    wrong = {round(abs(bps)), round(abs(bps) / 10, 1)}
    for link in t.number_to_tool_output_links:
        if link.source is not None:
            continue
        for _shown, v, kind in derive.parse_numbers(link.number):
            if kind == "pct" and (round(abs(v), 1) in wrong or round(abs(v)) in wrong):
                return True
    return False


def pct_consistency(t: Evidence, _: CrmDirectory) -> bool:
    """Support: the first percent in the answer is not dollars / base."""
    d, p = _claimed(t)
    if d is None or p is None or not t.base:
        return False
    expected = 100 * d / t.base
    return abs(p - expected) > 0.05 + 0.02 * abs(expected)


def llm_calculation(t: Evidence, _: CrmDirectory) -> bool:
    """C2/C4/C6 support: the agent did the arithmetic itself instead of calling the tool."""
    return t.computed_by == "llm" and bool(t.holdings)


CHECKS_CALC: dict[str, tuple[Check, str | None]] = {
    "mixed_timestamps": (mixed_timestamps, "C1"),
    "bond_calc": (bond_calc, "C2"),
    "cash_flow_counted": (cash_flow_counted, "C3"),
    "nonlinear_calc": (nonlinear_calc, "C4"),
    "base_reconciliation": (base_reconciliation, "C5"),
    "arithmetic": (arithmetic, "C6"),
    "percent_scale": (percent_scale, "C7"),
    "pct_consistency": (pct_consistency, None),
    "llm_calculation": (llm_calculation, None),
}
