"""Pydantic schemas for the per-profile YAML files (D-040).

Every model is immutable and rejects unknown keys (``extra="forbid"``). YAML keys are
in English (D-051); the values that Notion and Gmail use stay as they are in those
services.
"""

import datetime as dt
import re
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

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


class NotionDatabase(_Schema):
    id: str
    name: str
    status_map: NotionStatusMap
    dates: NotionDateProperties


class NotionSources(_Schema):
    databases: tuple[NotionDatabase, ...] = ()


# ---- reglas-correo.yaml ------------------------------------------------------


class MailRule(_Schema):
    sender: str | None = None
    subject: str | None = None
    pattern: str | None = None

    @model_validator(mode="after")
    def _needs_a_criterion(self) -> Self:
        if self.sender is None and self.subject is None and self.pattern is None:
            raise ValueError("la regla necesita al menos sender, subject o pattern")
        return self


class MailRules(_Schema):
    always_important: tuple[MailRule, ...] = ()
    informational_only: tuple[MailRule, ...] = ()
    junk: tuple[MailRule, ...] = ()
    offers_of_interest: tuple[MailRule, ...] = ()


# ---- intereses-noticias.yaml -------------------------------------------------


class InterestTopic(_Schema):
    name: str
    sites: tuple[str, ...] = ()
    max_headlines: int = Field(ge=3, le=5)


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
            raise ValueError("date es obligatoria cuando released es true")
        if self.decision is None:
            raise ValueError("decision es obligatoria cuando released es true")
        if DECISION_ID_PATTERN.fullmatch(self.decision) is None:
            raise ValueError("decision debe tener el formato D-NNN (por ejemplo D-028)")
        return self


class Capabilities(_Schema):
    todos_notion: CapabilityRelease = Field(default_factory=CapabilityRelease)
    calendar: CapabilityRelease = Field(default_factory=CapabilityRelease)
    mail: CapabilityRelease = Field(default_factory=CapabilityRelease)
    daily_summary: CapabilityRelease = Field(default_factory=CapabilityRelease)


class Releases(_Schema):
    capabilities: Capabilities = Field(default_factory=Capabilities)


# ---- sandbox.yaml (staging only) ---------------------------------------------


class Sandbox(_Schema):
    notion_root: str | None = None
    calendar_id: str | None = None
    gmail_label: str = "jarvis-test"
