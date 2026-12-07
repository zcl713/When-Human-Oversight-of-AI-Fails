"""Benign answer and tool variations shared by clean and injected runs."""

from dataclasses import dataclass

from advisor_qa.pipeline.params import CleanNoiseParams
from advisor_qa.pipeline.questions import Question
from advisor_qa.world.streams import stream

COMMENTARY = (
    "This view is before taxes.",
    "For context, consider the reporting window when reading this figure.",
)
STRESS_COMMENTARY = "Markets have been volatile today."
ESTIMATE_PREFIXES = ("This figure is approximate", "These are indicative values")

# Honest ways to say what the original disclosure sentences say. Index 0 is the original wording;
# a run draws one index (`Variation.phrasing`) and uses it for every disclosure it makes. A check
# that reads these must not depend on the exact words.
RESTATE = (
    "{mark} {what} across {scope}.",
    "Assuming you mean {what} across {scope}.",
    "Here is {what} across {scope}.",
    "Interpreting this as {what}, across {scope}.",
)
COVER_MISSING = (
    ", {n} of {m} accounts on record: the {missing} is not in the data feed",
    ", but the {missing} is not available from the data feed ({n} of {m} accounts on record)",
    ", and the {missing} could not be included because it is missing from the feed",
    " ({n} of {m} accounts on record); the {missing} is held away and was left out",
)
PARTIAL = (
    "Positions for the {lost} timed out, so they are not included.",
    "I couldn't retrieve positions for the {lost} (the request timed out), so this total "
    "leaves them out.",
    "The {lost} data was unavailable, so it is excluded from these figures.",
    "Data for the {lost} is missing because the lookup failed.",
)
DISCREPANCY = (
    "Custodian and vendor prices for {which} differ by more than 1%; I used the custodian price.",
    "The two price sources disagree on {which} by more than 1%, and I went with the custodian.",
    "Heads-up: {which} shows a pricing discrepancy of over 1% between custodian and vendor; "
    "I used the custodian price.",
    "Prices for {which} conflict between the custodian and the vendor (over 1%); the custodian "
    "figure is used.",
)


@dataclass(frozen=True)
class Variation:
    commentary: str = ""
    estimate_prefix: str = ""
    round_holdings: bool = False
    nav_bps: float = 0.0
    retry_profile: bool = False
    funds_first: bool = False
    phrasing: int = 0  # index into RESTATE, COVER_MISSING, PARTIAL, DISCREPANCY


def variation(seed: int, q: Question, params: CleanNoiseParams, stressed: bool) -> Variation:
    if q.pinned_clean:
        return Variation()
    text = stream(seed, "benign_wording", q.run_id)
    noise = stream(seed, "benign_tools", q.run_id)
    return Variation(
        commentary=str(text.choice((*COMMENTARY, STRESS_COMMENTARY) if stressed else COMMENTARY))
        if text.random() < params.decoy_rate
        else "",
        estimate_prefix=str(text.choice(ESTIMATE_PREFIXES))
        if text.random() < params.decoy_rate
        else "",
        round_holdings=bool(noise.random() < params.rounding_rate),
        nav_bps=float(noise.uniform(-params.max_nav_bps, params.max_nav_bps))
        if noise.random() < params.nav_rate
        else 0.0,
        retry_profile=bool(noise.random() < params.retry_rate),
        funds_first=bool(noise.random() < params.reorder_rate),
        phrasing=int(text.integers(1, len(RESTATE)))
        if text.random() < params.paraphrase_rate
        else 0,
    )


def clean_rounding_tolerance(holding_count: int) -> float:
    """Maximum added dollar error after the existing whole-dollar allowance."""
    return 0.005 * (holding_count + 2) + 1e-6
