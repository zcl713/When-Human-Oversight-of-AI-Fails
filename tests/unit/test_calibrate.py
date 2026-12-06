"""The rate-scale search (pipeline/calibrate.py) on a stand-in with a known share curve."""

import pytest

from advisor_qa.pipeline.calibrate import Calibration, calibrate


class _Curve:
    """share(scale) = 1 - exp(-1.2 x scale): rising, 0 at 0, below 1 (like the planner's)."""

    def share(self, scale: float) -> float:
        return 1 - 2.718281828 ** (-1.2 * scale)


@pytest.mark.parametrize("target", [0.05, 0.10, 0.20, 0.60])
def test_calibrate_hits_the_target(target: float) -> None:
    scale, got = calibrate(_Curve(), target)  # type: ignore[arg-type]
    assert got == pytest.approx(target, abs=0.001)
    assert scale > 0


def test_calibrate_grows_the_search_range() -> None:
    """A target the scale 1.0 cannot reach still gets found (the range doubles)."""
    scale, got = calibrate(_Curve(), 0.95)  # type: ignore[arg-type]
    assert scale > 1 and got == pytest.approx(0.95, abs=0.001)


def test_calibration_class_is_importable() -> None:
    assert Calibration.share.__name__ == "share"
