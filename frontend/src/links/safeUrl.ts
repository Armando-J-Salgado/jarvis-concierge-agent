/**
 * The `href` of a link the backend sends (Meet, the calendar event, a headline), or null when it
 * is not a plain web address. Only `http:` and `https:` pass (D-069): `javascript:`, `data:` and
 * relative paths are shown as text instead. React escapes the text; no HTML is ever injected.
 */
export function safeHref(raw: string | null | undefined): string | null {
  if (typeof raw !== "string" || raw.trim() === "") {
    return null;
  }
  let url: URL;
  try {
    url = new URL(raw.trim());
  } catch {
    return null;
  }
  return url.protocol === "http:" || url.protocol === "https:" ? url.href : null;
}
