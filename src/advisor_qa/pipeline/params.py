"""Run-generator and injection parameters (`pipeline:` and `injection:` in config/default.yaml)."""

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, model_validator

from advisor_qa.world.params import DEFAULT_CONFIG


class CleanNoiseParams(BaseModel):
    decoy_rate: float = Field(default=0, ge=0, le=1)
    rounding_rate: float = Field(default=0, ge=0, le=1)
    nav_rate: float = Field(default=0, ge=0, le=1)
    max_nav_bps: float = Field(default=0, ge=0, le=1)
    retry_rate: float = Field(default=0, ge=0, le=1)
    reorder_rate: float = Field(default=0, ge=0, le=1)
    paraphrase_rate: float = Field(default=0, ge=0, le=1)  # reword the disclosure sentences


class PipelineParams(BaseModel):
    questions_per_day: int = 60
    question_mix: dict[str, float]
    first_question_time: str = "09:35"
    surname_prompt_share: float = 0.2
    same_day_flow_rate: float = 0.05
    tools: list[str]
    calc_tools: dict[str, str]  # "intraday" / "period" -> calculation tool
    expected_tools: dict[str, list[str]]  # "core" plus resolved intent -> extra tools

    clean_noise: CleanNoiseParams = Field(default_factory=CleanNoiseParams)

    @model_validator(mode="after")
    def _check(self) -> "PipelineParams":
        if abs(sum(self.question_mix.values()) - 1) > 1e-9:
            raise ValueError("pipeline.question_mix must sum to 1")
        named = {"calc_tools": list(self.calc_tools.values()), **self.expected_tools}
        for intent, tools in named.items():
            unknown = set(tools) - set(self.tools)
            if unknown:
                raise ValueError(f"expected_tools[{intent}] names unknown tools {sorted(unknown)}")
        return self


class MagnitudesParams(BaseModel):
    # D4: corporate-action split ratio
    d4_integer_ratio_min: int = 2
    d4_integer_ratio_max: int = 20
    d4_fractional_prob: float = 0.3
    d4_fractional_min: float = 1.1
    d4_fractional_max: float = 1.9
    d4_target_top_n: int = 3
    # D2: full-account-drop vs. partial-holdings probability
    d2_full_drop_prob: float = 0.6  # P(entire 401k disappears from CRM); rest → partial holdings
    # C7: divisor confusion and rounding slip
    c7_divisor_choices: list[int] = [10, 100]
    c7_round_slip_weight: float = 0.25  # probability of rounding slip instead of divisor confusion
    # C1: timestamp gap (in 5-minute increments)
    c1_minutes_min: int = 2
    c1_minutes_max: int = 36
    # C5: reconciliation offset
    c5_offset_min: float = 0.002
    c5_offset_max: float = 0.08


class InjectionParams(BaseModel):
    rate_by_likelihood: dict[int, float]
    rate_scale: float = 1.0
    target_error_share: float = 0.10  # share of runs with an injected error; see calibrate.py
    d5_incident_hours: float = 2.0
    magnitudes: MagnitudesParams = MagnitudesParams()


def load_pipeline_config(
    path: Path = DEFAULT_CONFIG,
) -> tuple[int, PipelineParams, InjectionParams]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    pipe = PipelineParams(
        questions_per_day=raw.get("questions_per_day", 60),
        clean_noise=raw.get("clean_noise", {}),
        **raw["pipeline"],
    )
    return int(raw["seed"]), pipe, InjectionParams(**raw["injection"])
