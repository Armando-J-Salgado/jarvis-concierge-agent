// The daily summary as the backend sends it (`backend/src/jarvis/summary/README.md`): GET /summary,
// and the body of the `summary` panel event. Every text is plain text: the view shows it as text,
// never as HTML (D-051, plan § 5). Malformed items are dropped one by one, and anything missing
// reads as empty, so a summary from another version never breaks the dashboard.

export type SummaryStatus = "none" | "running" | "done" | "failed";

/** The five sections, in their fixed order (D-095). */
export const SECTION_ORDER = ["dates", "mail", "todos", "cleanup", "news"] as const;
export type SectionName = (typeof SECTION_ORDER)[number];

export interface SectionFlags {
  stale: boolean;
  /** A fixed code ("read_failed", "unreadable", "failed", "error", …) when the read failed. */
  stale_reason: string | null;
}

export interface EventItem {
  /** "HH:MM" or "all day". */
  time: string;
  title: string;
  meet: boolean;
}

export interface MailItem {
  sender: string;
  subject: string;
  snippet: string;
}

export interface TodoItem {
  name: string;
  project: string | null;
  status: string;
}

export interface Headline {
  title: string;
  /** The link of the headline, for the detail view only; null when the summary has none. */
  url: string | null;
  source: string;
}

export interface InformationalItem {
  sender: string;
  subject: string;
  /** ISO timestamp of the mail. */
  date: string;
}

export interface Topic {
  name: string;
  error: string | null;
  headlines: Headline[];
}

export interface DatesSection extends SectionFlags {
  items: EventItem[];
  total: number;
}

export interface MailSection extends SectionFlags {
  items: MailItem[];
  total: number;
}

export interface TodosSection extends SectionFlags {
  items: TodoItem[];
  total: number;
}

export interface CleanupSection extends SectionFlags {
  read: number;
  trashed: number;
  labeled: number;
  doubtful: number;
  questions: number;
}

export interface NewsSection extends SectionFlags {
  topics: Topic[];
}

export interface SummarySections {
  dates: DatesSection;
  mail: MailSection;
  todos: TodosSection;
  cleanup: CleanupSection;
  news: NewsSection;
}

export interface QuotaSnapshot {
  five_hour_pct: number | null;
  seven_day_pct: number | null;
}

export interface StaleSection {
  section: string;
  reason: string;
}

export interface SummaryData {
  id: number | null;
  /** ISO timestamp, or null before the first summary. */
  created_at: string | null;
  status: SummaryStatus;
  text: string | null;
  /** The five sections, or null while the summary has none (before the first, or running). */
  sections: SummarySections | null;
  fallback: boolean | null;
  quota_before: QuotaSnapshot | null;
  quota_after: QuotaSnapshot | null;
  stale_sections: StaleSection[];
  /** The informational mail of today (D-096), for the user only: never sent to the model. */
  informational: InformationalItem[];
  reason: string | null;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function text(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

function nullableText(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function count(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

function list(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function flags(value: Record<string, unknown>): SectionFlags {
  return {
    stale: value["stale"] === true,
    stale_reason: nullableText(value["stale_reason"]),
  };
}

function parseEvent(value: unknown): EventItem | null {
  if (!isRecord(value) || typeof value["title"] !== "string") {
    return null;
  }
  return {
    time: text(value["time"]),
    title: value["title"],
    meet: value["meet"] === true,
  };
}

function parseMailItem(value: unknown): MailItem | null {
  if (!isRecord(value)) {
    return null;
  }
  return {
    sender: text(value["sender"]),
    subject: text(value["subject"]),
    snippet: text(value["snippet"]),
  };
}

function parseTodo(value: unknown): TodoItem | null {
  if (!isRecord(value) || typeof value["name"] !== "string") {
    return null;
  }
  return {
    name: value["name"],
    project: nullableText(value["project"]),
    status: text(value["status"]),
  };
}

function parseHeadline(value: unknown): Headline | null {
  if (!isRecord(value) || typeof value["title"] !== "string") {
    return null;
  }
  return { title: value["title"], url: nullableText(value["url"]), source: text(value["source"]) };
}

function parseInformational(value: unknown): InformationalItem | null {
  if (!isRecord(value)) {
    return null;
  }
  return { sender: text(value["sender"]), subject: text(value["subject"]), date: text(value["date"]) };
}

function parseTopic(value: unknown): Topic | null {
  if (!isRecord(value) || typeof value["name"] !== "string") {
    return null;
  }
  return {
    name: value["name"],
    error: nullableText(value["error"]),
    headlines: list(value["headlines"]).map(parseHeadline).filter((h): h is Headline => h !== null),
  };
}

function parseSection<T>(raw: unknown, read: (section: Record<string, unknown>) => T): T {
  return read(isRecord(raw) ? raw : {});
}

function parseSections(raw: unknown): SummarySections | null {
  if (!isRecord(raw)) {
    return null;
  }
  return {
    dates: parseSection(raw["dates"], (s) => {
      const items = list(s["items"]).map(parseEvent).filter((e): e is EventItem => e !== null);
      return { ...flags(s), items, total: count(s["total"]) };
    }),
    mail: parseSection(raw["mail"], (s) => {
      const items = list(s["items"]).map(parseMailItem).filter((m): m is MailItem => m !== null);
      return { ...flags(s), items, total: count(s["total"]) };
    }),
    todos: parseSection(raw["todos"], (s) => {
      const items = list(s["items"]).map(parseTodo).filter((t): t is TodoItem => t !== null);
      return { ...flags(s), items, total: count(s["total"]) };
    }),
    cleanup: parseSection(raw["cleanup"], (s) => ({
      ...flags(s),
      read: count(s["read"]),
      trashed: count(s["trashed"]),
      labeled: count(s["labeled"]),
      doubtful: count(s["doubtful"]),
      questions: count(s["questions"]),
    })),
    news: parseSection(raw["news"], (s) => ({
      ...flags(s),
      topics: list(s["topics"]).map(parseTopic).filter((t): t is Topic => t !== null),
    })),
  };
}

function parseQuota(value: unknown): QuotaSnapshot | null {
  if (!isRecord(value)) {
    return null;
  }
  const pct = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
  return { five_hour_pct: pct(value["five_hour_pct"]), seven_day_pct: pct(value["seven_day_pct"]) };
}

function parseStale(value: unknown): StaleSection[] {
  return list(value)
    .filter(isRecord)
    .filter((item) => typeof item["section"] === "string")
    .map((item) => ({ section: String(item["section"]), reason: text(item["reason"], "error") }));
}

const STATUSES: readonly string[] = ["none", "running", "done", "failed"];

/** Reads GET /summary or a `summary` panel payload. Anything unknown reads as no summary. */
export function parseSummaryData(raw: unknown): SummaryData {
  const data = isRecord(raw) ? raw : {};
  const status = typeof data["status"] === "string" && STATUSES.includes(data["status"])
    ? (data["status"] as SummaryStatus)
    : "none";
  const id = data["id"];
  return {
    id: typeof id === "number" && Number.isFinite(id) ? id : null,
    created_at: nullableText(data["created_at"]),
    status,
    text: nullableText(data["text"]),
    sections: parseSections(data["sections"]),
    fallback: typeof data["fallback"] === "boolean" ? data["fallback"] : null,
    quota_before: parseQuota(data["quota_before"]),
    quota_after: parseQuota(data["quota_after"]),
    stale_sections: parseStale(data["stale_sections"]),
    informational: list(data["informational"])
      .map(parseInformational)
      .filter((item): item is InformationalItem => item !== null),
    reason: nullableText(data["reason"]),
  };
}

/** "HH:MM" in the PC's zone for an ISO timestamp, or null when it is not a date. */
export function formatSummaryTime(iso: string | null): string | null {
  if (iso === null) {
    return null;
  }
  const when = new Date(iso);
  if (Number.isNaN(when.getTime())) {
    return null;
  }
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(when.getHours())}:${pad(when.getMinutes())}`;
}

/** The sentence of a section whose read failed, from its fixed code. */
export function staleText(reason: string | null): string {
  const why = reason === null ? "failed" : reason.replace(/_/g, " ");
  return `Could not be read (${why}): this shows the last data Jarvis had.`;
}
