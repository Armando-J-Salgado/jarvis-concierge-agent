import { describe, expect, it } from "vitest";
import { parseEvent } from "./schema";

const TS = "2026-12-19T15:00:00Z";

function raw(overrides: Record<string, unknown>): string {
  return JSON.stringify({ v: 1, type: "status", command_id: null, ts: TS, payload: {}, ...overrides });
}

describe("parseEvent", () => {
  it("parses a status event", () => {
    const event = parseEvent(
      raw({ type: "status", command_id: "c1", payload: { state: "queued", position: 2 } }),
    );

    expect(event).toEqual({
      v: 1,
      type: "status",
      command_id: "c1",
      ts: TS,
      payload: { state: "queued", position: 2 },
    });
  });

  it("keeps the optional step of a status, and accepts a step it does not know", () => {
    const known = parseEvent(
      raw({ type: "status", command_id: "c1", payload: { state: "acting", position: null, step: "calendar" } }),
    );
    expect(known?.type === "status" && known.payload.step).toBe("calendar");
    const unknown = parseEvent(
      raw({ type: "status", command_id: "c1", payload: { state: "acting", position: null, step: "new_step" } }),
    );
    expect(unknown?.type === "status" && unknown.payload.step).toBe("new_step");
  });

  it("drops a status whose step is not a string", () => {
    expect(parseEvent(raw({ type: "status", payload: { state: "acting", position: null, step: 3 } }))).toBeNull();
  });

  it.each([
    ["text", { delta: "Hola" }],
    ["tool", { name: "gmail_search", allowed: true, reason: "ok", rule: "read" }],
    [
      "action",
      {
        action_id: 7,
        action_type: "proposed",
        status: "pending",
        capability: "todos_notion",
        description: "Delete a project",
        reason: null,
      },
    ],
    [
      "quota",
      {
        five_hour_pct: 16,
        seven_day_pct: null,
        five_hour_resets_at: 1797221400,
        seven_day_resets_at: null,
      },
    ],
    ["error", { kind: "internal_error", message: "internal error" }],
    ["done", { session_id: null }],
    ["panel", { panel: "todos", data: { today: [] } }],
  ])("parses a %s event", (type, payload) => {
    const event = parseEvent(raw({ type, payload }));

    expect(event?.type).toBe(type);
    expect(event?.payload).toEqual(payload);
  });

  it("ignores an unknown event type", () => {
    expect(parseEvent(raw({ type: "voice", payload: {} }))).toBeNull();
  });

  it("ignores an event whose version is not 1", () => {
    expect(
      parseEvent(raw({ v: 2, type: "status", payload: { state: "idle", position: null } })),
    ).toBeNull();
  });

  it("ignores malformed input without throwing", () => {
    expect(parseEvent("not json")).toBeNull();
    expect(parseEvent("[]")).toBeNull();
    expect(parseEvent(raw({ type: "status", payload: { state: "sleeping", position: null } }))).toBeNull();
    expect(parseEvent(raw({ type: "text", payload: { delta: 3 } }))).toBeNull();
    expect(parseEvent(raw({ command_id: 12, type: "done", payload: { session_id: null } }))).toBeNull();
    expect(parseEvent(raw({ ts: "yesterday", type: "done", payload: { session_id: null } }))).toBeNull();
    expect(parseEvent(raw({ type: "action", payload: { action_id: "7" } }))).toBeNull();
  });

  it("ignores non-string input", () => {
    expect(parseEvent(undefined)).toBeNull();
    expect(parseEvent(42)).toBeNull();
  });
});
