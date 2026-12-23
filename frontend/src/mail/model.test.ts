import { describe, expect, it } from "vitest";
import {
  CLEANUP_CATEGORIES,
  parseCleanupData,
  parseCleanupPage,
  parseMailSummary,
  type CleanupRun,
} from "./model";

const RUN = {
  category: "promotions",
  status: "simulated",
  phase: null,
  pause_reason: null,
  counts: { trash: 5, read: 0, label: 0, none: 2 },
  excluded: 1,
  approved: null,
  results: { done: 0, gone: 0, failed: 0 },
  batches: [{ batch_id: "b1", status: "executed", changes: 4, created_at: "2026-12-22T10:00:00+00:00" }],
};

describe("parseCleanupData", () => {
  it("reads the runs in the order received, with counts, excluded and batches", () => {
    const data = parseCleanupData({ updated_at: "2026-12-22T10:00:00+00:00", writes_allowed: false, runs: [RUN] });

    expect(data.writes_allowed).toBe(false);
    expect(data.runs).toEqual<CleanupRun[]>([
      {
        category: "promotions",
        status: "simulated",
        phase: null,
        pause_reason: null,
        counts: { trash: 5, read: 0, label: 0, none: 2 },
        excluded: 1,
        approved: null,
        results: { done: 0, gone: 0, failed: 0 },
        batches: [{ batch_id: "b1", status: "executed", changes: 4, created_at: "2026-12-22T10:00:00+00:00" }],
      },
    ]);
  });

  it("reads a missing or malformed body as no runs, never as a crash", () => {
    expect(parseCleanupData(null)).toEqual({ updated_at: null, writes_allowed: false, runs: [] });
    expect(parseCleanupData({ runs: "x" }).runs).toEqual([]);
  });

  it("drops a run with an unknown category or status, and keeps the others", () => {
    const data = parseCleanupData({
      runs: [{ ...RUN, category: "spam" }, { ...RUN, status: "weird" }, RUN],
    });

    expect(data.runs.map((run) => run.category)).toEqual(["promotions"]);
  });

  it("gives the approved counts only when the run has them", () => {
    const data = parseCleanupData({
      runs: [{ ...RUN, status: "approved", approved: { trash: 5, read: 0, label: 0, none: 2 } }],
    });

    expect(data.runs[0]?.approved).toEqual({ trash: 5, read: 0, label: 0, none: 2 });
  });

  it("lists the four categories in the order of D-088", () => {
    expect(CLEANUP_CATEGORIES).toEqual(["promotions", "social", "updates", "primary"]);
  });
});

describe("parseCleanupPage", () => {
  it("keeps the text of sender and subject as they arrive, with their state", () => {
    const page = parseCleanupPage({
      total: 1,
      offset: 0,
      limit: 50,
      items: [
        {
          id: "m1",
          sender: "shop@example.com",
          subject: "<img src=x onerror=alert(1)>",
          action: "trash",
          labels: [],
          excluded: false,
          result: null,
        },
      ],
    });

    expect(page.total).toBe(1);
    expect(page.items[0]).toEqual({
      id: "m1",
      sender: "shop@example.com",
      subject: "<img src=x onerror=alert(1)>",
      action: "trash",
      labels: [],
      excluded: false,
      result: null,
    });
  });

  it("drops an item without an id", () => {
    expect(parseCleanupPage({ total: 2, offset: 0, limit: 50, items: [{ sender: "a" }, { id: "m2", action: "read" }] }).items.map((i) => i.id)).toEqual(["m2"]);
  });
});

describe("parseMailSummary", () => {
  it("reads the counts of the last triage and the flags", () => {
    expect(
      parseMailSummary({
        updated_at: "2026-12-22T09:00:00+00:00",
        status: "done",
        counts: { read: 3, trashed: 2, labeled: 1, doubtful: 4, important: 0 },
        more: true,
        missing_labels: ["ESEN"],
      }),
    ).toEqual({
      updated_at: "2026-12-22T09:00:00+00:00",
      status: "done",
      counts: { read: 3, trashed: 2, labeled: 1, doubtful: 4, important: 0 },
      more: true,
      missing_labels: ["ESEN"],
    });
  });

  it("reads an empty summary when the body is malformed", () => {
    expect(parseMailSummary(undefined)).toEqual({
      updated_at: null,
      status: "none",
      counts: { read: 0, trashed: 0, labeled: 0, doubtful: 0, important: 0 },
      more: false,
      missing_labels: [],
    });
  });
});
