/**
 * The state of "Hey Jarvis" (plan 6B, § 6): what the page listens for, and what it asks of the
 * microphone and the server. Pure: no browser and no timers. The server decides when a phrase,
 * a speech start or a speech end happens (the page's clock never does); this machine only follows
 * its events and returns the commands the hook carries out.
 *
 * Phases: `off` (not listening), `connecting` (the microphone or the socket is not up yet),
 * `waiting` (the server listens for the phrase), `recording` (an order is being taken),
 * `following` (the page asked for the next order without the phrase, after an answer),
 * `sending` (the order is transcribed and sent; the phrase is ignored meanwhile).
 */

export type WakePhase = "off" | "connecting" | "waiting" | "recording" | "following" | "sending";
/** Where an order comes from: the phrase, or the follow-up after an answer. */
export type WakeSource = "wake" | "follow";
/** Why the page cannot listen now; shown in the indicator, with words. */
export type WakeBlock = "mic-blocked" | "no-mic" | "mic-failed" | "other-tab" | "unavailable" | "expired" | "needs-click" | "no-connection";
export type ServerEvent = "wake" | "speech_start" | "speech_end" | "no_speech";

export interface WakeState {
  /** The user's switch: on or off (remembered by the hook). */
  enabled: boolean;
  phase: WakePhase;
  /** The order being taken or sent, if any. */
  source: WakeSource | null;
  block: WakeBlock | null;
  /** An order sent with the phrase (or its follow-up) may be followed by a listening. */
  armed: boolean;
  /** A recording with the click is open: the server's events are ignored (plan 6B, § 1). */
  clicking: boolean;
  /** How long the server listens after an answer, from GET /voice; 0 turns the follow-up off. */
  followUpMs: number;
  /** A phrase heard before this time is a late one, from before a cancel: it is ignored. */
  ignoreWakeUntil: number;
}

export type WakeEvent =
  | { type: "enable" }
  | { type: "disable" }
  | { type: "ready"; followUpMs: number }
  | { type: "lost" }
  | { type: "block"; block: WakeBlock }
  | { type: "server"; event: ServerEvent; at: number }
  | { type: "sent" }
  | { type: "dropped" }
  | { type: "answer-ended" }
  | { type: "cancel"; at: number }
  | { type: "click-start" }
  | { type: "click-end" }
  | { type: "disarm" };

export type WakeCommand =
  | { type: "listen" }
  | { type: "idle" }
  | { type: "chime" }
  | { type: "silence" }
  | { type: "record"; source: WakeSource }
  | { type: "send"; source: WakeSource }
  | { type: "drop" };

/** A phrase heard this soon after a cancel is a late one (the server had it in flight). */
export const WAKE_LATE_MS = 1000;

export function wakeInitial(): WakeState {
  return {
    enabled: false,
    phase: "off",
    source: null,
    block: null,
    armed: false,
    clicking: false,
    followUpMs: 0,
    ignoreWakeUntil: 0,
  };
}

export interface WakeStep {
  state: WakeState;
  commands: WakeCommand[];
}

const none = (state: WakeState): WakeStep => ({ state, commands: [] });

/** What the recording (if any) costs when it is thrown away. */
function dropping(state: WakeState): WakeCommand[] {
  return state.phase === "recording" ? [{ type: "drop" }] : [];
}

export function wakeReduce(state: WakeState, event: WakeEvent): WakeStep {
  switch (event.type) {
    case "enable":
      return none({ ...wakeInitial(), enabled: true, phase: "connecting" });
    case "disable":
      return { state: wakeInitial(), commands: dropping(state) };
    case "ready": {
      if (!state.enabled) {
        return none(state);
      }
      const connecting = state.phase === "connecting" || state.phase === "off";
      return none({
        ...state,
        phase: connecting ? "waiting" : state.phase,
        block: connecting ? null : state.block,
        followUpMs: event.followUpMs,
      });
    }
    case "lost":
      if (!state.enabled) {
        return none(state);
      }
      return {
        state: { ...state, phase: "connecting", block: "no-connection", source: null, armed: false },
        commands: dropping(state),
      };
    case "block":
      if (!state.enabled) {
        return none(state);
      }
      return {
        state: {
          ...state,
          phase: event.block === "needs-click" ? "connecting" : "off",
          block: event.block,
          source: null,
          armed: false,
        },
        commands: dropping(state),
      };
    case "server":
      return onServer(state, event.event, event.at);
    case "sent":
      return state.phase === "sending" ? none({ ...state, phase: "waiting", source: null, armed: true }) : none(state);
    case "dropped":
      return state.phase === "sending" ? none({ ...state, phase: "waiting", source: null, armed: false }) : none(state);
    case "answer-ended": {
      const armed = state.armed;
      const cleared = { ...state, armed: false };
      if (!armed || state.phase !== "waiting" || state.followUpMs <= 0 || state.clicking || !state.enabled) {
        return none(cleared);
      }
      return { state: { ...cleared, phase: "following" }, commands: [{ type: "listen" }] };
    }
    case "cancel": {
      if (state.phase === "recording") {
        return {
          state: { ...state, phase: "waiting", source: null, armed: false, ignoreWakeUntil: event.at + WAKE_LATE_MS },
          commands: [{ type: "drop" }, { type: "idle" }],
        };
      }
      if (state.phase === "following") {
        return {
          state: { ...state, phase: "waiting", armed: false, ignoreWakeUntil: event.at + WAKE_LATE_MS },
          commands: [{ type: "idle" }],
        };
      }
      return none(state);
    }
    case "click-start": {
      const opened = state.phase === "recording" || state.phase === "following";
      const commands: WakeCommand[] = opened ? [...dropping(state), { type: "idle" }] : [];
      return {
        state: { ...state, clicking: true, armed: false, phase: opened ? "waiting" : state.phase, source: null },
        commands,
      };
    }
    case "click-end":
      if (!state.clicking) {
        return none(state);
      }
      return {
        state: { ...state, clicking: false },
        commands: state.enabled ? [{ type: "idle" }] : [],
      };
    case "disarm":
      return none({ ...state, armed: false });
  }
}

function onServer(state: WakeState, event: ServerEvent, at: number): WakeStep {
  if (state.clicking || !state.enabled) {
    return none(state);
  }
  switch (event) {
    case "wake": {
      if (state.phase === "sending") {
        return { state, commands: [{ type: "idle" }] };
      }
      // The phrase said again in the follow-up starts its own order; one with the phrase goes on.
      const following = state.phase === "following" || (state.phase === "recording" && state.source === "follow");
      if (state.phase !== "waiting" && !following) {
        return none(state);
      }
      if (at < state.ignoreWakeUntil) {
        return { state, commands: [{ type: "idle" }] };
      }
      return {
        state: { ...state, phase: "recording", source: "wake", armed: false },
        commands: [{ type: "chime" }, { type: "silence" }, { type: "record", source: "wake" }],
      };
    }
    case "speech_start":
      if (state.phase !== "following") {
        return none(state);
      }
      return { state: { ...state, phase: "recording", source: "follow" }, commands: [{ type: "record", source: "follow" }] };
    case "speech_end":
      if (state.phase !== "recording" || state.source === null) {
        return none(state);
      }
      return { state: { ...state, phase: "sending" }, commands: [{ type: "send", source: state.source }] };
    case "no_speech":
      if (state.phase === "following") {
        return none({ ...state, phase: "waiting" });
      }
      if (state.phase === "recording") {
        return { state: { ...state, phase: "waiting", source: null }, commands: [{ type: "drop" }] };
      }
      return none(state);
  }
}

export interface WakeIndicator {
  text: string;
  tone: "listening" | "waiting" | "blocked";
  /** The one action the indicator offers ("resume" takes the listening back from another tab). */
  action?: "resume";
}

/** What the indicator says now, in plain words (plan 6B, § 1); null while switched off. */
export function wakeIndicator(state: WakeState): WakeIndicator | null {
  if (!state.enabled) {
    return null;
  }
  switch (state.block) {
    case "mic-blocked":
      return { text: "Microphone blocked", tone: "blocked" };
    case "no-mic":
      return { text: "No microphone found", tone: "blocked" };
    case "mic-failed":
      return { text: "The microphone could not start", tone: "blocked" };
    case "no-connection":
      return { text: "No connection. Retrying…", tone: "waiting" };
    case "other-tab":
      return { text: "Another tab is listening", tone: "blocked", action: "resume" };
    case "needs-click":
      return { text: "Click anywhere to start listening", tone: "waiting" };
    case "unavailable":
      return { text: "Hey Jarvis is not available", tone: "blocked" };
    case "expired":
      return { text: "Reload the page to listen again", tone: "blocked" };
    case null:
      break;
  }
  switch (state.phase) {
    case "waiting":
      return { text: "Listening for “Hey Jarvis”", tone: "listening" };
    case "recording":
      return { text: "Hearing your order", tone: "listening" };
    case "following":
      return { text: "Listening for your next order", tone: "listening" };
    case "sending":
      return { text: "Sending your order", tone: "listening" };
    default:
      return { text: "Starting…", tone: "waiting" };
  }
}
