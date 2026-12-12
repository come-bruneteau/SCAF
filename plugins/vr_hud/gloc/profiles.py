"""User-selectable *artistic* G-load presets, never clinical G-LOC predictions.

The baseline engine defaults remain unchanged for compatibility. The desktop
preview opts into 'cinematic' by default for more visible G-load effects.
"""
from __future__ import annotations

from .engine import GlocConfig

PROFILES = {
    "standard": GlocConfig(),
    "enhanced": GlocConfig(onset_g=2.5, full_g=5.5, rise_tau_s=1.8,
                           recovery_tau_s=2.5, output_gamma=1.0),
    "cinematic": GlocConfig(onset_g=2.0, full_g=5.0, rise_tau_s=1.5,
                            recovery_tau_s=2.5, output_gamma=0.8),
}


def preview_geometry(intensity: float, width: int, height: int) -> tuple[float, float]:
    """Return vignette inner oval semi-axes in pixels.

    At zero the shader is disabled; nonzero effect begins at the screen edge,
    unlike the prior formula whose opening could remain entirely off-screen.
    """
    if not 0 <= intensity <= 1:
        raise ValueError("intensity must be within [0, 1]")
    if width <= 0 or height <= 0:
        raise ValueError("positive canvas size required")
    strength = intensity ** 0.65
    return ((0.50 - 0.39 * strength) * width,
            (0.50 - 0.39 * strength) * height)
