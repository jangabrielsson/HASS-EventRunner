"""Sunrise/sunset calculation (NOAA algorithm, ported from ER7's ``Utils.lua``).

Returns local times in seconds since midnight, matching ER7's ``sunCalc``:
``sunrise``/``sunset`` use the 90.83° zenith; ``dawn``/``dusk`` use 96.0°
(civil twilight). ``None`` marks a value that doesn't occur that day (polar
day/night).
"""

from __future__ import annotations

import math
from datetime import date, datetime

_SUNRISE_SUNSET_ZENITH = 90.83
_CIVIL_TWILIGHT_ZENITH = 96.0


def _fit_into_range(value: float, low: float, high: float) -> float:
    """Wrap ``value`` into ``[low, high)``."""
    span = high - low
    if value < low:
        n = int((low - value) / span) + 1
        return value + n * span
    if value >= high:
        n = int((value - high) / span) + 1
        return value - n * span
    return value


def _day_of_year(d: date) -> int:
    n1 = int(275 * d.month / 9)
    n2 = int((d.month + 9) / 12)
    n3 = 1 + int((d.year - 4 * int(d.year / 4) + 2) / 3)
    return n1 - (n2 * n3) + d.day - 30


def _sunturn(
    d: date, rising: bool, lat: float, lon: float, zenith: float, utc: float
) -> float | None:
    """Local time (hours, fractional) of sunrise/sunset, or ``None`` if never."""
    n = _day_of_year(d)
    lng_hour = lon / 15.0
    t = n + ((6.0 - lng_hour) / 24.0) if rising else n + ((18.0 - lng_hour) / 24.0)
    m = (0.9856 * t) - 3.289
    l = _fit_into_range(
        m
        + 1.916 * math.sin(math.radians(m))
        + 0.020 * math.sin(math.radians(2 * m))
        + 282.634,
        0.0,
        360.0,
    )
    ra = _fit_into_range(
        math.degrees(math.atan(0.91764 * math.tan(math.radians(l)))), 0.0, 360.0
    )
    lq = int(l / 90) * 90
    raq = int(ra / 90) * 90
    ra = (ra + lq - raq) / 15.0
    sin_dec = 0.39782 * math.sin(math.radians(l))
    cos_dec = math.cos(math.asin(sin_dec))
    cos_h = (
        math.cos(math.radians(zenith)) - sin_dec * math.sin(math.radians(lat))
    ) / (cos_dec * math.cos(math.radians(lat)))
    if cos_h > 1.0 or cos_h < -1.0:
        return None  # sun never rises/sets at this location on this date
    h = (360.0 - math.degrees(math.acos(cos_h))) if rising else math.degrees(math.acos(cos_h))
    h /= 15.0
    local_mean = h + ra - (0.06571 * t) - 6.622
    ut = _fit_into_range(local_mean - lng_hour, 0.0, 24.0)
    return ut + utc


def _utc_offset_hours(d: date, tz: Any = None) -> float:
    """Timezone offset (hours east of UTC) for ``d``, honouring DST.

    ``tz`` is a ``zoneinfo.ZoneInfo``; ``None`` uses the host's local zone.
    """
    if tz is None:
        local_noon = datetime(d.year, d.month, d.day, 12).astimezone()
    else:
        local_noon = datetime(d.year, d.month, d.day, 12, tzinfo=tz)
    return local_noon.utcoffset().total_seconds() / 3600.0


def _seconds_of_day(local_hours: float | None) -> int | None:
    if local_hours is None:
        return None
    local_hours %= 24.0  # UT + offset can exceed 24h near the solstice
    h = int(local_hours)
    m = int((local_hours - h) * 60)
    return h * 3600 + m * 60


def sun_times(lat: float, lon: float, d: date, tz: Any = None) -> dict[str, int | None]:
    """Return ``{sunrise, sunset, dawn, dusk}`` in local seconds since midnight.

    ``tz`` (a ``zoneinfo.ZoneInfo``) selects the timezone; ``None`` uses the
    host's local zone.
    """
    utc = _utc_offset_hours(d, tz)
    return {
        "sunrise": _seconds_of_day(_sunturn(d, True, lat, lon, _SUNRISE_SUNSET_ZENITH, utc)),
        "sunset": _seconds_of_day(_sunturn(d, False, lat, lon, _SUNRISE_SUNSET_ZENITH, utc)),
        "dawn": _seconds_of_day(_sunturn(d, True, lat, lon, _CIVIL_TWILIGHT_ZENITH, utc)),
        "dusk": _seconds_of_day(_sunturn(d, False, lat, lon, _CIVIL_TWILIGHT_ZENITH, utc)),
    }
