"""The rules writer (plan phase 4, D-087): an accepted rule is inserted into reglas-correo.yaml
without rewriting the file. Comments, the BOM and the line endings survive; the result is
validated before the atomic replacement; the undo restores the exact previous bytes, and only when
the file still has what Jarvis left.
"""

import codecs
from pathlib import Path

import pytest
import yaml

from jarvis.config.rules_writer import (
    RulesWriteError,
    apply_rule_change,
    insert_rule,
    restore_rule_file,
)
from jarvis.config.schemas import MailRules

BASE = """# Rules for production.
always_important: []      # e.g. - sender: "@example.edu"
informational_only: []    # marked as read
junk:                     # moved to trash, with undo
  - pattern: "(?i)last chance"   # keep this one
offers_of_interest: []

# Own Gmail labels (D-084).
labels:
  - label: "ESEN"
    sender: "@example.edu"
"""


def load(text: str) -> MailRules:
    return MailRules.model_validate(yaml.safe_load(text))


def test_a_rule_is_appended_to_a_non_empty_list_and_the_rest_stays_byte_for_byte() -> None:
    text = insert_rule(BASE, "junk", {"sender": "@shop.example.net"})

    assert text == BASE.replace(
        '  - pattern: "(?i)last chance"   # keep this one\n',
        '  - pattern: "(?i)last chance"   # keep this one\n  - sender: "@shop.example.net"\n',
    )


def test_an_empty_inline_list_becomes_a_block_and_keeps_its_comment() -> None:
    text = insert_rule(BASE, "always_important", {"sender": "boss@example.com"})

    assert text.startswith(
        '# Rules for production.\nalways_important:      # e.g. - sender: "@example.edu"\n'
        '  - sender: "boss@example.com"\ninformational_only: []    # marked as read\n'
    )
    assert load(text).always_important[0].sender == "boss@example.com"


def test_a_list_missing_from_the_file_is_added_at_the_end() -> None:
    text = insert_rule("junk: []\n", "informational_only", {"subject": "Weekly digest"})

    assert text.endswith('informational_only:\n  - subject: "Weekly digest"\n')
    assert load(text).informational_only[0].subject == "Weekly digest"


def test_a_label_rule_writes_the_label_first_and_the_sender_on_the_next_line() -> None:
    text = insert_rule(BASE, "labels", {"label": "Finanzas", "sender": "alerts@bank.example"})

    assert text.endswith(
        '    sender: "@example.edu"\n  - label: "Finanzas"\n    sender: "alerts@bank.example"\n'
    )
    assert [rule.label for rule in load(text).labels] == ["ESEN", "Finanzas"]


def test_crlf_line_endings_are_kept() -> None:
    crlf = BASE.replace("\n", "\r\n")

    text = insert_rule(crlf, "junk", {"sender": "@shop.example.net"})

    assert text.count("\r\n") == text.count("\n")
    assert '  - sender: "@shop.example.net"\r\n' in text


def test_a_value_with_quotes_colons_hash_and_a_newline_cannot_inject_a_key() -> None:
    subject = 'Quote " and colon: and # hash\n junk:\n  - sender: "@evil.example"'

    text = insert_rule("junk: []\n", "informational_only", {"subject": subject})

    rules = load(text)
    assert rules.junk == ()
    assert rules.informational_only[0].subject == subject


def test_an_unexpected_structure_is_refused_and_the_file_is_not_touched() -> None:
    with pytest.raises(RulesWriteError) as caught:
        insert_rule("junk: [{sender: a@example.org}]\n", "junk", {"sender": "@x.example"})

    assert caught.value.code == "structure"


def test_a_duplicated_key_is_refused() -> None:
    with pytest.raises(RulesWriteError) as caught:
        insert_rule("junk: []\njunk: []\n", "junk", {"sender": "@x.example"})

    assert caught.value.code == "structure"


def test_apply_writes_the_result_atomically_and_keeps_the_bom(tmp_path: Path) -> None:
    path = tmp_path / "reglas-correo.yaml"
    path.write_bytes(codecs.BOM_UTF8 + BASE.encode("utf-8"))

    change = apply_rule_change(path, "production", "junk", {"sender": "@shop.example.net"})

    data = path.read_bytes()
    assert data.startswith(codecs.BOM_UTF8)
    assert data[3:].decode("utf-8") == insert_rule(BASE, "junk", {"sender": "@shop.example.net"})
    assert change.existed is True
    assert change.before == codecs.BOM_UTF8 + BASE.encode("utf-8")
    assert not list(tmp_path.glob("*.tmp"))


def test_apply_refuses_a_result_that_does_not_validate_and_keeps_the_file(tmp_path: Path) -> None:
    path = tmp_path / "reglas-correo.yaml"
    path.write_text(BASE, encoding="utf-8")

    with pytest.raises(RulesWriteError) as caught:
        apply_rule_change(path, "junk", "junk", {"pattern": "(unclosed"})

    assert caught.value.code == "invalid_rules"
    assert path.read_text(encoding="utf-8") == BASE


def test_production_refuses_a_label_with_the_sandbox_prefix(tmp_path: Path) -> None:
    path = tmp_path / "reglas-correo.yaml"
    path.write_text("junk: []\n", encoding="utf-8")

    with pytest.raises(RulesWriteError) as caught:
        apply_rule_change(
            path, "production", "labels", {"label": "jarvis-test/X", "sender": "@a.example"}
        )

    assert caught.value.code == "invalid_rules"
    assert path.read_text(encoding="utf-8") == "junk: []\n"


def test_apply_to_a_missing_file_creates_it(tmp_path: Path) -> None:
    path = tmp_path / "reglas-correo.yaml"

    change = apply_rule_change(path, "staging", "junk", {"sender": "@a.example"})

    assert change.existed is False
    assert change.before == b""
    assert load(path.read_text(encoding="utf-8")).junk[0].sender == "@a.example"


def test_restore_puts_back_the_exact_previous_bytes(tmp_path: Path) -> None:
    path = tmp_path / "reglas-correo.yaml"
    original = codecs.BOM_UTF8 + b"junk: []\r\n# note\r\n"
    path.write_bytes(original)
    change = apply_rule_change(path, "staging", "junk", {"sender": "@a.example"})

    restore_rule_file(path, change.existed, change.before, change.after_sha256)

    assert path.read_bytes() == original


def test_restore_removes_a_file_that_jarvis_created(tmp_path: Path) -> None:
    path = tmp_path / "reglas-correo.yaml"
    change = apply_rule_change(path, "staging", "junk", {"sender": "@a.example"})

    restore_rule_file(path, change.existed, change.before, change.after_sha256)

    assert not path.exists()


def test_restore_refuses_when_the_file_changed_and_does_not_overwrite_it(tmp_path: Path) -> None:
    path = tmp_path / "reglas-correo.yaml"
    path.write_text("junk: []\n", encoding="utf-8")
    change = apply_rule_change(path, "staging", "junk", {"sender": "@a.example"})
    path.write_text("junk: []\n# edited by hand\n", encoding="utf-8")

    with pytest.raises(RulesWriteError) as caught:
        restore_rule_file(path, change.existed, change.before, change.after_sha256)

    assert caught.value.code == "file_changed"
    assert path.read_text(encoding="utf-8") == "junk: []\n# edited by hand\n"
