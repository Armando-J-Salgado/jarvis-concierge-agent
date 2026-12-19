import { describe, expect, it } from "vitest";
import { changesText, formatUpdatedAt, parseTodosData } from "./model";

const GOOD = {
  id: "a",
  name: "Pagar luz",
  project: "Casa",
  status: "in_progress",
  end_estimated: "2026-12-17",
  overdue: true,
  url: "https://app.notion.com/p/a",
  pending_sync: false,
};

describe("parseTodosData", () => {
  it("reads a well-formed panel", () => {
    const data = parseTodosData({
      today: [GOOD],
      tomorrow: [],
      updated_at: "2026-12-17T14:05:00Z",
      pending_sync: 2,
      stale: true,
      sources_configured: false,
    });

    expect(data).toEqual({
      today: [GOOD],
      tomorrow: [],
      updated_at: "2026-12-17T14:05:00Z",
      pending_sync: 2,
      stale: true,
      sources_configured: false,
    });
  });

  it("drops a malformed item and keeps the rest", () => {
    const data = parseTodosData({
      today: [GOOD, { ...GOOD, id: "b", status: "archived" }, { ...GOOD, id: "c", overdue: "yes" }, null],
    });

    expect(data.today.map((item) => item.id)).toEqual(["a"]);
  });

  it("reads anything that is not a panel as an empty panel", () => {
    expect(parseTodosData(null)).toEqual({
      today: [],
      tomorrow: [],
      updated_at: null,
      pending_sync: 0,
      stale: false,
      sources_configured: true,
    });
    expect(parseTodosData({ today: "x", pending_sync: "3" }).today).toEqual([]);
  });
});

describe("formatUpdatedAt", () => {
  it("shows the local time as HH:MM with two digits", () => {
    const iso = new Date(2026, 11, 17, 9, 5).toISOString();

    expect(formatUpdatedAt(iso)).toBe("09:05");
  });

  it("has no text before a read or for a bad date", () => {
    expect(formatUpdatedAt(null)).toBeNull();
    expect(formatUpdatedAt("not a date")).toBeNull();
  });
});

describe("changesText", () => {
  it("uses the singular for one change", () => {
    expect(changesText(0)).toBe("0 changes to sync");
    expect(changesText(1)).toBe("1 change to sync");
    expect(changesText(3)).toBe("3 changes to sync");
  });
});

describe("parseTodosData: original_status", () => {
  it("keeps a valid original status and drops an item whose original is not a status", () => {
    const data = parseTodosData({
      today: [
        { ...GOOD, id: "a", status: "finished", pending_sync: true, original_status: "pending" },
        { ...GOOD, id: "b", original_status: "archived" },
      ],
    });

    expect(data.today.map((item) => item.id)).toEqual(["a"]);
    expect(data.today[0]?.original_status).toBe("pending");
  });

  it("reads an item without the field as having no original", () => {
    expect(parseTodosData({ today: [GOOD] }).today[0]?.original_status).toBeUndefined();
  });
});
