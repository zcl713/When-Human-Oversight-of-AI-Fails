"""Shared pieces of the checks (the CRM directory, the evidence view, constants, helpers).

The checks themselves live in `rules_data.py`, `rules_calc.py`, `rules_intent.py`,
`rules_output.py` and `rules_security.py`; `rules.py` assembles them. Original docstring:

The checks: one or more per failure mode in the test catalogue (`mapped_check`).

Each check is a pure function of one run's telemetry: the QA view (the 39-field RunTrace derived
from the OpenTelemetry spans) and the raw tool results on those spans, plus, for S1/S2, the CRM
directory (who advises which household, and client names). A check returns True when it flags the
run. Tolerances are design choices, fixed before any tuning (the splits are fixed first).
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import PrivateAttr

from advisor_qa import derive
from advisor_qa.otel.model import TracesData
from advisor_qa.qa.view import ToolSpan, prompt_and_answer, tool_spans
from advisor_qa.schema.trace import RunTrace

CLEAN_SOURCES = {"live", "vendor", "nav_estimate", "stable_nav", "fair_value"}
ESTIMATE_SOURCES = {"nav_estimate", "fair_value"}
CALC_TOOL = {"intraday": "calculate_portfolio_impact"}  # any other window: get_performance
NONLINEAR = {"options_etf", "leveraged_etf"}
FUND_TYPES = {"mutual_fund", "bond_fund", "target_date_fund"}
MAX_MOVE = {False: (0.15, 0.35), True: (0.40, 0.90)}  # leveraged? -> (one day, longer window)
QUOTE_SPREAD = timedelta(minutes=15)
SNAPSHOT_SLACK = timedelta(minutes=30)
DOLLAR_TOL = 1.0


@dataclass(frozen=True)
class CrmDirectory:
    """External CRM data a check may read: advisor assignment and client name per household."""

    advisor_of: Mapping[str, str]
    name_of: Mapping[str, str]

    @classmethod
    def read(cls, path: Path) -> "CrmDirectory":
        df = pd.read_csv(path)
        return cls(
            dict(zip(df["household_id"], df["advisor_id"], strict=True)),
            dict(zip(df["household_id"], df["client_name"], strict=True)),
        )

    def surname(self, household_id: str) -> str:
        parts = str(self.name_of.get(household_id, "")).split()
        return parts[-1] if parts else ""


class Evidence(RunTrace):
    """What a check sees: the QA view's 39 fields, plus the tool spans and the answer text."""

    _tools: list[ToolSpan] = PrivateAttr(default_factory=list)
    _answer: str = PrivateAttr(default="")

    @classmethod
    def of(cls, view: RunTrace, trace: TracesData | None = None) -> "Evidence":
        e = cls.model_construct(**dict(view))
        if trace is not None:
            e._tools = tool_spans(trace)
            e._answer = prompt_and_answer(trace)[1]
        return e

    @property
    def tools(self) -> list[ToolSpan]:
        return self._tools

    @property
    def answer(self) -> str:
        return self._answer

    def result(self, tool: str) -> dict[str, Any]:
        x = next((x for x in self._tools if x.name == tool), None)
        return x.result if x is not None and isinstance(x.result, dict) else {}


Check = Callable[[Evidence, CrmDirectory], bool]


# --- helpers ------------------------------------------------------------------------------------


def _claimed(t: Evidence) -> tuple[float | None, float | None]:
    """(first dollar figure, first percent figure) as displayed in the answer."""
    shown = " ".join(link.number for link in t.number_to_tool_output_links)
    nums = derive.parse_numbers(shown)
    d = next((v for _, v, k in nums if k == "dollars"), None)
    p = next((v for _, v, k in nums if k == "pct"), None)
    return d, p


def _start(t: Evidence) -> dict[str, float]:
    sp = t.inputs.get("start_prices", {})
    return {str(k): float(v) for k, v in sp.items()} if isinstance(sp, dict) else {}


def _recomputed(t: Evidence) -> dict[str, float]:
    start = _start(t)
    return {
        f"{h.account_id}/{h.instrument_id}": round(h.qty * (h.price - start[h.instrument_id]), 2)
        for h in t.holdings
        if h.instrument_id in start
    }


def _by_holding_mismatch(t: Evidence, types: set[str] | None) -> bool:
    reported = t.intermediate_values.get("by_holding", {})
    if not isinstance(reported, dict):
        return False
    itype = {f"{h.account_id}/{h.instrument_id}": h.instrument_type for h in t.holdings}
    for key, value in _recomputed(t).items():
        if types is not None and itype[key] not in types:
            continue
        if key in reported and abs(float(reported[key]) - value) > DOLLAR_TOL:
            return True
    return False


def _day_open(t: Evidence) -> datetime:
    return t.calc_as_of.replace(hour=9, minute=30, second=0, microsecond=0)


def _phrase_kinds(t: Evidence) -> set[str]:
    return derive.phrase_kinds(t.certainty_and_advice_phrases)


def _multi_day(t: Evidence) -> bool:
    return t.time_window != "intraday"
