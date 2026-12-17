"""Top-level package for acoustic methane processing."""

from .bubble_inversion import (
    BubbleModelConfig,
    BubbleRadiusEstimate,
    TargetCandidate,
    bubble_target_strength_db,
    detect_and_invert_targets,
    detect_target_candidates,
    estimate_radius_from_ts,
    invert_candidates_to_table,
    resonance_frequency_hz,
)
from .bubble_flux_inversion import (
    FluxCalibration,
    bubble_screen_thickness_from_echo_duration_m,
    insonified_bubble_screen_volume_m3,
    transmission_loss_db,
    volume_backscattering_strength_db,
)

__all__ = [
    "BubbleModelConfig",
    "BubbleRadiusEstimate",
    "TargetCandidate",
    "bubble_target_strength_db",
    "bubble_screen_thickness_from_echo_duration_m",
    "detect_and_invert_targets",
    "detect_target_candidates",
    "estimate_radius_from_ts",
    "FluxCalibration",
    "insonified_bubble_screen_volume_m3",
    "invert_candidates_to_table",
    "resonance_frequency_hz",
    "transmission_loss_db",
    "volume_backscattering_strength_db",
]
