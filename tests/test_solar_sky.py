"""The sun's place, the clear sky's light on a plane and the cell's temperature, held to the
formulas worked by hand."""

from __future__ import annotations

import numpy as np
import pytest

from motionsim.solar import sky

SOLSTICE, EQUINOX = 172, 81  # 21 June and 22 March: Cooper's declination is 23.45° and 0°


def test_the_declination_is_the_axis_tilt_at_the_solstice_and_none_at_the_equinox() -> None:
    assert sky.declination(SOLSTICE) == pytest.approx(23.45, abs=0.01)
    assert sky.declination(EQUINOX) == pytest.approx(0.0, abs=1e-9)
    assert sky.declination(355) == pytest.approx(-23.45, abs=0.01)


@pytest.mark.parametrize(("latitude", "day"), [(45.0, SOLSTICE), (-30.0, SOLSTICE), (60.0, 355), (10.0, EQUINOX)])
def test_the_noon_sun_stands_at_ninety_less_latitude_from_declination(latitude: float, day: int) -> None:
    by_hand = 90.0 - abs(latitude - sky.declination(day))
    assert float(sky.elevation(latitude, day, 12.0)) == pytest.approx(by_hand, abs=1e-6)
    hours = np.linspace(0.0, 24.0, 97)
    assert sky.elevation(latitude, day, hours).max() == pytest.approx(by_hand, abs=1e-6)


def test_the_day_is_twelve_hours_at_the_equinox_and_long_in_summer() -> None:
    for latitude in (-50.0, 0.0, 45.0, 65.0):
        assert sky.day_length(latitude, EQUINOX) == pytest.approx(12.0, abs=0.01)
    # 45° north at the solstice: cos ω = −tan 45° tan 23.45° = −0.4338, ω = 115.71°, 15.43 h.
    assert sky.day_length(45.0, SOLSTICE) == pytest.approx(15.43, abs=0.01)
    assert sky.day_length(45.0, 355) == pytest.approx(24.0 - 15.43, abs=0.01)
    assert sky.day_length(80.0, SOLSTICE) == 24.0 and sky.day_length(80.0, 355) == 0.0
    # The sun is on the horizon at the ends of the day.
    half = sky.day_length(45.0, SOLSTICE) / 2
    assert sky.elevation(45.0, SOLSTICE, [12.0 - half, 12.0 + half]) == pytest.approx([0.0, 0.0], abs=1e-6)


def test_the_sun_overhead_gives_meinels_one_air_mass() -> None:
    # The equator at the equinox, a level plane: 1353 × 0.7 = 947.1 W/m² of beam and a tenth more.
    level = sky.Site(latitude=0.0)
    assert float(sky.beam(90.0)) == pytest.approx(947.1, abs=0.5)
    assert float(sky.clear_sky(level, EQUINOX, 12.0)) == pytest.approx(1.1 * 947.1, abs=0.5)
    # At 30° the air mass is 2: 1353 × 0.7^(2^0.678) = 765 W/m².
    assert float(sky.air_mass(30.0)) == pytest.approx(2.0, abs=0.01)
    assert float(sky.beam(30.0)) == pytest.approx(1353 * 0.7 ** (2**0.678), rel=0.005)


def test_a_plane_facing_the_summer_noon_sun_at_mid_latitude() -> None:
    # 45° north, 21 June: the sun at 68.45°, the plane tilted 21.55° to face it.
    facing = sky.Site(latitude=45.0, tilt=21.55)
    noon = float(sky.clear_sky(facing, SOLSTICE, 12.0))
    assert 850.0 < noon < 1100.0
    # Beam 930.3; sky 93.03 × (1 + cos 21.55°)/2 = 89.8; ground 0.2 × 958.3 × 0.0349 = 6.7.
    assert noon == pytest.approx(930.3 + 89.8 + 6.7, abs=1.0)


def test_there_is_no_light_at_night_and_the_day_is_even_about_noon() -> None:
    site = sky.Site(latitude=45.0, tilt=30.0)
    assert np.all(sky.clear_sky(site, SOLSTICE, [0.0, 2.0, 4.0, 20.5, 23.0]) == 0.0)
    morning, afternoon = sky.clear_sky(site, SOLSTICE, [9.0, 15.0])
    assert morning == pytest.approx(afternoon) and morning > 300.0
    # A plane turned east takes more in the morning, and the same mirrored when turned west.
    east, west = sky.Site(45.0, 30.0, azimuth=90.0), sky.Site(45.0, 30.0, azimuth=270.0)
    assert sky.clear_sky(east, SOLSTICE, 9.0) > morning > sky.clear_sky(east, SOLSTICE, 15.0)
    assert float(sky.clear_sky(west, SOLSTICE, 15.0)) == pytest.approx(float(sky.clear_sky(east, SOLSTICE, 9.0)))


def test_a_beam_along_the_plane_leaves_only_sky_and_ground() -> None:
    # A wall facing north at the equator at the equinox: the noon sun is overhead, in its plane.
    wall = sky.Site(latitude=0.0, tilt=90.0, azimuth=0.0)
    # Half the sky's 94.7, and half of the 20 % the ground returns of 1041.8.
    assert float(sky.clear_sky(wall, EQUINOX, 12.0)) == pytest.approx(94.71 / 2 + 0.2 * 1041.8 / 2, abs=0.5)


def test_the_cell_runs_over_the_air_by_the_noct_relation() -> None:
    # NOCT 45 °C: 25 K over 20 °C air at 800 W/m², so 31.25 K at 1000.
    assert float(sky.cell_temperature(20.0, 800.0, noct=45.0)) == pytest.approx(45.0)
    assert float(sky.cell_temperature(30.0, 1000.0, noct=47.0)) == pytest.approx(63.75)
    assert float(sky.cell_temperature(-5.0, 0.0)) == -5.0


def test_a_clear_day_is_the_clear_sky_at_each_step_with_the_cell_over_the_air() -> None:
    site = sky.Site(latitude=45.0, tilt=30.0)
    day = sky.clear_day(site, SOLSTICE, t_ambient=20.0, noct=45.0, step=600.0)
    assert day.time.size == 144 and day.time[1] == 600.0
    assert day.irradiance[72] == pytest.approx(float(sky.clear_sky(site, SOLSTICE, 12.0)))
    assert day.irradiance[0] == 0.0 and day.t_cell[0] == 20.0
    assert day.t_cell[72] == pytest.approx(20.0 + 25.0 / 800.0 * day.irradiance[72])
    # The lit steps are the day's length: 15.43 h of 10 min steps, give or take one at each end.
    assert np.count_nonzero(day.irradiance) == pytest.approx(15.43 * 6, abs=2)


def test_clouds_and_the_air_may_each_be_a_series() -> None:
    site = sky.Site(latitude=45.0, tilt=30.0)
    clear = sky.clear_day(site, SOLSTICE, step=3600.0)
    cloud = np.where(np.arange(24) >= 12, 0.25, 1.0)
    air = np.linspace(10.0, 33.0, 24)
    day = sky.clear_day(site, SOLSTICE, t_ambient=air, step=3600.0, cloud=cloud)
    assert day.irradiance[:12] == pytest.approx(clear.irradiance[:12])
    assert day.irradiance[12:] == pytest.approx(clear.irradiance[12:] / 4)
    assert np.array_equal(day.t_ambient, air)
    assert day.t_cell[12] == pytest.approx(air[12] + 25.0 / 800.0 * clear.irradiance[12] / 4)


def test_the_engineers_own_series_is_taken_as_given() -> None:
    day = sky.own_day([0.0, 60.0, 120.0], [0.0, 400.0, -3.0], 15.0, noct=44.0)
    assert day.irradiance.tolist() == [0.0, 400.0, 0.0]  # a sensor's negative reading is no light
    assert day.t_ambient.tolist() == [15.0, 15.0, 15.0]
    assert day.t_cell.tolist() == [15.0, 15.0 + 24.0 / 800.0 * 400.0, 15.0]
