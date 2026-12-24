import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import type { DashboardEvent } from "../events/schema";
import type { Clip, VoiceAudio } from "./audio";
import { AudioDecodeError } from "./errors";
import {
  BLOCKED_NOTICE,
  HOLD_MS,
  LEAD_SECONDS,
  UNAVAILABLE_NOTICE,
  createSpeaker,
  type SpeakerOptions,
  type SpeechState,
} from "./speaker";

const TS = "2026-12-23T15:00:00Z";

function ev(type: DashboardEvent["type"], payload: unknown, commandId: string | null = "c1"): DashboardEvent {
  return { v: 1, type, command_id: commandId, ts: TS, payload } as DashboardEvent;
}
const text = (delta: string, id = "c1") => ev("text", { delta }, id);
const done = (id = "c1") => ev("done", { session_id: null }, id);
const status = (state: string, id: string | null = "c1") => ev("status", { state, position: null }, id);

/** A sentence of `length` characters (capitals, so that the next sentence does not join it). */
function sentence(length: number, letter = "A"): string {
  return `${letter.repeat(length - 1)}.`;
}

/** Six sentences of 190 characters: three chunks of 381 characters each, 600 in all with the last word. */
function longAnswer(): string {
  return `${["A", "B", "C", "D", "E", "F"].map((letter) => sentence(190, letter)).join(" ")} Z`;
}

interface Play {
  seconds: number;
  when: number;
  signal: AbortSignal;
  end(): void;
}

interface Harness {
  speaker: ReturnType<typeof createSpeaker>;
  states: SpeechState[];
  notices: string[];
  requests: { text: string; signal: AbortSignal }[];
  plays: Play[];
  accepting: { value: boolean };
  unlock: { value: boolean };
}

interface HarnessOptions {
  /** How long the engine takes to make a text, in ms. */
  delay?: (text: string) => number;
  /** The length of the audio of a text, in seconds (1 by default). */
  seconds?: (text: string) => number;
  /** A status the engine refuses a text with, or null. */
  refuse?: (text: string) => number | null;
  accepting?: boolean;
  speakOverride?: SpeakerOptions["speak"];
}

/** The tests run with fake timers: the engine's delays, the sound clock and the 45 s hold move with `settle`. */
function harness(options: HarnessOptions = {}): Harness {
  const states: SpeechState[] = [];
  const notices: string[] = [];
  const requests: { text: string; signal: AbortSignal }[] = [];
  const plays: Play[] = [];
  const accepting = { value: options.accepting ?? true };
  const unlock = { value: true };
  // The sound clock runs on the fake clock, in seconds from the start of the test.
  const started = Date.now();

  const audio = {
    unlock: vi.fn(async () => unlock.value),
    decode: vi.fn(async (wav: ArrayBuffer): Promise<Clip> => {
      if (wav.byteLength === 0) {
        throw new AudioDecodeError();
      }
      return { seconds: wav.byteLength / 100 };
    }),
    now: () => (Date.now() - started) / 1000,
    schedule: vi.fn(
      (clip: Clip, when: number, signal: AbortSignal) =>
        new Promise<void>((resolve) => {
          plays.push({ seconds: clip.seconds, when, signal, end: resolve });
          signal.addEventListener("abort", () => resolve());
        }),
    ),
    level: () => 0,
    startCapture: vi.fn(),
  };

  const speak: SpeakerOptions["speak"] =
    options.speakOverride ??
    (async (spoken, signal) => {
      requests.push({ text: spoken, signal });
      await new Promise<void>((resolve) => {
        const timer = window.setTimeout(resolve, options.delay?.(spoken) ?? 0);
        signal.addEventListener("abort", () => {
          window.clearTimeout(timer);
          resolve();
        });
      });
      if (signal.aborted) {
        throw new DOMException("aborted", "AbortError");
      }
      const refused = options.refuse?.(spoken) ?? null;
      if (refused !== null) {
        throw new ApiError(refused, "refused");
      }
      const seconds = options.seconds?.(spoken) ?? 1;
      return new ArrayBuffer(Math.round(seconds * 100));
    });

  const speaker = createSpeaker({
    speak,
    audio: audio as unknown as VoiceAudio,
    accepting: () => accepting.value,
    onState: (state) => states.push(state),
    onNotice: (notice) => notices.push(notice),
    clock: () => Date.now(),
  });
  return { speaker, states, notices, requests, plays, accepting, unlock };
}

/** Lets the pending promises and the timers due within `ms` run. */
async function settle(ms = 0): Promise<void> {
  await vi.advanceTimersByTimeAsync(ms);
}

function last(h: Harness): SpeechState {
  const state = h.states[h.states.length - 1];
  if (state === undefined) {
    throw new Error("no state yet");
  }
  return state;
}

describe("createSpeaker: when the voice starts", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("asks for nothing while a short answer streams, and holds its text", async () => {
    const h = harness();
    h.speaker.handle(text("Short one."));
    await settle(10);

    expect(h.requests).toEqual([]);
    expect(last(h)).toEqual({ phase: "preparing", textShown: false, progress: 0 });
  });

  it("starts a short answer (up to 600 characters) only when all its chunks are generated", async () => {
    const h = harness({ delay: () => 100 });
    h.speaker.handle(text(`${sentence(300)} ${sentence(250, "B")} `));
    h.speaker.handle(done());
    await settle(50);
    expect(h.requests).toHaveLength(1);
    expect(h.plays).toHaveLength(0);

    await settle(200);
    expect(h.requests).toHaveLength(2);
    expect(h.plays).toHaveLength(2);
  });

  it("asks for a chunk as soon as it is full, while the answer still streams", async () => {
    const h = harness();
    // The third sentence is complete once the next word starts: then the first two are a full chunk.
    h.speaker.handle(text(`${sentence(199)} ${sentence(199, "B")} ${sentence(199, "C")} Z`));
    await settle(10);

    expect(h.requests.map((request) => request.text)).toEqual([`${sentence(199)} ${sentence(199, "B")}`]);
  });

  it("starts a long answer when the rest fits in the audio that is ready (1.3 times, measured speed)", async () => {
    // Three chunks of 381 characters, each 1 s to make and 1 s long. After the first one: 762
    // characters left at 1 s per 381 = 2 s, times 1.3 = 2.6 s, more than the 1 s ready. After the
    // second one: 1.3 s against 2 s ready, so the voice starts with two chunks.
    const h = harness({ delay: () => 1000, seconds: () => 1 });
    h.speaker.handle(text(longAnswer()));
    h.speaker.handle(done());
    await settle(1000);
    expect(h.plays).toHaveLength(0);

    await settle(1000);
    expect(h.plays).toHaveLength(2);
    await settle(1000);
    expect(h.plays).toHaveLength(3);
  });

  it("starts a long answer as soon as the ready audio is long enough for the rest", async () => {
    const h = harness({ delay: () => 1000, seconds: () => 10 });
    h.speaker.handle(text(longAnswer()));
    h.speaker.handle(done());
    await settle(1000);

    expect(h.plays).toHaveLength(1);
  });

  it("schedules the clips one after the other on the sound clock, with no gap", async () => {
    const h = harness({ seconds: () => 2 });
    h.speaker.handle(text(`${sentence(300)} ${sentence(300, "B")} `));
    h.speaker.handle(done());
    await settle(10);

    expect(h.plays).toHaveLength(2);
    const [first, second] = h.plays;
    expect(first?.when).toBeCloseTo(LEAD_SECONDS, 1);
    expect(second?.when).toBeCloseTo((first?.when ?? 0) + (first?.seconds ?? 0), 1);
  });

  it("asks for one chunk at a time, the next one when the last one is made", async () => {
    const h = harness({ delay: () => 100 });
    h.speaker.handle(text(longAnswer()));
    h.speaker.handle(done());
    await settle(50);
    expect(h.requests).toHaveLength(1);

    await settle(100);
    expect(h.requests).toHaveLength(2);
  });
});

describe("createSpeaker: the text is held until the voice starts", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("shows the text when the first clip starts, not before", async () => {
    const h = harness({ seconds: () => 3 });
    h.speaker.handle(text("Good morning."));
    h.speaker.handle(done());
    await settle(10);

    expect(h.plays).toHaveLength(1);
    expect(last(h).textShown).toBe(false);
    expect(last(h).phase).toBe("speaking");

    await settle(LEAD_SECONDS * 1000);
    expect(last(h).textShown).toBe(true);
  });

  it("shows the text at once when the voice is off", () => {
    const h = harness({ accepting: false });
    h.speaker.handle(text("Silent answer."));

    expect(last(h)).toEqual({ phase: "idle", textShown: true, progress: 0 });
    expect(h.requests).toEqual([]);
  });

  it("shows the text at once when the generation fails, with the notice", async () => {
    const h = harness({ refuse: () => 503 });
    h.speaker.handle(text("Will fail."));
    h.speaker.handle(done());
    await settle(10);

    expect(h.notices).toEqual([UNAVAILABLE_NOTICE]);
    expect(last(h).textShown).toBe(true);
    expect(last(h).phase).toBe("idle");
  });

  it("shows the text at once when the browser refuses the sound", async () => {
    const h = harness();
    h.unlock.value = false;
    h.speaker.handle(text("Blocked."));
    h.speaker.handle(done());
    await settle(10);

    expect(h.notices).toEqual([BLOCKED_NOTICE]);
    expect(last(h).textShown).toBe(true);
  });

  it("shows the text after 45 s if the voice still waits", async () => {
    const h = harness({ delay: () => 1_000_000 });
    h.speaker.handle(text("Slow answer."));
    h.speaker.handle(done());
    await settle(HOLD_MS - 1);
    expect(last(h).textShown).toBe(false);

    await settle(1);
    expect(last(h)).toEqual({ phase: "preparing", textShown: true, progress: 0 });
  });

  it("shows the text at once when the user stops, and asks for nothing more", async () => {
    const h = harness({ delay: () => 100 });
    h.speaker.handle(text(`${sentence(300)} ${sentence(300, "B")} `));
    h.speaker.handle(done());
    await settle(10);
    const firstRequest = h.requests[0];

    h.speaker.stop();
    await settle(500);

    expect(last(h)).toEqual({ phase: "idle", textShown: true, progress: 0 });
    expect(firstRequest?.signal.aborted).toBe(true);
    expect(h.requests).toHaveLength(1);
    expect(h.plays).toHaveLength(0);
  });

  it("never speaks the rest of an answer that the user cut, even one already scheduled", async () => {
    const h = harness({ seconds: () => 5 });
    h.speaker.handle(text("Long reply. "));
    h.speaker.handle(done());
    await settle(10);
    // The whole answer is scheduled: it has left the line, but it still sounds.
    expect(h.plays).toHaveLength(1);

    h.speaker.stop();
    h.speaker.handle(text("More of it.", "c1"));
    h.speaker.handle(done());
    await settle(10);

    expect(h.requests).toHaveLength(1);
    expect(last(h)).toEqual({ phase: "idle", textShown: true, progress: 0 });
  });

  it("never speaks the rest of an answer that the user cut", async () => {
    const h = harness({ delay: () => 100 });
    h.speaker.handle(text("First part. "));
    h.speaker.stop();
    h.speaker.handle(text("second part.", "c1"));
    h.speaker.handle(done());
    await settle(500);

    expect(h.requests).toEqual([]);
    expect(last(h).textShown).toBe(true);
  });
});

describe("createSpeaker: what is said", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("says nothing and shows the text at once for an answer of symbols only", async () => {
    const h = harness();
    h.speaker.handle(text("** -- ** `` "));
    h.speaker.handle(done());
    await settle(10);

    expect(h.requests).toEqual([]);
    expect(last(h)).toEqual({ phase: "idle", textShown: true, progress: 0 });
  });

  it("skips a chunk the engine refuses with 400 or 500, and says the rest", async () => {
    const h = harness({ refuse: (spoken) => (spoken.startsWith("A") ? 400 : null) });
    h.speaker.handle(text(`${sentence(300)} ${sentence(300, "B")} `));
    h.speaker.handle(done());
    await settle(10);

    expect(h.plays).toHaveLength(1);
    expect(h.notices).toEqual([]);
  });

  it("skips a recording the browser cannot decode", async () => {
    const h = harness({ speakOverride: async () => new ArrayBuffer(0) });
    h.speaker.handle(text("Broken audio."));
    h.speaker.handle(done());
    await settle(10);

    expect(h.plays).toHaveLength(0);
    expect(h.notices).toEqual([]);
    expect(last(h).textShown).toBe(true);
  });

  it("speaks two answers one after the other, in order", async () => {
    const h = harness({ seconds: () => 2 });
    h.speaker.handle(text("First answer."));
    h.speaker.handle(done("c1"));
    h.speaker.handle(text("Second answer.", "c2"));
    h.speaker.handle(done("c2"));
    await settle(10);

    expect(h.requests.map((request) => request.text)).toEqual(["First answer.", "Second answer."]);
    expect(h.plays).toHaveLength(2);
    expect(h.plays[1]?.when).toBeCloseTo((h.plays[0]?.when ?? 0) + 2, 1);
  });

  it("drops the answer in progress when a new order starts, and speaks the new one", async () => {
    const h = harness({ delay: () => 100 });
    h.speaker.handle(text("Old answer."));
    h.speaker.handle(done("c1"));
    await settle(10);
    h.speaker.stop();
    h.speaker.handle(text("New answer.", "c2"));
    h.speaker.handle(done("c2"));
    await settle(200);

    expect(h.requests.map((request) => request.text)).toEqual(["Old answer.", "New answer."]);
    expect(h.plays).toHaveLength(1);
    expect(h.requests[0]?.signal.aborted).toBe(true);
  });

  it("flushes the unfinished sentence when a job of another command starts or the orders go idle", async () => {
    const h = harness();
    h.speaker.handle(text("Almost done"));
    h.speaker.handle(status("thinking", "c2"));
    await settle(10);
    expect(h.requests.map((request) => request.text)).toEqual(["Almost done"]);

    h.speaker.handle(text("A summary without done.", "job9"));
    h.speaker.handle(status("idle", null));
    await settle(10);
    expect(h.requests.map((request) => request.text)).toEqual(["Almost done", "A summary without done."]);
  });

  it("does not flush on queued, nor on the thinking of its own command", async () => {
    const h = harness();
    h.speaker.handle(text("Waiting"));
    h.speaker.handle(status("queued", "c2"));
    h.speaker.handle(status("thinking", "c1"));
    await settle(10);

    expect(h.requests).toEqual([]);
  });

  it("flushes on error of the same command", async () => {
    const h = harness();
    h.speaker.handle(text("Partial"));
    h.speaker.handle(ev("error", { kind: "internal_error", message: "x" }));
    await settle(10);

    expect(h.requests.map((request) => request.text)).toEqual(["Partial"]);
  });

  it("reports the progress as the characters that sounded, and idle when the voice ends", async () => {
    const h = harness({ seconds: () => 1 });
    h.speaker.handle(text(`${sentence(300)} ${sentence(300, "B")} `));
    h.speaker.handle(done());
    await settle(LEAD_SECONDS * 1000 + 10);
    expect(last(h).progress).toBe(0);

    h.plays[0]?.end();
    await settle(10);
    expect(last(h).progress).toBeCloseTo(0.5, 2);

    h.plays[1]?.end();
    await settle(10);
    expect(last(h)).toEqual({ phase: "idle", textShown: true, progress: 1 });
  });

  it("says nothing after dispose, and cuts what is pending", async () => {
    const h = harness({ delay: () => 100 });
    h.speaker.handle(text("Pending."));
    h.speaker.handle(done());
    h.speaker.dispose();
    h.speaker.handle(text("Later.", "c2"));
    h.speaker.handle(done("c2"));
    await settle(500);

    expect(h.requests.map((request) => request.text)).toEqual(["Pending."]);
    expect(h.requests[0]?.signal.aborted).toBe(true);
    expect(h.plays).toHaveLength(0);
  });
});
