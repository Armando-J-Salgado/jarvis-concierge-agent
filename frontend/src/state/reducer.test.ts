import { describe, expect, it } from "vitest";
import type { DashboardEvent } from "../events/schema";
import { dashboardReducer, initialState, type DashboardState } from "./reducer";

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

  it("starts a new reply when a different order begins", () => {
    const first = apply(initialState("open"), event("text", { delta: "old" }, "c1"));
    const next = apply(first, event("status", { state: "queued", position: 1 }, "c2"));

    expect(next.reply).toBe("");
    expect(apply(next, event("text", { delta: "new" }, "c2")).reply).toBe("new");
  });

  it("clears the previous error when a new order is queued", () => {
    const failed = apply(
      initialState("open"),
      event("error", { kind: "internal_error", message: "internal error" }),
    );

    expect(apply(failed, event("status", { state: "queued", position: 1 }, "c2")).error).toBeNull();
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

  it("handles done, tool and panel without changing what is shown", () => {
    const before = apply(initialState("open"), event("text", { delta: "x" }));

    expect(apply(before, event("done", { session_id: null }))).toEqual(before);
    expect(apply(before, event("tool", { name: "t", allowed: true, reason: "", rule: "" }))).toEqual(
      before,
    );
    expect(apply(before, event("panel", { panel: "todos", data: {} }))).toEqual(before);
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
