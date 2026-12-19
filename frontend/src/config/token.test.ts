import { describe, expect, it } from "vitest";
import { TOKEN_SLOT, readDashboardToken } from "./token";

function pageWithMeta(content: string | null): Document {
  const doc = document.implementation.createHTMLDocument("test");
  if (content !== null) {
    const meta = doc.createElement("meta");
    meta.setAttribute("name", "jarvis-token");
    meta.setAttribute("content", content);
    doc.head.append(meta);
  }
  return doc;
}

describe("readDashboardToken", () => {
  it("reads the token from the meta tag", () => {
    expect(readDashboardToken(pageWithMeta("abc-123"))).toBe("abc-123");
  });

  it.each([
    ["no meta tag", null],
    ["an empty content", ""],
    ["the slot that was never filled", TOKEN_SLOT],
  ])("returns null for %s", (_label, content) => {
    expect(readDashboardToken(pageWithMeta(content))).toBeNull();
  });
});
