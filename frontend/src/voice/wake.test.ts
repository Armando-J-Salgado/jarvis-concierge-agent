import { describe, expect, it } from "vitest";
import { wakeInitial, wakeReduce, wakeIndicator, WAKE_LATE_MS, type WakeEvent, type WakeState } from "./wake";

/** Runs events one after another; returns the last state and every command, in order. */
function run(events: WakeEvent[], from: WakeState = wakeInitial()) {
  let state = from;
  const commands: unknown[] = [];
  for (const event of events) {
    const next = wakeReduce(state, event);
    state = next.state;
    commands.push(...next.commands);
  }
  return { state, commands };
}

const ready = (followUpMs = 6000): WakeEvent => ({ type: "ready", followUpMs });
const server = (event: "wake" | "speech_start" | "speech_end" | "no_speech", at = 0): WakeEvent => ({ type: "server", event, at });
const waiting = (): WakeState => run([{ type: "enable" }, ready()]).state;
/** Waiting, with a wake order sent and its answer ended: the follow-up is open or not. */
const armedWaiting = (followUpMs = 6000): WakeState =>
  run([{ type: "enable" }, ready(followUpMs), server("wake"), server("speech_end"), { type: "sent" }]).state;

describe("wakeReduce: switch and connection", () => {
  it("starts connecting when switched on, and asks for nothing yet", () => {
    const { state, commands } = run([{ type: "enable" }]);
    expect(state.enabled).toBe(true);
    expect(state.phase).toBe("connecting");
    expect(commands).toEqual([]);
  });

  it("is waiting for the phrase once the microphone and the socket are open", () => {
    const { state } = run([{ type: "enable" }, ready(6000)]);
    expect(state.phase).toBe("waiting");
    expect(state.followUpMs).toBe(6000);
  });

  it("is off, with nothing listening, when switched off, and drops a recording in progress", () => {
    const off = run([{ type: "enable" }, ready(), server("wake"), { type: "disable" }]);
    expect(off.state).toMatchObject({ enabled: false, phase: "off", source: null, armed: false });
    expect(off.commands.at(-1)).toEqual({ type: "drop" });
  });

  it("switched off from the start does nothing", () => {
    const { state, commands } = run([{ type: "disable" }]);
    expect(state.phase).toBe("off");
    expect(commands).toEqual([]);
  });

  it("goes back to connecting with the reason when the socket drops, and drops a recording", () => {
    const lost = run([{ type: "enable" }, ready(), server("wake"), { type: "lost" }]);
    expect(lost.state.phase).toBe("connecting");
    expect(lost.state.block).toBe("no-connection");
    expect(lost.state.source).toBeNull();
    expect(lost.commands.at(-1)).toEqual({ type: "drop" });
    expect(run([{ type: "enable" }, ready(), { type: "lost" }, ready()]).state.phase).toBe("waiting");
  });

  it.each([
    ["mic-blocked", "off"],
    ["no-mic", "off"],
    ["mic-failed", "off"],
    ["other-tab", "off"],
    ["unavailable", "off"],
  ] as const)("cannot listen with %s: phase %s and the reason shown", (block, phase) => {
    const { state } = run([{ type: "enable" }, { type: "block", block }]);
    expect(state.block).toBe(block);
    expect(state.phase).toBe(phase);
    expect(state.enabled).toBe(true);
  });

  it("waits for a click when the page cannot start the sound yet, and starts when ready", () => {
    const blocked = run([{ type: "enable" }, { type: "block", block: "needs-click" }]).state;
    expect(blocked.phase).toBe("connecting");
    expect(blocked.block).toBe("needs-click");
    expect(run([{ type: "enable" }, { type: "block", block: "needs-click" }, ready()]).state).toMatchObject({ phase: "waiting", block: null });
  });

  it("can be switched on again after another tab took the listening", () => {
    const { state } = run([{ type: "enable" }, { type: "block", block: "other-tab" }, { type: "enable" }]);
    expect(state.phase).toBe("connecting");
    expect(state.block).toBeNull();
  });
});

describe("wakeReduce: the phrase and the order", () => {
  it("starts an order when the phrase is heard: chime, silence the voice, record with the 2 s before", () => {
    const { state, commands } = run([{ type: "enable" }, ready(), server("wake")]);
    expect(state).toMatchObject({ phase: "recording", source: "wake" });
    expect(commands).toEqual([{ type: "chime" }, { type: "silence" }, { type: "record", source: "wake" }]);
  });

  it("sends the order when the speech ends, and goes on to sending", () => {
    const { state, commands } = run([{ type: "enable" }, ready(), server("wake"), server("speech_end")]);
    expect(state.phase).toBe("sending");
    expect(commands.at(-1)).toEqual({ type: "send", source: "wake" });
  });

  it("goes back to waiting with no sound when no speech came", () => {
    const { state, commands } = run([{ type: "enable" }, ready(), server("wake"), server("no_speech")]);
    expect(state.phase).toBe("waiting");
    expect(commands.at(-1)).toEqual({ type: "drop" });
  });

  it("ignores the phrase while an order is being sent, and sends idle so the server waits again", () => {
    const { state, commands } = run([{ type: "enable" }, ready(), server("wake"), server("speech_end"), server("wake", 10)]);
    expect(state.phase).toBe("sending");
    expect(commands.at(-1)).toEqual({ type: "idle" });
  });

  it("ignores the server's speech events while waiting for the phrase", () => {
    const { state, commands } = run([{ type: "enable" }, ready(), server("speech_start"), server("speech_end"), server("no_speech")]);
    expect(state.phase).toBe("waiting");
    expect(commands).toEqual([]);
  });

  it("arms the follow-up when the order was sent", () => {
    const { state } = run([{ type: "enable" }, ready(), server("wake"), server("speech_end"), { type: "sent" }]);
    expect(state).toMatchObject({ phase: "waiting", armed: true });
  });

  it("does not arm the follow-up when the order was dropped (empty or failed)", () => {
    const { state } = run([{ type: "enable" }, ready(), server("wake"), server("speech_end"), { type: "dropped" }]);
    expect(state).toMatchObject({ phase: "waiting", armed: false });
  });
});

describe("wakeReduce: the follow-up", () => {
  it("opens listening without the phrase when the answer ends, after an armed order", () => {
    const { state, commands } = run([{ type: "answer-ended" }], armedWaiting());
    expect(state.phase).toBe("following");
    expect(state.armed).toBe(false);
    expect(commands).toEqual([{ type: "listen" }]);
  });

  it("does not open when the follow-up is 0 ms", () => {
    const { state, commands } = run([{ type: "answer-ended" }], armedWaiting(0));
    expect(state.phase).toBe("waiting");
    expect(commands).toEqual([]);
  });

  it("does nothing when the answer ended and nothing was armed", () => {
    const { state, commands } = run([{ type: "answer-ended" }], waiting());
    expect(state.phase).toBe("waiting");
    expect(commands).toEqual([]);
  });

  it("starts recording with the second before speech starts, then sends at the end of speech", () => {
    const { state, commands } = run([{ type: "answer-ended" }, server("speech_start"), server("speech_end")], armedWaiting());
    expect(state.phase).toBe("sending");
    expect(commands).toEqual([{ type: "listen" }, { type: "record", source: "follow" }, { type: "send", source: "follow" }]);
  });

  it("chains: a follow-up order arms the next follow-up", () => {
    const chained = run(
      [{ type: "answer-ended" }, server("speech_start"), server("speech_end"), { type: "sent" }, { type: "answer-ended" }],
      armedWaiting(),
    );
    expect(chained.state.phase).toBe("following");
    expect(chained.commands.at(-1)).toEqual({ type: "listen" });
  });

  it("goes back to waiting without a sound when no speech came in the follow-up", () => {
    const { state, commands } = run([{ type: "answer-ended" }, server("no_speech")], armedWaiting());
    expect(state.phase).toBe("waiting");
    expect(commands.at(-1)).toEqual({ type: "listen" });
  });

  it("the disarm event stops the follow-up (a typed order, a click, the summary, a cut answer)", () => {
    const { state, commands } = run([{ type: "disarm" }, { type: "answer-ended" }], armedWaiting());
    expect(state.armed).toBe(false);
    expect(state.phase).toBe("waiting");
    expect(commands).toEqual([]);
  });
});

describe("wakeReduce: cancel, late phrases and clicks", () => {
  it("cancelling an open follow-up sends idle and waits", () => {
    const opened = run([{ type: "answer-ended" }], armedWaiting()).state;
    const { state, commands } = run([{ type: "cancel", at: 100 }], opened);
    expect(state.phase).toBe("waiting");
    expect(commands).toEqual([{ type: "idle" }]);
  });

  it("cancelling a recording drops it and sends idle", () => {
    const recording = run([{ type: "enable" }, ready(), server("wake")]).state;
    const { state, commands } = run([{ type: "cancel", at: 100 }], recording);
    expect(state.phase).toBe("waiting");
    expect(commands).toEqual([{ type: "drop" }, { type: "idle" }]);
  });

  it("ignores a phrase that arrives late, right after a cancel, and sends idle again", () => {
    const cancelled = run([{ type: "enable" }, ready(), server("wake"), { type: "cancel", at: 1000 }]).state;
    const late = run([server("wake", 1000 + WAKE_LATE_MS - 1)], cancelled);
    expect(late.state.phase).toBe("waiting");
    expect(late.commands).toEqual([{ type: "idle" }]);
    const later = run([server("wake", 1000 + WAKE_LATE_MS + 1)], cancelled);
    expect(later.state.phase).toBe("recording");
  });

  it("a click recording ignores the server's events and ends with idle", () => {
    const started = run([{ type: "enable" }, ready(), { type: "click-start" }]);
    expect(started.state.clicking).toBe(true);
    const heard = run([server("wake")], started.state);
    expect(heard.state.phase).toBe("waiting");
    expect(heard.commands).toEqual([]);
    const ended = run([{ type: "click-end" }], started.state);
    expect(ended.state.clicking).toBe(false);
    expect(ended.commands).toEqual([{ type: "idle" }]);
  });

  it("a click while listening for the phrase drops the open listening first", () => {
    const opened = run([{ type: "answer-ended" }], armedWaiting()).state;
    const clicked = run([{ type: "click-start" }], opened);
    expect(clicked.state.phase).toBe("waiting");
    expect(clicked.state.armed).toBe(false);
    expect(clicked.commands).toEqual([{ type: "idle" }]);
  });
});

describe("wakeIndicator", () => {
  it("says what is listened for while waiting", () => {
    expect(wakeIndicator(waiting())).toEqual({ text: "Listening for “Hey Jarvis”", tone: "listening" });
  });

  it("says why it cannot listen, in plain words", () => {
    expect(wakeIndicator(run([{ type: "enable" }, { type: "block", block: "mic-blocked" }]).state)?.text).toBe("Microphone blocked");
    expect(wakeIndicator(run([{ type: "enable" }, { type: "lost" }]).state)?.text).toBe("No connection. Retrying…");
    expect(wakeIndicator(run([{ type: "enable" }, { type: "block", block: "other-tab" }]).state)).toMatchObject({ text: "Another tab is listening", tone: "blocked", action: "resume" });
    expect(wakeIndicator(run([{ type: "enable" }, { type: "block", block: "needs-click" }]).state)?.text).toBe("Click anywhere to start listening");
    expect(wakeIndicator(run([{ type: "enable" }, { type: "block", block: "unavailable" }]).state)?.text).toBe("Hey Jarvis is not available");
  });

  it("is hidden while switched off", () => {
    expect(wakeIndicator(wakeInitial())).toBeNull();
  });
});

describe("wakeReduce: a click end that was not a click", () => {
  it("does nothing when no click was open", () => {
    const { commands } = run([{ type: "enable" }, ready(), { type: "click-end" }]);
    expect(commands).toEqual([]);
  });
});

describe("the phrase said again while the follow-up is open", () => {
  const following: WakeState = { ...wakeInitial(), enabled: true, phase: "following", followUpMs: 6000 };
  const heard = [{ type: "chime" }, { type: "silence" }, { type: "record", source: "wake" }];

  it("starts an order with the phrase, before or after the speech start", () => {
    const early = wakeReduce(following, { type: "server", event: "wake", at: 5000 });
    expect(early.state).toMatchObject({ phase: "recording", source: "wake" });
    expect(early.commands).toEqual(heard);

    const started = wakeReduce(following, { type: "server", event: "speech_start", at: 5000 }).state;
    const late = wakeReduce(started, { type: "server", event: "wake", at: 5500 });
    expect(late.state).toMatchObject({ phase: "recording", source: "wake" });
    expect(late.commands).toEqual(heard);
  });

  it("says that the page must be reloaded when the session expired", () => {
    expect(wakeIndicator({ ...following, phase: "off", block: "expired" })?.text).toBe("Reload the page to listen again");
  });
});
