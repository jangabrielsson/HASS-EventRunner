"""Solar calculation tests (NOAA algorithm ported from ER7's Utils.lua)."""

from datetime import date

from eventrunner.solar import _sunturn, sun_times


def _hm(hours: float) -> str:
    h = int(hours)
    return f"{h:02d}:{int((hours - h) * 60):02d}"


def _hms(secs: int | None) -> str | None:
    if secs is None:
        return None
    return f"{secs // 3600:02d}:{(secs % 3600) // 60:02d}"


def test_noaa_reference():
    # NOAA's published example: lat 40.72, lon -74.02, 2006-10-01, tz -4 (EDT).
    d = date(2006, 10, 1)
    assert _hm(_sunturn(d, True, 40.72, -74.02, 90.833, -4)) == "06:52"
    assert _hm(_sunturn(d, False, 40.72, -74.02, 90.833, -4)) == "18:38"


def test_sun_times_shape_and_order():
    t = sun_times(59.33, 18.07, date(2024, 6, 21))  # Stockholm midsummer
    assert set(t) == {"sunrise", "sunset", "dawn", "dusk"}
    for v in t.values():
        assert isinstance(v, int) and 0 <= v < 86400
    # civil dawn < sunrise < sunset < civil dusk
    assert t["dawn"] < t["sunrise"] < t["sunset"] < t["dusk"]


def test_polar_night_returns_none():
    t = sun_times(78.22, 15.63, date(2024, 12, 21))  # Longyearbyen midwinter
    assert t["sunrise"] is None
    assert t["sunset"] is None


def test_solar_dst_offset_is_per_date():
    # Solar uses zoneinfo, so a DST-observing zone yields different offsets on
    # either side of a transition (the real clock uses a startup snapshot and
    # does not).
    from zoneinfo import ZoneInfo

    from eventrunner.solar import _utc_offset_hours

    tz = ZoneInfo("Europe/Stockholm")
    assert _utc_offset_hours(date(2024, 1, 15), tz) == 1.0   # CET
    assert _utc_offset_hours(date(2024, 7, 15), tz) == 2.0   # CEST
