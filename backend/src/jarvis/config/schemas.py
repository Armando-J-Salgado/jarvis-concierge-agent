"""Pydantic schemas for the per-profile YAML files (D-040).

Every model is immutable and rejects unknown keys (``extra="forbid"``). YAML keys are
in English (D-051); the values that Notion and Gmail use stay as they are in those
services.
"""

import datetime as dt
import re
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from jarvis.mail.model import is_system_label
from jarvis.tools.targets import notion_view_url_ids

DECISION_ID_PATTERN = re.compile(r"D-[0-9]{3}")


class _Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# ---- fuentes-notion.yaml -----------------------------------------------------


class NotionStatusMap(_Schema):
    """Notion status names grouped in the three states Jarvis uses."""

    pending: tuple[str, ...] = ()
    in_progress: tuple[str, ...] = ()
    finished: tuple[str, ...] = ()


class NotionDateProperties(_Schema):
    """Names of the four date properties (D-002)."""

    start_estimated: str
    start_actual: str
    end_estimated: str
    end_actual: str


def _check_view_url(value: str) -> str:
    """The saved view Refresh reads (D-060): a Notion URL with the base in its path and ``v=``."""
    if notion_view_url_ids(value) is None:
        raise ValueError(
            "open_view_url must be a notion.so or app.notion.com view URL with the database "
            "in the path and a v= view id in the query"
        )
    return value


class NotionProjects(_Schema):
    """The Projects base: one row per project (D-053, D-054). Refresh reads its saved view
    ``open_view_url`` in mode ``view`` (D-060). ``todos_property`` is the relation of each project
    to the TO-DOs (the inverse of ``Project``); without it, finishing a project proposes no
    deletion (plan § 7)."""

    database_id: str
    data_source_id: str
    open_view_url: str
    status_map: NotionStatusMap
    todos_property: str | None = None

    _check_open_view_url = field_validator("open_view_url")(_check_view_url)


class NotionTodos(_Schema):
    """The global TO-DOs base: one row per TO-DO (D-053, D-054). Refresh reads its saved view
    ``open_view_url`` in mode ``view`` (D-060)."""

    database_id: str
    data_source_id: str
    open_view_url: str
    project_property: str
    status_map: NotionStatusMap
    dates: NotionDateProperties

    _check_open_view_url = field_validator("open_view_url")(_check_view_url)


class NotionSources(_Schema):
    """``fuentes-notion.yaml`` (v2, D-054). A missing file means every part is unset."""

    root_page_id: str | None = None
    projects: NotionProjects | None = None
    todos: NotionTodos | None = None


# ---- reglas-correo.yaml ------------------------------------------------------


MAIL_PATTERN_MAX_LENGTH = 200
MAIL_LABEL_MAX_LENGTH = 100
_SENDER_ADDRESS = re.compile(r"[^@\s<>]+@[^@\s<>]+")
_SENDER_DOMAIN = re.compile(r"@[^@\s<>]+")


class MailRule(_Schema):
    """A rule of reglas-correo.yaml (D-040). A sender is an exact address or ``@domain``; a subject
    is text the subject contains; a pattern is a regular expression over subject and snippet. A rule
    with several fields needs all of them (plan phase 4, § 5 step 2)."""

    sender: str | None = None
    subject: str | None = None
    pattern: str | None = None

    @model_validator(mode="after")
    def _needs_a_criterion(self) -> Self:
        if self.sender is None and self.subject is None and self.pattern is None:
            raise ValueError("a rule needs at least one of sender, subject or pattern")
        return self

    @field_validator("sender")
    @classmethod
    def _sender_is_address_or_domain(cls, value: str | None) -> str | None:
        if value is None:
            return None
        text = value.strip().lower()
        if _SENDER_DOMAIN.fullmatch(text) is None and _SENDER_ADDRESS.fullmatch(text) is None:
            raise ValueError("sender must be an address (name@domain) or a domain (@domain)")
        return text

    @field_validator("subject")
    @classmethod
    def _subject_has_text(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("subject must not be empty")
        return value

    @field_validator("pattern")
    @classmethod
    def _pattern_compiles(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if len(value) > MAIL_PATTERN_MAX_LENGTH:
            raise ValueError(f"pattern is longer than {MAIL_PATTERN_MAX_LENGTH} characters")
        try:
            re.compile(value)
        except re.error as exc:
            raise ValueError(f"pattern is not a valid regular expression ({exc.msg})") from exc
        return value


class LabelRule(MailRule):
    """A rule that gives an email one of the user's own Gmail labels (D-078, D-084). The label is
    not a Gmail label of the system and is never written by a class; the rule's criteria are the
    same as a class rule's."""

    label: str = Field(min_length=1, max_length=MAIL_LABEL_MAX_LENGTH, pattern=r"\S")

    @field_validator("label")
    @classmethod
    def _not_a_system_label(cls, value: str) -> str:
        if is_system_label(value):
            raise ValueError("a Gmail system label cannot be used as a rule label")
        return value


class MailRules(_Schema):
    always_important: tuple[MailRule, ...] = ()
    informational_only: tuple[MailRule, ...] = ()
    junk: tuple[MailRule, ...] = ()
    offers_of_interest: tuple[MailRule, ...] = ()
    labels: tuple[LabelRule, ...] = ()


# ---- intereses-noticias.yaml -------------------------------------------------


class InterestTopic(_Schema):
    """One news topic (D-066). ``query`` is the search text; without it the search uses ``name``.
    ``sites`` restricts the search to those domains (``allowed_domains``)."""

    name: str = Field(min_length=1, pattern=r"\S")
    query: str | None = Field(default=None, min_length=1, pattern=r"\S")
    sites: tuple[str, ...] = ()
    max_headlines: int = Field(default=3, ge=3, le=5)


class NewsInterests(_Schema):
    topics: tuple[InterestTopic, ...] = ()


# ---- liberaciones.yaml -------------------------------------------------------


class CapabilityRelease(_Schema):
    """Whether a write capability is released for production (D-028)."""

    released: bool = False
    date: dt.date | None = None
    decision: str | None = None

    @model_validator(mode="after")
    def _released_needs_date_and_decision(self) -> Self:
        if not self.released:
            return self
        if self.date is None:
            raise ValueError("date is required when released is true")
        if self.decision is None:
            raise ValueError("decision is required when released is true")
        if DECISION_ID_PATTERN.fullmatch(self.decision) is None:
            raise ValueError("decision must look like D-NNN (for example D-028)")
        return self


class Capabilities(_Schema):
    todos_notion: CapabilityRelease = Field(default_factory=CapabilityRelease)
    calendar: CapabilityRelease = Field(default_factory=CapabilityRelease)
    mail: CapabilityRelease = Field(default_factory=CapabilityRelease)
    daily_summary: CapabilityRelease = Field(default_factory=CapabilityRelease)


class Releases(_Schema):
    capabilities: Capabilities = Field(default_factory=Capabilities)


# ---- calendario.yaml (D-065) ---------------------------------------------------


class CalendarConfig(_Schema):
    """Calendars the Dates panel does not read. Each entry is a calendar id or an exact name."""

    exclude: tuple[str, ...] = ()


# ---- sandbox.yaml (staging only) ---------------------------------------------


class Sandbox(_Schema):
    notion_root: str | None = None
    calendar_id: str | None = None
    gmail_label: str = "jarvis-test"


# ---- voz.yaml (phase 6, D-104) -----------------------------------------------


class WakeConfig(_Schema):
    """The wake word of the voice (plan 6B, D-125): the model file name under ``models/wake/``,
    the score that counts as the phrase, the silence that ends an order, and the window to speak
    after a wake (0 means the wake keeps its 6 s floor; see ``voice/listening.py``)."""

    model: str = Field(default="hey_jarvis_v0.1", pattern=r"^[A-Za-z0-9_.-]+$")
    threshold: float = Field(default=0.8, ge=0.1, le=0.99)
    silence_ms: int = Field(default=1500, ge=500, le=5000)
    follow_up_ms: int = Field(default=6000, ge=0, le=15000)


class VoiceConfig(_Schema):
    """The voice of Jarvis: Kokoro's voice, speed and language, and the Whisper model (D-051).

    ``stt_model`` picks the Whisper folder under ``models/``; ``small.en`` is adopted only if the
    evaluation of phase 6 (feature 1) says so.
    """

    voice: str = "am_liam"
    speed: float = Field(default=0.9, ge=0.5, le=2.0)
    lang: str = "en-us"
    stt_model: Literal["small", "small.en"] = "small"
    stt_language: str = "en"
    wake: WakeConfig = Field(default_factory=WakeConfig)
