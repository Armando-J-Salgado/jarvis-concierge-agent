"""The model of News: the headlines of each topic as the last Refresh read them (D-066, D-069).

Pure helpers. The snapshot is what the cache keeps: when it was read and, for each topic in the
order of the file, its error (if any) and its headlines. A headline is a title, a link and the
source's hostname, all from the structured search results; no date (the search has none).
"""

import json
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

from jarvis.config.schemas import InterestTopic

# Month names are written here, not taken from the locale: the query is always in English.
MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

ERROR_READ_FAILED = "read_failed"
ERROR_UNREADABLE = "unreadable"


@dataclass(frozen=True)
class Headline:
    title: str
    url: str
    source: str


@dataclass(frozen=True)
class TopicReading:
    """One topic as the last Refresh read it. ``error`` set means no headlines."""

    name: str
    error: str | None
    headlines: tuple[Headline, ...]


@dataclass(frozen=True)
class NewsSnapshot:
    updated_at: str
    topics: tuple[TopicReading, ...]


def search_query(topic: InterestTopic, today: date) -> str:
    """The text of the search: the topic's query (or its name), then "latest news" and the month
    and year, so that the results lean to what is recent (plan phase 3, § 6 step 2)."""
    base = topic.query if topic.query is not None else topic.name
    return f"{base} latest news {MONTHS[today.month - 1]} {today.year}"


def snapshot_to_json(snapshot: NewsSnapshot) -> str:
    return json.dumps(asdict(snapshot), ensure_ascii=False, sort_keys=True)


def snapshot_from_json(text: str) -> NewsSnapshot:
    """Reads the cache back. Raises ``ValueError``, ``KeyError`` or ``TypeError`` on a damaged
    value; the service then treats the cache as empty."""
    data: Any = json.loads(text)
    if not isinstance(data, dict):
        raise TypeError("the news cache is not an object")
    topics = tuple(_topic_from(raw) for raw in data["topics"])
    return NewsSnapshot(updated_at=str(data["updated_at"]), topics=topics)


def _topic_from(raw: Any) -> TopicReading:
    if not isinstance(raw, dict):
        raise TypeError("a topic is not an object")
    headlines = tuple(
        Headline(title=str(h["title"]), url=str(h["url"]), source=str(h["source"]))
        for h in raw["headlines"]
    )
    error = raw["error"]
    return TopicReading(
        name=str(raw["name"]),
        error=None if error is None else str(error),
        headlines=headlines,
    )


def panel_json(snapshot: NewsSnapshot | None) -> dict[str, Any]:
    """The contract of ``GET /news`` and of the ``news`` panel (see README): ``updated_at`` (null
    before the first Refresh) and the topics in the order of the file."""
    if snapshot is None:
        return {"updated_at": None, "topics": []}
    return {
        "updated_at": snapshot.updated_at,
        "topics": [_topic_json(topic) for topic in snapshot.topics],
    }


def _topic_json(topic: TopicReading) -> dict[str, Any]:
    return {
        "name": topic.name,
        "error": topic.error,
        "headlines": [
            {"title": h.title, "url": h.url, "source": h.source} for h in topic.headlines
        ],
    }
