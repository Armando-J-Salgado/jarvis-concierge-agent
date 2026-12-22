from typing import Any

import pytest

from jarvis.tools.guards import (
    attendee_guard,
    calendar_create_guard,
    calendar_proposal_guard,
    calendar_update_guard,
    combined,
    delete_event_guard,
    exact_only_guard,
    notion_create_pages_guard,
    notion_update_data_source_guard,
    notion_update_page_guard,
    system_label_guard,
)
from jarvis.tools.model import Context, Decision, FilterContext

CHAT = FilterContext(Context.CHAT, "staging", None)
EXACT = FilterContext(Context.EXACT, "staging", None)
PRODUCTION_CHAT = FilterContext(Context.CHAT, "production", None)
HEX = "0123456789abcdef0123456789abcdef"


def _owned_only_own(calendar: str | None, event_id: str) -> bool:
    return event_id == "evt-own"


def _never_owned(calendar: str | None, event_id: str) -> bool:
    return False


def _is_denied(decision: Decision | None) -> bool:
    return decision is not None and decision.allow is False and decision.rule == "guard"


# ---- system labels in Gmail (SPAM, TRASH, DRAFT, SENT) -----------------------


@pytest.mark.parametrize("label", ["SPAM", "TRASH", "DRAFT", "SENT", "spam", " trash "])
def test_system_label_guard_rejects_protected_labels(label: str) -> None:
    guard = system_label_guard("labelIds")

    assert _is_denied(guard({"labelIds": ["Label_1", label]}, CHAT, _never_owned))


def test_system_label_guard_allows_user_labels() -> None:
    guard = system_label_guard("labelIds")

    assert guard({"labelIds": ["Label_1", "STARRED"]}, CHAT, _never_owned) is None


def test_system_label_guard_checks_every_listed_field() -> None:
    guard = system_label_guard("addLabelIds", "removeLabelIds")

    assert _is_denied(
        guard({"addLabelIds": ["Label_1"], "removeLabelIds": ["TRASH"]}, CHAT, _never_owned)
    )
    assert guard({"addLabelIds": ["Label_1"]}, CHAT, _never_owned) is None


def test_system_label_guard_rejects_a_malformed_label_list() -> None:
    guard = system_label_guard("labelIds")

    assert _is_denied(guard({"labelIds": "TRASH"}, CHAT, _never_owned))
    assert _is_denied(guard({"labelIds": ["Label_1", 3]}, CHAT, _never_owned))


# ---- attendees (inviting other people needs an exact call) -------------------


@pytest.mark.parametrize("field", ["attendees", "attendeeEmails"])
def test_attendee_guard_rejects_non_empty_attendees_in_chat(field: str) -> None:
    guard = attendee_guard("attendees", "attendeeEmails")

    assert _is_denied(guard({field: ["a@example.com"]}, CHAT, _never_owned))


@pytest.mark.parametrize("value", [[], None])
def test_attendee_guard_allows_absent_or_empty_attendees(value: Any) -> None:
    guard = attendee_guard("attendees", "attendeeEmails")

    assert guard({"attendees": value}, CHAT, _never_owned) is None
    assert guard({}, CHAT, _never_owned) is None


def test_attendee_guard_rejects_a_non_list_attendee_value() -> None:
    guard = attendee_guard("attendeeEmails")

    assert _is_denied(guard({"attendeeEmails": "a@example.com"}, CHAT, _never_owned))


def test_attendee_guard_is_not_applied_in_exact_context() -> None:
    guard = attendee_guard("attendees")

    assert guard({"attendees": ["a@example.com"]}, EXACT, _never_owned) is None


# ---- Notion create pages -----------------------------------------------------


def test_create_pages_guard_rejects_memory_parent() -> None:
    result = notion_create_pages_guard({"parent": "memory", "pages": []}, CHAT, _never_owned)

    assert _is_denied(result)


def test_create_pages_guard_rejects_skill_pages() -> None:
    result = notion_create_pages_guard(
        {"pages": [{"content": "x", "is_skill": True}]}, CHAT, _never_owned
    )

    assert _is_denied(result)


def test_create_pages_guard_allows_regular_pages() -> None:
    result = notion_create_pages_guard(
        {"parent": {"page_id": HEX}, "pages": [{"content": "x", "is_skill": False}]},
        CHAT,
        _never_owned,
    )

    assert result is None


def test_create_pages_guard_rejects_a_malformed_pages_value() -> None:
    assert _is_denied(notion_create_pages_guard({"pages": "x"}, CHAT, _never_owned))


# ---- Notion update page ------------------------------------------------------


@pytest.mark.parametrize(
    "input_",
    [
        {"page_id": HEX, "is_skill": False},
        {"page_id": HEX, "command": "update_verification"},
    ],
)
def test_update_page_guard_rejects_skill_fields_and_verification_even_in_exact(
    input_: dict[str, Any],
) -> None:
    assert _is_denied(notion_update_page_guard(input_, EXACT, _never_owned))


def test_update_page_guard_rejects_content_deletion_outside_exact() -> None:
    input_ = {"page_id": HEX, "allow_deleting_content": True}

    assert _is_denied(notion_update_page_guard(input_, CHAT, _never_owned))
    assert notion_update_page_guard(input_, EXACT, _never_owned) is None


def test_update_page_guard_allows_a_plain_update() -> None:
    result = notion_update_page_guard(
        {"page_id": HEX, "allow_deleting_content": False, "command": "replace_content"},
        CHAT,
        _never_owned,
    )

    assert result is None


# ---- Notion update data source -----------------------------------------------


def test_update_data_source_guard_rejects_trashed_sources_even_in_exact() -> None:
    assert _is_denied(
        notion_update_data_source_guard(
            {"data_source_id": HEX, "in_trash": True}, EXACT, _never_owned
        )
    )


@pytest.mark.parametrize(
    "statement", ["DROP COLUMN old", "drop   column old", "ADD COLUMN x; Drop Column y"]
)
def test_update_data_source_guard_drop_column_needs_exact(statement: str) -> None:
    input_ = {"data_source_id": HEX, "statements": statement}

    assert _is_denied(notion_update_data_source_guard(input_, CHAT, _never_owned))
    assert notion_update_data_source_guard(input_, EXACT, _never_owned) is None


def test_update_data_source_guard_allows_other_statements() -> None:
    result = notion_update_data_source_guard(
        {"data_source_id": HEX, "statements": "ADD COLUMN x TEXT", "in_trash": False},
        CHAT,
        _never_owned,
    )

    assert result is None


# ---- Notion deletions (exact only) -------------------------------------------


def test_exact_only_guard_rejects_outside_exact_and_passes_inside() -> None:
    guard = exact_only_guard("deleting Notion pages needs an authorized call")

    assert _is_denied(guard({"page_ids": [HEX]}, CHAT, _never_owned))
    assert guard({"page_ids": [HEX]}, EXACT, _never_owned) is None


# ---- delete_event (only events Jarvis created) -------------------------------


def test_delete_event_guard_allows_an_event_jarvis_created() -> None:
    assert delete_event_guard({"eventId": "evt-own"}, CHAT, _owned_only_own) is None


def test_delete_event_guard_rejects_someone_elses_event() -> None:
    assert _is_denied(delete_event_guard({"eventId": "evt-other"}, CHAT, _owned_only_own))


@pytest.mark.parametrize("input_", [{}, {"eventId": None}, {"eventId": 5}])
def test_delete_event_guard_rejects_missing_or_non_string_event_id(input_: dict[str, Any]) -> None:
    assert _is_denied(delete_event_guard(input_, CHAT, _owned_only_own))


# ---- combination -------------------------------------------------------------


def test_combined_returns_the_first_rejection() -> None:
    guard = combined(
        system_label_guard("labelIds"),
        attendee_guard("attendees"),
    )

    result = guard({"labelIds": ["TRASH"], "attendees": ["a@example.com"]}, CHAT, _never_owned)

    assert _is_denied(result)
    assert result is not None
    assert "label" in result.reason


def test_combined_passes_when_every_guard_passes() -> None:
    guard = combined(system_label_guard("labelIds"), attendee_guard("attendees"))

    assert guard({"labelIds": ["Label_1"]}, PRODUCTION_CHAT, _never_owned) is None


def test_update_data_source_guard_rejects_malformed_statements() -> None:
    result = notion_update_data_source_guard(
        {"data_source_id": HEX, "statements": 5}, CHAT, _never_owned
    )

    assert _is_denied(result)


def test_delete_event_guard_asks_ownership_for_the_calendar_and_the_event() -> None:
    asked: list[tuple[str | None, str]] = []

    def owned(calendar: str | None, event_id: str) -> bool:
        asked.append((calendar, event_id))
        return True

    assert delete_event_guard({"calendarId": "cal-1", "eventId": "evt"}, CHAT, owned) is None
    assert delete_event_guard({"eventId": "evt"}, CHAT, owned) is None
    assert asked == [("cal-1", "evt"), (None, "evt")]


def test_delete_event_guard_rejects_a_malformed_calendar_id() -> None:
    assert _is_denied(delete_event_guard({"calendarId": 3, "eventId": "evt"}, CHAT, _never_owned))


# ---- calendar update: allow-list of fields (D-068) ----------------------------

UPDATE_INPUT: dict[str, Any] = {"calendarId": "cal-1", "eventId": "evt-own"}


@pytest.mark.parametrize(
    "changes",
    [
        {"summary": "Renamed"},
        {"startTime": "2026-12-23T11:00:00-06:00"},
        {"endTime": "2026-12-23T11:30:00-06:00"},
        {"allDay": True, "startTime": "2026-12-24", "endTime": "2026-12-25"},
        {"location": "Room 5"},
        {"location": None},
        {"description": "New agenda"},
        {"summary": "Renamed", "timeZone": "America/El_Salvador"},
        {"summary": "Renamed", "notificationLevel": "NONE"},
    ],
)
def test_calendar_update_guard_allows_the_editable_fields(changes: dict[str, Any]) -> None:
    assert calendar_update_guard({**UPDATE_INPUT, **changes}, CHAT, _never_owned) is None


@pytest.mark.parametrize(
    "field",
    [
        "addGoogleMeetUrl",
        "googleMeetUrl",
        "addedAttendees",
        "addedAttendeeEmails",
        "removedAttendeeEmails",
        "attachments",
        "reminders",
        "recurrence",
        "colorId",
    ],
)
def test_calendar_update_guard_rejects_fields_outside_the_allow_list(field: str) -> None:
    decision = calendar_update_guard({**UPDATE_INPUT, field: "x"}, CHAT, _never_owned)

    assert _is_denied(decision)
    assert decision is not None and "not" in decision.reason


def test_calendar_update_guard_rejects_outside_the_allow_list_in_exact_too() -> None:
    decision = calendar_update_guard(
        {**UPDATE_INPUT, "addedAttendees": ["a@example.com"]}, EXACT, _never_owned
    )

    assert _is_denied(decision)


def test_calendar_update_guard_rejects_a_missing_event_id() -> None:
    assert _is_denied(calendar_update_guard({"summary": "x"}, CHAT, _never_owned))


def test_calendar_update_guard_rejects_a_call_with_nothing_to_change() -> None:
    assert _is_denied(calendar_update_guard(UPDATE_INPUT, CHAT, _never_owned))
    assert _is_denied(
        calendar_update_guard(
            {**UPDATE_INPUT, "timeZone": "America/El_Salvador"}, CHAT, _never_owned
        )
    )


def test_calendar_update_guard_rejects_malformed_values() -> None:
    assert _is_denied(calendar_update_guard({**UPDATE_INPUT, "summary": 7}, CHAT, _never_owned))
    assert _is_denied(calendar_update_guard({**UPDATE_INPUT, "allDay": "yes"}, CHAT, _never_owned))
    assert _is_denied(
        calendar_update_guard({**UPDATE_INPUT, "startTime": None}, CHAT, _never_owned)
    )
    assert _is_denied(
        calendar_update_guard(
            {"eventId": "evt", "calendarId": 9, "summary": "x"}, CHAT, _never_owned
        )
    )


# ---- calendar creation and proposals (D-052, D-055, plan § 1.3) ---------------

CREATE_INPUT: dict[str, Any] = {
    "summary": "Team sync",
    "startTime": "2026-12-23T10:00:00-06:00",
    "endTime": "2026-12-23T10:30:00-06:00",
}
PROPOSAL_INPUT: dict[str, Any] = {**CREATE_INPUT, "attendees": [{"email": "ana@example.com"}]}


def test_create_guard_allows_the_fields_the_skill_uses() -> None:
    value = {
        **CREATE_INPUT,
        "allDay": False,
        "timeZone": "America/El_Salvador",
        "location": None,
        "description": "",
        "addGoogleMeetUrl": True,
        "calendarId": "sandbox-cal",
        "notificationLevel": "NONE",
    }

    assert calendar_create_guard(value, CHAT, _never_owned) is None


@pytest.mark.parametrize("field", ["attendeeEmails", "recurrence", "reminders", "visibility"])
def test_create_guard_rejects_fields_outside_the_allow_list(field: str) -> None:
    assert _is_denied(calendar_create_guard({**CREATE_INPUT, field: "x"}, CHAT, _never_owned))


def test_create_guard_rejects_guests_in_chat_but_not_in_exact() -> None:
    assert _is_denied(calendar_create_guard(PROPOSAL_INPUT, CHAT, _never_owned))
    assert calendar_create_guard(PROPOSAL_INPUT, EXACT, _never_owned) is None


def test_proposal_guard_allows_a_full_proposal_in_chat() -> None:
    value = {**PROPOSAL_INPUT, "addGoogleMeetUrl": True, "calendarId": "sandbox-cal"}

    assert calendar_proposal_guard(value, CHAT, _never_owned) is None


def test_proposal_guard_accepts_guests_given_as_text() -> None:
    value = {**CREATE_INPUT, "attendees": ["ana@example.com", "luis@example.com"]}

    assert calendar_proposal_guard(value, CHAT, _never_owned) is None


def test_proposal_guard_rejects_notification_level_so_the_connector_default_applies() -> None:
    value = {**PROPOSAL_INPUT, "notificationLevel": "NONE"}

    assert _is_denied(calendar_proposal_guard(value, CHAT, _never_owned))


@pytest.mark.parametrize("attendees", [None, [], "ana@example.com", [7], ["ana.example.com"]])
def test_proposal_guard_needs_at_least_one_well_formed_guest(attendees: Any) -> None:
    value = {**CREATE_INPUT, "attendees": attendees}

    assert _is_denied(calendar_proposal_guard(value, CHAT, _never_owned))


@pytest.mark.parametrize("summary", [None, "", "   ", 5])
def test_proposal_guard_needs_a_title(summary: Any) -> None:
    value = {**PROPOSAL_INPUT, "summary": summary}

    assert _is_denied(calendar_proposal_guard(value, CHAT, _never_owned))


def test_proposal_guard_rejects_an_end_that_is_not_after_the_start() -> None:
    value = {**PROPOSAL_INPUT, "endTime": "2026-12-23T09:00:00-06:00"}

    assert _is_denied(calendar_proposal_guard(value, CHAT, _never_owned))


def test_proposal_guard_rejects_a_timed_event_with_a_date_only_start() -> None:
    value = {**PROPOSAL_INPUT, "startTime": "2026-12-23", "endTime": "2026-12-24"}

    assert _is_denied(calendar_proposal_guard(value, CHAT, _never_owned))


def test_proposal_guard_allows_an_all_day_proposal_with_dates_only() -> None:
    value = {
        **PROPOSAL_INPUT,
        "allDay": True,
        "startTime": "2026-12-24",
        "endTime": "2026-12-25",
    }

    assert calendar_proposal_guard(value, CHAT, _never_owned) is None


def test_proposal_guard_rejects_an_all_day_proposal_with_times() -> None:
    value = {**PROPOSAL_INPUT, "allDay": True}

    assert _is_denied(calendar_proposal_guard(value, CHAT, _never_owned))


def test_proposal_guard_rejects_a_naive_start_mixed_with_an_offset_end() -> None:
    value = {**PROPOSAL_INPUT, "startTime": "2026-12-23T10:00:00"}

    assert _is_denied(calendar_proposal_guard(value, CHAT, _never_owned))


@pytest.mark.parametrize("field", ["attendeeEmails", "recurrence", "addedAttendees", "eventId"])
def test_proposal_guard_rejects_fields_outside_the_proposal_list(field: str) -> None:
    assert _is_denied(calendar_proposal_guard({**PROPOSAL_INPUT, field: "x"}, CHAT, _never_owned))
