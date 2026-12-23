import { describe, expect, it } from "vitest";
import { formatSummaryTime, parseSummaryData, staleText } from "./model";

const FULL = {
  id: 3,
  created_at: "2026-12-23T12:00:00+00:00",
  status: "done",
  text: "Good morning.",
  sections: {
    dates: {
      items: [{ time: "10:00", title: "Standup", meet: true }, { title: 5 }],
      total: 1,
      stale: true,
      stale_reason: "read_failed",
    },
    mail: { items: [{ sender: "Bank", subject: "<img onerror>", snippet: "x" }], total: 1, stale: false, stale_reason: null },
    todos: { items: [{ name: "Pay", project: null, status: "pending" }], total: 1, stale: false, stale_reason: null },
    cleanup: { read: 2, trashed: 1, labeled: 0, doubtful: 3, questions: 1, stale: false, stale_reason: null },
    news: {
      topics: [{ name: "Tennis", error: null, headlines: [{ title: "Final", source: "example.com" }, 7] }, 4],
      stale: false,
      stale_reason: null,
    },
  },
  fallback: true,
  quota_before: { five_hour_pct: 16, seven_day_pct: 4 },
  quota_after: { five_hour_pct: 18.5, seven_day_pct: null },
  stale_sections: [{ section: "dates", reason: "read_failed" }],
  reason: null,
};

describe("parseSummaryData", () => {
  it("reads a finished summary with its five sections and drops malformed items", () => {
    const data = parseSummaryData(FULL);

    expect(data.status).toBe("done");
    expect(data.id).toBe(3);
    expect(data.text).toBe("Good morning.");
    expect(data.fallback).toBe(true);
    expect(data.quota_after).toEqual({ five_hour_pct: 18.5, seven_day_pct: null });
    expect(data.stale_sections).toEqual([{ section: "dates", reason: "read_failed" }]);
    expect(data.sections?.dates.items).toEqual([{ time: "10:00", title: "Standup", meet: true }]);
    expect(data.sections?.dates.stale).toBe(true);
    expect(data.sections?.dates.stale_reason).toBe("read_failed");
    expect(data.sections?.mail.items[0]?.subject).toBe("<img onerror>");
    expect(data.sections?.cleanup.doubtful).toBe(3);
    expect(data.sections?.news.topics).toEqual([
      { name: "Tennis", error: null, headlines: [{ title: "Final", url: null, source: "example.com" }] },
    ]);
  });

  it("reads a summary before the first one as none, with no sections", () => {
    const data = parseSummaryData({ id: null, status: "none", sections: null, stale_sections: [] });

    expect(data.status).toBe("none");
    expect(data.id).toBeNull();
    expect(data.sections).toBeNull();
    expect(data.text).toBeNull();
  });

  it("reads anything that is not a summary as none, never throwing", () => {
    expect(parseSummaryData(null).status).toBe("none");
    expect(parseSummaryData("nope").status).toBe("none");
    expect(parseSummaryData({ status: "exploded" }).status).toBe("none");
  });

  it("gives a missing section empty items and not stale", () => {
    const data = parseSummaryData({ status: "done", sections: { news: "bad" } });

    expect(data.sections?.dates).toEqual({ items: [], total: 0, stale: false, stale_reason: null });
    expect(data.sections?.news.topics).toEqual([]);
  });

  it("keeps a failed summary with its reason", () => {
    const data = parseSummaryData({ status: "failed", reason: "error" });

    expect(data.status).toBe("failed");
    expect(data.reason).toBe("error");
  });
});

describe("formatSummaryTime", () => {
  it("shows the PC's local HH:MM of the timestamp", () => {
    const iso = new Date(2026, 11, 23, 7, 5).toISOString();

    expect(formatSummaryTime(iso)).toBe("07:05");
  });

  it("is null for no timestamp or a bad one", () => {
    expect(formatSummaryTime(null)).toBeNull();
    expect(formatSummaryTime("not a date")).toBeNull();
  });
});

describe("staleText", () => {
  it("says the read failed and shows the code in words", () => {
    expect(staleText("read_failed")).toBe("Could not be read (read failed): this shows the last data Jarvis had.");
    expect(staleText(null)).toBe("Could not be read (failed): this shows the last data Jarvis had.");
  });
});

describe("parseSummaryData: links and informational mail", () => {
  it("keeps a headline's url as text, or null when it has none", () => {
    const data = parseSummaryData({
      status: "done",
      sections: {
        news: {
          topics: [
            {
              name: "Tennis",
              error: null,
              headlines: [
                { title: "With link", url: "https://example.com/a", source: "example.com" },
                { title: "Without", source: "example.com" },
              ],
            },
          ],
        },
      },
    });

    expect(data.sections?.news.topics[0]?.headlines).toEqual([
      { title: "With link", url: "https://example.com/a", source: "example.com" },
      { title: "Without", url: null, source: "example.com" },
    ]);
  });

  it("reads the informational mail list and drops malformed entries", () => {
    const data = parseSummaryData({
      status: "done",
      informational: [{ sender: "Shop", subject: "Sale", date: "2026-12-23T09:30:00+00:00" }, 4],
    });

    expect(data.informational).toEqual([
      { sender: "Shop", subject: "Sale", date: "2026-12-23T09:30:00+00:00" },
    ]);
  });

  it("reads no informational mail when the summary has none", () => {
    expect(parseSummaryData({ status: "none" }).informational).toEqual([]);
  });
});
