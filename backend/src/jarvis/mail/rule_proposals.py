"""Proposals of changes to reglas-correo.yaml (plan phase 4, D-082, D-084, D-087).

A rule never changes because a message asks for it. It changes only when the user accepts a
proposal in Actions. A proposal is an action of type ``proposed`` whose call is the change itself:
``{"rule_change": {"list": ..., "rule": {...}}}``. Its description shows the exact change in
English.

Two sources propose: a question answered in Actions (``propose``, from ``mail/answers.py``), and the
local tool ``mail_rule_propose``, which an order of the user can call in chat. Neither writes the
file. Accepting goes through ``config/rules_writer.py`` (atomic, validated, byte-exact undo), and
the rules are reloaded afterwards.

The change is stored canonically; the undo stores the exact previous bytes, base64 encoded, with
the hash of what Jarvis wrote. Nothing here logs a sender, a subject or a pattern (D-050).
"""

import base64
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jarvis.actions.registry import ActionsRegistry
from jarvis.actions.service import RuleChangeError
from jarvis.brain.local_tools import LocalHandler
from jarvis.config.rules_writer import (
    RULE_LISTS,
    RulesWriteError,
    apply_rule_change,
    restore_rule_file,
)
from jarvis.config.schemas import LabelRule, MailRule, MailRules
from jarvis.store.repositories import ActionRecord

RULE_CHANGE_KEY = "rule_change"
RULE_FILE_KEY = "rule_file"
# How each list reads in a description (English, D-051).
LIST_TITLES: Mapping[str, str] = {
    "always_important": "always important",
    "informational_only": "informational only",
    "junk": "junk",
    "labels": "label",
}
_CRITERIA = ("sender", "subject", "pattern")
MAIL_RULE_PROPOSE = "mail_rule_propose"
PROPOSED_ANSWER = "proposal registered; the user accepts or rejects it in Actions"
ALREADY_THERE = "that rule is already in reglas-correo.yaml; nothing was proposed"


@dataclass(frozen=True)
class _Change:
    list_name: str
    rule: dict[str, str]


def rule_of(rule: Mapping[str, str], list_name: str) -> dict[str, str]:
    """The rule as the schema reads it (a sender lowercased, a label kept), or ``ValueError``."""
    if list_name not in RULE_LISTS:
        raise ValueError("unknown rule list")
    if list_name == "labels":
        if not rule.get("label"):
            raise ValueError("a labels rule needs a label")
        return LabelRule.model_validate(dict(rule)).model_dump(exclude_none=True)
    return MailRule.model_validate(dict(rule)).model_dump(exclude_none=True)


def change_json(list_name: str, rule: Mapping[str, str]) -> str:
    payload = {RULE_CHANGE_KEY: {"list": list_name, "rule": dict(rule)}}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _change_of(record: ActionRecord) -> _Change | None:
    """The change a record carries, or None when it is not a rule change."""
    if record.action_type != "proposed":
        return None
    try:
        data = json.loads(record.call_json)
    except ValueError:
        return None
    body = data.get(RULE_CHANGE_KEY) if isinstance(data, dict) else None
    if not isinstance(body, dict):
        return None
    list_name, rule = body.get("list"), body.get("rule")
    if not isinstance(list_name, str) or not isinstance(rule, dict):
        return None
    return _Change(list_name, {str(k): str(v) for k, v in rule.items()})


def describe(list_name: str, rule: Mapping[str, str]) -> str:
    """The change in one English line, for example ``Add to junk: sender "@shop.example.net"``."""
    title = LIST_TITLES.get(list_name, list_name)
    if list_name == "labels":
        title = f'label "{rule.get("label", "")}"'
    criteria = " and ".join(f'{key} "{rule[key]}"' for key in _CRITERIA if key in rule)
    return f"Add to {title}: {criteria}"


def _inverse_json(existed: bool, before: bytes, after_sha256: str) -> str:
    payload = {
        RULE_FILE_KEY: {
            "existed": existed,
            "before": base64.b64encode(before).decode("ascii"),
            "after_sha256": after_sha256,
        }
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _inverse_of(record: ActionRecord) -> tuple[bool, bytes, str]:
    try:
        body = json.loads(record.inverse_json or "")[RULE_FILE_KEY]
        return (
            bool(body["existed"]),
            base64.b64decode(body["before"], validate=True),
            str(body["after_sha256"]),
        )
    except (ValueError, KeyError, TypeError) as exc:
        raise RuleChangeError("not_undoable") from exc


class RuleProposals:
    """Proposes, applies and reverts the changes of reglas-correo.yaml. It implements the
    ``RuleChanges`` protocol of the actions service."""

    def __init__(
        self,
        registry: ActionsRegistry,
        *,
        path: Path,
        env: str,
        rules: Callable[[], MailRules],
        reload: Callable[[], None],
    ) -> None:
        """``rules`` is the rules in use now (duplicates are checked against them); ``reload``
        runs after every applied or reverted change, so the triage uses the new file (D-087)."""
        self._registry = registry
        self._path = path
        self._env = env
        self._rules = rules
        self._reload = reload

    # ---- proposing -----------------------------------------------------------

    def propose(self, list_name: str, rule: Mapping[str, str]) -> ActionRecord | None:
        """A proposal of ``rule`` in ``list_name``. None when the same rule is already there.
        Raises ``ValueError`` for a rule the schema refuses. Writes nothing."""
        normalized = rule_of(rule, list_name)
        if self._already_there(list_name, normalized):
            return None
        return self._registry.propose_rule(
            change_json(list_name, normalized), describe(list_name, normalized)
        )

    def _already_there(self, list_name: str, rule: Mapping[str, str]) -> bool:
        """True when the rules in use already have this exact rule in this list."""
        current = getattr(self._rules(), list_name)
        return any(item.model_dump(exclude_none=True) == dict(rule) for item in current)

    # ---- RuleChanges -----------------------------------------------------------

    def is_change(self, record: ActionRecord) -> bool:
        return _change_of(record) is not None

    def apply(self, record: ActionRecord) -> str:
        change = _change_of(record)
        if change is None:
            raise RuleChangeError("invalid_call")
        try:
            written = apply_rule_change(self._path, self._env, change.list_name, change.rule)
        except RulesWriteError as exc:
            raise RuleChangeError(exc.code) from exc
        self._reload()
        return _inverse_json(written.existed, written.before, written.after_sha256)

    def revert(self, record: ActionRecord) -> None:
        existed, before, after_sha256 = _inverse_of(record)
        try:
            restore_rule_file(self._path, existed, before, after_sha256)
        except RulesWriteError as exc:
            raise RuleChangeError(exc.code) from exc
        self._reload()


def mail_rule_handlers(proposals: RuleProposals) -> dict[str, LocalHandler]:
    """The handler of ``mcp__jarvis__mail_rule_propose``: an order asks for a rule, and the rule
    becomes a proposal. It never writes the file, and the filter admits it only in chat (D-084)."""

    async def mail_rule_propose(arguments: dict[str, Any]) -> Any:
        list_name = arguments.get("list")
        if not isinstance(list_name, str) or list_name not in RULE_LISTS:
            raise ValueError("list must be always_important, informational_only, junk or labels")
        rule = {
            key: str(arguments[key])
            for key in ("sender", "subject", "label")
            if arguments.get(key) is not None
        }
        if list_name == "labels" and "label" not in rule:
            raise ValueError("label is required for the labels list")
        if list_name != "labels" and "label" in rule:
            raise ValueError("label is only for the labels list")
        if "label" in rule:
            rule["label"] = rule["label"].strip()
        proposed = proposals.propose(list_name, rule)
        return {"text": PROPOSED_ANSWER if proposed is not None else ALREADY_THERE}

    handlers: dict[str, LocalHandler] = {MAIL_RULE_PROPOSE: mail_rule_propose}
    return handlers
