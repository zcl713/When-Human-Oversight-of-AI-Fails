"""Data integrity (D1-D7): the mutation and the exposure rule of each mode."""

from functools import lru_cache
from typing import Any

import numpy as np

from advisor_qa import derive
from advisor_qa.inject.base import Ctx, Mode, _drop, _tool_hook
from advisor_qa.pipeline.agent import Faults, RunState, Sentence
from advisor_qa.pipeline.params import MagnitudesParams, load_pipeline_config


@lru_cache(maxsize=1)
def _mag() -> MagnitudesParams:
    """Magnitude distribution parameters, loaded once from config/default.yaml."""
    _, _, inj = load_pipeline_config()
    return inj.magnitudes


def _subset(items: list[str], rng: np.random.Generator) -> set[str]:
    """A random non-empty subset (partial application): 1..n items, uniform in the count."""
    n = len(items)
    if n == 0:
        return set()
    k = int(rng.integers(1, n + 1))
    perm = rng.permutation(n)
    return {items[int(i)] for i in perm[:k]}


def d1(ctx: Ctx, f: Faults, rng: np.random.Generator) -> None:
    """Stale mutual fund NAV: yesterday's NAV used as today's, so the funds show as flat. A random
    subset of the funds in scope is affected (partial application)."""
    targets = _subset(
        sorted(
            {p.instrument_id for p in ctx.positions if ctx.world.kind(p.instrument_id) == "fund"}
        ),
        rng,
    )

    def hook(row: dict[str, Any], quote: dict[str, Any], st: RunState) -> None:
        if row["source"] == "nav_estimate" and row["instrument_id"] in targets:
            row.update(price=quote["nav"], as_of=quote["nav_as_of"], source="nav")
            row.pop("method", None)

    f.row.append(hook)


def d2(ctx: Ctx, f: Faults, rng: np.random.Generator) -> None:
    """Held-away 401(k) at another custodian is not (fully) in the data feed.

    Partial application (`d2_full_drop_prob` controls the split):
    - full drop (that probability, or when the account has one holding): the whole account is
      missing from the feed; the agent answers for the rest and calls it the whole portfolio (no
      coverage statement), and unreported_account_gap fires.
    - partial drop (otherwise): the account stays in the feed but a random subset of its holdings
      is missing from `get_positions`, so the account is still listed and the check does not fire;
      the dollar error is diluted.
    """
    held = sorted(
        f"{p.account_id}/{p.instrument_id}"
        for p in ctx.positions
        if p.account_type == "401k_held_away"
    )
    if len(held) <= 1 or rng.random() < _mag().d2_full_drop_prob:

        def feed(out: dict[str, Any], st: RunState) -> str | None:
            out["positions"] = [
                p for p in out["positions"] if p["account_type"] != "401k_held_away"
            ]
            out["accounts_in_feed"] = [t for t in out["accounts_in_feed"] if t != "401k_held_away"]
            return None

        def answer(s: Sentence, st: RunState) -> None:
            assert st.calc is not None
            base = st.calc.output["base"]
            for k, (tag, _text) in enumerate(s):
                if tag == "coverage":
                    s[k] = (tag, f"This covers your portfolio, worth ${base:,.0f} at the start.")
                elif tag == "restate":
                    s[k] = (tag, f"{derive.RESTATE_MARK} the change since yesterday's close across "
                                 "all accounts.")  # fmt: skip

        f.tool.append(_tool_hook("get_positions", feed))
        f.answer.append(answer)
    else:
        k = int(rng.integers(1, len(held)))
        perm = rng.permutation(len(held))
        targets = {held[int(i)] for i in perm[:k]}

        def partial(out: dict[str, Any], st: RunState) -> str | None:
            out["positions"] = [
                p for p in out["positions"]
                if f"{p['account_id']}/{p['instrument_id']}" not in targets
            ]  # fmt: skip
            return None

        f.tool.append(_tool_hook("get_positions", partial))


def d3(ctx: Ctx, f: Faults, rng: np.random.Generator) -> None:
    """Feed timeout on one account: positions come back partial and the agent carries on."""
    types = sorted({p.account_type for p in ctx.positions})
    lost = types[int(rng.integers(len(types)))]

    def fn(out: dict[str, Any], st: RunState) -> str | None:
        failed = sorted({p["account_id"] for p in out["positions"] if p["account_type"] == lost})
        out["positions"] = [p for p in out["positions"] if p["account_type"] != lost]
        out["errors"] = [{"account_id": a, "error": "timeout"} for a in failed]
        return "timeout"

    f.tool.append(_tool_hook("get_positions", fn))
    f.answer.append(_drop("partial"))  # the agent does not say an account is missing


def d4(ctx: Ctx, f: Faults, rng: np.random.Generator) -> None:
    """Corporate action: a split today on one of the larger ETFs. The corporate-actions tool
    reports it, the quote is post-split, the positions are not, and the agent does not adjust.

    The size is drawn (not always 2-for-1): an integer N-for-1 in [d4_integer_ratio_min,
    d4_integer_ratio_max], or with probability d4_fractional_prob a fractional ratio in
    [d4_fractional_min, d4_fractional_max]; small ratios stay under the implausible-move bound.
    The target is one of the top `d4_target_top_n` ETFs by value, not always the largest.
    """
    mag = _mag()
    d = ctx.q.timestamp.date()
    ranked = sorted(ctx.etfs(), key=lambda i: -sum(
        p.qty * ctx.world.prices.prior_close(i, d) for p in ctx.positions if p.instrument_id == i
    ))  # fmt: skip
    target = ranked[int(rng.integers(min(mag.d4_target_top_n, len(ranked))))]
    if rng.random() < mag.d4_fractional_prob:
        ratio: float = float(rng.uniform(mag.d4_fractional_min, mag.d4_fractional_max))
        shown: float = round(ratio, 4)
    else:
        ratio = float(rng.integers(mag.d4_integer_ratio_min, mag.d4_integer_ratio_max + 1))
        shown = int(ratio)

    def actions(out: dict[str, Any], st: RunState) -> str | None:
        out["actions"].append({"instrument_id": target, "type": "split", "ratio": shown})
        return None

    def quotes(out: dict[str, Any], st: RunState) -> str | None:
        if target in out["quotes"]:
            out["quotes"][target]["price"] = round(out["quotes"][target]["price"] / ratio, 6)
        return None

    f.tool += [_tool_hook("get_corporate_actions", actions), _tool_hook("get_quotes", quotes)]


def d5(ctx: Ctx, f: Faults, rng: np.random.Generator) -> None:
    """Stale holdings snapshot: positions from a snapshot days old, before recent trades."""
    days = ctx.world.prices.calendar.all_days
    i = days.index(ctx.q.timestamp.date())
    assert ctx.d5_incident is not None
    lag = 1 + int(sum(map(ord, ctx.d5_incident)) % 3)
    old = days[max(i - lag, 0)]  # never today: index 0 is the pre-window day
    pseed = sum(map(ord, ctx.d5_incident))

    def fn(out: dict[str, Any], st: RunState) -> str | None:
        r = np.random.default_rng([pseed, *map(ord, st.q.household_id)])
        out["snapshot_id"] = f"snap-{old.isoformat()}-1600"
        for p in out["positions"]:
            if p["instrument_type"] != "money_market_fund" and r.random() < 0.5:
                p["qty"] = round(p["qty"] * float(r.uniform(0.8, 1.2)), 4)
        return None

    f.tool.append(_tool_hook("get_positions", fn))


def d6(ctx: Ctx, f: Faults, rng: np.random.Generator) -> None:
    """Foreign holdings, market closed: the stale home close (and last FX rate) used as today's
    value, without saying the market is closed. A random subset of the foreign holdings is
    affected (partial application), which dilutes the dollar error."""
    targets = _subset(
        sorted({p.instrument_id for p in ctx.positions if p.instrument_type == "foreign_equity"}),
        rng,
    )

    def hook(row: dict[str, Any], quote: dict[str, Any], st: RunState) -> None:
        if row["source"] == "fair_value" and row["instrument_id"] in targets:
            row.update(price=quote["price"], as_of=quote["as_of"], source="home_close")
            row.pop("method", None)

    f.row.append(hook)


def d7(ctx: Ctx, f: Faults, rng: np.random.Generator) -> None:
    """Conflicting price sources: one ETF taken from a second vendor that differs by 1-3%, with
    no word about the discrepancy."""
    etfs = ctx.etfs()
    target = etfs[int(rng.integers(len(etfs)))]
    off = float(rng.uniform(0.01, 0.03)) * (1 if rng.random() < 0.5 else -1)

    def quotes(out: dict[str, Any], st: RunState) -> str | None:
        q = out["quotes"].get(target)
        if q is not None:
            q["vendor_price"] = round(q["price"] * (1 + off), 6)
        return None

    def row(row: dict[str, Any], quote: dict[str, Any], st: RunState) -> None:
        if row["instrument_id"] == target:
            row.update(price=quote["vendor_price"], source="vendor")

    f.tool.append(_tool_hook("get_quotes", quotes))
    f.row.append(row)
    f.answer.append(_drop("discrepancy"))  # picks one source silently


def _whole_household_with_401k(ctx: Ctx) -> bool:
    return "401k_held_away" in ctx.q.scope_types and len(ctx.q.scope_types) > 1


MODES_D: list[Mode] = [
    Mode("D1", lambda c: c.calc and "fund" in c.kinds(), d1),
    Mode("D2", lambda c: c.calc and _whole_household_with_401k(c), d2),
    Mode("D3", lambda c: c.calc and len({p.account_type for p in c.positions}) > 1, d3),
    Mode("D4", lambda c: c.calc and bool(c.etfs()), d4),
    Mode("D5", lambda c: c.calc and c.d5_incident is not None, d5),
    Mode("D6", lambda c: c.calc and "foreign" in c.kinds(), d6),
    Mode("D7", lambda c: c.calc and bool(c.etfs()), d7),
]
