import { describe, expect, it } from "vitest";
import { safeHref } from "./safeUrl";

describe("safeHref", () => {
  it("keeps http and https addresses", () => {
    expect(safeHref("https://meet.google.com/aaa-bbbb-ccc")).toBe("https://meet.google.com/aaa-bbbb-ccc");
    expect(safeHref("http://example.com/a?b=1")).toBe("http://example.com/a?b=1");
  });

  it("refuses javascript: and data: addresses (D-069)", () => {
    expect(safeHref("javascript:alert(1)")).toBeNull();
    expect(safeHref("JavaScript:alert(1)")).toBeNull();
    expect(safeHref("data:text/html,<script>alert(1)</script>")).toBeNull();
    expect(safeHref("vbscript:msgbox(1)")).toBeNull();
    expect(safeHref("file:///C:/Windows/win.ini")).toBeNull();
  });

  it("refuses relative paths, empty values and anything that is not a URL", () => {
    expect(safeHref("/calendar/event")).toBeNull();
    expect(safeHref("example.com")).toBeNull();
    expect(safeHref("")).toBeNull();
    expect(safeHref("   ")).toBeNull();
    expect(safeHref(null)).toBeNull();
    expect(safeHref(undefined)).toBeNull();
  });
});
