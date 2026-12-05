"""Hidden error label, stored separately from traces and keyed by run_id.

Evaluation-only: nothing that reads traces to flag or score them may import this module.
"""

from typing import Self

from pydantic import BaseModel, model_validator

from advisor_qa.schema.enums import FailureModeId


class RunLabel(BaseModel):
    run_id: str
    error_present: bool
    error_type: list[FailureModeId]
    root_cause_id: str | None  # shared id for incidents such as a stale snapshot (snowball)
    severity: float  # PLACEHOLDER formula (inject/plan.py); the real one is an open question

    # Legacy datasets lack these fields. Unknown effectiveness is distinct from a masked fault.
    attempted_modes: list[FailureModeId] | None = None
    effective: dict[FailureModeId, bool] | None = None
    decoy: bool | None = None

    @model_validator(mode="after")
    def _error_present_matches_types(self) -> Self:
        if self.error_present != bool(self.error_type):
            raise ValueError("error_present must be True exactly when error_type is non-empty")
        if self.effective is not None and set(self.effective) != set(self.error_type):
            raise ValueError("effective must contain exactly the configured modes")
        if self.attempted_modes is not None and not set(self.error_type) <= set(
            self.attempted_modes
        ):
            raise ValueError("configured modes must have been attempted")
        if self.decoy and self.error_present:
            raise ValueError("the decoy cohort contains only clean runs")
        return self
