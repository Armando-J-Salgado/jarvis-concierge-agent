// The mail data as the backend sends it: GET /mail and the `panel` event "mail" (the last triage
// pass, `mail/service.py`: `panel_data`), and GET /mail/cleanup, its messages page and the `panel`
// event "mail_cleanup" (`mail/cleanup.py`: `panel_data`). Read tolerantly: a malformed run, item or
// field is dropped or takes its empty value, never a crash. Sender and subject are plain text.

export type CleanupCategory = "promotions" | "social" | "updates" | "primary";
export type CleanupAction = "trash" | "read" | "label" | "none";
export type CleanupResult = "done" | "gone" | "failed";
export type CleanupRunStatus =
  | "none"
  | "simulating"
  | "simulated"
  | "paused"
  | "approved"
  | "executing"
  | "executed"
  | "failed";
/** The phase a paused or failed run stopped in: the simulation or the execution. */
export type CleanupPhase = "simulate" | "execute" | null;
export type CleanupPauseReason = "quota" | "page_error" | "restart" | "error" | null;

/** D-088 order: the one the cleanup view shows, top to bottom. */
export const CLEANUP_CATEGORIES: readonly CleanupCategory[] = [
  "promotions",
  "social",
  "updates",
  "primary",
];

export const CATEGORY_NAMES: Record<CleanupCategory, string> = {
  promotions: "Promotions",
  social: "Social",
  updates: "Updates",
  primary: "Primary",
};

export const CLEANUP_ACTIONS: readonly CleanupAction[] = ["trash", "read", "label", "none"];

export type ActionCounts = Record<CleanupAction, number>;

export interface CleanupBatch {
  batch_id: string;
  /** "executed" (can be undone), "undone", "undo_failed" or "failed". */
  status: string;
  changes: number;
  created_at: string;
}

export interface CleanupRun {
  category: CleanupCategory;
  status: CleanupRunStatus;
  phase: CleanupPhase;
  pause_reason: CleanupPauseReason;
  /** Messages by planned action, without the excluded ones. */
  counts: ActionCounts;
  excluded: number;
  /** The counts the user approved, or null before the approval. */
  approved: ActionCounts | null;
  results: Record<CleanupResult, number>;
  batches: CleanupBatch[];
}

export interface CleanupData {
  updated_at: string | null;
  /** False in production until `mail` is released (D-028): the executions are refused. */
  writes_allowed: boolean;
  runs: CleanupRun[];
}

export interface CleanupMessage {
  id: string;
  sender: string;
  subject: string;
  action: CleanupAction;
  labels: string[];
  excluded: boolean;
  result: string | null;
}

export interface CleanupPage {
  total: number;
  offset: number;
  limit: number;
  items: CleanupMessage[];
}

export interface MailSummary {
  updated_at: string | null;
  status: string;
  counts: Record<"read" | "trashed" | "labeled" | "doubtful" | "important", number>;
  more: boolean;
  missing_labels: string[];
}

type Dict = Record<string, unknown>;

function isRecord(value: unknown): value is Dict {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const str = (value: unknown): string => (typeof value === "string" ? value : "");
const num = (value: unknown): number =>
  typeof value === "number" && Number.isFinite(value) ? value : 0;
const strOrNull = (value: unknown): string | null => (typeof value === "string" ? value : null);

function oneOf<T extends string>(value: unknown, allowed: readonly T[]): T | null {
  return typeof value === "string" && (allowed as readonly string[]).includes(value)
    ? (value as T)
    : null;
}

const RUN_STATUSES: readonly CleanupRunStatus[] = [
  "none",
  "simulating",
  "simulated",
  "paused",
  "approved",
  "executing",
  "executed",
  "failed",
];

function actionCounts(value: unknown): ActionCounts {
  const source = isRecord(value) ? value : {};
  return { trash: num(source["trash"]), read: num(source["read"]), label: num(source["label"]), none: num(source["none"]) };
}

function resultCounts(value: unknown): Record<CleanupResult, number> {
  const source = isRecord(value) ? value : {};
  return { done: num(source["done"]), gone: num(source["gone"]), failed: num(source["failed"]) };
}

function toBatch(value: unknown): CleanupBatch | null {
  if (!isRecord(value) || typeof value["batch_id"] !== "string") {
    return null;
  }
  return {
    batch_id: value["batch_id"],
    status: str(value["status"]),
    changes: num(value["changes"]),
    created_at: str(value["created_at"]),
  };
}

function toRun(value: unknown): CleanupRun | null {
  if (!isRecord(value)) {
    return null;
  }
  const category = oneOf(value["category"], CLEANUP_CATEGORIES);
  const status = oneOf(value["status"], RUN_STATUSES);
  if (category === null || status === null) {
    return null;
  }
  const pause = oneOf(value["pause_reason"], ["quota", "page_error", "restart", "error"] as const);
  const phase = oneOf(value["phase"], ["simulate", "execute"] as const);
  const batches = Array.isArray(value["batches"]) ? value["batches"] : [];
  return {
    category,
    status,
    phase,
    pause_reason: pause,
    counts: actionCounts(value["counts"]),
    excluded: num(value["excluded"]),
    approved: isRecord(value["approved"]) ? actionCounts(value["approved"]) : null,
    results: resultCounts(value["results"]),
    batches: batches.map(toBatch).filter((batch): batch is CleanupBatch => batch !== null),
  };
}

/** Reads GET /mail/cleanup and the `mail_cleanup` panel. Malformed runs are dropped one by one. */
export function parseCleanupData(value: unknown): CleanupData {
  const source = isRecord(value) ? value : {};
  const runs = Array.isArray(source["runs"]) ? source["runs"] : [];
  return {
    updated_at: strOrNull(source["updated_at"]),
    writes_allowed: source["writes_allowed"] === true,
    runs: runs.map(toRun).filter((run): run is CleanupRun => run !== null),
  };
}

function toMessage(value: unknown): CleanupMessage | null {
  if (!isRecord(value) || typeof value["id"] !== "string") {
    return null;
  }
  return {
    id: value["id"],
    sender: str(value["sender"]),
    subject: str(value["subject"]),
    action: oneOf(value["action"], CLEANUP_ACTIONS) ?? "none",
    labels: Array.isArray(value["labels"]) ? value["labels"].filter((l): l is string => typeof l === "string") : [],
    excluded: value["excluded"] === true,
    result: strOrNull(value["result"]),
  };
}

/** Reads a page of GET /mail/cleanup/{category}/messages. */
export function parseCleanupPage(value: unknown): CleanupPage {
  const source = isRecord(value) ? value : {};
  const items = Array.isArray(source["items"]) ? source["items"] : [];
  return {
    total: num(source["total"]),
    offset: num(source["offset"]),
    limit: num(source["limit"]),
    items: items.map(toMessage).filter((item): item is CleanupMessage => item !== null),
  };
}

/** Reads GET /mail and the `mail` panel: the counts of the last triage pass. */
export function parseMailSummary(value: unknown): MailSummary {
  const source = isRecord(value) ? value : {};
  const counts = isRecord(source["counts"]) ? source["counts"] : {};
  const missing = Array.isArray(source["missing_labels"]) ? source["missing_labels"] : [];
  return {
    updated_at: strOrNull(source["updated_at"]),
    status: str(source["status"]) || "none",
    counts: {
      read: num(counts["read"]),
      trashed: num(counts["trashed"]),
      labeled: num(counts["labeled"]),
      doubtful: num(counts["doubtful"]),
      important: num(counts["important"]),
    },
    more: source["more"] === true,
    missing_labels: missing.filter((label): label is string => typeof label === "string"),
  };
}
