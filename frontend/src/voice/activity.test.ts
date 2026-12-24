import { describe, expect, it } from "vitest";
import type { DashboardEvent } from "../events/schema";
import { IDLE, LABEL_HOLD_MS, activityLabel, activityReducer, holdLabel, type ActivityState } from "./activity";

const TS = "2026-12-23T15:00:00Z";
function ev(type: DashboardEvent["type"], payload: unknown, commandId: string | null = "c1"): DashboardEvent {
  return { v: 1, type, command_id: commandId, ts: TS, payload } as DashboardEvent;
}
const status = (state: string, step?: string | null, id: string | null = "c1") =>
  ev("status", step === undefined ? { state, position: null } : { state, position: null, step }, id);
const tool = (name: string, id = "c1") => ev("tool", { name, allowed: true, reason: "", rule: "" }, id);
const text = (delta: string, id = "c1") => ev("text", { delta }, id);

function run(actions: Parameters<typeof activityReducer>[1][], start: ActivityState = IDLE): ActivityState {
  return actions.reduce((state, action) => activityReducer(state, action), start);
}
const sent = (at = 1_000, summary = false) => ({ type: "sent" as const, at, summary });
const on = (at: number, event: DashboardEvent) => ({ type: "event" as const, at, event });

describe("activityReducer: the order", () => {
  it("is awaiting from the send, and claims the order with its first event", () => {
    const awaiting = run([sent()]);
    expect(awaiting.kind).toBe("awaiting");
    const claimed = activityReducer(awaiting, on(1_100, status("thinking")));
    expect(claimed).toMatchObject({ kind: "working", commandId: "c1", sentAt: 1_000 });
  });

  it("ignores events of another command once the order is claimed", () => {
    const working = run([sent(), on(1_100, status("thinking", null, "c1"))]);
    expect(run([on(1_200, tool("mcp__claude_ai_Gmail__search_threads", "c9"))], working)).toEqual(working);
  });

  it("ignores the events of a refresh that was not sent as an order", () => {
    expect(run([on(1_100, status("thinking", null, "refresh-1")), on(1_200, tool("mcp__claude_ai_Gmail__search_threads", "refresh-1"))])).toEqual(IDLE);
  });

  it("ends with the done of its command, and with an idle status", () => {
    expect(run([sent(), on(1_100, status("thinking")), on(1_200, ev("done", { session_id: null }))]).kind).toBe("idle");
    expect(run([sent(), on(1_100, status("thinking")), on(1_200, status("idle", undefined, null))]).kind).toBe("idle");
  });

  it("keeps awaiting through an idle that came before the order", () => {
    expect(run([sent(), on(1_100, status("idle", undefined, null))]).kind).toBe("awaiting");
  });

  it("remembers that the order is the summary", () => {
    expect(run([sent(1_000, true)]).summary).toBe(true);
  });

  it("claims the order with a text, and marks it as having text", () => {
    const state = run([sent(), on(1_100, text("Hi."))]);
    expect(state).toMatchObject({ kind: "working", hasText: true });
  });
});

describe("activityReducer: the step and the tools", () => {
  it("takes the step of a status, and keeps the last one", () => {
    const state = run([sent(), on(1_100, status("acting", "calendar")), on(1_200, status("acting", null))]);
    expect(state.step).toBe("calendar");
  });

  it("takes the first topic and when it was known", () => {
    const state = run([sent(), on(1_100, status("thinking")), on(1_500, tool("mcp__jarvis__mail_read")), on(1_700, tool("mcp__claude_ai_Gmail__list_labels"))]);
    expect(state).toMatchObject({ tool: "mcp__claude_ai_Gmail__list_labels", topic: "mail", topicAt: 1_500 });
  });

  it("does not change the label for Skill or ToolSearch", () => {
    const state = run([sent(), on(1_100, tool("mcp__claude_ai_Google_Calendar__list_events")), on(1_200, tool("Skill")), on(1_300, tool("ToolSearch"))]);
    expect(state.tool).toBe("mcp__claude_ai_Google_Calendar__list_events");
  });
});

describe("activityLabel", () => {
  const working = (extra: Partial<ActivityState>): ActivityState => ({ ...IDLE, kind: "working", commandId: "c1", ...extra });

  it("says nothing when Jarvis does nothing", () => {
    expect(activityLabel(IDLE, false)).toBeNull();
  });

  it("says Thinking while the order is awaiting or has no tool yet", () => {
    expect(activityLabel({ ...IDLE, kind: "awaiting" }, false)).toBe("Thinking…");
    expect(activityLabel(working({}), false)).toBe("Thinking…");
  });

  it("says what the topic is doing: calendar, mail, to-dos and news", () => {
    expect(activityLabel(working({ tool: "mcp__claude_ai_Google_Calendar__list_events" }), false)).toBe("Checking your calendar…");
    expect(activityLabel(working({ tool: "mcp__claude_ai_Gmail__search_threads" }), false)).toBe("Reading your mail…");
    expect(activityLabel(working({ tool: "mcp__claude_ai_Notion__notion-query-data-sources" }), false)).toBe("Looking at your to-dos…");
    expect(activityLabel(working({ tool: "WebSearch" }), false)).toBe("Looking for the news…");
  });

  it("uses the step when the status gives one, and says Writing for the summary", () => {
    expect(activityLabel(working({ step: "news" }), false)).toBe("Looking for the news…");
    expect(activityLabel(working({ step: "writing" }), false)).toBe("Writing your summary…");
  });

  it("says Using tools for any other tool", () => {
    expect(activityLabel(working({ tool: "mcp__jarvis__something" }), false)).toBe("Using tools…");
  });

  it("says Preparing the answer while the voice prepares the text, whatever the order does", () => {
    expect(activityLabel(working({ tool: "mcp__claude_ai_Gmail__search_threads" }), true)).toBe("Preparing the answer…");
    expect(activityLabel(IDLE, true)).toBe("Preparing the answer…");
  });
});

describe("holdLabel", () => {
  it("changes at once when the label has been up for the hold time", () => {
    const shown = { text: "Thinking…", since: 0 };
    expect(holdLabel(shown, "Using tools…", LABEL_HOLD_MS)).toEqual({
      next: { text: "Using tools…", since: LABEL_HOLD_MS },
      wakeAt: null,
    });
  });

  it("keeps the label for 900 ms, and says when to ask again", () => {
    const shown = { text: "Thinking…", since: 0 };
    expect(holdLabel(shown, "Using tools…", 300)).toEqual({ next: shown, wakeAt: LABEL_HOLD_MS });
  });

  it("holds a label that is going away, too", () => {
    const shown = { text: "Thinking…", since: 0 };
    expect(holdLabel(shown, null, 100).wakeAt).toBe(LABEL_HOLD_MS);
  });

  it("does nothing when the target is the one shown", () => {
    const shown = { text: "Thinking…", since: 0 };
    expect(holdLabel(shown, "Thinking…", 10)).toEqual({ next: shown, wakeAt: null });
  });
});

describe("activityReducer: work with another id", () => {
  it("follows the summary that an order asked for, which runs as a job of its own", () => {
    const asked = [sent(), on(1_100, status("thinking")), on(2_000, text("On its way.")), on(2_100, ev("done", { session_id: null }))];
    const reading = run([...asked, on(3_000, status("acting", "calendar", "job-1"))]);
    expect(reading).toMatchObject({ kind: "working", commandId: "job-1", sentAt: 3_000, hasText: true });
    expect(activityLabel(reading, false)).toBe("Checking your calendar…");
    const writing = run([on(9_000, status("acting", "writing", "job-1"))], reading);
    expect(activityLabel(writing, false)).toBe("Writing your summary…");
    expect(run([on(12_000, text("Your day looks quiet.", "job-1"))], writing)).toEqual(IDLE);
  });

  it("moves to the order that starts after the work it was showing", () => {
    const summary = run([on(1_000, status("acting", "news", "job-1")), sent(2_000), on(2_100, status("acting", "writing", "job-1"))]);
    const next = run([on(5_000, status("thinking", undefined, "c2"))], summary);
    expect(next).toMatchObject({ kind: "working", commandId: "c2", step: null, hasText: false, job: false });
  });

  it("says thinking again when the brain is back after a read", () => {
    const state = run([sent(), on(1_100, status("thinking")), on(1_200, tool("mcp__jarvis__news_refresh")), on(1_300, status("acting", "news")), on(9_000, status("thinking"))]);
    expect(activityLabel(state, false)).toBe("Thinking…");
    expect(state.topic).toBe("news");
  });
});
