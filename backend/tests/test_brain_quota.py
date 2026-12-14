from typing import Any

import pytest

from jarvis.brain.base import QuotaInfo
from jarvis.brain.quota import quota_from_raw

RAW_FROM_SDK: dict[str, Any] = {
    "status": "allowed",
    "unifiedWindows": {
        "five_hour": {"utilization": 0.16, "resetsAt": 1797221400, "status": "allowed"},
        "seven_day": {"utilization": 0.04, "resetsAt": 1797642000, "status": "allowed"},
    },
}


def test_utilization_fraction_becomes_percent_with_one_decimal() -> None:
    quota = quota_from_raw(RAW_FROM_SDK)

    assert quota == QuotaInfo(
        five_hour_pct=16.0,
        seven_day_pct=4.0,
        five_hour_resets_at=1797221400,
        seven_day_resets_at=1797642000,
    )


def test_utilization_rounds_to_one_decimal() -> None:
    raw = {"unifiedWindows": {"five_hour": {"utilization": 0.2249, "resetsAt": 1}}}

    assert quota_from_raw(raw).five_hour_pct == 22.5


def test_used_percentage_is_accepted_as_is() -> None:
    raw = {"unifiedWindows": {"five_hour": {"used_percentage": 22, "resetsAt": 5}}}

    quota = quota_from_raw(raw)

    assert quota.five_hour_pct == 22.0
    assert quota.five_hour_resets_at == 5


@pytest.mark.parametrize("value", [1.5, -0.1, 101, float("nan")])
def test_out_of_range_values_are_unknown(value: float) -> None:
    raw = {"unifiedWindows": {"seven_day": {"utilization": value}}}

    assert quota_from_raw(raw).seven_day_pct is None


def test_missing_fields_become_none() -> None:
    quota = quota_from_raw({"unifiedWindows": {"five_hour": {"status": "allowed"}}})

    assert quota == QuotaInfo(
        five_hour_pct=None,
        seven_day_pct=None,
        five_hour_resets_at=None,
        seven_day_resets_at=None,
    )


def test_missing_windows_are_all_unknown() -> None:
    assert quota_from_raw({"status": "allowed"}) == QuotaInfo(None, None, None, None)


@pytest.mark.parametrize(
    "payload",
    [
        None,
        "texto",
        42,
        ["lista"],
        {"unifiedWindows": "no es mapa"},
        {"unifiedWindows": {"five_hour": "no es mapa"}},
        {"unifiedWindows": {"five_hour": {"utilization": "0.5", "resetsAt": "mañana"}}},
        {"unifiedWindows": {"five_hour": {"utilization": True, "resetsAt": True}}},
    ],
)
def test_garbage_payload_never_raises(payload: object) -> None:
    quota = quota_from_raw(payload)

    assert quota.five_hour_pct is None or 0.0 <= quota.five_hour_pct <= 100.0
    assert quota.seven_day_pct is None
    assert quota.five_hour_resets_at is None or isinstance(quota.five_hour_resets_at, int)
