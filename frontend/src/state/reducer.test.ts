import { describe, expect, it } from "vitest";
import type { DashboardEvent } from "../events/schema";
import { parseDatesData } from "../dates/model";
import { parseNewsData } from "../news/model";
import { parseSummaryData } from "../summary/model";
import { dashboardReducer, initialState, MAX_COMMAND_ERRORS, type DashboardState } from "./reducer";

const TS = "2026-12-19T15:00:00Z";

function event<T extends DashboardEvent["type"]>(
  type: T,
  payload: Extract<DashboardEvent, { type: T }>["payload"],
  commandId: string | null = "c1",
): DashboardEvent {
  return { v: 1, type, command_id: commandId, ts: TS, payload } as DashboardEvent;
}

const QUOTA = {
  five_hour_pct: 42,
  seven_day_pct: 18,
  five_hour_resets_at: 1797221400,
  seven_day_resets_at: 1797642000,
};

function apply(state: DashboardState, ...events: DashboardEvent[]): DashboardState {
  return events.reduce((current, next) => dashboardReducer(current, { type: "event", event: next }), state);
}

describe("dashboardReducer: status and text", () => {
  it("starts idle with no reply and no quota", () => {
    expect(initialState("connecting")).toMatchObject({
      connection: "connecting",
      status: { state: "idle", position: null },
      reply: "",
      quota: null,
    });
  });

  it("shows the state and the position of a queued order", () => {
    const state = apply(initialState("open"), event("status", { state: "queued", position: 2 }));

    expect(state.status).toEqual({ state: "queued", position: 2 });
  });

  it("accumulates the text deltas of one order", () => {
    const state = apply(
      initialState("open"),
      event("text", { delta: "Hola " }),
      event("text", { delta: "Jarvis" }),
    );

    expect(state.reply).toBe("Hola Jarvis");
  });

  it("starts a new reply when the text of a different order arrives", () => {
    const first = apply(initialState("open"), event("text", { delta: "old" }, "c1"));
    const next = apply(first, event("status", { state: "queued", position: 1 }, "c2"));

    expect(apply(next, event("text", { delta: "new" }, "c2"))).toMatchObject({
      reply: "new",
      replyCommandId: "c2",
    });
  });

  it("keeps the reply on the screen when a background job changes the status", () => {
    const answered = apply(initialState("open"), event("text", { delta: "Done." }, "c1"));

    const busy = apply(answered, event("status", { state: "thinking", position: null }, "c9"));

    expect(busy).toMatchObject({ reply: "Done.", replyCommandId: "c1" });
    expect(busy.status).toEqual({ state: "thinking", position: null });
  });

  it("keeps the reply when the status goes back to idle", () => {
    const answered = apply(initialState("open"), event("text", { delta: "Done." }, "c1"));

    expect(apply(answered, event("status", { state: "idle", position: null }, "c1")).reply).toBe("Done.");
  });

  it("clears the previous error when a new order is queued", () => {
    const failed = apply(
      initialState("open"),
      event("error", { kind: "internal_error", message: "internal error" }),
    );

    expect(apply(failed, event("status", { state: "queued", position: 1 }, "c2")).error).toBeNull();
  });
});

describe("dashboardReducer: an order sent", () => {
  it("clears the reply and the error, and counts the order", () => {
    const answered = apply(
      initialState("open"),
      event("text", { delta: "Old answer." }, "c1"),
      event("error", { kind: "internal_error", message: "boom" }, "c1"),
    );

    const next = dashboardReducer(answered, { type: "order-sent", spoken: null });

    expect(next).toMatchObject({ reply: "", replyCommandId: null, error: null, ordersSent: 1, spokenOrder: null });
  });

  it("keeps the spoken order text and counts each order once more", () => {
    const first = dashboardReducer(initialState("open"), { type: "order-sent", spoken: "open my mail" });
    const second = dashboardReducer(first, { type: "order-sent", spoken: "what is next" });

    expect(second).toMatchObject({ spokenOrder: "what is next", ordersSent: 2 });
  });

  it("clears the reply and the spoken order when a summary starts", () => {
    const answered = apply(initialState("open"), event("text", { delta: "Old." }, "c1"));

    const next = dashboardReducer(answered, { type: "summary-starting" });

    expect(next).toMatchObject({ summaryStarting: true, reply: "", replyCommandId: null, spokenOrder: null, ordersSent: 1 });
  });
});

describe("dashboardReducer: queued order", () => {
  it("keeps the queue position of an order while it is queued", () => {
    const state = apply(initialState("open"), event("status", { state: "queued", position: 1 }, "c1"));

    expect(state.queued).toEqual({ commandId: "c1", position: 1 });
  });

  it("clears it when the order leaves queued", () => {
    const queued = apply(initialState("open"), event("status", { state: "queued", position: 1 }, "c1"));

    expect(apply(queued, event("status", { state: "thinking", position: null }, "c1")).queued).toBeNull();
  });

  it("clears it when the order finishes or fails", () => {
    const queued = apply(initialState("open"), event("status", { state: "queued", position: 2 }, "c1"));

    expect(apply(queued, event("done", { session_id: null }, "c1")).queued).toBeNull();
    expect(
      apply(queued, event("error", { kind: "internal_error", message: "internal error" }, "c1")).queued,
    ).toBeNull();
  });

  it("does not clear it for another order's done", () => {
    const queued = apply(initialState("open"), event("status", { state: "queued", position: 2 }, "c1"));

    expect(apply(queued, event("done", { session_id: null }, "c0")).queued).toEqual({
      commandId: "c1",
      position: 2,
    });
  });
});

describe("dashboardReducer: other event types", () => {
  it("stores the quota", () => {
    const state = apply(initialState("open"), event("quota", QUOTA, null));

    expect(state.quota).toEqual(QUOTA);
  });

  it("stores an error message for the response area", () => {
    const state = apply(
      initialState("open"),
      event("error", { kind: "internal_error", message: "internal error" }),
    );

    expect(state.error).toBe("internal error");
    expect(state.actionError).toBeNull();
  });

  it("routes an action rejection to the actions panel", () => {
    const state = apply(
      initialState("open"),
      event("error", { kind: "action_rejected", message: "action not undone: not_found" }),
    );

    expect(state.actionError).toBe("action not undone: not_found");
    expect(state.error).toBeNull();
  });

  it("bumps the actions version on an action event and keeps its reason", () => {
    const before = initialState("open");
    const state = apply(
      before,
      event("action", {
        action_id: 7,
        action_type: "executed",
        status: "failed",
        capability: "gmail",
        description: "Trash 3 messages",
        reason: "partial",
      }),
    );

    expect(state.actionsVersion).toBe(before.actionsVersion + 1);
    expect(state.actionReasons).toEqual({ 7: "partial" });
  });

  it("forgets the reason of an action whose later change has none", () => {
    const failed = apply(
      initialState("open"),
      event("action", {
        action_id: 7,
        action_type: "question",
        status: "pending",
        capability: "mail",
        description: "Doubtful email",
        reason: "read_failed",
      }),
    );
    const answered = apply(
      failed,
      event("action", {
        action_id: 7,
        action_type: "question",
        status: "answered",
        capability: "mail",
        description: "Doubtful email",
        reason: null,
      }),
    );

    expect(answered.actionReasons).toEqual({});
  });

  it("handles done, tool and panel without changing what is shown", () => {
    const before = apply(initialState("open"), event("text", { delta: "x" }));

    expect(apply(before, event("done", { session_id: null }))).toEqual(before);
    expect(apply(before, event("tool", { name: "t", allowed: true, reason: "", rule: "" }))).toEqual(
      before,
    );
    expect(apply(before, event("panel", { panel: "other", data: {} }))).toEqual(before);
  });
});

describe("dashboardReducer: connection and quota from the API", () => {
  it("records the connection state", () => {
    expect(dashboardReducer(initialState("connecting"), { type: "socket", state: "open" }).connection).toBe(
      "open",
    );
    expect(
      dashboardReducer(initialState("open"), { type: "socket", state: "unauthorized" }).connection,
    ).toBe("unauthorized");
  });

  it("stores the quota read from GET /quota, or null when unknown", () => {
    expect(dashboardReducer(initialState("open"), { type: "quota", quota: QUOTA }).quota).toEqual(QUOTA);
    expect(dashboardReducer(initialState("open"), { type: "quota", quota: null }).quota).toBeNull();
  });
});

describe("dashboardReducer: the TO-DOs panel", () => {
  const TODO = {
    id: "a",
    name: "Pagar luz",
    project: null,
    status: "pending",
    end_estimated: "2026-12-17",
    overdue: false,
    url: "u",
    pending_sync: false,
  };
  const READ = {
    today: [TODO],
    tomorrow: [],
    updated_at: TS,
    pending_sync: 0,
    stale: false,
  };

  it("follows the panel events for the todos panel only", () => {
    const state = apply(initialState("open"), event("panel", { panel: "todos", data: READ }));

    expect(state.todos?.today.map((i) => i.id)).toEqual(["a"]);
  });

  it("shows a status change at once, with its original and one change to sync", () => {
    const loaded = apply(initialState("open"), event("panel", { panel: "todos", data: READ }));

    const changed = dashboardReducer(loaded, { type: "todo-status", todoId: "a", status: "finished" });

    expect(changed.todos?.today[0]).toMatchObject({ status: "finished", pending_sync: true });
    expect(changed.todos?.pending_sync).toBe(1);
    expect(changed.todoOriginals).toEqual({ a: "pending" });
  });

  it("cancels the change when the status goes back to the original", () => {
    const loaded = apply(initialState("open"), event("panel", { panel: "todos", data: READ }));
    const changed = dashboardReducer(loaded, { type: "todo-status", todoId: "a", status: "finished" });

    const back = dashboardReducer(changed, { type: "todo-status", todoId: "a", status: "pending" });

    expect(back.todos?.today[0]).toMatchObject({ status: "pending", pending_sync: false });
    expect(back.todos?.pending_sync).toBe(0);
    expect(back.todoOriginals).toEqual({});
  });

  it("forgets the originals of changes that a panel event no longer shows as open", () => {
    const loaded = apply(initialState("open"), event("panel", { panel: "todos", data: READ }));
    const changed = dashboardReducer(loaded, { type: "todo-status", todoId: "a", status: "finished" });

    const synced = apply(changed, event("panel", { panel: "todos", data: { ...READ, today: [] } }));

    expect(synced.todoOriginals).toEqual({});
  });

  it("ignores a status change for a TO-DO that is not in the panel", () => {
    const loaded = apply(initialState("open"), event("panel", { panel: "todos", data: READ }));

    expect(dashboardReducer(loaded, { type: "todo-status", todoId: "zz", status: "finished" })).toEqual(loaded);
  });

  it("records a writes-blocked reason", () => {
    const blocked = dashboardReducer(initialState("open"), { type: "todos-blocked", reason: "no" });

    expect(blocked.todosBlocked).toBe("no");
  });
});

describe("dashboardReducer: the Dates and News panels", () => {
  const DATES = {
    updated_at: TS,
    timezone: "America/El_Salvador",
    window: { start: "2026-12-22T00:00:00-06:00", end: "2026-12-29T00:00:00-06:00" },
    calendars: [{ id: "p", name: "p", primary: true, error: null }],
    events: [
      {
        id: "e1",
        calendar_id: "p",
        calendar_name: "p",
        title: "Reunion",
        start: "2026-12-23T10:00:00-06:00",
        end: "2026-12-23T10:30:00-06:00",
        all_day: false,
        meet_url: null,
        html_link: null,
        location: null,
        status: "confirmed",
        recurring_event_id: null,
      },
    ],
  };
  const NEWS = {
    updated_at: TS,
    topics: [{ name: "Tennis", error: null, headlines: [{ title: "T", url: "https://example.com/t", source: "example.com" }] }],
  };

  it("starts with no dates and no news read", () => {
    expect(initialState("open")).toMatchObject({ dates: null, datesReads: 0, news: null, newsReads: 0 });
  });

  it("follows the dates panel events: a write or an undo changes the panel at once", () => {
    const read = apply(initialState("open"), event("panel", { panel: "dates", data: DATES }));
    const removed = apply(read, event("panel", { panel: "dates", data: { ...DATES, events: [] } }));

    expect(read.dates?.events.map((e) => e.id)).toEqual(["e1"]);
    expect(read.datesReads).toBe(1);
    expect(removed.dates?.events).toEqual([]);
    expect(removed.datesReads).toBe(2);
  });

  it("follows the news panel events", () => {
    const state = apply(initialState("open"), event("panel", { panel: "news", data: NEWS }));

    expect(state.news?.topics.map((t) => t.name)).toEqual(["Tennis"]);
    expect(state.newsReads).toBe(1);
  });

  it("keeps the other panels when one panel changes", () => {
    const state = apply(
      initialState("open"),
      event("panel", { panel: "news", data: NEWS }),
      event("panel", { panel: "dates", data: DATES }),
    );

    expect(state.news?.topics).toHaveLength(1);
    expect(state.todos).toBeNull();
  });

  it("reads the dates and the news from the loaded data", () => {
    const loaded = dashboardReducer(initialState("open"), { type: "dates-loaded", data: parseDatesData(DATES) });
    const news = dashboardReducer(loaded, { type: "news-loaded", data: parseNewsData(NEWS) });

    expect(news).toMatchObject({ datesReads: 1, newsReads: 1 });
    expect(news.dates?.events).toHaveLength(1);
    expect(news.news?.topics).toHaveLength(1);
  });
});

describe("dashboardReducer: errors by command", () => {
  const error = (commandId: string | null, message = "internal error") =>
    event("error", { kind: "internal_error", message }, commandId);

  it("remembers the error of each command by its command_id", () => {
    const state = apply(initialState("open"), error("j1"), error("j2", "other"));

    expect(state.commandErrors).toEqual({ j1: "internal error", j2: "other" });
  });

  it("does not remember an error that has no command_id", () => {
    expect(apply(initialState("open"), error(null)).commandErrors).toEqual({});
  });

  it("keeps only the most recent errors", () => {
    const many = Array.from({ length: MAX_COMMAND_ERRORS + 5 }, (_, index) => error(`j${index}`));
    const state = apply(initialState("open"), ...many);

    expect(Object.keys(state.commandErrors)).toHaveLength(MAX_COMMAND_ERRORS);
    expect(state.commandErrors).not.toHaveProperty("j0");
    expect(state.commandErrors).toHaveProperty(`j${MAX_COMMAND_ERRORS + 4}`);
  });
});

describe("dashboardReducer: the mail panels", () => {
  const RUN = {
    category: "promotions",
    status: "simulating",
    phase: "simulate",
    pause_reason: null,
    counts: { trash: 40, read: 0, label: 0, none: 3 },
    excluded: 0,
    approved: null,
    results: { done: 0, gone: 0, failed: 0 },
    batches: [],
  };

  it("follows the mail_cleanup panel event: the progress arrives live", () => {
    const state = apply(
      initialState("open"),
      event("panel", { panel: "mail_cleanup", data: { writes_allowed: false, runs: [RUN] } }),
    );

    expect(state.mailCleanup?.runs[0]).toMatchObject({ category: "promotions", status: "simulating" });
    expect(state.mailCleanup?.runs[0]?.counts.trash).toBe(40);
  });

  it("follows the mail panel event with the counts of the last triage", () => {
    const state = apply(
      initialState("open"),
      event("panel", {
        panel: "mail",
        data: { status: "done", counts: { read: 1, trashed: 2, labeled: 0, doubtful: 3, important: 0 } },
      }),
    );

    expect(state.mail?.counts).toEqual({ read: 1, trashed: 2, labeled: 0, doubtful: 3, important: 0 });
    expect(state.mailCleanup).toBeNull();
  });

  it("reads a malformed mail_cleanup panel event as no runs, never as a crash", () => {
    const before = apply(
      initialState("open"),
      event("panel", { panel: "mail_cleanup", data: { writes_allowed: true, runs: [RUN] } }),
    );
    const after = apply(before, event("panel", { panel: "mail_cleanup", data: { runs: "nope" } }));

    expect(after.mailCleanup?.runs).toEqual([]);
  });

  it("stores what GET /mail/cleanup and GET /mail return", () => {
    const state = dashboardReducer(initialState("open"), {
      type: "cleanup-loaded",
      data: { updated_at: null, writes_allowed: true, runs: [] },
    });

    expect(state.mailCleanup).toEqual({ updated_at: null, writes_allowed: true, runs: [] });
  });
});

describe("dashboardReducer: the daily summary", () => {
  const RUNNING = { id: 4, status: "running", created_at: TS, sections: null, stale_sections: [] };
  const DONE = { id: 4, status: "done", created_at: TS, text: "Good morning.", sections: null, stale_sections: [] };

  function dispatchAction(state: DashboardState, action: Parameters<typeof dashboardReducer>[1]): DashboardState {
    return dashboardReducer(state, action);
  }

  it("starts with no summary and nothing starting", () => {
    const state = initialState("open");

    expect(state.summary).toBeNull();
    expect(state.summaryStarting).toBe(false);
  });

  it("keeps the button starting from the click until the summary is done", () => {
    let state = dispatchAction(initialState("open"), { type: "summary-starting" });
    expect(state.summaryStarting).toBe(true);

    state = apply(state, event("panel", { panel: "summary", data: RUNNING }));
    expect(state.summary?.status).toBe("running");
    expect(state.summaryStarting).toBe(true);

    state = apply(state, event("panel", { panel: "summary", data: DONE }));
    expect(state.summary?.status).toBe("done");
    expect(state.summary?.text).toBe("Good morning.");
    expect(state.summaryStarting).toBe(false);
  });

  it("stops starting when the summary fails, so the button is active again", () => {
    let state = dispatchAction(initialState("open"), { type: "summary-starting" });
    state = apply(state, event("panel", { panel: "summary", data: { ...RUNNING, status: "failed", reason: "error" } }));

    expect(state.summary?.status).toBe("failed");
    expect(state.summaryStarting).toBe(false);
  });

  it("stops starting when a failed start is not a 409 (the POST was refused)", () => {
    const state = dispatchAction(
      dispatchAction(initialState("open"), { type: "summary-starting" }),
      { type: "summary-start-failed" },
    );

    expect(state.summaryStarting).toBe(false);
  });

  it("reads GET /summary as the last summary, without ending a start the user just made", () => {
    const loaded = dispatchAction(initialState("open"), { type: "summary-loaded", data: parseSummaryData(RUNNING) });
    expect(loaded.summary?.status).toBe("running");
    expect(loaded.summaryStarting).toBe(false);

    const started = dispatchAction(
      dispatchAction(initialState("open"), { type: "summary-starting" }),
      { type: "summary-loaded", data: parseSummaryData({ status: "none" }) },
    );
    expect(started.summary?.status).toBe("none");
    expect(started.summaryStarting).toBe(true);
  });

  it("does not change the four panels", () => {
    const before = initialState("open");
    const after = apply(before, event("panel", { panel: "summary", data: DONE }));

    expect(after.todos).toBeNull();
    expect(after.dates).toBeNull();
    expect(after.news).toBeNull();
    expect(after.mail).toBeNull();
  });
});
