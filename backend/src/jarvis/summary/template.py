"""The fallback wording of the daily summary (phase 5, D-095; limit of D-122): deterministic, in
English, in the same section order. It is used when the model's wording breaks the rules twice.

It keeps all five sections, always. To fit the word limit it lists fewer items per section, never
fewer sections: each list names how many it leaves out ("And 3 more."). A section with nothing in
it says so in one short sentence.
"""

import re
from collections.abc import Mapping
from typing import Any

from jarvis.summary.assemble import ALL_DAY

MAX_WORDS = 240
# How many items a section lists, tried from the most to the fewest, until the text fits.
ITEM_LIMITS = (6, 4, 3, 2, 1, 0)
_TOKEN = re.compile(r"\S+")


def render(sections: Mapping[str, Mapping[str, Any]], limit: int = MAX_WORDS) -> str:
    """The five sections as plain paragraphs (no markers). The most items that fit ``limit``
    words are listed; when none fits, the text with no items is returned as it is."""
    text = ""
    for cap in ITEM_LIMITS:
        text = _paragraphs(sections, cap)
        if word_count(text) <= limit:
            return text
    return text


def word_count(text: str) -> int:
    return len(_TOKEN.findall(text))


def _paragraphs(sections: Mapping[str, Mapping[str, Any]], cap: int) -> str:
    return "\n\n".join(
        [
            _dates(sections["dates"], cap),
            _mail(sections["mail"], cap),
            _todos(sections["todos"], cap),
            _cleanup(sections["cleanup"]),
            _news(sections["news"], cap),
        ]
    )


def _listed(head: str, parts: list[str], total: int) -> str:
    """``head`` and the listed parts, with the count of the ones left out. With no part listed,
    only the head."""
    if not parts:
        return f"{head}."
    text = f"{head}: " + "; ".join(parts) + "."
    more = total - len(parts)
    if more > 0:
        text += f" And {more} more."
    return text


def _dates(section: Mapping[str, Any], cap: int) -> str:
    if section["total"] == 0:
        text = "No events today."
    else:
        parts = []
        for item in section["items"][:cap]:
            meet = " (Meet)" if item["meet"] else ""
            when = "all day" if item["time"] == ALL_DAY else f"at {item['time']}"
            parts.append(f"{item['title']} {when}{meet}")
        text = _listed(f"You have {section['total']} events today", parts, section["total"])
    return _with_stale(text, section)


def _mail(section: Mapping[str, Any], cap: int) -> str:
    if section["total"] == 0:
        text = "No important mail in the last 24 hours."
    else:
        parts = [f"{item['sender']}: {item['subject']}" for item in section["items"][:cap]]
        text = _listed(f"You have {section['total']} important emails", parts, section["total"])
    return _with_stale(text, section)


def _todos(section: Mapping[str, Any], cap: int) -> str:
    if section["total"] == 0:
        text = "No TO-DOs for today or overdue."
    else:
        parts = []
        for item in section["items"][:cap]:
            project = f", {item['project']}" if item["project"] else ""
            late = ", overdue" if item.get("days_overdue") else ""
            parts.append(f"{item['name']} ({item['status']}{project}{late})")
        text = _listed(
            f"You have {section['total']} TO-DOs for today or overdue", parts, section["total"]
        )
    return _with_stale(text, section)


def _cleanup(section: Mapping[str, Any]) -> str:
    text = (
        f"Mail triage: {section['read']} marked as read, {section['trashed']} moved to trash, "
        f"{section['labeled']} labeled, {section['doubtful']} doubtful. "
        f"{section['questions']} questions are waiting for you."
    )
    return _with_stale(text, section)


def _news(section: Mapping[str, Any], cap: int) -> str:
    topics = section["topics"]
    if not topics:
        return _with_stale("No news topics are set.", section)
    lines = []
    for topic in topics:
        headlines = topic.get("headlines", [])
        if topic["error"] is not None:
            lines.append(f"{topic['name']}: its search failed.")
        elif not headlines:
            lines.append(f"{topic['name']}: no headlines.")
        else:
            parts = [f"{h['title']} ({h['source']})" for h in headlines[:cap]]
            if parts:
                lines.append(_listed(topic["name"], parts, len(headlines)))
            else:
                lines.append(f"{topic['name']}: {len(headlines)} headlines.")
    return _with_stale(" ".join(lines), section)


def _with_stale(text: str, section: Mapping[str, Any]) -> str:
    if not section.get("stale"):
        return text
    return f"{text} (From the last reading: the refresh failed, {section.get('stale_reason')}.)"
