import { describe, expect, it } from "vitest";
import { updatedAgo } from "./updated";

const NOW = new Date("2026-12-22T15:00:00Z");

describe("updatedAgo", () => {
  it("is null before the first read", () => {
    expect(updatedAgo(null, NOW)).toBeNull();
    expect(updatedAgo("not a date", NOW)).toBeNull();
  });

  it("says just now for the first minute, and never a negative age", () => {
    expect(updatedAgo("2026-12-22T14:59:40Z", NOW)).toBe("updated just now");
    expect(updatedAgo("2026-12-22T15:00:30Z", NOW)).toBe("updated just now");
  });

  it("counts minutes, then hours, then days", () => {
    expect(updatedAgo("2026-12-22T14:55:00Z", NOW)).toBe("updated 5 min ago");
    expect(updatedAgo("2026-12-22T12:00:00Z", NOW)).toBe("updated 3 h ago");
    expect(updatedAgo("2026-12-20T15:00:00Z", NOW)).toBe("updated 2 d ago");
  });
});
