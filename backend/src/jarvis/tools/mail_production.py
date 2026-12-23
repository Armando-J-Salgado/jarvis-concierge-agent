"""The Gmail writes that production admits (D-079), decided in code.

Only these are admitted, and only on a message the open mail pass observed (the pass is in
``mail/passes.py``):

- ``trash_message`` and ``untrash_message``;
- ``update_message_labels`` that removes only ``UNREAD`` or adds ``UNREAD``, or adds ``INBOX`` as
  part of an undo (the INBOX rule is a guard in ``guards.py``, and it runs before this check);
- ``label_message`` and ``unlabel_message`` with the ids of the user's own labels that the rules
  name (resolved in the pass).

Every other Gmail write is refused: thread writes, ``create_label``, system labels and categories,
and any label that is not a rule label. Outside an open pass nothing is written, except the
inverse of an action Jarvis executed (D-086): an undo batch (``undo=True``) admits the same kinds of
write without a pass, and the filter has already limited it to the calls that the undo listed. A
trash is never an undo write. Reasons are fixed English sentences and never carry a value of the
input (D-050).
"""

from collections.abc import Mapping
from typing import Any

from jarvis.mail.model import INBOX, UNREAD
from jarvis.mail.passes import MailPass
from jarvis.tools.model import Decision, ToolCall, allow, deny
from jarvis.tools.names import (
    GMAIL_LABEL_MESSAGE,
    GMAIL_TRASH_MESSAGE,
    GMAIL_UNLABEL_MESSAGE,
    GMAIL_UNTRASH_MESSAGE,
    GMAIL_UPDATE_MESSAGE_LABELS,
)

_ADMITTED_ADD = frozenset({UNREAD, INBOX})
_ADMITTED_REMOVE = frozenset({UNREAD})
_MESSAGE_WRITES = frozenset(
    {
        GMAIL_TRASH_MESSAGE,
        GMAIL_UNTRASH_MESSAGE,
        GMAIL_UPDATE_MESSAGE_LABELS,
        GMAIL_LABEL_MESSAGE,
        GMAIL_UNLABEL_MESSAGE,
    }
)

_NO_TRIAGE_RUN = "production mail writes need an open triage pass"
_NOT_OBSERVED = "the message was not read in the open triage pass"
_NOT_ADMITTED = "this Gmail write is not admitted in production"
_BAD_LABELS = "production label writes only use the labels of the rules"
_BAD_LIST = "label list is malformed"
_BAD_UPDATE = "production may only mark a message read or unread, or restore it to the inbox"
_NO_MESSAGE_ID = "a Gmail message write needs a message id"


def production_mail_decision(
    call: ToolCall, mail_pass: MailPass | None, *, undo: bool = False
) -> Decision:
    """Whether a Gmail write may run in production (D-079, D-086). ``mail_pass``: the open pass or
    None. ``undo``: the call is listed by an undo batch, so it needs no pass."""
    if call.name not in _MESSAGE_WRITES:
        return deny(_NOT_ADMITTED, "profile")
    if undo:
        return _undo_decision(call)
    if mail_pass is None or not mail_pass.is_open:
        return deny(_NO_TRIAGE_RUN, "profile")
    message_id = call.input.get("messageId")
    if not isinstance(message_id, str) or not mail_pass.is_observed(message_id):
        return deny(_NOT_OBSERVED, "profile")
    if call.name in (GMAIL_TRASH_MESSAGE, GMAIL_UNTRASH_MESSAGE):
        return allow("production message write on an observed message")
    if call.name == GMAIL_UPDATE_MESSAGE_LABELS:
        return _update_decision(call.input)
    return _label_decision(call.input, mail_pass)


def _undo_decision(call: ToolCall) -> Decision:
    """An undo write (D-086): a restore of a trash, or the label and read state an action changed.
    The message is the one the action recorded, because the undo batch lists nothing else."""
    if call.name == GMAIL_TRASH_MESSAGE:
        return deny(_NOT_ADMITTED, "profile")
    if not isinstance(call.input.get("messageId"), str):
        return deny(_NO_MESSAGE_ID, "profile")
    if call.name == GMAIL_UNTRASH_MESSAGE:
        return allow("production undo of a trash")
    if call.name == GMAIL_UPDATE_MESSAGE_LABELS:
        return _update_decision(call.input)
    labels = _label_list(call.input.get("labelIds"))
    if not labels:
        return deny(_BAD_LABELS, "profile")
    return allow("production undo of a label write")


def _update_decision(tool_input: Mapping[str, Any]) -> Decision:
    added = _label_list(tool_input.get("addLabelIds"))
    removed = _label_list(tool_input.get("removeLabelIds"))
    if added is None or removed is None:
        return deny(_BAD_LIST, "profile")
    if not added and not removed:
        return deny(_BAD_UPDATE, "profile")
    if not set(added) <= _ADMITTED_ADD or not set(removed) <= _ADMITTED_REMOVE:
        return deny(_BAD_UPDATE, "profile")
    return allow("production label update: read state or inbox restore")


def _label_decision(tool_input: Mapping[str, Any], mail_pass: MailPass) -> Decision:
    labels = _label_list(tool_input.get("labelIds"))
    if not labels:
        return deny(_BAD_LABELS, "profile")
    if not set(labels) <= mail_pass.own_label_ids():
        return deny(_BAD_LABELS, "profile")
    return allow("production label write with a rule label on an observed message")


def _label_list(value: object) -> list[str] | None:
    """A list of strings, or None when the value is malformed. An absent value is an empty list."""
    if value is None:
        return []
    if not isinstance(value, list | tuple) or not all(isinstance(item, str) for item in value):
        return None
    return list(value)
