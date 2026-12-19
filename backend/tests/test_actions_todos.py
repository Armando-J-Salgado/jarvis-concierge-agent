"""Actions of the TO-DO queue (plan § 6): queued local tools are not recorded in chat, and a
synced change is recorded once, with its inverse (``ActionsRegistry.record_done``)."""

import json
from pathlib import Path

from support_actions import FakeClock, make_registry, open_store

from jarvis.store.repositories import ActionsRepository
from jarvis.tools.model import Context, FilterContext, ToolCall
from jarvis.tools.names import (
    NOTION_PREFIX,
    PROJECT_CREATE,
    PROJECT_FINISH,
    TODO_SET_STATUS,
    TODOS_REFRESH,
)

UPDATE = f"{NOTION_PREFIX}notion-update-page"
PAGE = "aaaaaaaabbbbccccddddeeeeeeeeeeee"
CHAT = FilterContext(context=Context.CHAT, profile="staging", exact_budget=None)


def test_chat_set_status_and_refresh_are_not_recorded(tmp_path: Path) -> None:
    conn = open_store(tmp_path / "jarvis.db")
    registry = make_registry(conn, FakeClock())
    set_status = ToolCall(TODO_SET_STATUS, {"todo_id": PAGE, "status": "finished"})

    registry.record_executed(set_status, {"ok": True}, CHAT)
    registry.record_executed(ToolCall(TODOS_REFRESH, {}), {"ok": True}, CHAT)

    assert ActionsRepository(conn).list_by_status("done") == []


def test_record_done_stores_one_done_action_with_its_inverse(tmp_path: Path) -> None:
    conn = open_store(tmp_path / "jarvis.db")
    registry = make_registry(conn, FakeClock())
    call = ToolCall(UPDATE, {"page_id": PAGE, "command": "update_properties", "properties": {}})
    inverse = ToolCall(UPDATE, {"page_id": PAGE, "command": "update_properties", "properties": {}})

    registry.record_done(call, inverse)

    records = ActionsRepository(conn).list_by_status("done")
    assert len(records) == 1
    assert records[0].capability == "todos_notion"
    assert records[0].inverse_json is not None
    assert json.loads(records[0].call_json)["name"] == UPDATE


def test_chat_project_create_and_finish_are_not_recorded(tmp_path: Path) -> None:
    """The project tools only schedule work; the job records what it writes (plan § 7)."""
    conn = open_store(tmp_path / "jarvis.db")
    registry = make_registry(conn, FakeClock())

    registry.record_executed(ToolCall(PROJECT_CREATE, {"name": "A"}), {"text": "ok"}, CHAT)
    registry.record_executed(ToolCall(PROJECT_FINISH, {"project_id": PAGE}), {"text": "ok"}, CHAT)

    assert ActionsRepository(conn).list_by_status("done") == []
