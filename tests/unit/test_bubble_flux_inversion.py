import numpy as np
import pytest

from acoustic_methane.bubble_flux_inversion import (
    FluxCalibration,
    bubble_screen_thickness_from_echo_duration_m,
    insonified_bubble_screen_volume_m3,
    transmission_loss_db,
    volume_backscattering_strength_db,
)


def test_transmission_loss_matches_paper_equation_without_absorption():
    tl = transmission_loss_db(range_m=15.0, attenuation_db_per_km=0.0)
    expected = 2.0 * 20.0 * np.log10(15.0)
    assert tl == pytest.approx(expected)


def test_volume_backscattering_strength_uses_levels_volume_and_loss():
    mv = volume_backscattering_strength_db(
        received_level_db=165.0,
        source_level_db=232.0,
        range_m=15.0,
        insonified_volume_m3=1.0,
        attenuation_db_per_km=0.0,
    )
    expected = 165.0 - 232.0 + 2.0 * 20.0 * np.log10(15.0)
    assert mv == pytest.approx(expected)


def test_echo_duration_to_screen_thickness():
    thickness = bubble_screen_thickness_from_echo_duration_m(
        echo_duration_s=1e-3,
        sound_speed_m_s=1500.0,
    )
    assert thickness == pytest.approx(0.75)


def test_insonified_volume_uses_beam_footprint_and_thickness():
    volume = insonified_bubble_screen_volume_m3(
        range_m=15.0,
        beam_width_deg=2.2,
        screen_thickness_m=1.0,
    )
    beam_width_m = 2.0 * 15.0 * np.tan(np.deg2rad(2.2 / 2.0))
    assert volume == pytest.approx(beam_width_m**2)


def test_flux_calibration_interpolates_and_clamps():
    calibration = FluxCalibration.from_points(
        mv_db=np.array([-35.0, -30.0, -25.0]),
        flux_l_min=np.array([1.0, 3.0, 8.0]),
    )
    assert calibration.invert(mv_db=-32.5) == pytest.approx(2.0)
    assert calibration.invert(mv_db=-100.0) == pytest.approx(1.0)
    assert calibration.invert(mv_db=0.0) == pytest.approx(8.0)


def test_flux_calibration_rejects_invalid_input():
    with pytest.raises(ValueError, match="At least two calibration points"):
        FluxCalibration.from_points(mv_db=np.array([-30.0]), flux_l_min=np.array([2.0]))

    with pytest.raises(ValueError, match="same number"):
        FluxCalibration.from_points(
            mv_db=np.array([-35.0, -30.0]),
            flux_l_min=np.array([1.0]),
        )
