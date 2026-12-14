"""Normalizes the usage payload of the SDK's ``RateLimitEvent`` into ``QuotaInfo`` (D-032, D-034).

The SDK reports ``rate_limit_info.raw.unifiedWindows.{five_hour,seven_day}`` with
``utilization`` as a fraction (0 to 1) and ``resetsAt`` in epoch seconds. A window that
carries ``used_percentage`` (0 to 100) is accepted too. Anything missing or out of range
becomes ``None``. ``quota_from_raw`` never raises.
"""

import math
from collections.abc import Mapping
from typing import Any

from jarvis.brain.base import QuotaInfo

_WINDOWS_KEY = "unifiedWindows"
_FIVE_HOUR = "five_hour"
_SEVEN_DAY = "seven_day"


def quota_from_raw(raw: object) -> QuotaInfo:
    """Build the quota from ``rate_limit_info.raw``. Unknown or malformed parts are None."""
    windows = _mapping(raw).get(_WINDOWS_KEY)
    windows_map = _mapping(windows)
    five_hour = _mapping(windows_map.get(_FIVE_HOUR))
    seven_day = _mapping(windows_map.get(_SEVEN_DAY))
    return QuotaInfo(
        five_hour_pct=_percent(five_hour),
        seven_day_pct=_percent(seven_day),
        five_hour_resets_at=_epoch(five_hour),
        seven_day_resets_at=_epoch(seven_day),
    )


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _number(value: object) -> float | None:
    """A real number that is finite. Booleans are not numbers here."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _percent(window: Mapping[str, Any]) -> float | None:
    utilization = _number(window.get("utilization"))
    if utilization is not None:
        if not 0.0 <= utilization <= 1.0:
            return None
        return round(utilization * 100.0, 1)
    used = _number(window.get("used_percentage"))
    if used is not None and 0.0 <= used <= 100.0:
        return round(used, 1)
    return None


def _epoch(window: Mapping[str, Any]) -> int | None:
    value = _number(window.get("resetsAt"))
    return None if value is None else int(value)
