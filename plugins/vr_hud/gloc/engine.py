"""Deterministic, presentation-agnostic G-load effect model.

WARNING: The parameters are artistic demonstration values, NOT physiological
thresholds. A "blackout" intensity here is a visual effect, not a medical
prediction of G-induced loss of consciousness. This module is disabled by
its caller unless explicitly opted into a preview.
"""
from __future__ import annotations

from dataclasses import dataclass
import math


def _finite(name: str, value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    return float(value)


@dataclass(frozen=True)
class GlocConfig:
    """Illustrative model settings. Not calibrated against human subjects."""
    onset_g: float = 3.0          # visual onset above sustained positive normal G
    full_g: float = 7.0           # G load mapped to full drive (not instant blackout)
    rise_tau_s: float = 4.0       # exposure accumulation time constant
    recovery_tau_s: float = 2.5   # gradual recovery time constant
    max_step_s: float = 0.25      # numerical integration resolution
    max_gap_s: float = 3.0        # stale/replay gap resets the model
    output_gamma: float = 1.4    # visual shaping curve

    def __post_init__(self) -> None:
        for name in ("onset_g", "full_g", "rise_tau_s", "recovery_tau_s", "max_step_s", "max_gap_s", "output_gamma"):
            _finite(name, getattr(self, name))
        if self.onset_g < 0 or self.full_g <= self.onset_g:
            raise ValueError("full_g must be greater than nonnegative onset_g")
        if min(self.rise_tau_s, self.recovery_tau_s, self.max_step_s, self.max_gap_s, self.output_gamma) <= 0:
            raise ValueError("time constants, integration steps, gap and gamma must be positive")
        if self.max_step_s > self.max_gap_s:
            raise ValueError("max_step_s cannot exceed max_gap_s")


@dataclass(frozen=True)
class GlocFrame:
    time_s: float
    normal_g: float | None
    exposure: float         # normalized internal state [0, 1]
    intensity: float        # normalized presentation value [0, 1]
    valid: bool
    reason: str


class GlocEngine:
    """Process simulation timestamps, never wall-clock time.

    - A nonpositive/low G drive decays exposure; negative G is not modeled as
      positive G-LOC and has no dedicated redout implementation.
    - Missing/invalid samples reset the effect to transparent to fail safe.
    - Backward timestamps or gaps over max_gap_s reset state, preventing a
      previous sortie from contaminating the new one.
    - The first valid sample only initializes the clock; it cannot start an
      arbitrary-duration exposure.
    """

    def __init__(self, config: GlocConfig | None = None):
        self.config = config or GlocConfig()
        self.reset()

    def reset(self) -> None:
        self._time: float | None = None
        self._exposure = 0.0

    @property
    def exposure(self) -> float:
        return self._exposure

    def _frame(self, time_s: float, normal_g: float | None, valid: bool, reason: str) -> GlocFrame:
        intensity = min(1.0, max(0.0, self._exposure ** self.config.output_gamma))
        return GlocFrame(time_s, normal_g, self._exposure, intensity, valid, reason)

    def update(self, time_s: float, normal_g: float | None) -> GlocFrame:
        t = _finite("time_s", time_s)
        if t < 0:
            raise ValueError("time_s must be >= 0")
        if normal_g is None or isinstance(normal_g, bool) or not isinstance(normal_g, (int, float)) or not math.isfinite(normal_g):
            self.reset()
            return self._frame(t, None, False, "missing_g")
        g = float(normal_g)
        if self._time is None:
            self._time = t
            return self._frame(t, g, True, "initialized")
        dt = t - self._time
        if dt < 0:
            self.reset()
            self._time = t
            return self._frame(t, g, True, "time_reset")
        if dt > self.config.max_gap_s:
            self.reset()
            self._time = t
            return self._frame(t, g, True, "stale_gap")
        if dt == 0:
            return self._frame(t, g, True, "duplicate_time")
        self._time = t
        drive = min(1.0, max(0.0, (g - self.config.onset_g) / (self.config.full_g - self.config.onset_g)))
        tau = self.config.rise_tau_s if drive > self._exposure else self.config.recovery_tau_s
        # For a fixed drive and tau, the exact exponential solution is stable
        # without an arbitrary frame-rate dependence. Substeps aid future
        # nonlinear extensions and keep large (but valid) dt bounded.
        count = max(1, math.ceil(dt / self.config.max_step_s))
        step = dt / count
        for _ in range(count):
            self._exposure += (drive - self._exposure) * (-math.expm1(-step / tau))
        self._exposure = min(1.0, max(0.0, self._exposure))
        return self._frame(t, g, True, "updated")
