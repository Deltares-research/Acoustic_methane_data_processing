import pytest

from acoustic_methane.bubble_inversion import (
    BubbleModelConfig,
    bubble_target_strength_db,
    detect_and_invert_targets,
    detect_target_candidates,
    estimate_radius_from_ts,
    invert_candidates_to_table,
    resonance_frequency_hz,
)


def test_resonance_frequency_decreases_with_radius():
    f_small = resonance_frequency_hz(radius_mm=0.5, depth_m=10.0)
    f_large = resonance_frequency_hz(radius_mm=2.0, depth_m=10.0)
    assert f_small > f_large


def test_target_strength_increases_with_radius_at_fixed_frequency():
    ts_small = bubble_target_strength_db(radius_mm=0.5, frequency_hz=18_000.0, depth_m=20.0)
    ts_large = bubble_target_strength_db(radius_mm=1.5, frequency_hz=18_000.0, depth_m=20.0)
    assert ts_large > ts_small


def test_radius_inversion_recovers_known_radius():
    true_radius_mm = 2.4
    frequency_hz = 18_000.0
    depth_m = 30.0
    observed_ts = bubble_target_strength_db(
        radius_mm=true_radius_mm,
        frequency_hz=frequency_hz,
        depth_m=depth_m,
    )

    estimate = estimate_radius_from_ts(
        ts_db=observed_ts,
        frequency_hz=frequency_hz,
        depth_m=depth_m,
        radius_bounds_mm=(0.2, 8.0),
        ts_std_db=1.5,
    )

    assert estimate.map_radius_mm == pytest.approx(true_radius_mm, rel=0.05)
    assert estimate.ci95_radius_mm[0] <= true_radius_mm <= estimate.ci95_radius_mm[1]


def test_radius_inversion_rejects_invalid_inputs():
    with pytest.raises(ValueError, match="radius_bounds_mm"):
        estimate_radius_from_ts(
            ts_db=-55.0,
            frequency_hz=18_000.0,
            depth_m=10.0,
            radius_bounds_mm=(2.0, 0.5),
        )

    with pytest.raises(ValueError, match="grid_size"):
        estimate_radius_from_ts(
            ts_db=-55.0,
            frequency_hz=18_000.0,
            depth_m=10.0,
            grid_size=100,
        )


def test_model_config_validation():
    with pytest.raises(ValueError, match="damping"):
        bubble_target_strength_db(
            radius_mm=1.0,
            frequency_hz=18_000.0,
            depth_m=10.0,
            config=BubbleModelConfig(damping=0.0),
        )


def test_detect_target_candidates_finds_local_maxima():
    ts = [
        [-90.0, -70.0, -52.0, -72.0, -90.0],
        [-90.0, -67.0, -80.0, -55.0, -90.0],
    ]
    candidates = detect_target_candidates(
        ts,
        threshold_db=-60.0,
        neighborhood_bins=1,
        max_candidates_per_ping=2,
    )
    assert len(candidates) == 2
    assert candidates[0].ping_index == 0
    assert candidates[0].range_index == 2
    assert candidates[1].ping_index == 1
    assert candidates[1].range_index == 3


def test_invert_candidates_to_table_returns_expected_columns():
    ts = [[-90.0, -70.0, -52.0, -72.0, -90.0]]
    candidates = detect_target_candidates(ts, threshold_db=-60.0)
    table = invert_candidates_to_table(
        candidates,
        ping_time=[0.0],
        range_m=[0.5, 0.6, 0.7, 0.8, 0.9],
        frequency_hz=18_000.0,
    )
    assert table.shape[0] == 1
    assert "radius_map_mm" in table.columns
    assert "radius_ci95_high_mm" in table.columns
    assert table.loc[0, "depth_m"] == pytest.approx(0.7)


def test_detect_and_invert_targets_runs_end_to_end():
    ts = [
        [-90.0, -70.0, -52.0, -72.0, -90.0],
        [-90.0, -67.0, -80.0, -55.0, -90.0],
    ]
    result = detect_and_invert_targets(
        ts,
        ping_time=[1.0, 2.0],
        range_m=[0.5, 0.6, 0.7, 0.8, 0.9],
        frequency_hz=18_000.0,
        threshold_db=-60.0,
    )
    assert result.shape[0] == 2
    assert set(result["ping_index"].tolist()) == {0, 1}
