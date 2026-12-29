import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import type { DashboardEvent } from "../events/schema";
import type { Clip } from "./audio";
import { AudioDecodeError } from "./errors";
import {
  BLOCKED_NOTICE,
  LAG_MS,
  OFFER_MS,
  PARAGRAPH_GAP_S,
  PIECE_GAP_S,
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

/** A WAV stand-in whose length, in bytes, says how many seconds the clip lasts (100 bytes a second). */
function wavOf(seconds: number): ArrayBuffer {
  return new ArrayBuffer(Math.round(seconds * 100));
}

/** Two sentences of 50 characters, each long enough to stand alone. */
const ONE = "Alpha is the first sentence and it is long enough to stand alone.";
const TWO = "Bravo is the second sentence and it is also long enough to stand alone.";
const THREE = "Charlie is the third sentence and it is long enough to stand alone too.";

interface Harness {
  speaker: ReturnType<typeof createSpeaker>;
  states: SpeechState[];
  notices: string[];
  requests: { text: string; signal: AbortSignal }[];
  plays: { when: number; seconds: number; signal: AbortSignal; ended: boolean }[];
  accepting: { value: boolean };
  unlock: { value: boolean };
  /** The sound clock, in seconds since the start of the test. */
  now(): number;
  latest(): SpeechState;
}

interface HarnessOptions {
  /** How long the engine takes to make a text, in ms. */
  delay?: (text: string) => number;
  /** The length of the audio of a text, in seconds (1 by default). */
  seconds?: (text: string) => number;
  /** A status the engine refuses a text with, or null. */
  refuse?: (text: string) => number | null;
  /** The engine fails with this status (not a refusal), or null. */
  fail?: (text: string) => number | null;
  accepting?: boolean;
}

/** The tests run with fake timers: the engine's delays and the sound clock move with `vi.advanceTimersByTime`. */
function harness(options: HarnessOptions = {}): Harness {
  const states: SpeechState[] = [];
  const notices: string[] = [];
  const requests: { text: string; signal: AbortSignal }[] = [];
  const plays: { when: number; seconds: number; signal: AbortSignal; ended: boolean }[] = [];
  const accepting = { value: options.accepting ?? true };
  const unlock = { value: true };
  const started = Date.now();
  const now = () => (Date.now() - started) / 1000;

  const audio = {
    unlock: vi.fn(async () => unlock.value),
    decode: vi.fn(async (wav: ArrayBuffer): Promise<Clip> => {
      if (wav.byteLength === 0) {
        throw new AudioDecodeError();
      }
      return { seconds: wav.byteLength / 100 };
    }),
    now: vi.fn(now),
    schedule: vi.fn((clip: Clip, when: number, signal: AbortSignal) => {
      return new Promise<void>((resolve) => {
        const play = { when, seconds: clip.seconds, signal, ended: false };
        plays.push(play);
        if (signal.aborted) {
          resolve();
          return;
        }
        const timer = window.setTimeout(() => {
          play.ended = true;
          resolve();
        }, Math.max(0, (when - now()) * 1000 + clip.seconds * 1000));
        signal.addEventListener("abort", () => {
          window.clearTimeout(timer);
          resolve();
        });
      });
    }),
  };

  const speaker = createSpeaker({
    speak: (textToSpeak, signal) => {
      requests.push({ text: textToSpeak, signal });
      return new Promise<ArrayBuffer>((resolve, reject) => {
        const refused = options.refuse?.(textToSpeak) ?? null;
        const failed = options.fail?.(textToSpeak) ?? null;
        const timer = window.setTimeout(() => {
          if (refused !== null) {
            reject(new ApiError(refused, "refused"));
          } else if (failed !== null) {
            reject(new ApiError(failed, "failed"));
          } else {
            resolve(wavOf(options.seconds?.(textToSpeak) ?? 1));
          }
        }, options.delay?.(textToSpeak) ?? 0);
        signal.addEventListener("abort", () => {
          window.clearTimeout(timer);
          reject(new DOMException("aborted", "AbortError"));
        });
      });
    },
    audio,
    accepting: () => accepting.value,
    onState: (state) => states.push(state),
    onNotice: (message) => notices.push(message),
    clock: () => Date.now() - started,
  } satisfies SpeakerOptions);

  return {
    speaker,
    states,
    notices,
    requests,
    plays,
    accepting,
    unlock,
    now,
    latest: () => states[states.length - 1] ?? { phase: "idle", pieces: [], current: -1, full: false, lagging: false, offerFull: false },
  };
}

async function settle(ms: number): Promise<void> {
  await vi.advanceTimersByTimeAsync(ms);
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("createSpeaker: the first piece", () => {
  it("shows the first piece with its sound, and not before", async () => {
    const h = harness({ delay: () => 3000 });
    h.speaker.handle(text(`${ONE} `));
    h.speaker.handle(text("B"));
    await settle(2_900);
    expect(h.latest().pieces).toEqual([]);
    await settle(300);
    expect(h.latest().pieces.map((piece) => piece.text)).toEqual([ONE]);
    expect(h.latest().current).toBe(0);
    expect(h.latest().phase).toBe("speaking");
  });

  it("starts at most 4 s after the first piece is ready, when the rest is still being made", async () => {
    // The first piece is ready at 100 ms, but the second one takes a minute: the voice starts at 4.1 s.
    const h = harness({ delay: (text) => (text.startsWith("Alpha") ? 100 : 60_000), seconds: () => 0.01 });
    h.speaker.handle(text(`${ONE} ${TWO} Z`));
    await settle(4_000);
    expect(h.latest().pieces).toEqual([]);
    await settle(300);
    expect(h.latest().pieces).toHaveLength(1);
  });
});

describe("createSpeaker: pauses on the sound clock", () => {
  it("leaves 0.2 s between the pieces of a paragraph, and 0.7 s between paragraphs", async () => {
    const h = harness({ seconds: () => 1 });
    h.speaker.handle(text(`${ONE} ${TWO}\n${THREE} `));
    h.speaker.handle(done());
    await settle(1_000);
    const [first, second, third] = h.plays;
    expect(first?.when).toBeCloseTo(0.05, 2);
    expect(second?.when).toBeCloseTo(0.05 + 1 + PIECE_GAP_S, 2);
    expect(third?.when).toBeCloseTo((second?.when ?? 0) + 1 + PARAGRAPH_GAP_S, 2);
  });
});

describe("createSpeaker: the text comes with the voice", () => {
  it("shows one piece at a time as each one starts, with the earlier ones kept", async () => {
    const h = harness({ seconds: () => 1 });
    h.speaker.handle(text(`${ONE} ${TWO} ${THREE} `));
    h.speaker.handle(done());
    await settle(50);
    expect(h.latest().pieces.map((piece) => piece.text)).toEqual([ONE]);
    await settle(1_300);
    expect(h.latest().pieces.map((piece) => piece.text)).toEqual([ONE, TWO]);
    expect(h.latest().current).toBe(1);
  });

  it("never shows the whole answer ahead of its voice, even after 60 s", async () => {
    const h = harness({ delay: () => 3000, seconds: () => 1 });
    h.speaker.handle(text(`${ONE} ${TWO} ${THREE} `));
    h.speaker.handle(done());
    await settle(2_900);
    expect(h.latest().pieces).toEqual([]);
    await settle(60_000);
    expect(h.latest().full).toBe(false);
    expect(h.latest().pieces).toHaveLength(3);
  });

  it("keeps the text of a short sentence joined, as the caption shows it", async () => {
    const h = harness({ seconds: () => 1 });
    h.speaker.handle(text("Yes. Sure thing, and here is the rest of the answer. "));
    h.speaker.handle(done());
    await settle(100);
    expect(h.latest().pieces[0]?.text).toBe("Yes. Sure thing, and here is the rest of the answer.");
  });

  it("marks the end of a paragraph on its piece", async () => {
    const h = harness({ seconds: () => 1 });
    h.speaker.handle(text(`${ONE}\n${TWO} `));
    h.speaker.handle(done());
    await settle(100);
    expect(h.latest().pieces[0]?.paragraphEnd).toBe(true);
  });
});

describe("createSpeaker: when the whole text shows", () => {
  it("shows the whole text at once, with no voice, when the answer is not accepted", () => {
    const h = harness({ accepting: false });
    h.speaker.handle(text(`${ONE} `));
    expect(h.latest().full).toBe(true);
    expect(h.requests).toEqual([]);
    expect(h.latest().phase).toBe("idle");
  });

  it("shows the whole text when the voice refuses the whole answer, with no notice", async () => {
    const h = harness({ refuse: () => 400, seconds: () => 1 });
    h.speaker.handle(text(`${ONE} `));
    h.speaker.handle(done());
    await settle(100);
    expect(h.latest().full).toBe(true);
    expect(h.notices).toEqual([]);
  });

  it("shows the whole text and says so when the voice fails", async () => {
    const h = harness({ fail: () => 503 });
    h.speaker.handle(text(`${ONE} `));
    h.speaker.handle(done());
    await settle(100);
    expect(h.notices).toEqual([UNAVAILABLE_NOTICE]);
    expect(h.latest().full).toBe(true);
    expect(h.latest().phase).toBe("idle");
  });

  it("shows the whole text and says so when the browser blocks the sound", async () => {
    const h = harness();
    h.unlock.value = false;
    h.speaker.handle(text(`${ONE} `));
    h.speaker.handle(done());
    await settle(100);
    expect(h.notices).toEqual([BLOCKED_NOTICE]);
    expect(h.latest().full).toBe(true);
  });

  it("shows the whole text when the user stops, and cuts the voice", async () => {
    const h = harness({ delay: () => 3000 });
    h.speaker.handle(text(`${ONE} ${TWO} `));
    await settle(3_100);
    h.speaker.stop();
    expect(h.latest().full).toBe(true);
    expect(h.latest().phase).toBe("idle");
    expect(h.requests.every((request) => request.signal.aborted || request.text === ONE)).toBe(true);
    h.speaker.handle(text(`${THREE} `));
    h.speaker.handle(done());
    expect(h.requests.some((request) => request.text.startsWith("Charlie"))).toBe(false);
  });

  it("shows the whole text on request, and the voice goes on", async () => {
    const h = harness({ seconds: () => 2 });
    h.speaker.handle(text(`${ONE} ${TWO} ${THREE} `));
    h.speaker.handle(done());
    await settle(100);
    h.speaker.showAll();
    expect(h.latest().full).toBe(true);
    await settle(2_500);
    expect(h.latest().phase).toBe("speaking");
  });

  it("offers the whole text after 10 s of preparing, and stops offering it when the voice starts", async () => {
    const h = harness({ delay: (textToSpeak) => (textToSpeak.startsWith("Alpha") ? 30_000 : 0) });
    h.speaker.handle(text(`${ONE} `));
    h.speaker.handle(done());
    await settle(OFFER_MS - 100);
    expect(h.latest().offerFull).toBe(false);
    await settle(200);
    expect(h.latest().offerFull).toBe(true);
    await settle(20_000);
    expect(h.latest().pieces).toHaveLength(1);
    expect(h.latest().offerFull).toBe(false);
  });
});

describe("createSpeaker: refused pieces and lag", () => {
  it("skips a refused piece and plays the next one", async () => {
    const h = harness({ refuse: (textToSpeak) => (textToSpeak.startsWith("Bravo") ? 500 : null), seconds: () => 1 });
    h.speaker.handle(text(`${ONE} ${TWO} ${THREE} `));
    h.speaker.handle(done());
    await settle(3_000);
    expect(h.latest().pieces.map((piece) => piece.text)).toEqual([ONE, THREE]);
  });

  it("does not show the whole text when the answer ends before its first piece starts", async () => {
    // The answer ends (done) as soon as its pieces are scheduled: the pieces still show when they start.
    const h = harness({ seconds: () => 1 });
    h.speaker.handle(text(`${ONE} `));
    h.speaker.handle(done());
    await settle(20);
    expect(h.latest().full).toBe(false);
    expect(h.latest().pieces).toEqual([]);
    await settle(200);
    expect(h.latest().full).toBe(false);
    expect(h.latest().pieces.map((piece) => piece.text)).toEqual([ONE]);
  });

  it("shows a mark that Jarvis is still preparing when the next piece is late", async () => {
    const h = harness({ delay: (textToSpeak) => (textToSpeak.startsWith("Bravo") ? 8_000 : 0), seconds: () => 1 });
    h.speaker.handle(text(`${ONE} ${TWO} `));
    h.speaker.handle(done());
    await settle(1_500);
    expect(h.latest().lagging).toBe(false);
    await settle(LAG_MS + 2_000);
    expect(h.latest().lagging).toBe(true);
    await settle(8_000);
    expect(h.latest().lagging).toBe(false);
  });
});

describe("createSpeaker: short sounds before the answer", () => {
  it("plays a waiting phrase, and the answer's pieces wait until it ends", async () => {
    const h = harness({ seconds: () => 1 });
    const phrase = h.speaker.sayFirst({ seconds: 2 });
    expect(phrase).not.toBeNull();
    h.speaker.handle(text(`${ONE} `));
    h.speaker.handle(done());
    await settle(100);
    expect(h.plays[1]?.when).toBeGreaterThanOrEqual(2.05 - 0.01);
    expect(h.latest().pieces).toEqual([]);
  });

  it("does not show the phrase as text", async () => {
    const h = harness();
    h.speaker.sayFirst({ seconds: 1 });
    await settle(1_500);
    expect(h.latest().pieces).toEqual([]);
    expect(h.latest().full).toBe(false);
  });

  it("says when it sounds: a phrase or an answer, not while it prepares", async () => {
    const h = harness({ seconds: () => 1, delay: () => 500 });
    expect(h.speaker.sounding()).toBe(false);
    void h.speaker.sayFirst({ seconds: 2 });
    expect(h.speaker.sounding()).toBe(true);
    await settle(2_500);
    expect(h.speaker.sounding()).toBe(false);
    h.speaker.handle(text(`${ONE} `));
    h.speaker.handle(done());
    expect(h.speaker.sounding()).toBe(false);
    await settle(700);
    expect(h.speaker.sounding()).toBe(true);
    h.speaker.stop();
    expect(h.speaker.sounding()).toBe(false);
  });

  it("cuts the phrase with stop", async () => {
    const h = harness();
    const phrase = h.speaker.sayFirst({ seconds: 5 });
    h.speaker.stop();
    await expect(phrase).resolves.toBeUndefined();
  });

  it("refuses to play a phrase once an answer runs", () => {
    const h = harness();
    h.speaker.handle(text(`${ONE} `));
    expect(h.speaker.sayFirst({ seconds: 1 })).toBeNull();
  });
});

describe("createSpeaker: the engine", () => {
  it("asks for one piece at a time, in order, and reports that it is busy", async () => {
    const h = harness({ delay: () => 1000 });
    h.speaker.handle(text(`${ONE} ${TWO} `));
    expect(h.speaker.busy()).toBe(true);
    await settle(1_000);
    expect(h.requests.map((request) => request.text)).toEqual([ONE, TWO].slice(0, h.requests.length));
    h.speaker.handle(done());
    await settle(5_000);
    expect(h.speaker.busy()).toBe(false);
  });

  it("plays two answers in order, with no gap between their pieces", async () => {
    const h = harness({ seconds: () => 1 });
    h.speaker.handle(text(`${ONE} `));
    h.speaker.handle(done("c1"));
    h.speaker.handle(text(`${TWO} `, "c2"));
    h.speaker.handle(done("c2"));
    await settle(200);
    expect(h.requests.map((request) => request.text)).toEqual([ONE, TWO]);
    // The last piece of an answer ends a paragraph: the pause before the next answer is the longer one.
    expect(h.plays[1]?.when).toBeCloseTo(0.05 + 1 + PARAGRAPH_GAP_S, 2);
  });

  it("cuts an answer that is ordered again, and does not resume it", async () => {
    const h = harness({ delay: () => 3000 });
    h.speaker.handle(text(`${ONE} `));
    h.speaker.handle(text(`${TWO} `));
    h.speaker.stop();
    h.speaker.handle(text(`${THREE} `, "c1"));
    h.speaker.handle(done("c1"));
    await settle(10_000);
    expect(h.requests.some((request) => request.text.startsWith("Charlie"))).toBe(false);
  });

  it("finishes an answer when a status of another order comes, as the summary needs", async () => {
    const h = harness({ seconds: () => 1 });
    h.speaker.handle(text(`${ONE} `));
    h.speaker.handle(status("thinking", "c2"));
    await settle(100);
    expect(h.latest().pieces.map((piece) => piece.text)).toEqual([ONE]);
  });

  it("ignores events without a command id, and events after dispose", async () => {
    const h = harness();
    h.speaker.handle(text(`${ONE} `, null as unknown as string));
    expect(h.requests).toEqual([]);
    h.speaker.dispose();
    h.speaker.handle(text(`${ONE} `));
    expect(h.requests).toEqual([]);
  });

  it("uses the paragraph gap constant of the rule", () => {
    expect(PARAGRAPH_GAP_S).toBe(0.7);
  });
});
