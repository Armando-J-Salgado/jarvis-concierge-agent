"""What the application keeps for its routes: built once in the lifespan, read by every request."""

from dataclasses import dataclass
from typing import cast

from starlette.requests import HTTPConnection

from jarvis.actions.registry import ActionsRegistry
from jarvis.actions.service import ActionsService
from jarvis.api.command_queue import CommandQueue
from jarvis.api.tickets import TicketStore
from jarvis.dates.service import DatesService
from jarvis.events.bus import EventBus
from jarvis.mail.answers import QuestionAnswers
from jarvis.mail.cleanup import CleanupService
from jarvis.mail.service import MailTriageService
from jarvis.news.service import NewsService
from jarvis.settings import Settings
from jarvis.store.repositories import ActionsRepository
from jarvis.summary.service import SummaryService
from jarvis.todos.service import TodosService
from jarvis.voice.service import VoiceService
from jarvis.voice.wake_service import WakeService


@dataclass(frozen=True)
class Services:
    settings: Settings
    token: str
    tickets: TicketStore
    bus: EventBus
    queue: CommandQueue
    actions: ActionsService
    registry: ActionsRegistry
    actions_repo: ActionsRepository
    todos: TodosService
    dates: DatesService
    news: NewsService
    mail: MailTriageService
    answers: QuestionAnswers
    cleanup: CleanupService
    summary: SummaryService
    voice: VoiceService
    wake: WakeService


def get_services(connection: HTTPConnection) -> Services:
    """The services of the running application (set by the lifespan in ``app.py``)."""
    return cast(Services, connection.app.state.services)
