"""Writes an accepted rule into reglas-correo.yaml without rewriting the file (plan phase 4, D-087).

The rule becomes new lines at the end of its list. The rest of the file keeps its bytes: comments,
blank lines, the line endings and a BOM if there is one. A list written as ``key: []`` becomes the
block form, and its comment stays. Every value is a JSON string, which is also a valid YAML
double-quoted scalar, so a quote, a colon, a hash or a newline in a value can never add a key.

The result is validated with the same schema as the loader (and the production label rule)
before the file is replaced. The replacement is atomic: a temporary file in the same folder, then
``os.replace``. The undo restores the exact previous bytes, and only if the file still holds what
Jarvis wrote; otherwise it refuses and touches nothing.

Errors carry a code, never the content (D-050): ``structure``, ``invalid_rules``, ``file_changed``
and ``write_failed``.
"""

import codecs
import hashlib
import json
import os
import re
import tempfile
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from pydantic import ValidationError

from jarvis.config.schemas import MailRules

RuleList = Literal["always_important", "informational_only", "junk", "labels"]
RULE_LISTS: tuple[str, ...] = ("always_important", "informational_only", "junk", "labels")
# Keys of one rule, in the order they are written. A label rule starts with its label.
_RULE_KEYS: tuple[str, ...] = ("sender", "subject", "pattern")
_LABEL_KEYS: tuple[str, ...] = ("label", "sender", "subject", "pattern")
_PRODUCTION_SANDBOX_PREFIX = "jarvis-test"
_EMPTY_INLINE = re.compile(r"^\s*\[\]")
_ITEM = re.compile(r"^(\s*)-(\s|$)")


class RulesWriteError(Exception):
    """A rule change that cannot be written. ``code`` says why; it never carries the content."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class RuleFileChange:
    """What an applied change needs for its undo: whether the file existed, its exact previous
    bytes, and the hash of what Jarvis wrote."""

    existed: bool
    before: bytes
    after_sha256: str


def insert_rule(text: str, list_name: str, rule: Mapping[str, str]) -> str:
    """The text with ``rule`` added at the end of ``list_name``. Raises ``RulesWriteError``
    (``structure``) when the list is not in a form Jarvis can extend safely."""
    if list_name not in RULE_LISTS:
        raise RulesWriteError("invalid_rules")
    entry = _entry_pairs(list_name, rule)
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    key_index = _key_line(lines, list_name)
    if key_index is None:
        if lines and not lines[-1].endswith(("\n", "\r")):
            lines[-1] += newline
        lines.append(f"{list_name}:{newline}")
        lines.extend(_entry_lines(entry, "  ", newline))
        return "".join(lines)

    key_line = lines[key_index]
    body = key_line.rstrip("\r\n")
    ending = key_line[len(body) :]
    match = re.match(rf"^{re.escape(list_name)}:(?P<rest>.*)$", body)
    if match is None:
        raise RulesWriteError("structure")
    rest = match.group("rest")
    if rest.strip() == "" or rest.strip().startswith("#"):
        anchor, indent = _block_anchor(lines, key_index)
        lines[anchor + 1 : anchor + 1] = _entry_lines(entry, indent, newline)
        return "".join(lines)
    empty = _EMPTY_INLINE.match(rest)
    if empty is None:
        raise RulesWriteError("structure")
    # ``key: []   # comment`` becomes ``key:   # comment``, and the block follows it.
    lines[key_index] = f"{list_name}:{rest[empty.end() :]}{ending}"
    anchor, indent = _block_anchor(lines, key_index)
    lines[anchor + 1 : anchor + 1] = _entry_lines(entry, indent, newline)
    return "".join(lines)


def check_rules_text(text: str, env: str) -> MailRules:
    """The rules of ``text`` after the loader's checks. Raises ``RulesWriteError``
    (``invalid_rules``) on bad YAML, a schema error, or a production label with the sandbox
    prefix (plan phase 4, § 5)."""
    try:
        raw: object = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise RulesWriteError("invalid_rules") from exc
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise RulesWriteError("invalid_rules")
    try:
        rules = MailRules.model_validate(raw)
    except ValidationError as exc:
        raise RulesWriteError("invalid_rules") from exc
    if env == "production":
        for rule in rules.labels:
            if rule.label.strip().casefold().startswith(_PRODUCTION_SANDBOX_PREFIX):
                raise RulesWriteError("invalid_rules")
    return rules


def apply_rule_change(
    path: Path, env: str, list_name: str, rule: Mapping[str, str]
) -> RuleFileChange:
    """Insert ``rule`` into ``list_name`` of the file at ``path``, validated, then replaced
    atomically. A missing file is created. Returns what the undo needs."""
    existed = path.is_file()
    try:
        before = path.read_bytes() if existed else b""
    except OSError as exc:
        raise RulesWriteError("write_failed") from exc
    bom = before.startswith(codecs.BOM_UTF8)
    try:
        text = (before[3:] if bom else before).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise RulesWriteError("structure") from exc
    new_text = insert_rule(text, list_name, rule)
    check_rules_text(new_text, env)
    data = (codecs.BOM_UTF8 if bom else b"") + new_text.encode("utf-8")
    write_atomic(path, data)
    return RuleFileChange(existed=existed, before=before, after_sha256=_sha256(data))


def restore_rule_file(path: Path, existed: bool, before: bytes, after_sha256: str) -> None:
    """Put back the exact bytes of ``before`` (or remove a file Jarvis created). Refuses with
    ``file_changed`` when the file no longer holds what Jarvis wrote."""
    try:
        current = path.read_bytes() if path.is_file() else None
    except OSError as exc:
        raise RulesWriteError("write_failed") from exc
    if current is None or _sha256(current) != after_sha256:
        raise RulesWriteError("file_changed")
    if not existed:
        try:
            path.unlink()
        except OSError as exc:
            raise RulesWriteError("write_failed") from exc
        return
    write_atomic(path, before)


def write_atomic(path: Path, data: bytes) -> None:
    """Write ``data`` to a temporary file in the same folder and replace ``path`` with it."""
    temporary: str | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(
            dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
        )
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except OSError as exc:
        if temporary is not None:
            with suppress(OSError):
                os.remove(temporary)
        raise RulesWriteError("write_failed") from exc


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _entry_pairs(list_name: str, rule: Mapping[str, str]) -> list[tuple[str, str]]:
    keys = _LABEL_KEYS if list_name == "labels" else _RULE_KEYS
    unknown = set(rule) - set(keys)
    if unknown or not rule:
        raise RulesWriteError("invalid_rules")
    pairs: list[tuple[str, str]] = []
    for key in keys:
        if key in rule:
            value = rule[key]
            if not isinstance(value, str):
                raise RulesWriteError("invalid_rules")
            pairs.append((key, value))
    return pairs


def _entry_lines(pairs: list[tuple[str, str]], indent: str, newline: str) -> list[str]:
    """One list item: the first pair after the dash, the others aligned under it. Values are JSON
    strings, which YAML reads as double-quoted scalars (escapes included)."""
    lines: list[str] = []
    for position, (key, value) in enumerate(pairs):
        prefix = f"{indent}- " if position == 0 else f"{indent}  "
        lines.append(f"{prefix}{key}: {json.dumps(value, ensure_ascii=True)}{newline}")
    return lines


def _key_line(lines: list[str], list_name: str) -> int | None:
    """The index of the one top-level line of ``list_name``. Two of them are a structure error."""
    pattern = re.compile(rf"^{re.escape(list_name)}:")
    found = [index for index, line in enumerate(lines) if pattern.match(line)]
    if len(found) > 1:
        raise RulesWriteError("structure")
    return found[0] if found else None


def _block_anchor(lines: list[str], key_index: int) -> tuple[int, str]:
    """The index of the last line of the list's block (its key line when the block is empty), and
    the indent of its items. Blank and comment lines never move the anchor; a continuation line of
    an item does. Anything else indented, or a line the form does not allow, is a structure
    error."""
    anchor = key_index
    indent: str | None = None
    for index in range(key_index + 1, len(lines)):
        line = lines[index]
        content = line.strip()
        if content == "" or content.startswith("#"):
            continue
        item = _ITEM.match(line)
        if item is not None:
            if indent is None:
                indent = item.group(1)
            anchor = index
        elif line[:1] in (" ", "\t"):
            if indent is None:
                raise RulesWriteError("structure")
            anchor = index
        else:
            break
    return anchor, indent if indent is not None else "  "
