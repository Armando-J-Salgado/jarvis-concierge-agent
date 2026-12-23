"""The pass of mail triage: the messages it observed in Gmail, and the ids of the user's own labels
(D-079, D-084). It is the production record that lets a write touch a message (plan phase 4, § 2.2).

A pass is opened by the triage service, filled by the reads of that pass (``observe``, called by
the provenance hook for ``search_threads`` and ``get_message``, and by ``resolve_labels`` for
``list_labels``), and closed when the pass ends. Outside an open pass nothing is writable in
production. Only one pass is open at a time (single user, single process).

The labels of the first reading of a message are its photo (D-085): the inverse of a trash is
built from them, so a later reading after a write never replaces them.
"""

from collections.abc import Iterable, Mapping

from jarvis.mail.model import MailMessage


class PassAlreadyOpenError(RuntimeError):
    """A pass is already open; the triage service must close it first."""


class MailPass:
    def __init__(self, rule_labels: frozenset[str]) -> None:
        self._rule_labels = rule_labels
        self._open = True
        self._observed: dict[str, MailMessage] = {}
        self._own_label_ids: frozenset[str] = frozenset()

    @property
    def is_open(self) -> bool:
        return self._open

    def observe(self, messages: Iterable[MailMessage]) -> None:
        """Record the messages a read of this pass returned. The first reading of a message wins.
        A closed pass records nothing."""
        if not self._open:
            return
        for message in messages:
            self._observed.setdefault(message.id, message)

    def is_observed(self, message_id: str) -> bool:
        return self._open and message_id in self._observed

    def message_of(self, message_id: str) -> MailMessage | None:
        """The first reading of a message (its sender, subject and labels), or None when it was not
        observed. A chat write shows the sender and subject from it (D-091)."""
        if not self._open:
            return None
        return self._observed.get(message_id)

    def labels_before(self, message_id: str) -> tuple[str, ...] | None:
        """The label ids of the first reading of a message, or None when it was not observed."""
        message = self.message_of(message_id)
        return None if message is None else message.label_ids

    def resolve_labels(self, labels: Mapping[str, str]) -> None:
        """Keep the ids of the labels the rules name (name to id, from ``list_labels``). A rule
        label that Gmail does not have stays unresolved, so nothing is written with it (D-080)."""
        if not self._open:
            return
        self._own_label_ids = frozenset(
            label_id for name, label_id in labels.items() if name in self._rule_labels
        )

    def own_label_ids(self) -> frozenset[str]:
        return self._own_label_ids if self._open else frozenset()

    def close(self) -> None:
        self._open = False
        self._observed = {}
        self._own_label_ids = frozenset()


class MailPasses:
    """Holds the one open pass, if any."""

    def __init__(self) -> None:
        self._current: MailPass | None = None

    def open(self, rule_labels: Iterable[str]) -> MailPass:
        if self._current is not None and self._current.is_open:
            raise PassAlreadyOpenError("a mail pass is already open")
        self._current = MailPass(frozenset(rule_labels))
        return self._current

    def current(self) -> MailPass | None:
        if self._current is None or not self._current.is_open:
            return None
        return self._current

    def labels_before(self, message_id: str) -> tuple[str, ...] | None:
        current = self.current()
        return None if current is None else current.labels_before(message_id)

    def message_of(self, message_id: str) -> MailMessage | None:
        current = self.current()
        return None if current is None else current.message_of(message_id)

    def close(self) -> None:
        if self._current is not None:
            self._current.close()
        self._current = None
