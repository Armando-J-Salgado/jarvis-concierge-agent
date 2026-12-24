/**
 * What Jarvis is doing, in simple words, under the orb (plan phase 6, D-121). Pure: a reducer over
 * the dashboard's events and the send of an order, and the label that the state gives.
 *
 * An order sent from this page is "awaiting" until the first event with a command id claims it
 * (the order's id comes back with the POST, so the events can come first). Refresh jobs never
 * send an order, so they never claim the label.
 */
import type { DashboardEvent } from "../events/schema";
import { topicOfStep, topicOfTool, type Topic } from "./phrases";

/** Each label stays on screen at least this long before it changes (D-121). */
export const LABEL_HOLD_MS = 900;

/** Tools that never change the label: they only load other tools. */
const QUIET_TOOLS: ReadonlySet<string> = new Set(["Skill", "ToolSearch"]);

export const LABELS = {
  thinking: "Thinking…",
  preparing: "Preparing the answer…",
  writing: "Writing your summary…",
  usingTools: "Using tools…",
} as const;

const TOPIC_LABELS: Record<Topic, string> = {
  calendar: "Checking your calendar…",
  mail: "Reading your mail…",
  todos: "Looking at your to-dos…",
  news: "Looking for the news…",
};

export interface ActivityState {
  /** Nothing to do; an order was sent and no event has claimed it yet; or the order is being worked on. */
  kind: "idle" | "awaiting" | "working";
  /** The command id of the order, once an event has claimed it. */
  commandId: string | null;
  /** When the order was sent (ms on the page clock). */
  sentAt: number;
  /** The sent order is the daily summary, which has its own answer (no phrase, D-121). */
  summary: boolean;
  /** The latest step the status reported, or null. */
  step: string | null;
  /** The latest tool that changes the label, or null. */
  tool: string | null;
  /** The first topic of the order, and when it was known (ms). */
  topic: Topic | null;
  topicAt: number | null;
  /** The order has text (a text event claimed it). */
  hasText: boolean;
}

export const IDLE: ActivityState = {
  kind: "idle",
  commandId: null,
  sentAt: 0,
  summary: false,
  step: null,
  tool: null,
  topic: null,
  topicAt: null,
  hasText: false,
};

export type ActivityAction =
  | { type: "sent"; at: number; summary: boolean }
  | { type: "event"; at: number; event: DashboardEvent };

/** Whether an event with this command id belongs to the order: claims it when it is awaiting. */
function claim(state: ActivityState, commandId: string | null): ActivityState | null {
  if (commandId === null) {
    return null;
  }
  if (state.kind === "awaiting") {
    return { ...state, kind: "working", commandId };
  }
  if (state.kind === "working" && state.commandId === commandId) {
    return state;
  }
  return null;
}

export function activityReducer(state: ActivityState, action: ActivityAction): ActivityState {
  if (action.type === "sent") {
    return { ...IDLE, kind: "awaiting", sentAt: action.at, summary: action.summary };
  }
  const { event, at } = action;
  switch (event.type) {
    case "status": {
      if (event.payload.state === "idle") {
        return state.kind === "working" ? { ...IDLE } : state;
      }
      const owned = claim(state, event.command_id);
      if (owned === null) {
        return state;
      }
      const step = event.payload.step;
      return step === undefined || step === null ? owned : { ...owned, step };
    }
    case "tool": {
      const owned = claim(state, event.command_id);
      if (owned === null) {
        return state;
      }
      if (QUIET_TOOLS.has(event.payload.name)) {
        return owned;
      }
      const topic = topicOfTool(event.payload.name);
      return {
        ...owned,
        tool: event.payload.name,
        topic: owned.topic ?? topic,
        topicAt: owned.topic === null && topic !== null ? at : owned.topicAt,
      };
    }
    case "text": {
      const owned = claim(state, event.command_id);
      return owned === null ? state : { ...owned, hasText: true };
    }
    case "done":
    case "error": {
      if (state.kind === "working" && state.commandId === event.command_id) {
        return { ...IDLE };
      }
      return state;
    }
    default:
      return state;
  }
}

/**
 * The label under the orb, or null when Jarvis does nothing. `voicePreparing`: the answer's text
 * has arrived and its voice is still being made (D-121).
 */
export function activityLabel(state: ActivityState, voicePreparing: boolean): string | null {
  if (voicePreparing) {
    return LABELS.preparing;
  }
  if (state.kind === "idle") {
    return null;
  }
  if (state.kind === "awaiting") {
    return LABELS.thinking;
  }
  if (state.step === "writing") {
    return LABELS.writing;
  }
  const topic = topicOfStep(state.step) ?? (state.tool !== null ? topicOfTool(state.tool) : null);
  if (topic !== null) {
    return TOPIC_LABELS[topic];
  }
  if (state.tool !== null) {
    return LABELS.usingTools;
  }
  return LABELS.thinking;
}

/** The label that is on screen, and when it appeared (ms). */
export interface ShownLabel {
  text: string | null;
  since: number;
}

/**
 * Moves the shown label to the target one, but no sooner than LABEL_HOLD_MS after it appeared.
 * `wakeAt` says when to ask again (null when the label is up to date).
 */
export function holdLabel(shown: ShownLabel, target: string | null, now: number): { next: ShownLabel; wakeAt: number | null } {
  if (target === shown.text) {
    return { next: shown, wakeAt: null };
  }
  const dueAt = shown.since + LABEL_HOLD_MS;
  if (now >= dueAt) {
    return { next: { text: target, since: now }, wakeAt: null };
  }
  return { next: shown, wakeAt: dueAt };
}
