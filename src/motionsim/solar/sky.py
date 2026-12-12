"""The light on a tilted plane and the cell temperature through a day, from a clear-sky model or
from the engineer's own series.

The sun's place is by the usual formulas: Cooper's declination for the day of the year, the
hour angle at 15° an hour from solar noon, and the elevation from the two and the latitude.
Time is solar time, noon with the sun on the meridian: no longitude, time zone or equation of
time.

The clear sky is Meinel's: the beam on a plane facing the sun is 1353 × 0.7^(AM^0.678) W/m²,
with the air mass AM by Kasten and Young's formula, and the sky adds a tenth of the beam as
diffuse light, the same from every part of it. A tilted plane takes the beam by the cosine of
its angle to the sun, the share of the sky it sees, and what the ground in front of it
reflects. Clouds are a factor on the whole, given as a series or left out.

The cell runs over the air by the NOCT relation: the rise the datasheet gives at 800 W/m² in
20 °C air, in proportion to the light. Wind and the cell's thermal mass are left out.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray

SOLAR_CONSTANT = 1353.0  # W/m², the beam above the air, as Meinel has it
CLEARNESS = 0.7  # of the beam, what one air mass lets through
AIR_MASS_POWER = 0.678  # Meinel's exponent on the air mass
DIFFUSE_SHARE = 0.1  # of the beam, the clear sky's diffuse light on a level plane
TILT_OF_AXIS = 23.45  # degrees, the earth's
DAYS = 365.0  # in the year
DEGREES_AN_HOUR = 15.0  # the hour angle's rate
DAY = 86400.0  # s
HOUR = 3600.0  # s
G_NOCT = 800.0  # W/m², the light NOCT is given at
T_AIR_NOCT = 20.0  # °C, the air it is given in

Floats = NDArray[np.float64]


@dataclass(frozen=True)
class Site:
    """Where a plane is and how it lies."""

    latitude: float  # degrees, north positive
    tilt: float = 0.0  # degrees from level
    azimuth: float = 180.0  # degrees clockwise from north the plane faces: 180 is due south
    albedo: float = 0.2  # of the light on the ground, what it reflects


@dataclass(frozen=True)
class Day:
    """A day's series, one value at each time."""

    time: Floats  # s from solar midnight
    irradiance: Floats  # W/m² on the plane
    t_ambient: Floats  # °C
    t_cell: Floats  # °C


def declination(day_of_year: float) -> float:
    """Degrees the sun stands north of the equator on this day (1 is 1 January), by Cooper."""
    return float(TILT_OF_AXIS * np.sin(np.radians(360.0 * (284.0 + day_of_year) / DAYS)))


def _sun(latitude: float, day_of_year: float, hour: ArrayLike) -> tuple[Floats, Floats, Floats]:
    """The unit vector to the sun as (east, north, up), at these hours of solar time."""
    lat, dec = np.radians(latitude), np.radians(declination(day_of_year))
    angle = np.radians(DEGREES_AN_HOUR * (np.asarray(hour, dtype=float) - 12.0))
    east = -np.cos(dec) * np.sin(angle)
    north = np.cos(lat) * np.sin(dec) - np.sin(lat) * np.cos(dec) * np.cos(angle)
    up = np.sin(lat) * np.sin(dec) + np.cos(lat) * np.cos(dec) * np.cos(angle)
    return east, north, up


def elevation(latitude: float, day_of_year: float, hour: ArrayLike) -> Floats:
    """Degrees the sun stands over the horizon; negative at night."""
    return np.degrees(np.arcsin(np.clip(_sun(latitude, day_of_year, hour)[2], -1.0, 1.0)))


def day_length(latitude: float, day_of_year: float) -> float:
    """Hours from sunrise to sunset: 0 in the polar night, 24 in the polar day."""
    reach = -np.tan(np.radians(latitude)) * np.tan(np.radians(declination(day_of_year)))
    return float(2.0 * np.degrees(np.arccos(np.clip(reach, -1.0, 1.0))) / DEGREES_AN_HOUR)


def air_mass(elevation_deg: ArrayLike) -> Floats:
    """The air the beam crosses, in thicknesses of the air overhead, by Kasten and Young. Read
    only with the sun up."""
    up = np.maximum(np.asarray(elevation_deg, dtype=float), 0.0)
    return 1.0 / (np.sin(np.radians(up)) + 0.50572 * (up + 6.07995) ** -1.6364)


def beam(elevation_deg: ArrayLike) -> Floats:
    """W/m² of clear-sky beam on a plane facing the sun; none with the sun down."""
    high = np.asarray(elevation_deg, dtype=float)
    return np.where(high > 0.0, SOLAR_CONSTANT * CLEARNESS ** (air_mass(high) ** AIR_MASS_POWER), 0.0)


def clear_sky(site: Site, day_of_year: float, hour: ArrayLike) -> Floats:
    """W/m² on the site's plane under a clear sky at these hours of solar time: beam, sky and
    ground together."""
    east, north, up = _sun(site.latitude, day_of_year, hour)
    tilt, faces = np.radians(site.tilt), np.radians(site.azimuth)
    onto = east * np.sin(tilt) * np.sin(faces) + north * np.sin(tilt) * np.cos(faces) + up * np.cos(tilt)
    direct = beam(np.degrees(np.arcsin(np.clip(up, -1.0, 1.0))))
    diffuse = DIFFUSE_SHARE * direct
    level = direct * np.maximum(up, 0.0) + diffuse
    sky_seen, ground_seen = (1.0 + np.cos(tilt)) / 2.0, (1.0 - np.cos(tilt)) / 2.0
    return direct * np.maximum(onto, 0.0) + diffuse * sky_seen + site.albedo * level * ground_seen


def cell_temperature(t_ambient: ArrayLike, irradiance: ArrayLike, noct: float = 45.0) -> Floats:
    """°C of the cell: the air's, and the NOCT rise in proportion to the light."""
    rise = (noct - T_AIR_NOCT) / G_NOCT * np.asarray(irradiance, dtype=float)
    return np.asarray(t_ambient, dtype=float) + rise


def clear_day(
    site: Site,
    day_of_year: float,
    *,
    t_ambient: ArrayLike = 25.0,
    noct: float = 45.0,
    step: float = 60.0,
    cloud: ArrayLike = 1.0,
) -> Day:
    """A clear day on the site's plane, every `step` seconds from solar midnight. `t_ambient`
    and `cloud` (the share of the clear sky's light that gets through) are each one value or a
    series as long as the day's."""
    time = np.arange(0.0, DAY, step)
    light = clear_sky(site, day_of_year, time / HOUR) * np.asarray(cloud, dtype=float)
    return own_day(time, light, t_ambient, noct)


def own_day(time: ArrayLike, irradiance: ArrayLike, t_ambient: ArrayLike, noct: float = 45.0) -> Day:
    """The engineer's own series: the light on the plane (W/m²) and the air (°C) at each time
    (s). The cell's temperature is worked out from the two."""
    time = np.asarray(time, dtype=float)
    light = np.broadcast_to(np.maximum(np.asarray(irradiance, dtype=float), 0.0), time.shape)
    air = np.broadcast_to(np.asarray(t_ambient, dtype=float), time.shape)
    return Day(time, light.copy(), air.copy(), cell_temperature(air, light, noct))
