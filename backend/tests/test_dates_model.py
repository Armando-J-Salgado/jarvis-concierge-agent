"""Zones of Dates (D-073): real IANA zones from ``tzdata``, with El Salvador as the fallback."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from jarvis.dates.model import DEFAULT_ZONE_NAME, Window, window_for, zone_for


def test_default_zone_is_el_salvador() -> None:
    assert DEFAULT_ZONE_NAME == "America/El_Salvador"


def test_known_zone_is_a_real_zoneinfo() -> None:
    name, zone = zone_for("Europe/Madrid")

    assert name == "Europe/Madrid"
    assert isinstance(zone, ZoneInfo)


def test_unknown_zone_falls_back_to_el_salvador_zoneinfo() -> None:
    name, zone = zone_for("Mars/Olympus_Mons")

    assert name == "America/El_Salvador"
    assert isinstance(zone, ZoneInfo)
    offset = datetime(2026, 7, 1, 12, tzinfo=zone).utcoffset()
    assert offset is not None
    assert offset.total_seconds() == -6 * 3600


def test_missing_zone_falls_back_to_el_salvador() -> None:
    name, zone = zone_for(None)

    assert name == "America/El_Salvador"
    assert isinstance(zone, ZoneInfo)


def test_window_follows_daylight_saving_in_a_real_zone() -> None:
    # Madrid moves to UTC+2 on 2026-03-29; a window that spans that day is 7 x 24 h minus 1 h.
    zone = ZoneInfo("Europe/Madrid")
    now = datetime(2026, 3, 26, 9, 0, tzinfo=zone)

    window: Window = window_for(now, zone)

    assert window.start == datetime(2026, 3, 26, 0, 0, tzinfo=zone)
    assert window.end == datetime(2026, 4, 2, 0, 0, tzinfo=zone)
    elapsed = window.end.astimezone(UTC) - window.start.astimezone(UTC)
    assert elapsed.total_seconds() == 7 * 24 * 3600 - 3600
