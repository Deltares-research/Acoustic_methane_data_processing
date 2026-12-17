"""Bubble acoustic forward model and radius inversion helpers.

Method provenance:
- Greinert, J., & Nützel, B. (2004), Geo-Marine Letters.
  https://doi.org/10.1007/s00367-003-0165-7
- Rychert, K. M., & Weber, T. C. (2020), JTECH.
  https://doi.org/10.1175/JTECH-D-19-0133.1
"""

from __future__ import annotations

from dataclasses import dataclass
from math import pi
from typing import Any, Sequence

import numpy as np
import pandas as pd


_ATM_PRESSURE_PA = 101_325.0
_SEA_WATER_DENSITY_KG_M3 = 1025.0
_GRAVITY_M_S2 = 9.80665


@dataclass(frozen=True)
class BubbleModelConfig:
    """Physical and numerical settings for bubble target-strength modeling."""

    specific_heat_ratio: float = 1.31
    damping: float = 0.12
    water_density_kg_m3: float = _SEA_WATER_DENSITY_KG_M3
    atmospheric_pressure_pa: float = _ATM_PRESSURE_PA


@dataclass(frozen=True)
class BubbleRadiusEstimate:
    """Radius-estimation output from one TS observation."""

    map_radius_mm: float
    median_radius_mm: float
    ci95_radius_mm: tuple[float, float]
    modeled_ts_db_at_map: float
    absolute_misfit_db: float
    mode_count_estimate: int


@dataclass(frozen=True)
class TargetCandidate:
    """Single detected acoustic target candidate."""

    ping_index: int
    range_index: int
    ts_db: float


def _validate_positive(name: str, value: float) -> None:
    if not np.isfinite(value) or value <= 0.0:
        raise ValueError(f"{name} must be a positive finite value.")


def _ambient_pressure_pa(depth_m: float, config: BubbleModelConfig) -> float:
    return config.atmospheric_pressure_pa + config.water_density_kg_m3 * _GRAVITY_M_S2 * depth_m


def resonance_frequency_hz(
    radius_mm: float,
    depth_m: float,
    *,
    config: BubbleModelConfig = BubbleModelConfig(),
) -> float:
    """Compute Minnaert-type resonance frequency for one bubble."""
    _validate_positive("radius_mm", radius_mm)
    if not np.isfinite(depth_m) or depth_m < 0.0:
        raise ValueError("depth_m must be a finite value greater than or equal to zero.")
    _validate_positive("specific_heat_ratio", config.specific_heat_ratio)
    _validate_positive("water_density_kg_m3", config.water_density_kg_m3)
    _validate_positive("atmospheric_pressure_pa", config.atmospheric_pressure_pa)

    radius_m = radius_mm * 1e-3
    pressure_pa = _ambient_pressure_pa(depth_m, config)
    return (1.0 / (2.0 * pi * radius_m)) * np.sqrt(
        (3.0 * config.specific_heat_ratio * pressure_pa) / config.water_density_kg_m3
    )


def bubble_target_strength_db(
    radius_mm: float,
    frequency_hz: float,
    depth_m: float,
    *,
    config: BubbleModelConfig = BubbleModelConfig(),
) -> float:
    """Approximate bubble target strength using a damped resonance model."""
    _validate_positive("frequency_hz", frequency_hz)
    _validate_positive("damping", config.damping)

    radius_m = radius_mm * 1e-3
    f0_hz = resonance_frequency_hz(radius_mm, depth_m, config=config)
    denominator = ((f0_hz / frequency_hz) ** 2 - 1.0) ** 2 + config.damping**2
    sigma_bs_m2 = (radius_m**2) / denominator
    return 10.0 * np.log10(sigma_bs_m2)


def estimate_radius_from_ts(
    ts_db: float,
    frequency_hz: float,
    depth_m: float,
    *,
    radius_bounds_mm: tuple[float, float] = (0.1, 15.0),
    ts_std_db: float = 3.0,
    grid_size: int = 4000,
    config: BubbleModelConfig = BubbleModelConfig(),
) -> BubbleRadiusEstimate:
    """Estimate equivalent bubble radius from one target-strength observation.

    The inversion uses a log-spaced radius grid with Gaussian likelihood in dB.
    """
    if not np.isfinite(ts_db):
        raise ValueError("ts_db must be a finite value.")
    _validate_positive("ts_std_db", ts_std_db)
    if grid_size < 200:
        raise ValueError("grid_size must be at least 200.")

    radius_min_mm, radius_max_mm = radius_bounds_mm
    _validate_positive("radius_bounds_mm[0]", radius_min_mm)
    _validate_positive("radius_bounds_mm[1]", radius_max_mm)
    if radius_min_mm >= radius_max_mm:
        raise ValueError("radius_bounds_mm must be in ascending order.")

    radius_grid_mm = np.logspace(np.log10(radius_min_mm), np.log10(radius_max_mm), grid_size)
    ts_model_db = np.array(
        [bubble_target_strength_db(r, frequency_hz, depth_m, config=config) for r in radius_grid_mm]
    )

    residual_db = ts_db - ts_model_db
    log_likelihood = -0.5 * (residual_db / ts_std_db) ** 2
    log_likelihood -= np.max(log_likelihood)
    posterior = np.exp(log_likelihood)
    posterior_sum = float(np.sum(posterior))
    if posterior_sum <= 0.0 or not np.isfinite(posterior_sum):
        raise ValueError("Could not build a finite posterior distribution for the supplied inputs.")
    posterior /= posterior_sum

    map_idx = int(np.argmax(posterior))
    map_radius_mm = float(radius_grid_mm[map_idx])
    modeled_ts = float(ts_model_db[map_idx])
    abs_misfit = float(abs(ts_db - modeled_ts))

    cdf = np.cumsum(posterior)
    median_radius = float(np.interp(0.5, cdf, radius_grid_mm))
    ci_low = float(np.interp(0.025, cdf, radius_grid_mm))
    ci_high = float(np.interp(0.975, cdf, radius_grid_mm))

    peak_candidates = np.where(
        (posterior[1:-1] > posterior[:-2])
        & (posterior[1:-1] > posterior[2:])
        & (posterior[1:-1] >= 0.2 * posterior[map_idx])
    )[0]
    mode_count_estimate = int(peak_candidates.size + 1)

    return BubbleRadiusEstimate(
        map_radius_mm=map_radius_mm,
        median_radius_mm=median_radius,
        ci95_radius_mm=(ci_low, ci_high),
        modeled_ts_db_at_map=modeled_ts,
        absolute_misfit_db=abs_misfit,
        mode_count_estimate=mode_count_estimate,
    )


def detect_target_candidates(
    ts_grid_db: np.ndarray,
    *,
    threshold_db: float = -65.0,
    neighborhood_bins: int = 1,
    max_candidates_per_ping: int = 3,
) -> list[TargetCandidate]:
    """Detect local-maximum TS candidates from a (ping, range) TS grid."""
    ts_array = np.asarray(ts_grid_db, dtype=float)
    if ts_array.ndim != 2:
        raise ValueError("ts_grid_db must be a 2D array with shape (ping, range).")
    if not np.isfinite(threshold_db):
        raise ValueError("threshold_db must be a finite value.")
    if neighborhood_bins < 1:
        raise ValueError("neighborhood_bins must be at least 1.")
    if max_candidates_per_ping < 1:
        raise ValueError("max_candidates_per_ping must be at least 1.")

    n_pings, n_ranges = ts_array.shape
    candidates: list[TargetCandidate] = []
    for ping_idx in range(n_pings):
        row = ts_array[ping_idx]
        local_candidates: list[TargetCandidate] = []
        for range_idx in range(neighborhood_bins, n_ranges - neighborhood_bins):
            ts_value = row[range_idx]
            if not np.isfinite(ts_value) or ts_value < threshold_db:
                continue
            left = row[range_idx - neighborhood_bins : range_idx]
            right = row[range_idx + 1 : range_idx + neighborhood_bins + 1]
            if np.all(ts_value > left) and np.all(ts_value > right):
                local_candidates.append(
                    TargetCandidate(
                        ping_index=ping_idx,
                        range_index=range_idx,
                        ts_db=float(ts_value),
                    )
                )
        local_candidates.sort(key=lambda item: item.ts_db, reverse=True)
        candidates.extend(local_candidates[:max_candidates_per_ping])
    return candidates


def invert_candidates_to_table(
    candidates: Sequence[TargetCandidate],
    *,
    ping_time: Sequence[Any],
    range_m: Sequence[float],
    frequency_hz: float,
    depth_offset_m: float = 0.0,
    radius_bounds_mm: tuple[float, float] = (0.1, 15.0),
    ts_std_db: float = 3.0,
    grid_size: int = 4000,
    config: BubbleModelConfig = BubbleModelConfig(),
) -> pd.DataFrame:
    """Run radius inversion for each candidate and return a table."""
    _validate_positive("frequency_hz", frequency_hz)
    if not np.isfinite(depth_offset_m):
        raise ValueError("depth_offset_m must be a finite value.")

    ping_time_array = np.asarray(ping_time)
    range_array = np.asarray(range_m, dtype=float)
    rows: list[dict[str, Any]] = []
    for candidate in candidates:
        if candidate.ping_index < 0 or candidate.ping_index >= ping_time_array.size:
            raise IndexError("Candidate ping_index is out of ping_time bounds.")
        if candidate.range_index < 0 or candidate.range_index >= range_array.size:
            raise IndexError("Candidate range_index is out of range_m bounds.")
        depth_m = float(range_array[candidate.range_index] + depth_offset_m)
        if depth_m < 0:
            raise ValueError("Computed depth_m is negative; check depth_offset_m and range_m.")
        estimate = estimate_radius_from_ts(
            ts_db=candidate.ts_db,
            frequency_hz=frequency_hz,
            depth_m=depth_m,
            radius_bounds_mm=radius_bounds_mm,
            ts_std_db=ts_std_db,
            grid_size=grid_size,
            config=config,
        )
        rows.append(
            {
                "ping_index": candidate.ping_index,
                "ping_time": ping_time_array[candidate.ping_index],
                "range_index": candidate.range_index,
                "range_m": float(range_array[candidate.range_index]),
                "depth_m": depth_m,
                "ts_db": candidate.ts_db,
                "radius_map_mm": estimate.map_radius_mm,
                "radius_median_mm": estimate.median_radius_mm,
                "radius_ci95_low_mm": estimate.ci95_radius_mm[0],
                "radius_ci95_high_mm": estimate.ci95_radius_mm[1],
                "modeled_ts_db": estimate.modeled_ts_db_at_map,
                "ts_abs_misfit_db": estimate.absolute_misfit_db,
                "posterior_mode_count": estimate.mode_count_estimate,
            }
        )

    return pd.DataFrame(rows)


def detect_and_invert_targets(
    ts_grid_db: np.ndarray,
    *,
    ping_time: Sequence[Any],
    range_m: Sequence[float],
    frequency_hz: float,
    threshold_db: float = -65.0,
    neighborhood_bins: int = 1,
    max_candidates_per_ping: int = 3,
    depth_offset_m: float = 0.0,
    radius_bounds_mm: tuple[float, float] = (0.1, 15.0),
    ts_std_db: float = 3.0,
    grid_size: int = 4000,
    config: BubbleModelConfig = BubbleModelConfig(),
) -> pd.DataFrame:
    """Detect candidate targets from TS grid and invert each to bubble radius."""
    candidates = detect_target_candidates(
        ts_grid_db,
        threshold_db=threshold_db,
        neighborhood_bins=neighborhood_bins,
        max_candidates_per_ping=max_candidates_per_ping,
    )
    return invert_candidates_to_table(
        candidates,
        ping_time=ping_time,
        range_m=range_m,
        frequency_hz=frequency_hz,
        depth_offset_m=depth_offset_m,
        radius_bounds_mm=radius_bounds_mm,
        ts_std_db=ts_std_db,
        grid_size=grid_size,
        config=config,
    )
