"""The rules of reglas-correo.yaml, evaluated in code before the model (D-080).

``evaluate`` is pure and deterministic: the same message and rules always give the same verdict.
The class is the first group, in precedence order, that has a matching rule:
``always_important`` > ``junk`` > ``informational_only`` > ``offers_of_interest`` (informational).
The own labels (D-084) are apart from the class: every matching label rule gives its label once.
Rules are validated when the file loads (``config/schemas.py``), so a pattern here always compiles.
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from jarvis.config.schemas import MailRule, MailRules
from jarvis.mail.model import MailMessage

RuleClass = Literal["important", "informational", "junk"]

# Precedence of the class groups, and the class each one gives (D-075: offers are informational).
_CLASS_GROUPS: tuple[tuple[str, RuleClass], ...] = (
    ("always_important", "important"),
    ("junk", "junk"),
    ("informational_only", "informational"),
    ("offers_of_interest", "informational"),
)


@dataclass(frozen=True)
class RuleVerdict:
    """What the rules say about one message. ``matched`` names the rules that matched, for example
    ``junk[0]`` or ``labels[1]``; it never carries the content of the message."""

    klass: RuleClass | None
    labels: tuple[str, ...]
    matched: tuple[str, ...]


@lru_cache(maxsize=256)
def _compiled(pattern: str) -> re.Pattern[str]:
    # Validated when the file loads, so this cannot fail for a loaded rule.
    return re.compile(pattern)


def _sender_matches(message: MailMessage, sender: str) -> bool:
    """A ``@domain`` matches that exact domain (never a suffix); an address matches itself."""
    if sender.startswith("@"):
        return message.sender_domain.lower() == sender[1:]
    return message.sender.lower() == sender


def _matches(message: MailMessage, rule: MailRule) -> bool:
    """A rule matches when every one of its fields matches (plan phase 4, § 5 step 2)."""
    if rule.sender is not None and not _sender_matches(message, rule.sender):
        return False
    if rule.subject is not None and rule.subject.casefold() not in message.subject.casefold():
        return False
    if rule.pattern is not None:
        text = f"{message.subject} {message.snippet}"
        if _compiled(rule.pattern).search(text) is None:
            return False
    return True


def evaluate(message: MailMessage, rules: MailRules) -> RuleVerdict:
    """The class and the own labels that the rules give ``message``."""
    klass: RuleClass | None = None
    matched: list[str] = []
    for group, group_class in _CLASS_GROUPS:
        for index, rule in enumerate(getattr(rules, group)):
            if _matches(message, rule):
                matched.append(f"{group}[{index}]")
                if klass is None:
                    klass = group_class
    labels: list[str] = []
    for index, rule in enumerate(rules.labels):
        if _matches(message, rule):
            matched.append(f"labels[{index}]")
            if rule.label not in labels:
                labels.append(rule.label)
    return RuleVerdict(klass=klass, labels=tuple(labels), matched=tuple(matched))
