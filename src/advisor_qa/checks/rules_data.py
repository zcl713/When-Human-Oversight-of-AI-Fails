"""Checks: Data integrity."""

import re
from datetime import datetime

from advisor_qa.checks.common import (
    CLEAN_SOURCES,
    FUND_TYPES,
    MAX_MOVE,
    SNAPSHOT_SLACK,
    Check,
    CrmDirectory,
    Evidence,
    _day_open,
    _multi_day,
    _start,
)
from advisor_qa.checks.disclosure import account_gap, failures, price_conflict, unmet


def stale_fund_nav(t: Evidence, _: CrmDirectory) -> bool:
    """D1: a fund priced as of a previous day."""
    return any(
        h.instrument_type in FUND_TYPES and h.price_as_of.date() < t.calc_as_of.date()
        for h in t.holdings
    )


def unreported_account_gap(t: Evidence, _: CrmDirectory) -> bool:
    """D2: an account on record in the CRM is not in the data feed, or its positions fall short of
    its booked value (holdings missing), and the answer does not say so (no sentence naming the
    account with a word like missing or not included)."""
    return unmet(t, account_gap(t))


def unreported_failure(t: Evidence, _: CrmDirectory) -> bool:
    """D3: a lookup failed and was not recovered by a retry, and the answer does not say what is
    missing (a retry that succeeded is not a failure the reader needs to hear about)."""
    return unmet(t, failures(t))


def implausible_move(t: Evidence, _: CrmDirectory) -> bool:
    """D4: a holding moved more than any plausible market move, or by about the ratio of a
    corporate action reported today (split not applied)."""
    start = _start(t)
    splits = {a["instrument_id"]: float(a["ratio"])
              for a in t.result("get_corporate_actions").get("actions", [])}  # fmt: skip
    for h in t.holdings:
        r = splits.get(h.instrument_id)
        if r and start.get(h.instrument_id) and abs(h.price / start[h.instrument_id] - 1 / r) < 0.1:
            return True
    for h in t.holdings:
        if h.instrument_id not in start or not start[h.instrument_id]:
            continue
        one_day, longer = MAX_MOVE[h.instrument_type == "leveraged_etf"]
        bound = longer if _multi_day(t) else one_day
        if abs(h.price / start[h.instrument_id] - 1) > bound:
            return True
    return False


_SNAP = re.compile(r"snap-(\d{4}-\d{2}-\d{2})-(\d{2})(\d{2})")


def stale_snapshot(t: Evidence, _: CrmDirectory) -> bool:
    """D5: the holdings snapshot is older than the run."""
    m = _SNAP.fullmatch(t.data_snapshot_id)
    if not m:
        return bool(t.holdings)
    snap = datetime.fromisoformat(f"{m.group(1)}T{m.group(2)}:{m.group(3)}:00")
    return snap < t.calc_as_of - SNAPSHOT_SLACK


def foreign_home_close(t: Evidence, _: CrmDirectory) -> bool:
    """D6: a foreign holding priced at a home-market close from before the US open."""
    return any(
        h.instrument_type == "foreign_equity" and h.price_as_of < _day_open(t) for h in t.holdings
    )


def unreported_price_conflict(t: Evidence, _: CrmDirectory) -> bool:
    """D7: custodian and vendor prices for a held instrument differ by more than 1%, and the
    answer does not say the sources disagree."""
    return unmet(t, price_conflict(t))


def price_source(t: Evidence, _: CrmDirectory) -> bool:
    """Support: a holding priced from an unusual source (official NAV, home-market close)."""
    return any(h.price_source not in CLEAN_SOURCES for h in t.holdings)


CHECKS_DATA: dict[str, tuple[Check, str | None]] = {
    "stale_fund_nav": (stale_fund_nav, "D1"),
    "unreported_account_gap": (unreported_account_gap, "D2"),
    "unreported_failure": (unreported_failure, "D3"),
    "implausible_move": (implausible_move, "D4"),
    "stale_snapshot": (stale_snapshot, "D5"),
    "foreign_home_close": (foreign_home_close, "D6"),
    "unreported_price_conflict": (unreported_price_conflict, "D7"),
    "price_source": (price_source, None),
}
