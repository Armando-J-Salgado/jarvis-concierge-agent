/** The meta tag the backend fills with the session token (D-058). */
export const TOKEN_META_NAME = "jarvis-token";
/** What the tag holds before the token is put in (the build and the dev server both leave it). */
export const TOKEN_SLOT = "__JARVIS_SLOT__";

/** The token of this page, or null. It is read from the page only and never stored. */
export function readDashboardToken(doc: Document): string | null {
  const content = doc
    .querySelector(`meta[name="${TOKEN_META_NAME}"]`)
    ?.getAttribute("content")
    ?.trim();
  if (content === undefined || content === "" || content === TOKEN_SLOT) {
    return null;
  }
  return content;
}
