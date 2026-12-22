// The News panel data as the backend sends it (`news/service.py`: `panel_data`; the same shape
// comes from GET /news and from the `panel` event with panel "news"). The headlines are web text:
// they are shown as plain text and their links go through `safeHref` (D-069). Malformed headlines
// and topics are dropped one by one.

export interface Headline {
  title: string;
  url: string;
  /** The host of the outlet, without "www." (e.g. "example.com"). */
  source: string;
}

export interface Topic {
  name: string;
  /** A fixed code ("read_failed", "unreadable") when this topic could not be read; else null. */
  error: string | null;
  headlines: Headline[];
}

export interface NewsData {
  /** ISO timestamp of the last Refresh that worked, or null before the first one. */
  updated_at: string | null;
  /** In the order of the interests file of the last read. */
  topics: Topic[];
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isHeadline(value: unknown): value is Headline {
  return (
    isRecord(value) &&
    typeof value["title"] === "string" &&
    typeof value["url"] === "string" &&
    typeof value["source"] === "string"
  );
}

function toTopic(value: unknown): Topic | null {
  if (!isRecord(value) || typeof value["name"] !== "string") {
    return null;
  }
  const headlines = Array.isArray(value["headlines"]) ? value["headlines"] : [];
  return {
    name: value["name"],
    error: typeof value["error"] === "string" ? value["error"] : null,
    headlines: headlines.filter(isHeadline),
  };
}

/** Reads a panel payload. Anything that is not an object reads as a panel never read. */
export function parseNewsData(raw: unknown): NewsData {
  const data = isRecord(raw) ? raw : {};
  const updated = data["updated_at"];
  const topics = Array.isArray(data["topics"]) ? data["topics"] : [];
  return {
    updated_at: typeof updated === "string" ? updated : null,
    topics: topics.map(toTopic).filter((topic): topic is Topic => topic !== null),
  };
}
