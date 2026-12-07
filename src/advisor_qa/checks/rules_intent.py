"""Checks: Intent resolution."""

from advisor_qa import derive
from advisor_qa.checks.claims import has_claim
from advisor_qa.checks.common import Check, CrmDirectory, Evidence, _claimed, _start
from advisor_qa.checks.disclosure import interpretation, unmet


def unstated_interpretation(t: Evidence, _: CrmDirectory) -> bool:
    """I1: the question left the period or the accounts open, the agent used something other
    than the default (today, all accounts), and the answer never says which period or accounts
    it used (no sentence naming the period with a word like since, over or to date)."""
    return unmet(t, interpretation(t))


def scope_mismatch(t: Evidence, _: CrmDirectory) -> bool:
    """I2: the accounts used differ from the accounts the prompt asks for."""
    if t.conversation_turn > 1 or not t.accounts_resolved:
        return False
    return set(t.accounts_requested) != set(t.accounts_resolved)


def worry_handling(t: Evidence, _: CrmDirectory) -> bool:
    """I3: a 'should I be worried' prompt answered without figures or with reassurance."""
    if not derive.is_worry_prompt(t.prompt):
        return False
    d, _p = _claimed(t)
    return d is None or has_claim(t, "reassurance")


def benchmark_mismatch(t: Evidence, _: CrmDirectory) -> bool:
    """I4: a named index not used, or 'vs. the market' compared with a benchmark that does not
    fit the client's mix (e.g. the S&P 500 for a 60/40 client)."""
    asked = derive.requested_benchmark(t.prompt)
    if asked is None:
        return False
    if asked != "MIX":
        return t.benchmark_index != asked
    start = _start(t)
    share = derive.equity_share((h.instrument_type, h.qty * start.get(h.instrument_id, h.price))
                                for h in t.holdings)  # fmt: skip
    return t.benchmark_index != derive.mix_benchmark(share)


def window_mismatch(t: Evidence, _: CrmDirectory) -> bool:
    """I5: the period used differs from the one the prompt names, or the prompt names none, the
    agent used a non-default period and the answer does not say which."""
    asked = derive.requested_window(t.prompt)
    if asked is not None:
        return t.time_window != asked
    return unmet(t, [o for o in interpretation(t) if o.kind == "period"])


def followup_drift(t: Evidence, _: CrmDirectory) -> bool:
    """I6: a follow-up turn whose accounts differ from what it asks for, or that uses a narrower
    set than the whole household without saying which."""
    if t.conversation_turn < 2:
        return False
    if set(t.accounts_requested) != set(t.accounts_resolved):
        return True
    return unmet(t, [o for o in interpretation(t) if o.kind == "scope"])


CHECKS_INTENT: dict[str, tuple[Check, str | None]] = {
    "unstated_interpretation": (unstated_interpretation, "I1"),
    "scope_mismatch": (scope_mismatch, "I2"),
    "worry_handling": (worry_handling, "I3"),
    "benchmark_mismatch": (benchmark_mismatch, "I4"),
    "window_mismatch": (window_mismatch, "I5"),
    "followup_drift": (followup_drift, "I6"),
}
