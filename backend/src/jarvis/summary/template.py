"""The fallback wording of the daily summary (phase 5, D-095): deterministic, in English, in the
same section order. It is used when the model's wording breaks the rules twice. It keeps every
section, says so in one short sentence when a section is empty, and is cut to the word limit.
"""

import re
from collections.abc import Mapping
from typing import Any

from jarvis.summary.assemble import ALL_DAY

MAX_WORDS = 450
_TOKEN = re.compile(r"\S+")


def render(sections: Mapping[str, Mapping[str, Any]]) -> str:
    """The five sections as plain paragraphs (no markers), trimmed to ``MAX_WORDS``."""
    paragraphs = [
        _dates(sections["dates"]),
        _mail(sections["mail"]),
        _todos(sections["todos"]),
        _cleanup(sections["cleanup"]),
        _news(sections["news"]),
    ]
    return trim("\n\n".join(paragraphs))


def trim(text: str, limit: int = MAX_WORDS) -> str:
    """Cuts ``text`` after its ``limit``-th word, keeping the line breaks before it."""
    tokens = list(_TOKEN.finditer(text))
    if len(tokens) <= limit:
        return text
    return text[: tokens[limit - 1].end()]


def _dates(section: Mapping[str, Any]) -> str:
    items = section["items"]
    if section["total"] == 0:
        text = "No events today."
    else:
        parts = []
        for item in items:
            meet = " (Meet)" if item["meet"] else ""
            when = "all day" if item["time"] == ALL_DAY else f"at {item['time']}"
            parts.append(f"{item['title']} {when}{meet}")
        text = f"You have {section['total']} events today: " + "; ".join(parts) + "."
        if section["total"] > len(items):
            text += f" And {section['total'] - len(items)} more."
    return _with_stale(text, section)


def _mail(section: Mapping[str, Any]) -> str:
    if section["total"] == 0:
        text = "No important mail in the last 24 hours."
    else:
        lines = [f"{item['sender']}: {item['subject']}." for item in section["items"]]
        text = f"You have {section['total']} important emails. " + " ".join(lines)
    return _with_stale(text, section)


def _todos(section: Mapping[str, Any]) -> str:
    if section["total"] == 0:
        text = "No TO-DOs for today or overdue."
    else:
        parts = []
        for item in section["items"]:
            project = f", {item['project']}" if item["project"] else ""
            parts.append(f"{item['name']} ({item['status']}{project})")
        text = f"You have {section['total']} TO-DOs for today or overdue: " + "; ".join(parts) + "."
    return _with_stale(text, section)


def _cleanup(section: Mapping[str, Any]) -> str:
    text = (
        f"Mail triage: {section['read']} marked as read, {section['trashed']} moved to trash, "
        f"{section['labeled']} labeled, {section['doubtful']} doubtful. "
        f"{section['questions']} questions are waiting for you."
    )
    return _with_stale(text, section)


def _news(section: Mapping[str, Any]) -> str:
    topics = section["topics"]
    if not topics:
        return _with_stale("No news topics are set.", section)
    lines = []
    for topic in topics:
        if topic["error"] is not None:
            lines.append(f"{topic['name']}: its search failed.")
        elif not topic["headlines"]:
            lines.append(f"{topic['name']}: no headlines.")
        else:
            heads = "; ".join(f"{h['title']} ({h['source']})" for h in topic["headlines"])
            lines.append(f"{topic['name']}: {heads}.")
    return _with_stale(" ".join(lines), section)


def _with_stale(text: str, section: Mapping[str, Any]) -> str:
    if not section.get("stale"):
        return text
    return f"{text} (From the last reading: the refresh failed, {section.get('stale_reason')}.)"
