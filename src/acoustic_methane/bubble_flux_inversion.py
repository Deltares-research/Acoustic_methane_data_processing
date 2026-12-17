"""Bubble-flux inversion utilities aligned with Greinert & Nützel (2004).

This module implements the calibration-based gas-flux approach:
- Compute volume backscattering strength from sonar levels and geometry.
- Convert measured backscattering to flux using empirical calibration.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import tan

import numpy as np


def _validate_finite(name: str, value: float) -> None:
    if not np.isfinite(value):
        raise ValueError(f"{name} must be a finite value.")


def _validate_positive(name: str, value: float) -> None:
    _validate_finite(name, value)
    if value <= 0.0:
        raise ValueError(f"{name} must be a positive value.")


def transmission_loss_db(*, range_m: float, attenuation_db_per_km: float = 0.0) -> float:
    """Two-way transmission loss in dB using Eq. (2) of Greinert & Nützel (2004)."""
    _validate_positive("range_m", range_m)
    _validate_finite("attenuation_db_per_km", attenuation_db_per_km)
    one_way_spreading_db = 20.0 * np.log10(range_m)
    one_way_absorption_db = attenuation_db_per_km * range_m / 1000.0
    return 2.0 * (one_way_spreading_db + one_way_absorption_db)


def volume_backscattering_strength_db(
    *,
    received_level_db: float,
    source_level_db: float,
    range_m: float,
    insonified_volume_m3: float,
    attenuation_db_per_km: float = 0.0,
) -> float:
    """Compute MV [dB re 1/m] using Eq. (1): MV = RL - SL + TL - 10log10(V)."""
    _validate_finite("received_level_db", received_level_db)
    _validate_finite("source_level_db", source_level_db)
    _validate_positive("insonified_volume_m3", insonified_volume_m3)
    tl_db = transmission_loss_db(range_m=range_m, attenuation_db_per_km=attenuation_db_per_km)
    return received_level_db - source_level_db + tl_db - 10.0 * np.log10(insonified_volume_m3)


def bubble_screen_thickness_from_echo_duration_m(
    *, echo_duration_s: float, sound_speed_m_s: float = 1500.0
) -> float:
    """Estimate bubble-screen thickness from two-way echo duration."""
    _validate_positive("echo_duration_s", echo_duration_s)
    _validate_positive("sound_speed_m_s", sound_speed_m_s)
    return 0.5 * sound_speed_m_s * echo_duration_s


def insonified_bubble_screen_volume_m3(
    *,
    range_m: float,
    beam_width_deg: float,
    screen_thickness_m: float,
    screen_width_m: float | None = None,
) -> float:
    """Estimate insonified volume for a horizontally-looking single beam.

    The vertical extent is set by beam width at range. Horizontal extent is
    the smaller of beam footprint width and bubble-screen width (if provided).
    """
    _validate_positive("range_m", range_m)
    _validate_positive("beam_width_deg", beam_width_deg)
    _validate_positive("screen_thickness_m", screen_thickness_m)
    half_angle_rad = np.deg2rad(beam_width_deg / 2.0)
    beam_footprint_width_m = 2.0 * range_m * tan(half_angle_rad)
    if screen_width_m is None:
        horizontal_extent_m = beam_footprint_width_m
    else:
        _validate_positive("screen_width_m", screen_width_m)
        horizontal_extent_m = min(screen_width_m, beam_footprint_width_m)
    vertical_extent_m = beam_footprint_width_m
    return vertical_extent_m * horizontal_extent_m * screen_thickness_m


@dataclass(frozen=True)
class FluxCalibration:
    """Monotonic calibration curve from MV (dB) to gas flux (l/min)."""

    mv_db: np.ndarray
    flux_l_min: np.ndarray

    @classmethod
    def from_points(cls, *, mv_db: np.ndarray, flux_l_min: np.ndarray) -> "FluxCalibration":
        mv = np.asarray(mv_db, dtype=float).reshape(-1)
        flux = np.asarray(flux_l_min, dtype=float).reshape(-1)
        if mv.size < 2:
            raise ValueError("At least two calibration points are required.")
        if mv.size != flux.size:
            raise ValueError("mv_db and flux_l_min must have the same number of points.")
        if not np.all(np.isfinite(mv)) or not np.all(np.isfinite(flux)):
            raise ValueError("Calibration points must be finite values.")
        if np.any(flux < 0.0):
            raise ValueError("flux_l_min must be non-negative.")

        order = np.argsort(mv)
        mv_sorted = mv[order]
        flux_sorted = flux[order]
        unique_mv, first_idx = np.unique(mv_sorted, return_index=True)
        unique_flux = flux_sorted[first_idx]
        if unique_mv.size < 2:
            raise ValueError("Calibration requires at least two unique mv_db values.")

        monotonic_flux = np.maximum.accumulate(unique_flux)
        return cls(mv_db=unique_mv, flux_l_min=monotonic_flux)

    def invert(self, *, mv_db: float, clamp: bool = True) -> float:
        """Estimate flux from MV using piecewise linear interpolation."""
        _validate_finite("mv_db", mv_db)
        left = float(self.flux_l_min[0]) if clamp else np.nan
        right = float(self.flux_l_min[-1]) if clamp else np.nan
        return float(np.interp(mv_db, self.mv_db, self.flux_l_min, left=left, right=right))

    def invert_many(self, *, mv_db: np.ndarray, clamp: bool = True) -> np.ndarray:
        """Vectorized inversion for an array of MV values."""
        mv = np.asarray(mv_db, dtype=float)
        if not np.all(np.isfinite(mv)):
            raise ValueError("mv_db must contain only finite values.")
        left = float(self.flux_l_min[0]) if clamp else np.nan
        right = float(self.flux_l_min[-1]) if clamp else np.nan
        return np.interp(mv, self.mv_db, self.flux_l_min, left=left, right=right)
