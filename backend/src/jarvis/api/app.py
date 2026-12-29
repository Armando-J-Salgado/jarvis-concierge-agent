"""``create_app``: wires the store, the config, the filter, the registry, the brain, the service,
the bus and the command queue in the lifespan (see ``actions/README.md``, "Piezas y cableado").

Every start creates and writes a new token and opens the store. Shutdown cancels the worker,
closes the brain and the store. ``brain_factory`` replaces the brain chosen by ``settings.brain``
(tests use it to script failures); it receives the filter, the provenance and the registry's
``record_executed``.
"""

import asyncio
import sqlite3
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager, contextmanager, suppress
from typing import Any, cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from jarvis import __version__
from jarvis.actions.changes import ActionChange
from jarvis.actions.describe import describe_calendar_update, describe_notion_write
from jarvis.actions.registry import ActionsRegistry
from jarvis.actions.service import ActionsService
from jarvis.api.command_queue import CommandQueue, action_event, current_command_id, quota_event
from jarvis.api.listen_ws import router as listen_router
from jarvis.api.routes import protected, public
from jarvis.api.security import (
    AUTH_HEADER,
    LOCAL_HOSTS,
    OriginGuard,
    allowed_origins,
    generate_token,
    token_path,
    write_token_file,
)
from jarvis.api.state import Services
from jarvis.api.static import dashboard_router, mount_assets
from jarvis.api.tickets import TicketStore
from jarvis.api.voice_routes import voice_router
from jarvis.api.ws import router as ws_router
from jarvis.brain.base import Brain, BrainRequest, Error, ExactBatchBrain, ExactResult, QuotaInfo
from jarvis.brain.fake import FakeBrain
from jarvis.brain.hooks import OnExecuted
from jarvis.brain.local_tools import LocalHandlers
from jarvis.brain.sdk import SdkBrain
from jarvis.config.loader import (
    MAIL_RULES_FILE,
    ProfileConfig,
    load_mail_rules,
    load_profile_config,
)
from jarvis.dates.photos import EventPhotos
from jarvis.dates.proposals import event_handlers
from jarvis.dates.service import DatesService
from jarvis.events.bus import EventBus
from jarvis.events.schema import (
    Clock,
    QuotaEvent,
    StatusEvent,
    StatusPayload,
    Step,
    TextEvent,
    TextPayload,
    utc_now,
)
from jarvis.mail.answers import QuestionAnswers
from jarvis.mail.classify import BatchClassifier
from jarvis.mail.cleanup import CleanupService
from jarvis.mail.cleanup_store import CleanupStore
from jarvis.mail.handlers import mail_handlers
from jarvis.mail.passes import MailPasses
from jarvis.mail.rule_proposals import RuleProposals, mail_rule_handlers
from jarvis.mail.seen import SeenStore
from jarvis.mail.service import MailTriageService
from jarvis.news.handlers import news_handlers
from jarvis.news.service import NewsService
from jarvis.settings import Settings
from jarvis.store.db import connect
from jarvis.store.migrations import migrate
from jarvis.store.repositories import (
    ActionRecord,
    ActionsRepository,
    ObservedResourcesRepository,
    ProductionObservedResourcesRepository,
)
from jarvis.summary.compose import brain_writer
from jarvis.summary.handlers import summary_handlers
from jarvis.summary.service import SummaryService
from jarvis.todos.handlers import project_handlers, todo_handlers
from jarvis.todos.projects import ProjectsService
from jarvis.todos.service import SHUTDOWN_SYNC_TIMEOUT, TodosService
from jarvis.tools.catalog import CATALOG
from jarvis.tools.filter import ToolFilter
from jarvis.tools.model import Capability, Context, FilterContext, ToolCall
from jarvis.tools.provenance import Provenance
from jarvis.voice.factory import make_loader, make_wake_loader
from jarvis.voice.service import EngineLoader, VoiceService
from jarvis.voice.wake_service import WakeLoader, WakeService

DB_FILE_NAME = "jarvis.db"
INVALID_REQUEST = "the request is not valid"
CORS_METHODS = ["GET", "POST"]
CORS_HEADERS = [AUTH_HEADER, "Content-Type"]

BrainFactory = Callable[[ToolFilter, Provenance, OnExecuted], Brain]
LifespanFactory = Callable[[FastAPI], AbstractAsyncContextManager[None]]


def create_app(
    settings: Settings,
    *,
    brain_factory: BrainFactory | None = None,
    clock: Clock | None = None,
    voice_loader: EngineLoader | None = None,
    wake_loader: WakeLoader | None = None,
) -> FastAPI:
    now: Clock = clock if clock is not None else utc_now
    app = FastAPI(
        title="Jarvis",
        version=__version__,
        lifespan=_lifespan(settings, brain_factory, now, voice_loader, wake_loader),
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    origins = list(allowed_origins(settings.port))
    # Middleware added last runs first: Host, then Origin, then CORS, then the routes.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=CORS_METHODS,
        allow_headers=CORS_HEADERS,
    )
    app.add_middleware(OriginGuard, allowed=frozenset(origins))
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(LOCAL_HOSTS))
    app.include_router(public)
    app.include_router(protected)
    app.include_router(voice_router)
    app.include_router(listen_router)
    app.include_router(ws_router)
    app.include_router(dashboard_router(settings))
    mount_assets(app, settings)

    @app.exception_handler(RequestValidationError)
    async def _invalid_request(_request: Request, _exc: RequestValidationError) -> JSONResponse:
        # The default body echoes the rejected input; a fixed message does not (D-050).
        return JSONResponse({"detail": INVALID_REQUEST}, status_code=422)

    return app


def _lifespan(
    settings: Settings,
    brain_factory: BrainFactory | None,
    now: Clock,
    voice_loader: EngineLoader | None,
    wake_loader: WakeLoader | None,
) -> LifespanFactory:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        profile = load_profile_config(settings.config_dir / settings.env, settings.env)
        conn = connect(settings.data_dir / DB_FILE_NAME)
        try:
            migrate(conn)
            token = generate_token()
            write_token_file(token_path(settings.data_dir), token)
            services, brain = _build(
                settings,
                conn,
                profile,
                brain_factory,
                now,
                token,
                voice_loader,
                wake_loader,
            )
            app.state.services = services
            worker = asyncio.create_task(services.queue.run())
            voice_load = services.voice.start()
            wake_load = services.wake.start()
            try:
                services.todos.recover_interrupted()  # rows a dead process left syncing
                services.cleanup.recover_interrupted()  # cleanup runs a dead process left working
                services.summary.recover_interrupted()  # a summary left running is failed (D-097)
                if services.todos.writes_allowed and services.todos.has_open_changes():
                    services.queue.enqueue_job(services.todos.sync)  # pending from last time
                yield
            finally:
                worker.cancel()
                with suppress(asyncio.CancelledError):
                    await worker
                await _sync_on_close(services.todos)
                voice_load.cancel()
                wake_load.cancel()
                with suppress(asyncio.CancelledError):
                    await voice_load
                with suppress(asyncio.CancelledError):
                    await wake_load
                await brain.aclose()
        finally:
            conn.close()

    return lifespan


async def _sync_on_close(todos: TodosService) -> None:
    """Sends what is still queued, within a short timeout; the rest stays queued (plan § 6)."""
    if not todos.writes_allowed or not todos.has_open_changes():
        return
    with suppress(Exception):
        await asyncio.wait_for(todos.sync(), timeout=SHUTDOWN_SYNC_TIMEOUT)


def _build(
    settings: Settings,
    conn: sqlite3.Connection,
    profile: ProfileConfig,
    brain_factory: BrainFactory | None,
    now: Clock,
    token: str,
    voice_loader: EngineLoader | None = None,
    wake_loader: WakeLoader | None = None,
) -> tuple[Services, Brain]:
    bus = EventBus()
    repo = ActionsRepository(conn)
    # The open mail pass of the triage (D-079): it records what the Gmail reads of a pass observed.
    mail_passes = MailPasses()

    def publish_change(change: ActionChange) -> None:
        bus.publish(action_event(change, command_id=current_command_id(), ts=now()))

    def publish_quota(info: QuotaInfo) -> None:
        # An exact batch (a Refresh, a triage, a cleanup run) reports its quota like a chat order
        # does, so the bar and the cleanup's 90 % pause see it during a long run (D-010).
        bus.publish(quota_event(info, command_id=current_command_id(), ts=now()))

    registry = ActionsRegistry(
        repo,
        clock=now,
        publish=publish_change,
        describe_write=lambda call: (
            describe_notion_write(call, profile.notion_sources)
            or describe_calendar_update(call, title_before(call))
        ),
        # The id of the user's calendar, once Dates has read it (D-072). Read at call time.
        principal=lambda: dates.principal_id(),
        # The photo an edit had before it (D-068), read at call time: the photos service is below.
        previous_photo=lambda calendar, event_id: photos.lookup(calendar, event_id),
        # The labels a Gmail message had in the open pass: the photo of a trash's undo (D-085).
        previous_labels=mail_passes.labels_before,
        # The sender and subject of a chat mail write, from the open pass's read (D-091).
        observed_message=mail_passes.message_of,
    )
    # Each profile has its own root and store (D-043, D-064): an id observed in one never counts
    # in the other. Production's root is the root_page_id of its fuentes-notion.
    staging_observed = ObservedResourcesRepository(conn)
    production_observed = ProductionObservedResourcesRepository(conn)
    provenance = Provenance(
        profile.sandbox,
        staging_observed,
        production_root=profile.notion_sources.root_page_id,
        production_observed=production_observed,
        mail_passes=mail_passes,
    )
    tool_filter = ToolFilter(
        CATALOG,
        profile.releases,
        provenance,
        registry.is_jarvis_event,
        event_photo=lambda calendar, event_id: photos.lookup(calendar, event_id),
    )
    writes_allowed = (
        settings.env == "staging" or profile.releases.capabilities.todos_notion.released
    )

    # The TO-DO service, the brain and the queue refer to each other: the callbacks below read
    # them when they run, after this function has bound all three (plan § 6, D-048, D-057).
    def schedule_refresh() -> None:
        queue.enqueue_job(todos.refresh)

    def schedule_job(work: Callable[[], Awaitable[object]]) -> None:
        queue.enqueue_job(work)

    def defer_read(key: str, work: Callable[[], Awaitable[object]], *, cancellable: bool) -> str:
        """A read a local tool asks for: the order in progress waits for it (D-118)."""
        return queue.defer_read(key, work, cancellable=cancellable)

    def after_settled(record: ActionRecord) -> None:
        """An accepted or undone Notion action changes the TO-DOs: a Refresh follows (D-057)."""
        if record.capability == str(Capability.TODOS_NOTION):
            schedule_refresh()

    async def run_exact(calls: Sequence[ToolCall]) -> list[ExactResult]:
        return await cast(ExactBatchBrain, brain).run_exact(calls)

    dates = DatesService(
        conn,
        run_exact=run_exact,
        publish=bus.publish,
        clock=now,
        exclude=profile.calendar.exclude,
    )
    photos = EventPhotos(conn, dates)

    async def run_news_exact(calls: Sequence[ToolCall]) -> list[ExactResult]:
        """The news Refresh runs as a batch in the news context (D-042): web tools only."""
        return await cast(ExactBatchBrain, brain).run_exact(calls, context=Context.NEWS)

    news = NewsService(
        conn,
        run_exact=run_news_exact,
        publish=bus.publish,
        clock=now,
        topics=profile.news_interests.topics,
    )

    # Mail is read in staging, and in production once the user releases it (D-028).
    mail_enabled = settings.env == "staging" or profile.releases.capabilities.mail.released
    classifier = BatchClassifier()

    async def run_mail_exact(calls: Sequence[ToolCall]) -> list[ExactResult]:
        """The reads and writes of a triage pass, one exact batch each (D-055, D-083)."""
        return await cast(ExactBatchBrain, brain).run_exact(calls)

    async def run_mail_classify(text: str) -> bool:
        """One classification batch: a mail-context request (D-080). False if the brain failed."""
        finished = True
        async for event in brain.run(BrainRequest(text=text, context=Context.MAIL, model="haiku")):
            if isinstance(event, Error):
                finished = False
        return finished

    mail = MailTriageService(
        conn,
        run_exact=run_mail_exact,
        run_classify=run_mail_classify,
        passes=mail_passes,
        registry=registry,
        classifier=classifier,
        publish=bus.publish,
        clock=now,
        profile=settings.env,
        # Only staging scopes its reads to the sandbox label (D-043); production has no sandbox.
        sandbox_label="" if profile.sandbox is None else profile.sandbox.gmail_label,
        rules=profile.mail_rules,
        enabled=mail_enabled,
        # What the inbox cleanup already wrote or found gone is not triaged again (plan § 7).
        handled=CleanupStore(conn).handled_ids,
    )

    def reload_rules() -> None:
        """After an accepted change to reglas-correo.yaml, the triage uses the new file (D-087)."""
        mail.set_rules(load_mail_rules(settings.config_dir / settings.env, settings.env))

    # Rule proposals: an accepted one writes the file atomically and reloads the rules (D-087).
    rule_proposals = RuleProposals(
        registry,
        path=settings.config_dir / settings.env / MAIL_RULES_FILE,
        env=settings.env,
        rules=lambda: mail.rules,
        reload=reload_rules,
    )
    answers = QuestionAnswers(
        registry,
        passes=mail_passes,
        run_exact=run_mail_exact,
        rule_labels=lambda: mail.rule_labels,
        proposals=rule_proposals,
        publish=publish_change,
    )

    @contextmanager
    def chat_order_pass() -> Iterator[None]:
        """Each chat order opens a mail pass while it runs, so what it reads is observed and
        what it writes can be undone (D-086). The pass closes even when the order fails."""
        if not mail_enabled:
            yield
            return
        mail_passes.open(mail.rule_labels)
        try:
            yield
        finally:
            mail_passes.close()

    def title_before(call: ToolCall) -> str | None:
        """The title an event had before an edit, for the action's name (D-068)."""
        calendar = call.input.get("calendarId")
        event_id = call.input.get("eventId")
        if not isinstance(event_id, str):
            return None
        photo = photos.lookup(calendar if isinstance(calendar, str) else None, event_id)
        title = None if photo is None else photo.fields.get("summary")
        return title if isinstance(title, str) else None

    todos = TodosService(
        conn,
        sources=profile.notion_sources,
        writes_allowed=writes_allowed,
        run_exact=run_exact,
        registry=registry,
        publish=bus.publish,
        clock=now,
        schedule=schedule_refresh,
        observed=staging_observed if settings.env == "staging" else production_observed,
    )
    projects = ProjectsService(
        todos=todos,
        sources=profile.notion_sources,
        writes_allowed=writes_allowed,
        run_exact=run_exact,
        registry=registry,
        schedule_refresh=schedule_refresh,
    )

    async def write_summary(prompt: str) -> str | None:
        """The summary wording: Sonnet in the summary context, no tools (D-095)."""
        return await brain_writer(brain)(prompt)

    def reply(text: str) -> None:
        """The summary's text is Jarvis's answer of its job: the subtitle shows it (D-048)."""
        bus.publish(
            TextEvent(
                command_id=current_command_id(),
                ts=now(),
                payload=TextPayload(delta=text),
            )
        )

    def progress(step: Step) -> None:
        """The part of the daily summary that starts now (D-121): the status names it."""
        bus.publish(
            StatusEvent(
                command_id=current_command_id(),
                ts=now(),
                payload=StatusPayload(state="acting", position=None, step=step),
            )
        )

    def pending_questions() -> int:
        return sum(
            1 for record in repo.list_by_status("pending") if record.action_type == "question"
        )

    summary = SummaryService(
        conn,
        dates=dates,
        todos=todos,
        mail=mail,
        news=news,
        seen=SeenStore(conn),
        write=write_summary,
        reply=reply,
        publish=bus.publish,
        clock=now,
        quota=lambda: _quota_json(bus.last_quota),
        pending_questions=pending_questions,
        progress=progress,
    )
    local_handlers: LocalHandlers = {
        **todo_handlers(todos, defer_read),
        **project_handlers(projects, schedule_job),
        **news_handlers(news, defer_read),
        **mail_handlers(mail, classifier, defer_read),
        **mail_rule_handlers(rule_proposals),
        **event_handlers(registry),
        **summary_handlers(summary, schedule_job),
    }

    def on_executed(call: ToolCall, response: Any, ctx: FilterContext) -> None:
        registry.record_executed(call, response, ctx)  # reads the photo before the edit first
        dates.learn_principal(call, response)  # before the photo, which is keyed by it (D-072)
        photos.note(call, response)  # after the registry: the inverse needs the old photo (D-068)
        dates.note_write(call, response)  # also for undo, which runs in an exact batch (D-071)
        if ctx.exact_budget is None:  # a chat order, not a batch (D-057)
            todos.note_order_write(call)

    brain = _make_brain(
        settings,
        tool_filter,
        provenance,
        profile,
        on_executed,
        local_handlers,
        brain_factory,
        publish_quota,
    )
    actions = ActionsService(
        registry,
        brain,
        publish_change,
        clock=now,
        settled=after_settled,
        rule_changes=rule_proposals,
    )

    def quota_usage() -> float | None:
        """The higher of the two windows of the last quota event (D-010), None when unknown."""
        last = bus.last_quota
        if last is None:
            return None
        usages = [
            value
            for value in (last.payload.five_hour_pct, last.payload.seven_day_pct)
            if value is not None
        ]
        return max(usages) if usages else None

    # The inbox cleanup by category (plan phase 4, § 7): it reads the same way as the triage and
    # writes only after the user approves, and only where mail is released (D-028).
    cleanup = CleanupService(
        conn,
        run_exact=run_mail_exact,
        run_classify=run_mail_classify,
        passes=mail_passes,
        registry=registry,
        actions=actions,
        # The same classifier as the triage: the local tool mail_classes writes into it (D-080).
        classifier=classifier,
        publish=bus.publish,
        clock=now,
        profile=settings.env,
        sandbox_label="" if profile.sandbox is None else profile.sandbox.gmail_label,
        rules=lambda: mail.rules,
        rule_labels=lambda: mail.rule_labels,
        writes_allowed=mail_enabled,
        quota=quota_usage,
    )
    queue = CommandQueue(
        bus,
        brain,
        actions,
        maxsize=settings.queue_max,
        clock=now,
        order_scope=chat_order_pass,
    )
    services = Services(
        settings=settings,
        token=token,
        tickets=TicketStore(now),
        bus=bus,
        queue=queue,
        actions=actions,
        registry=registry,
        actions_repo=repo,
        todos=todos,
        dates=dates,
        news=news,
        mail=mail,
        answers=answers,
        cleanup=cleanup,
        summary=summary,
        voice=VoiceService(
            profile.voice,
            voice_loader if voice_loader is not None else make_loader(settings, profile.voice),
        ),
        wake=WakeService(
            profile.voice.wake,
            wake_loader
            if wake_loader is not None
            else make_wake_loader(settings, profile.voice.wake),
        ),
    )
    return services, brain


def _quota_json(event: QuotaEvent | None) -> dict[str, Any] | None:
    """The last quota reading as the summary stores it (D-097), or None when unknown."""
    if event is None:
        return None
    return {
        "five_hour_pct": event.payload.five_hour_pct,
        "seven_day_pct": event.payload.seven_day_pct,
    }


def _make_brain(
    settings: Settings,
    tool_filter: ToolFilter,
    provenance: Provenance,
    profile: ProfileConfig,
    on_executed: OnExecuted,
    local_handlers: LocalHandlers,
    brain_factory: BrainFactory | None,
    on_quota: Callable[[QuotaInfo], None],
) -> Brain:
    if brain_factory is not None:
        return brain_factory(tool_filter, provenance, on_executed)
    if settings.brain == "sdk":
        return SdkBrain(
            settings,
            tool_filter,
            provenance,
            profile,
            on_executed=on_executed,
            local_handlers=local_handlers,
            on_quota=on_quota,
        )
    return FakeBrain(
        settings.cassette_dir,
        tool_filter,
        provenance,
        on_executed=on_executed,
        local_handlers=local_handlers,
        on_quota=on_quota,
    )
