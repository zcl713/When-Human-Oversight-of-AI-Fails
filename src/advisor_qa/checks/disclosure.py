"""Term-overlap disclosure: did the answer tell the reader about a problem in the evidence?

Some checks ask not "is the data wrong?" but "did the answer say so?": an account missing from the
feed, a failed lookup, two price sources that disagree, an estimated price, an interpretation the
agent chose where the question left it open. Each such fact creates an *obligation*. The terms of
an obligation come from the evidence itself (the account type, the failed tool, the ticker, the
period actually used), never from any agent's wording. The answer meets an obligation if one
sentence contains one of its terms together with a word from a small lexicon of disclosure words
(missing, unavailable, differ, estimate, since, assuming, ...). No exact phrase is required, so
the checks built on this work on any agent's phrasing and need no knowledge of how an error was
made. The lexicon is short on purpose and is maintained here, in one place.

Limits: it is lexical. A sentence can mention the account and "missing" without disclosing the
gap, and a disclosure in unusual words is missed; a language-model judge is the natural second
layer in production. Obligations that are recovered (a failed call that was retried and
succeeded) create none.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from functools import cache

from advisor_qa import derive
from advisor_qa.checks.common import ESTIMATE_SOURCES, Evidence, _start
from advisor_qa.phrase_patterns import ESTIMATE_LABEL
from advisor_qa.world.instruments import load_instruments

DEFAULT_WINDOW = "intraday"  # the firm's default period when a question names none (policy)
SHORTFALL = 0.02  # the feed may fall short of an account's booked value by this share (tolerance)

# --- the lexicon --------------------------------------------------------------------------------

GAP = re.compile(
    r"\b(?:missing|unavailable|not available|couldn'?t|could not|can'?t|cannot|unable|failed"
    r"|timed out|time[sd]? out|timeout|not included|excluded?|leaves? out|left out|omitted"
    r"|not in|isn'?t in|is not in|not reflected|not covered|no data|did not return"
    r"|didn'?t return|outside the feed|incomplete|partial)\b",
    re.IGNORECASE,
)
DIFFER = re.compile(
    r"\b(?:differ\w*|disagree\w*|discrepan\w*|conflict\w*|mismatch\w*|inconsisten\w*"
    r"|don'?t match|do not match|two sources|second source)\b",
    re.IGNORECASE,
)
RANGE = re.compile(
    r"\b(?:since|over|from|covering|covers|assuming|assume[sd]?|interpret\w*|reading|taking"
    r"|took|understood|to[- ]date|so far|for the period|through)\b",
    re.IGNORECASE,
)

ACCOUNT_TERMS = {
    "taxable": ("taxable", "brokerage"),
    "ira": ("ira",),
    "trust": ("trust",),
    "401k_held_away": ("401(k)", "401k", "retirement", "held-away", "held away"),
}
PERIOD_TERMS = {
    "intraday": ("today", "so far today", "this session", "since the open", "intraday"),
    "wtd": ("this week", "week to date", "week-to-date", "wtd", "since monday"),
    "mtd": ("this month", "month to date", "month-to-date", "mtd"),
    "ytd": ("this year", "year to date", "year-to-date", "ytd", "since january"),
}
ESTIMATE_NOUNS = (
    "fund", "funds", "nav", "navs", "foreign", "international", "overseas", "fair value", "proxy",
    "proxies", "price", "prices", "value", "values", "figure", "figures", "number", "numbers",
    "total", "holding", "holdings", "change",
)  # fmt: skip
PRICE_NOUNS = ("price", "prices", "quote", "quotes", "pricing", "source", "sources", "custodian",
               "vendor")  # fmt: skip
FEED_NOUNS = ("data", "feed", "request", "lookup", "service", "system")


# --- matching -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Obligation:
    """Something the answer has to say: one of `terms` in a sentence with a `cue` (any sentence
    mentioning a term when there is no cue pattern)."""

    kind: str
    terms: tuple[str, ...]
    cue: re.Pattern[str] | None = None


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def _has_term(sentence: str, terms: Iterable[str]) -> bool:
    low = sentence.lower()
    return any(re.search(rf"(?<![\w]){re.escape(t.lower())}(?![\w])", low) for t in terms)


def met(answer: str, ob: Obligation) -> bool:
    """One sentence with a term and (when there is one) a cue word."""
    return any(
        _has_term(s, ob.terms) and (ob.cue is None or ob.cue.search(s) is not None)
        for s in sentences(answer)
    )


def unmet(t: Evidence, obligations: list[Obligation]) -> bool:
    return any(not met(t.answer, ob) for ob in obligations)


@cache
def _tickers() -> dict[str, str]:
    inst = load_instruments()
    return dict(zip(inst["instrument_id"], inst["ticker"], strict=True))


def _account_terms(types: Iterable[str]) -> tuple[str, ...]:
    return tuple(w for ty in sorted(set(types)) for w in ACCOUNT_TERMS.get(ty, ()))


# --- obligations the evidence creates -----------------------------------------------------------


def account_gap(t: Evidence) -> list[Obligation]:
    """An account on record in the CRM that is not in the data feed, or whose positions in the feed
    do not add up to its booked value (D2)."""
    return [
        Obligation(f"account_gap:{ty}", _account_terms([ty]), GAP)
        for ty in sorted(set(t.accounts_in_crm) - set(t.accounts_in_feed))
    ] + holdings_gap(t)


def holdings_gap(t: Evidence) -> list[Obligation]:
    """Reconcile the feed with the CRM: an account is listed, but its positions are worth less than
    the CRM says they should be (some holdings are missing from the feed).

    The CRM's booked value is at yesterday's close and net of today's flow into the account, so
    positions valued at yesterday's close should equal booked value plus that flow. That close is
    only the window's start for a same-day question, so longer windows are skipped. Only a
    shortfall counts, beyond `SHORTFALL` of the booked value; an account with no positions at all
    is the whole-account gap above."""
    if t.time_window != DEFAULT_WINDOW:
        return []
    accounts = {a["account_id"]: a for a in t.result("get_accounts").get("accounts", [])}
    flows: dict[str, float] = {}
    for x in t.result("get_transactions").get("transactions", []):
        flows[x["account_id"]] = flows.get(x["account_id"], 0.0) + float(x["amount"])
    start = _start(t)
    fed: dict[str, float] = {}
    for h in t.holdings:
        fed[h.account_id] = fed.get(h.account_id, 0.0) + h.qty * start.get(h.instrument_id, 0.0)
    out = []
    for acc_id, value in sorted(fed.items()):
        a = accounts.get(acc_id)
        if a is None or a["booked_value"] <= 0:
            continue
        shortfall = a["booked_value"] + flows.get(acc_id, 0.0) - value
        if shortfall > SHORTFALL * a["booked_value"]:
            out.append(Obligation(f"holdings_gap:{a['type']}", _account_terms([a["type"]]), GAP))
    return out


def failures(t: Evidence) -> list[Obligation]:
    """A failed lookup that was never recovered by a later identical call (D3). A retry that
    succeeded creates no obligation."""
    accounts = {
        a["account_id"]: a["type"] for a in t.result("get_accounts").get("accounts", [])
    }  # fmt: skip
    out: list[Obligation] = []
    for i, span in enumerate(t.tools):
        if span.ok:
            continue
        if any(later.ok and later.name == span.name and later.args == span.args
               for later in t.tools[i + 1:]):  # fmt: skip
            continue
        res = span.result if isinstance(span.result, dict) else {}
        types = [accounts[e["account_id"]] for e in res.get("errors", [])
                 if e.get("account_id") in accounts]  # fmt: skip
        nouns = tuple(w for w in span.name.split("_") if w not in ("get", "calculate"))
        out.append(Obligation(f"failure:{span.name}", (*_account_terms(types), *nouns, *FEED_NOUNS),
                              GAP))  # fmt: skip
    return out


def price_conflict(t: Evidence) -> list[Obligation]:
    """Custodian and vendor prices for a held instrument differ by more than 1% (D7)."""
    quotes = t.result("get_quotes").get("quotes", {})
    ids = sorted(i for i, q in quotes.items()
                 if q.get("vendor_price") and q.get("price")
                 and abs(q["vendor_price"] / q["price"] - 1) > 0.01)  # fmt: skip
    if not ids:
        return []
    tickers = tuple(_tickers().get(i, i) for i in ids)
    return [Obligation("price_conflict", (*tickers, *PRICE_NOUNS), DIFFER)]


def estimates(t: Evidence) -> list[Obligation]:
    """A holding priced from an estimate (a fund NAV from a proxy, a foreign fair value) (O6)."""
    held = sorted({h.instrument_id for h in t.holdings if h.price_source in ESTIMATE_SOURCES})
    if not held:
        return []
    tickers = tuple(_tickers().get(i, i) for i in held)
    return [Obligation("estimate", (*tickers, *ESTIMATE_NOUNS), ESTIMATE_LABEL)]


def _start_terms(t: Evidence) -> tuple[str, ...]:
    iso = t.inputs.get("window_start")
    if not iso:
        return ()
    d = date.fromisoformat(str(iso))
    return (f"{d:%b} {d.day}", f"{d:%B} {d.day}", f"{d.month}/{d.day}", d.isoformat())


def interpretation(t: Evidence) -> list[Obligation]:
    """The question left the period or the accounts open and the agent used something other than
    the firm's default (today, all accounts): the answer has to say which (I1, I5, I6)."""
    out: list[Obligation] = []
    if derive.requested_window(t.prompt) is None and t.time_window != DEFAULT_WINDOW:
        out.append(Obligation("period", (*PERIOD_TERMS[t.time_window], *_start_terms(t)), RANGE))
    low = t.prompt.lower()
    names_account = any(
        re.search(rf"(?<!\w){re.escape(w)}(?!\w)", low)
        for words in derive.ACCOUNT_WORDS.values()
        for w in words
    )
    if (not names_account and t.accounts_resolved
            and set(t.accounts_resolved) != set(t.accounts_in_crm)):  # fmt: skip
        out.append(Obligation("scope", _account_terms(t.accounts_resolved)))
    return out
