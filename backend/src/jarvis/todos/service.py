"""TodosService: Refresh, the local queue, the sync and the panel (plan § 6, D-055, D-057).

Reads of Notion run as exact batches through the brain (``run_exact``). The routes and the local
tools put them in the command queue, so they never overlap an order (D-048). A click or a local
status change only touches the cache and the queue: no Notion call (plan § 6, D-056).

Changes that write more than one row run in an explicit transaction. Nothing here logs content:
only counts, reasons and internal ids (D-050).
"""

import json
import logging
import sqlite3
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import date, tzinfo
from typing import Any

from jarvis.actions.registry import ActionsRegistry
from jarvis.brain.base import ExactResult
from jarvis.config.schemas import NotionSources
from jarvis.events.schema import Clock, Event, PanelEvent, PanelPayload
from jarvis.store.repositories import (
    CacheRepository,
    MetaRepository,
    ObservedResourcesRepository,
    QueueItem,
    QueueRepository,
)
from jarvis.todos import views
from jarvis.todos.calls import fetch_call, projects_query, todos_query
from jarvis.todos.model import (
    Original,
    Project,
    QueuedChange,
    Todo,
    TodoStatus,
    as_status,
    change_from_json,
    change_to_json,
    project_from_json,
    project_to_json,
    todo_from_json,
    todo_to_json,
)
from jarvis.todos.parse import parse_projects, parse_todos
from jarvis.todos.sync import (
    PENDING_KIND,
    SYNC_BATCH_SIZE,
    ExactRunner,
    SyncDeps,
    SyncOutcome,
    expected_after,
    status_names,
    sync_pending,
)
from jarvis.tools.catalog import CATALOG
from jarvis.tools.model import Kind, ToolCall
from jarvis.tools.provenance import ObservedResourceStore
from jarvis.tools.responses import NotionRow, notion_query_rows
from jarvis.tools.targets import TargetError, normalize_notion_id

TODOS_LOGGER = "jarvis.todos"
TODOS_KEY = "todos"
PROJECTS_KEY = "projects"
STALE_KEY = "todos_stale"
PANEL_NAME = "todos"
NOTION_OBSERVER = "notion"
MAX_PAGES = 50
SHUTDOWN_SYNC_TIMEOUT = 10.0
WRITES_BLOCKED_CODE = "todos_writes_blocked"
WRITES_BLOCKED_REASON = "todos_notion is not released for production (D-028)"

ScheduleRefresh = Callable[[], None]
NOT_CONFIGURED = "not_configured"
Page = tuple[tuple[NotionRow, ...], bool, str | None]


class TodosError(Exception):
    """Base of the errors the routes and the local tools answer."""


class WritesBlockedError(TodosError):
    """The TO-DO writes are not released for this profile (D-028)."""


class UnknownTodoError(TodosError):
    """The TO-DO is not in the cache."""


class InvalidStatusError(TodosError):
    """The status is not one of pending, in_progress, finished."""


@dataclass(frozen=True)
class RefreshOutcome:
    ok: bool
    reason: str


@dataclass(frozen=True)
class _Snapshot:
    items: tuple[Todo, ...]
    discarded: int
    refreshed_at: str | None


class TodosService:
    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        sources: NotionSources,
        writes_allowed: bool,
        run_exact: ExactRunner,
        registry: ActionsRegistry,
        publish: Callable[[Event], object],
        clock: Clock,
        schedule: ScheduleRefresh,
        tz: tzinfo | None = None,
        batch_size: int = SYNC_BATCH_SIZE,
        observed: ObservedResourceStore | None = None,
    ) -> None:
        """``observed`` is the store of the profile's observed ids (staging by default, D-064)."""
        if batch_size < 1:
            raise ValueError("the sync batch size must be at least 1")
        self._conn = conn
        self._sources = sources
        self._writes_allowed = writes_allowed
        self._exact = run_exact
        self._registry = registry
        self._publish = publish
        self._clock = clock
        self._schedule = schedule
        self._tz = tz
        self._batch_size = batch_size
        self._cache = CacheRepository(conn)
        self._queue = QueueRepository(conn)
        self._meta = MetaRepository(conn)
        self._observed = observed if observed is not None else ObservedResourcesRepository(conn)
        self._logger = logging.getLogger(TODOS_LOGGER)

    @property
    def writes_allowed(self) -> bool:
        return self._writes_allowed

    # ---- reads ------------------------------------------------------------

    def cached_todos(self) -> list[Todo]:
        snapshot = self._load_snapshot()
        return list(snapshot.items) if snapshot is not None else []

    def cached_projects(self) -> list[Project]:
        """The open projects of the last Refresh. A damaged entry reads as none (plan § 7)."""
        entry = self._cache.get(PROJECTS_KEY)
        if entry is None:
            return []
        try:
            raw = json.loads(entry.value_json)["projects"]
            return [project_from_json(item) for item in raw]
        except (ValueError, KeyError, TypeError):
            self._logger.error(
                "projects cache is damaged", extra={"event": "todos", "reason": "cache"}
            )
            return []

    @property
    def sources_configured(self) -> bool:
        """False when the profile has no Notion sources or lacks one of the two bases (F-02)."""
        return self._sources.todos is not None and self._sources.projects is not None

    def panel_data(self) -> dict[str, Any]:
        snapshot = self._load_snapshot()
        items = snapshot.items if snapshot is not None else ()
        now = self._clock()
        day = views.local_day(now, self._tz)
        originals = self._open_originals()
        return {
            "today": [
                _panel_item(t, day, originals) for t in views.today(items, now, self._tz, originals)
            ],
            "tomorrow": [
                _panel_item(t, day, originals)
                for t in views.tomorrow(items, now, self._tz, originals)
            ],
            "updated_at": snapshot.refreshed_at if snapshot is not None else None,
            "pending_sync": len(self._queue.list_open(PENDING_KIND, include_syncing=True)),
            "stale": self._meta.get(STALE_KEY) == "1",
            "sources_configured": self.sources_configured,
        }

    def _open_originals(self) -> dict[str, TodoStatus]:
        """TO-DO id -> the status Notion has for it, for each change still waiting to reach it
        (pending or syncing). A waiting change's original is the newer one (D-062)."""
        originals: dict[str, TodoStatus] = {}
        for item in self._queue.list_open(PENDING_KIND, include_syncing=True):
            change = _change_or_none(item)
            if change is None:
                continue
            if change.todo_id not in originals or item.status != "syncing":
                originals[change.todo_id] = change.original.status
        return originals

    def summary_text(self) -> str:
        """A short text for the model (English, D-051). It answers from the cache only."""
        snapshot = self._load_snapshot()
        projects = _projects_block(self.cached_projects())
        ids = self._data_source_ids_line()
        if snapshot is None:
            return "\n".join(
                ["There are no TO-DOs in the cache yet. A refresh is needed.", projects, ids]
            )
        now = self._clock()
        day = views.local_day(now, self._tz)
        originals = self._open_originals()
        today = views.today(snapshot.items, now, self._tz, originals)
        tomorrow = views.tomorrow(snapshot.items, now, self._tz, originals)
        return "\n".join(
            [
                _summary_block("Today", today, day, originals),
                _summary_block("Tomorrow", tomorrow, day, originals),
                projects,
                ids,
            ]
        )

    def _data_source_ids_line(self) -> str:
        """Data source ids the skill needs to create TO-DOs and projects (plan § 7). Ids only."""
        todos = self._sources.todos
        projects = self._sources.projects
        parts = []
        if todos is not None:
            parts.append(f"TO-DOs data source {todos.data_source_id}")
        if projects is not None:
            parts.append(f"Projects data source {projects.data_source_id}")
        return "Notion ids: " + ", ".join(parts) + "." if parts else ""

    # ---- Refresh (plan § 6) -----------------------------------------------

    async def refresh(self) -> RefreshOutcome:
        """Reads TO-DOs and Projects from Notion and stores them. On any failure the cache stays
        as it was and the panel says it is stale."""
        outcome = await self._refresh()
        if outcome.ok:
            self._logger.info("todos refreshed", extra={"event": "todos", "reason": "ok"})
        elif outcome.reason == NOT_CONFIGURED:
            # Nothing was read, so the last good read is not a failed one: no stale flag (F-02).
            self._logger.info(
                "todos refresh skipped", extra={"event": "todos", "reason": outcome.reason}
            )
        else:
            self._set_stale(True)
            self._logger.warning(
                "todos refresh failed", extra={"event": "todos", "reason": outcome.reason}
            )
        self._emit_panel()
        return outcome

    async def _refresh(self) -> RefreshOutcome:
        todos_config = self._sources.todos
        projects_config = self._sources.projects
        if todos_config is None or projects_config is None:
            return RefreshOutcome(ok=False, reason=NOT_CONFIGURED)
        fetches = self._observation_fetches()
        todo_rows: list[NotionRow] = []
        project_rows: list[NotionRow] = []
        todo_cursor: str | None = None
        project_cursor: str | None = None
        todo_more = True
        project_more = True
        first = True
        for _page in range(MAX_PAGES):
            batch: list[tuple[str, ToolCall]] = []
            if first:
                batch.extend(("fetch", call) for call in fetches)
            if todo_more:
                batch.append(("todos", todos_query(todos_config, todo_cursor)))
            if project_more:
                batch.append(("projects", projects_query(projects_config, project_cursor)))
            results = await self._exact([call for _kind, call in batch])
            for (kind, _call), result in zip(batch, results, strict=True):
                if result.status != "executed":
                    reason = "failed" if result.status == "failed" else "not_executed"
                    return RefreshOutcome(ok=False, reason=reason)
                if kind == "fetch":
                    continue
                page = _read_page(result)
                if page is None:
                    return RefreshOutcome(ok=False, reason="unreadable")
                rows, more, cursor = page
                if kind == "todos":
                    todo_rows.extend(rows)
                    todo_more, todo_cursor = more, cursor
                else:
                    project_rows.extend(rows)
                    project_more, project_cursor = more, cursor
            first = False
            if not todo_more and not project_more:
                projects = parse_projects(project_rows, projects_config)
                names = {project.id: project.name for project in projects}
                parsed = parse_todos(todo_rows, todos_config, names)
                self._store_snapshot(parsed.items, parsed.discarded, projects)
                return RefreshOutcome(ok=True, reason="ok")
        return RefreshOutcome(ok=False, reason="too_many_pages")

    def _observation_fetches(self) -> list[ToolCall]:
        """Each base must be observed before its rows can be written, in both profiles (plan § 6,
        D-064): the fetch registers the base and its data sources in the store of the profile."""
        calls: list[ToolCall] = []
        for config in (self._sources.todos, self._sources.projects):
            if config is None:
                continue
            # The store keeps ids in their plain 32-digit form; a config may write them with dashes.
            database = _plain_id(config.database_id)
            data_source = _plain_id(config.data_source_id)
            observed = (
                database is not None
                and data_source is not None
                and self._observed.has(NOTION_OBSERVER, database)
                and self._observed.has(NOTION_OBSERVER, data_source)
            )
            if not observed:
                calls.append(fetch_call(config.database_id))
        return calls

    def _store_snapshot(
        self, items: Sequence[Todo], discarded: int, projects: Sequence[Project]
    ) -> None:
        """Replaces the cache with a fresh read and re-applies the queued changes on top of it."""
        refreshed_at = self._clock().isoformat()
        with self._transaction():
            fresh = {todo.id: todo for todo in items}
            overlay: dict[str, TodoStatus] = {}
            open_rows = self._queue.list_open(PENDING_KIND, include_syncing=True)
            in_flight = {
                change.todo_id
                for change in (_change_or_none(r) for r in open_rows if r.status == "syncing")
                if change is not None
            }
            for open_item in open_rows:
                change = _change_or_none(open_item)
                if change is None:
                    continue
                if open_item.status == "syncing" or change.todo_id in in_flight:
                    # A batch is in flight for this TO-DO: show its change, and leave the row (and
                    # its original) alone until the batch settles.
                    overlay[change.todo_id] = change.status
                    continue
                todo = fresh.get(change.todo_id)
                if todo is None:
                    continue
                if change.status == todo.status:
                    self._queue.delete(open_item.id)  # already true in Notion: cancelled
                    continue
                rebased = Original(todo.status, todo.start_actual, todo.end_actual)
                self._queue.update(
                    open_item.id,
                    open_item.status,
                    change_to_json(replace(change, original=rebased)),
                )
                overlay[change.todo_id] = change.status
            shown = tuple(
                replace(todo, status=overlay[todo.id]) if todo.id in overlay else todo
                for todo in items
            )
            self._save_snapshot(shown, discarded, refreshed_at)
            self._cache.put(
                PROJECTS_KEY,
                json.dumps(
                    {"projects": [project_to_json(project) for project in projects]},
                    ensure_ascii=False,
                ),
            )
            self._meta.set(STALE_KEY, "0")

    # ---- the local queue (plan § 6, D-056) --------------------------------

    def set_status(self, todo_id: str, status: object) -> Todo:
        """Queues a status change: the cache shows it at once and the sync sends it later."""
        if not self._writes_allowed:
            raise WritesBlockedError(WRITES_BLOCKED_REASON)
        state = as_status(status)
        if state is None:
            raise InvalidStatusError("status is not pending, in_progress or finished")
        snapshot = self._load_snapshot()
        if snapshot is None:
            raise UnknownTodoError(todo_id)
        current = next((t for t in snapshot.items if t.id == todo_id), None)
        if current is None:
            raise UnknownTodoError(todo_id)
        with self._transaction():
            rows = [
                item
                for item in self._queue.list_open(PENDING_KIND, include_syncing=True)
                if _change_targets(item.payload_json, todo_id)
            ]
            # A row in flight is never touched: a new change waits in its own row.
            waiting = [item for item in rows if item.status != "syncing"]
            flying = [item for item in rows if item.status == "syncing"]
            if waiting:
                original = change_from_json(waiting[0].payload_json).original
            elif flying:
                in_flight = change_from_json(flying[0].payload_json)
                original = expected_after(in_flight, views.local_day(self._clock(), self._tz))
            else:
                original = Original(current.status, current.start_actual, current.end_actual)
            if state == original.status:
                for item in waiting:
                    self._queue.delete(item.id)  # back to the original: the change is cancelled
            else:
                payload = change_to_json(QueuedChange(todo_id, state, original))
                if waiting:
                    self._queue.update(waiting[0].id, "pending", payload)
                else:
                    self._queue.enqueue(PENDING_KIND, payload)
            updated = replace(current, status=state)
            self._save_snapshot(
                tuple(updated if t.id == todo_id else t for t in snapshot.items),
                snapshot.discarded,
                snapshot.refreshed_at,
            )
        self._emit_panel()
        return updated

    # ---- sync (plan § 6, D-055) -------------------------------------------

    async def sync(self) -> SyncOutcome:
        """Sends the open changes to Notion in exact batches. Blocked when the writes are not
        released for this profile (D-028): then nothing is sent."""
        if not self._writes_allowed:
            return SyncOutcome(uploaded=0, failed=0, blocked=True)
        todos_config = self._sources.todos
        if todos_config is None:
            return SyncOutcome(uploaded=0, failed=0)
        deps = SyncDeps(
            queue=self._queue,
            transaction=self._transaction,
            registry=self._registry,
            run_exact=self._exact,
            names=status_names(todos_config.status_map),
            dates=todos_config.dates,
            today=lambda: views.local_day(self._clock(), self._tz),
            batch_size=self._batch_size,
            titles={todo.id: todo.name for todo in self.cached_todos()},
        )
        outcome = await sync_pending(deps)
        self._logger.info(
            "todos synced",
            extra={
                "event": "todos",
                "reason": f"uploaded={outcome.uploaded} failed={outcome.failed}",
            },
        )
        self._emit_panel()
        return outcome

    def has_open_changes(self) -> bool:
        return len(self._queue.list_open(PENDING_KIND, include_syncing=True)) > 0

    def recover_interrupted(self) -> int:
        """At start: rows left ``syncing`` by a process that died mid-batch go back to ``failed``
        and are sent again by the next sync (plan § 6). Returns how many."""
        recovered = self._queue.recover_syncing(PENDING_KIND)
        if recovered:
            self._logger.warning(
                "todos sync interrupted", extra={"event": "todos", "reason": str(recovered)}
            )
            self._emit_panel()
        return recovered

    # ---- Refresh after orders and from the local tools (D-057) ------------

    def schedule_refresh(self) -> None:
        """Asks for a Refresh after the order in progress (the command queue runs it later)."""
        self._schedule()

    def note_order_write(self, call: ToolCall) -> None:
        """After a write of a chat order: schedules a Refresh if it touched a cached TO-DO or
        project, or a base of ``fuentes-notion`` (D-057). Never raises."""
        try:
            if self._touches_known_source(call):
                self._schedule()
        except Exception as exc:
            self._logger.error(
                "could not schedule a todos refresh",
                extra={"event": "todos", "reason": type(exc).__name__},
            )

    def _touches_known_source(self, call: ToolCall) -> bool:
        spec = CATALOG.get(call.name)
        if spec is None or spec.kind is Kind.READ or spec.targets is None:
            return False
        try:
            targets = spec.targets(call.input)
        except TargetError:
            return False
        known = self._known_notion_ids()
        return any(target.kind == "notion" and target.id in known for target in targets)

    def _known_notion_ids(self) -> set[str]:
        known: set[str] = set()
        snapshot = self._load_snapshot()
        if snapshot is not None:
            known.update(todo.id for todo in snapshot.items)
        for config in (self._sources.todos, self._sources.projects):
            if config is not None:
                known.update(_normalized([config.database_id, config.data_source_id]))
        known.update(_normalized([project.id for project in self.cached_projects()]))
        return known

    # ---- storage and publishing -------------------------------------------

    def _load_snapshot(self) -> _Snapshot | None:
        entry = self._cache.get(TODOS_KEY)
        if entry is None:
            return None
        try:
            data = json.loads(entry.value_json)
            items = tuple(todo_from_json(raw) for raw in data["items"])
            discarded = int(data.get("discarded", 0))
            refreshed_at = data.get("refreshed_at")
        except (ValueError, KeyError, TypeError):
            self._logger.error(
                "todos cache is damaged", extra={"event": "todos", "reason": "cache"}
            )
            return None
        return _Snapshot(items=items, discarded=discarded, refreshed_at=refreshed_at)

    def _save_snapshot(
        self, items: tuple[Todo, ...], discarded: int, refreshed_at: str | None
    ) -> None:
        value = {
            "items": [todo_to_json(todo) for todo in items],
            "discarded": discarded,
            "refreshed_at": refreshed_at,
        }
        self._cache.put(TODOS_KEY, json.dumps(value, ensure_ascii=False))

    def _set_stale(self, stale: bool) -> None:
        self._meta.set(STALE_KEY, "1" if stale else "0")

    def _emit_panel(self) -> None:
        event = PanelEvent(
            command_id=None,
            ts=self._clock(),
            payload=PanelPayload(panel=PANEL_NAME, data=self.panel_data()),
        )
        try:
            self._publish(event)
        except Exception as exc:
            self._logger.error(
                "could not publish the todos panel",
                extra={"event": "todos", "reason": type(exc).__name__},
            )

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise
        self._conn.execute("COMMIT")


# ---- module helpers ---------------------------------------------------------


def _read_page(result: ExactResult) -> Page | None:
    """Rows, ``has_more`` and ``next_cursor`` of one query answer; None if it is unreadable."""
    rows = notion_query_rows(result.response)
    response = result.response
    if rows is None or not isinstance(response, Mapping):
        return None
    more = response.get("has_more")
    if not isinstance(more, bool):
        return None
    if not more:
        return rows, False, None
    cursor = response.get("next_cursor")
    if not isinstance(cursor, str) or not cursor:
        return None
    return rows, True, cursor


def _change_or_none(item: QueueItem) -> QueuedChange | None:
    try:
        return change_from_json(item.payload_json)
    except (ValueError, KeyError, TypeError):
        return None


def _change_targets(payload_json: str, todo_id: str) -> bool:
    try:
        return change_from_json(payload_json).todo_id == todo_id
    except (ValueError, KeyError, TypeError):
        return False


def _normalized(values: Sequence[str]) -> set[str]:
    result: set[str] = set()
    for value in values:
        try:
            result.add(normalize_notion_id(value))
        except TargetError:
            continue
    return result


def _panel_item(todo: Todo, day: date, originals: Mapping[str, TodoStatus]) -> dict[str, Any]:
    """One TO-DO for the panel and ``GET /todos``: its queue status, and ``pending_sync`` when a
    change of it still waits to reach Notion (D-062), with its ``original_status`` then."""
    item: dict[str, Any] = {
        "id": todo.id,
        "name": todo.name,
        "project": todo.project,
        "status": todo.status,
        "end_estimated": todo.end_estimated.isoformat() if todo.end_estimated else None,
        "overdue": views.is_overdue(views.effective(todo, originals), day),
        "url": todo.url,
        "pending_sync": todo.id in originals,
    }
    if todo.id in originals:
        # Only while a change waits: the status Notion has, to return the TO-DO (D-062).
        item["original_status"] = originals[todo.id]
    return item


def _summary_block(
    title: str, todos: Sequence[Todo], day: date, originals: Mapping[str, TodoStatus]
) -> str:
    if not todos:
        return f"{title}: nothing."
    lines = [f"{title} ({len(todos)}):"]
    for todo in todos:
        due = todo.end_estimated.isoformat() if todo.end_estimated else "no date"
        overdue = ", overdue" if views.is_overdue(views.effective(todo, originals), day) else ""
        project = todo.project or "no project"
        lines.append(f"- {todo.name} ({project}), {todo.status}, due {due}{overdue}")
    return "\n".join(lines)


def _projects_block(projects: Sequence[Project]) -> str:
    """Open projects with their id, so the model can name them to ``project_finish`` (plan § 7)."""
    if not projects:
        return "Open projects: none in the cache."
    lines = [f"Open projects ({len(projects)}):"]
    for project in projects:
        lines.append(f"- {project.name} (id {project.id}), {project.status or 'unknown status'}")
    return "\n".join(lines)


def _plain_id(value: str) -> str | None:
    """The 32-digit form of a Notion id; None when it is not one (then it counts as unobserved)."""
    try:
        return normalize_notion_id(value)
    except TargetError:
        return None
