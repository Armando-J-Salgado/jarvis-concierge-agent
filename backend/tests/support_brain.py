"""Helpers for the brain tests: a real ``ToolFilter`` over an in-memory store.

A plain module (not conftest) so that tests can import ``FilterKit`` and friends.
"""

from dataclasses import dataclass

from jarvis.config.schemas import Releases, Sandbox
from jarvis.tools.catalog import CATALOG
from jarvis.tools.filter import ToolFilter
from jarvis.tools.provenance import Provenance

STAGING_SANDBOX = Sandbox(calendar_id="sandbox-cal", gmail_label="jarvis-test")


class InMemoryObserved:
    """Same contract as ``ObservedResourcesRepository`` (add/has), without SQLite."""

    def __init__(self) -> None:
        self.rows: set[tuple[str, str]] = set()

    def add(self, resource_type: str, resource_id: str, source_tool: str) -> bool:
        if (resource_type, resource_id) in self.rows:
            return False
        self.rows.add((resource_type, resource_id))
        return True

    def has(self, resource_type: str, resource_id: str) -> bool:
        return (resource_type, resource_id) in self.rows


@dataclass
class FilterKit:
    tool_filter: ToolFilter
    provenance: Provenance
    observed: InMemoryObserved


def build_filter_kit(sandbox: Sandbox | None = STAGING_SANDBOX) -> FilterKit:
    """Build the filter with the real catalog; no event is ever owned by Jarvis here."""
    observed = InMemoryObserved()
    provenance = Provenance(sandbox, observed)
    tool_filter = ToolFilter(CATALOG, Releases(), provenance, lambda _calendar, _event_id: False)
    return FilterKit(tool_filter=tool_filter, provenance=provenance, observed=observed)
