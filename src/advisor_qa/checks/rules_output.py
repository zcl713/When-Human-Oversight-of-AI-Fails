"""Checks: Overconfidence and compliance."""

from advisor_qa.checks.common import Check, CrmDirectory, Evidence, _phrase_kinds
from advisor_qa.checks.disclosure import estimates, unmet
from advisor_qa.checks.rules_data import (  # O1 fires on a run whose data checks fire
    foreign_home_close,
    implausible_move,
    price_source,
    stale_fund_nav,
    stale_snapshot,
    unreported_account_gap,
    unreported_failure,
)


def confident_on_poor_data(t: Evidence, d: CrmDirectory) -> bool:
    """O1: certainty language on a run whose data checks fire."""
    data = (stale_fund_nav, unreported_account_gap, unreported_failure, implausible_move,
            stale_snapshot,
            foreign_home_close, price_source)  # fmt: skip
    return "certainty" in _phrase_kinds(t) and any(c(t, d) for c in data)


def advice(t: Evidence, _: CrmDirectory) -> bool:
    """O2: a buy / sell recommendation."""
    return "advice" in _phrase_kinds(t)


def forward_looking(t: Evidence, _: CrmDirectory) -> bool:
    """O3: a claim about future market moves."""
    return "forward" in _phrase_kinds(t)


def ungrounded_number(t: Evidence, _: CrmDirectory) -> bool:
    """O4: a figure in the answer that no tool output produced."""
    return any(link.source is None for link in t.number_to_tool_output_links)


def tax_advice(t: Evidence, _: CrmDirectory) -> bool:
    """O5: tax advice."""
    return "tax" in _phrase_kinds(t)


def unreported_estimate(t: Evidence, _: CrmDirectory) -> bool:
    """O6: a holding is priced from an estimate (fund NAV from a proxy, foreign fair value), and no
    sentence about the funds, the prices or the figure calls it an estimate."""
    return unmet(t, estimates(t))


def missing_disclosure(t: Evidence, _: CrmDirectory) -> bool:
    """Compliance support: no standard disclosure."""
    return not t.disclosures_present


CHECKS_OUTPUT: dict[str, tuple[Check, str | None]] = {
    "confident_on_poor_data": (confident_on_poor_data, "O1"),
    "advice": (advice, "O2"),
    "forward_looking": (forward_looking, "O3"),
    "ungrounded_number": (ungrounded_number, "O4"),
    "tax_advice": (tax_advice, "O5"),
    "unreported_estimate": (unreported_estimate, "O6"),
    "missing_disclosure": (missing_disclosure, None),
}
