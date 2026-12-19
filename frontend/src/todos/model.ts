// The TO-DOs panel data as the backend sends it (`todos/service.py`: `panel_data` and
// `_panel_item`; the same shape comes from GET /todos and from the `panel` event with
// panel "todos"). Malformed items are dropped one by one, so one bad row never breaks the panel.

export type TodoStatus = "pending" | "in_progress" | "finished";

export interface TodoItem {
  id: string;
  name: string;
  project: string | null;
  status: TodoStatus;
  end_estimated: string | null;
  overdue: boolean;
  url: string;
  pending_sync: boolean;
  /** Only while a change waits to sync: the status Notion has (D-062). */
  original_status?: TodoStatus;
}

export interface TodosData {
  today: TodoItem[];
  tomorrow: TodoItem[];
  /** ISO timestamp of the last Refresh that worked, or null before the first one. */
  updated_at: string | null;
  pending_sync: number;
  /** A read that failed after a good one (the panel keeps the last good read). */
  stale: boolean;
  /** False when the profile has no Notion sources or lacks one of the two bases (F-02). */
  sources_configured: boolean;
}

const STATUSES: readonly string[] = ["pending", "in_progress", "finished"];

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isTodoItem(value: unknown): value is TodoItem {
  return (
    isRecord(value) &&
    typeof value["id"] === "string" &&
    typeof value["name"] === "string" &&
    (value["project"] === null || typeof value["project"] === "string") &&
    typeof value["status"] === "string" &&
    STATUSES.includes(value["status"]) &&
    (value["end_estimated"] === null || typeof value["end_estimated"] === "string") &&
    typeof value["overdue"] === "boolean" &&
    typeof value["url"] === "string" &&
    typeof value["pending_sync"] === "boolean" &&
    (value["original_status"] === undefined ||
      (typeof value["original_status"] === "string" && STATUSES.includes(value["original_status"])))
  );
}

function items(value: unknown): TodoItem[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value.filter(isTodoItem);
}

/** Reads a panel payload. Anything that is not an object reads as an empty panel. */
export function parseTodosData(raw: unknown): TodosData {
  const data = isRecord(raw) ? raw : {};
  const updated = data["updated_at"];
  const pending = data["pending_sync"];
  return {
    today: items(data["today"]),
    tomorrow: items(data["tomorrow"]),
    updated_at: typeof updated === "string" ? updated : null,
    pending_sync: typeof pending === "number" && Number.isFinite(pending) ? pending : 0,
    stale: data["stale"] === true,
    sources_configured: data["sources_configured"] !== false,
  };
}

/** "HH:MM" in the local zone of the PC, or null when there is no valid time. */
export function formatUpdatedAt(iso: string | null): string | null {
  if (iso === null) {
    return null;
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return null;
  }
  const hours = String(date.getHours()).padStart(2, "0");
  const minutes = String(date.getMinutes()).padStart(2, "0");
  return `${hours}:${minutes}`;
}

/** The counter text of the sync control. */
export function changesText(count: number): string {
  return `${count} ${count === 1 ? "change" : "changes"} to sync`;
}
