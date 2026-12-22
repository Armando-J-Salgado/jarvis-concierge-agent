from jarvis.tools.inverses import (
    calendar_create_event_inverse,
    calendar_update_event_inverse,
    copy_inverse,
    notion_create_inverse,
    notion_delete_inverse,
    swap_label_lists_inverse,
)
from jarvis.tools.model import ToolCall
from jarvis.tools.names import (
    CALENDAR_DELETE_EVENT,
    CALENDAR_UPDATE_EVENT,
    GMAIL_UNLABEL_MESSAGE,
    GMAIL_UPDATE_MESSAGE_LABELS,
    NOTION_DELETE_PAGES,
    NOTION_RESTORE_PAGES,
)
from jarvis.tools.photos import EventPhoto

HEX = "0123456789abcdef0123456789abcdef"
DASHED = "01234567-89ab-cdef-0123-456789abcdef"


def test_label_message_inverse_is_unlabel_with_the_same_labels() -> None:
    inverse = copy_inverse(
        GMAIL_UNLABEL_MESSAGE, {"messageId": "messageId", "labelIds": "labelIds"}
    )

    result = inverse({"messageId": "m1", "labelIds": ["Label_1"]}, {})

    assert result == ToolCall(GMAIL_UNLABEL_MESSAGE, {"messageId": "m1", "labelIds": ["Label_1"]})


def test_copy_inverse_without_a_required_field_has_no_inverse() -> None:
    inverse = copy_inverse(
        GMAIL_UNLABEL_MESSAGE, {"messageId": "messageId", "labelIds": "labelIds"}
    )

    assert inverse({"messageId": "m1"}, {}) is None


def test_copy_inverse_can_rename_fields() -> None:
    inverse = copy_inverse(NOTION_RESTORE_PAGES, {"database_ids": "page_ids"})

    assert inverse({"database_ids": ["d1"]}, {}) == ToolCall(
        NOTION_RESTORE_PAGES, {"page_ids": ["d1"]}
    )


def test_update_message_labels_inverse_swaps_add_and_remove() -> None:
    result = swap_label_lists_inverse(
        {"messageId": "m1", "addLabelIds": ["A"], "removeLabelIds": ["B"]}, {}
    )

    assert result == ToolCall(
        GMAIL_UPDATE_MESSAGE_LABELS,
        {"messageId": "m1", "addLabelIds": ["B"], "removeLabelIds": ["A"]},
    )


def test_update_message_labels_inverse_with_only_add_removes_on_undo() -> None:
    result = swap_label_lists_inverse({"messageId": "m1", "addLabelIds": ["A"]}, {})

    assert result == ToolCall(
        GMAIL_UPDATE_MESSAGE_LABELS, {"messageId": "m1", "removeLabelIds": ["A"]}
    )


def test_update_message_labels_inverse_without_labels_has_no_inverse() -> None:
    assert swap_label_lists_inverse({"messageId": "m1"}, {}) is None


def test_create_event_inverse_deletes_the_created_event() -> None:
    result = calendar_create_event_inverse({"calendarId": "cal-1", "summary": "x"}, {"id": "evt_1"})

    assert result == ToolCall(CALENDAR_DELETE_EVENT, {"calendarId": "cal-1", "eventId": "evt_1"})


def test_create_event_inverse_defaults_to_primary_calendar() -> None:
    result = calendar_create_event_inverse({"summary": "x"}, {"id": "evt_1"})

    assert result == ToolCall(CALENDAR_DELETE_EVENT, {"calendarId": "primary", "eventId": "evt_1"})


def test_create_event_inverse_is_none_without_an_event_id() -> None:
    assert calendar_create_event_inverse({"summary": "x"}, {"status": "ok"}) is None
    assert calendar_create_event_inverse({"summary": "x"}, "not-json") is None


def test_notion_create_inverse_deletes_the_created_pages_with_confirmation() -> None:
    result = notion_create_inverse({"parent": {"page_id": HEX}}, {"pages": [{"id": DASHED}]})

    assert result == ToolCall(NOTION_DELETE_PAGES, {"page_ids": [HEX], "user_confirmed": True})


def test_notion_create_inverse_is_none_without_ids() -> None:
    assert notion_create_inverse({}, {"pages": []}) is None
    assert notion_create_inverse({}, {"other": 1}) is None


def test_update_message_labels_inverse_without_message_id_has_no_inverse() -> None:
    assert swap_label_lists_inverse({"addLabelIds": ["A"]}, {}) is None


def test_create_event_inverse_with_a_non_string_calendar_has_no_inverse() -> None:
    assert calendar_create_event_inverse({"calendarId": 7}, {"id": "evt_1"}) is None


CONFIRMED = {
    "results": [
        {"id": DASHED, "url": f"https://app.notion.com/p/{HEX}", "title": "Tarea"},
    ],
    "note": "Moved to Trash.",
}


def test_notion_delete_inverse_restores_the_pages_the_response_confirms() -> None:
    result = notion_delete_inverse({"page_ids": [HEX], "user_confirmed": True}, CONFIRMED)

    assert result == ToolCall(NOTION_RESTORE_PAGES, {"page_ids": [HEX]})


def test_notion_delete_inverse_is_none_when_the_response_is_not_confirmed() -> None:
    assert notion_delete_inverse({"page_ids": [HEX]}, {"ok": True}) is None
    assert notion_delete_inverse({"page_ids": [HEX]}, None) is None


def test_notion_delete_inverse_never_restores_a_page_the_call_did_not_ask_for() -> None:
    other = "f" * 32
    response = {
        "results": [{"id": other, "url": f"https://app.notion.com/p/{other}", "title": "x"}],
        "note": "n",
    }

    assert notion_delete_inverse({"page_ids": [HEX]}, response) is None


# ---- calendar update: the exact undo from the photo (D-068) -------------------

PHOTO = EventPhoto(
    fields={
        "summary": "Team sync",
        "startTime": "2026-12-23T10:00:00-06:00",
        "endTime": "2026-12-23T10:30:00-06:00",
        "allDay": False,
        "location": None,
        "description": "Agenda placeholder",
    }
)


def test_update_inverse_restores_only_the_touched_title() -> None:
    result = calendar_update_event_inverse(
        {"calendarId": "cal-1", "eventId": "evt_1", "summary": "Renamed"}, PHOTO
    )

    assert result == ToolCall(
        CALENDAR_UPDATE_EVENT, {"calendarId": "cal-1", "eventId": "evt_1", "summary": "Team sync"}
    )


def test_update_inverse_of_a_start_change_restores_start_and_end() -> None:
    result = calendar_update_event_inverse(
        {"eventId": "evt_1", "startTime": "2026-12-23T11:00:00-06:00"}, PHOTO
    )

    assert result == ToolCall(
        CALENDAR_UPDATE_EVENT,
        {
            "eventId": "evt_1",
            "startTime": "2026-12-23T10:00:00-06:00",
            "endTime": "2026-12-23T10:30:00-06:00",
            "allDay": False,
        },
    )


def test_update_inverse_without_a_calendar_id_omits_it() -> None:
    result = calendar_update_event_inverse({"eventId": "evt_1", "summary": "x"}, PHOTO)

    assert result is not None
    assert "calendarId" not in result.input


def test_update_inverse_restores_an_empty_location_as_empty_text() -> None:
    result = calendar_update_event_inverse({"eventId": "evt_1", "location": "Room 5"}, PHOTO)

    assert result is not None
    assert result.input["location"] == ""


def test_update_inverse_needs_the_previous_value_of_every_touched_field() -> None:
    cached = EventPhoto(fields={"summary": "Team sync", "startTime": "a", "endTime": "b"})

    assert calendar_update_event_inverse({"eventId": "e", "description": "x"}, cached) is None
    assert calendar_update_event_inverse({"eventId": "e", "summary": "x"}, cached) is not None


def test_update_inverse_without_a_photo_is_none() -> None:
    assert calendar_update_event_inverse({"eventId": "e", "summary": "x"}, None) is None


def test_update_inverse_of_a_series_is_none() -> None:
    series = EventPhoto(fields=PHOTO.fields, series=True)

    assert calendar_update_event_inverse({"eventId": "e", "summary": "x"}, series) is None


def test_create_inverse_uses_primary_when_the_create_targeted_the_primary_calendar() -> None:
    result = calendar_create_event_inverse(
        {"summary": "x"}, {"id": "evt_1", "organizer": {"email": "me@x.com", "self": True}}
    )

    assert result == ToolCall(CALENDAR_DELETE_EVENT, {"calendarId": "primary", "eventId": "evt_1"})


def test_update_inverse_of_an_all_day_move_restores_dates_and_the_flag() -> None:
    all_day = EventPhoto(
        fields={
            "summary": "Holiday",
            "startTime": "2026-12-24",
            "endTime": "2026-12-25",
            "allDay": True,
        }
    )

    result = calendar_update_event_inverse(
        {
            "eventId": "evt_1",
            "allDay": False,
            "startTime": "2026-12-24T09:00:00-06:00",
            "endTime": "2026-12-24T10:00:00-06:00",
        },
        all_day,
    )

    assert result == ToolCall(
        CALENDAR_UPDATE_EVENT,
        {"eventId": "evt_1", "startTime": "2026-12-24", "endTime": "2026-12-25", "allDay": True},
    )


def test_update_inverse_of_an_instance_targets_the_same_instance_never_the_series() -> None:
    instance = "evt_master_20261223T160000Z"
    photo = EventPhoto(fields=PHOTO.fields, series=False)

    result = calendar_update_event_inverse({"eventId": instance, "summary": "x"}, photo)

    assert result == ToolCall(CALENDAR_UPDATE_EVENT, {"eventId": instance, "summary": "Team sync"})
