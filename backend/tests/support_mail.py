"""Shared helpers for the mail tests (test_mail_production.py, test_mail_injection.py).

A real ``ToolFilter`` over the real catalog, with an in-memory store for the observed resources
and a ``MailPasses`` that the test opens or leaves closed.
"""

import datetime as dt
from dataclasses import dataclass
from datetime import UTC, datetime

from jarvis.config.schemas import Capabilities, CapabilityRelease, Releases, Sandbox
from jarvis.mail.model import MailMessage
from jarvis.mail.passes import MailPasses
from jarvis.tools.catalog import CATALOG
from jarvis.tools.filter import ToolFilter
from jarvis.tools.model import Context, ExactBudget, FilterContext, Profile, ToolCall
from jarvis.tools.provenance import Provenance

G = "mcp__claude_ai_Gmail__"
OBSERVED = "msg-observed"
OUTSIDE = "msg-outside"
OWN_LABEL = "Label_41"
ROOT = "aaaaaaaabbbbccccddddeeeeeeeeeeee"
SANDBOX = Sandbox(notion_root=ROOT, gmail_label="jarvis-test")


@dataclass
class Store:
    """Same contract as the observed-resources repositories (add/has)."""

    rows: set[tuple[str, str]]

    def add(self, resource_type: str, resource_id: str, source_tool: str) -> bool:
        if (resource_type, resource_id) in self.rows:
            return False
        self.rows.add((resource_type, resource_id))
        return True

    def has(self, resource_type: str, resource_id: str) -> bool:
        return (resource_type, resource_id) in self.rows


def releases(*, mail: bool) -> Releases:
    if not mail:
        return Releases()
    released = CapabilityRelease(released=True, date=dt.date(2026, 12, 22), decision="D-028")
    return Releases(capabilities=Capabilities(mail=released))


def gate(
    *, mail: bool = True, passes: MailPasses | None = None, staging_observed: bool = True
) -> ToolFilter:
    """The filter. In staging ``OBSERVED`` is a sandbox message; in production it is not known
    unless the open pass observed it."""
    staging_rows = {("gmail_message", OBSERVED)} if staging_observed else set()
    provenance = Provenance(
        SANDBOX,
        Store(staging_rows),
        production_root=ROOT,
        production_observed=Store(set()),
        mail_passes=passes,
    )
    return ToolFilter(CATALOG, releases(mail=mail), provenance, lambda _c, _e: False)


def open_pass(*, observed: str | None = OBSERVED, resolved: bool = True) -> MailPasses:
    """A pass that read ``observed`` (INBOX, UNREAD) and resolved ``ESEN`` to ``OWN_LABEL``."""
    passes = MailPasses()
    mail_pass = passes.open(["ESEN"])
    if observed is not None:
        mail_pass.observe(
            [
                MailMessage(
                    id=observed,
                    thread_id="thr-1",
                    sender="a@example.edu",
                    sender_domain="example.edu",
                    display_name="",
                    subject="Hola",
                    snippet="Texto",
                    date=datetime(2026, 12, 21, tzinfo=UTC),
                    label_ids=("INBOX", "UNREAD"),
                )
            ]
        )
    if resolved:
        mail_pass.resolve_labels({"ESEN": OWN_LABEL, "Personal": "Label_7"})
    return passes


def mail_message(message_id: str, labels: tuple[str, ...] = ("INBOX", "UNREAD")) -> MailMessage:
    """A message of the mail pass, read as a Gmail search would return it."""
    return MailMessage(
        id=message_id,
        thread_id="thr-" + message_id,
        sender="a@example.edu",
        sender_domain="example.edu",
        display_name="",
        subject="Hola",
        snippet="Texto",
        date=datetime(2026, 12, 21, tzinfo=UTC),
        label_ids=labels,
    )


def chat(profile: Profile) -> FilterContext:
    return FilterContext(Context.CHAT, profile, None)


def exact(profile: Profile, *calls: ToolCall) -> FilterContext:
    return FilterContext(Context.EXACT, profile, ExactBudget(calls))


def call(name: str, **args: object) -> ToolCall:
    """A Gmail call by its short name, for example ``call("trash_message", messageId=...)``."""
    return ToolCall(G + name, dict(args))
