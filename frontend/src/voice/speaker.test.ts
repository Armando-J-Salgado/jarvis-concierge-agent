import { describe, expect, it, vi, type Mock } from "vitest";
import { ApiError } from "../api/client";
import type { DashboardEvent } from "../events/schema";
import type { VoiceAudio } from "./audio";
import { AudioDecodeError } from "./errors";
import { BLOCKED_NOTICE, UNAVAILABLE_NOTICE, createSpeaker, type SpeakerOptions } from "./speaker";

const TS = "2026-12-23T15:00:00Z";

function ev(type: DashboardEvent["type"], payload: unknown, commandId: string | null = "c1"): DashboardEvent {
  return { v: 1, type, command_id: commandId, ts: TS, payload } as DashboardEvent;
}
const text = (delta: string, id = "c1") => ev("text", { delta }, id);
const status = (state: string, id: string | null = "c1") => ev("status", { state, position: null }, id);

/** Lets the pending promises run (the speaker works through promises). */
async function settle(): Promise<void> {
  for (let i = 0; i < 5; i += 1) {
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
}

interface Playing {
  wav: ArrayBuffer;
  signal: AbortSignal;
  end(): void;
  fail(error: unknown): void;
}

/** Audio that holds each sentence until the test ends it, or until the speaker aborts it. */
function fakeAudio(overrides: Partial<VoiceAudio> = {}) {
  const plays: Playing[] = [];
  const audio = {
    unlock: vi.fn(async () => true),
    startCapture: vi.fn(),
    level: () => 0,
    play: vi.fn<(wav: ArrayBuffer, signal: AbortSignal) => Promise<void>>(
      (wav, signal) =>
        new Promise<void>((resolve, reject) => {
          plays.push({ wav, signal, end: resolve, fail: reject });
          signal.addEventListener("abort", () => resolve());
        }),
    ),
    ...overrides,
  };
  return { audio: audio as unknown as VoiceAudio, plays, mock: audio };
}

interface Harness {
  speakerOptions: SpeakerOptions;
  sentences: (string | null)[];
  notices: string[];
  requests: string[];
  accepting: { value: boolean };
  audio: ReturnType<typeof fakeAudio>;
}

function harness(
  overrides: { speak?: SpeakerOptions["speak"]; audio?: Partial<VoiceAudio>; accepting?: boolean } = {},
): Harness {
  const sentences: (string | null)[] = [];
  const notices: string[] = [];
  const requests: string[] = [];
  const accepting = { value: overrides.accepting ?? true };
  const audio = fakeAudio(overrides.audio);
  const speakerOptions: SpeakerOptions = {
    speak:
      overrides.speak ??
      (async (sentence) => {
        requests.push(sentence);
        return new ArrayBuffer(8);
      }),
    audio: audio.audio,
    accepting: () => accepting.value,
    onSentence: (sentence) => sentences.push(sentence),
    onNotice: (notice) => notices.push(notice),
  };
  return { speakerOptions, sentences, notices, requests, accepting, audio };
}

describe("createSpeaker: what is spoken", () => {
  it("asks for each complete sentence and plays them in order", async () => {
    const h = harness();
    const speaker = createSpeaker(h.speakerOptions);

    speaker.handle(text("First one. Second one. Third"));
    await settle();
    expect(h.requests).toEqual(["First one.", "Second one."]);
    h.audio.plays[0]?.end();
    await settle();
    expect(h.audio.plays[1]?.wav).toBeDefined();
    h.audio.plays[1]?.end();
    await settle();
    expect(h.sentences).toEqual(["First one.", "Second one.", null]);
  });

  it("asks for at most one sentence in advance", async () => {
    const h = harness();
    const speaker = createSpeaker(h.speakerOptions);

    speaker.handle(text("A. B. C. D. "));
    await settle();

    expect(h.requests).toEqual(["A.", "B."]);
    expect(h.audio.plays).toHaveLength(1);
  });

  it("flushes the unfinished sentence when the order is done", async () => {
    const h = harness();
    const speaker = createSpeaker(h.speakerOptions);

    speaker.handle(text("Almost done"));
    speaker.handle(ev("done", { session_id: null }));
    await settle();

    expect(h.requests).toEqual(["Almost done"]);
  });

  it("flushes on error of the same command, and on idle", async () => {
    const h = harness();
    const speaker = createSpeaker(h.speakerOptions);
    speaker.handle(text("Partial one"));
    speaker.handle(ev("error", { kind: "internal_error", message: "x" }));
    speaker.handle(text("Partial two", "c2"));
    speaker.handle(status("idle", null));
    await settle();

    expect(h.requests).toEqual(["Partial one", "Partial two"]);
  });

  it("does not flush on queued, but does on thinking or acting of another order", async () => {
    const h = harness();
    const speaker = createSpeaker(h.speakerOptions);
    speaker.handle(text("Waiting"));
    speaker.handle(status("queued", "c2"));
    await settle();
    expect(h.requests).toEqual([]);

    speaker.handle(status("thinking", "c2"));
    await settle();
    expect(h.requests).toEqual(["Waiting"]);
  });

  it("speaks an answer of a job that publishes no done, from its one delta", async () => {
    const h = harness();
    const speaker = createSpeaker(h.speakerOptions);

    speaker.handle(text("Good morning. You have two meetings.", "job9"));
    speaker.handle(status("idle", null));
    await settle();

    expect(h.requests).toEqual(["Good morning.", "You have two meetings."]);
  });

  it("plays two answers one after the other, in order", async () => {
    const h = harness();
    const speaker = createSpeaker(h.speakerOptions);

    speaker.handle(text("Old answer", "c1"));
    speaker.handle(text("New answer. X", "c2"));
    await settle();
    expect(h.requests).toEqual(["Old answer", "New answer."]);
    h.audio.plays[0]?.end();
    await settle();

    expect(h.audio.plays[1]?.wav).toBeDefined();
    expect(h.sentences).toEqual(["Old answer", "New answer."]);
  });

  it("does not cut a sentence that sounds when a background status arrives", async () => {
    const h = harness();
    const speaker = createSpeaker(h.speakerOptions);
    speaker.handle(text("Still talking. Yes"));
    await settle();

    speaker.handle(status("thinking", "job"));
    await settle();

    expect(h.audio.plays[0]?.signal.aborted).toBe(false);
  });

  it("does not speak a text that arrives while the user is recording, and drops that order", async () => {
    const h = harness({ accepting: false });
    const speaker = createSpeaker(h.speakerOptions);

    speaker.handle(text("Ignored. "));
    h.accepting.value = true;
    speaker.handle(text("Still ignored. "));
    await settle();

    expect(h.requests).toEqual([]);
  });
});

describe("createSpeaker: streaming and the unlock", () => {
  it("asks for the next sentence as soon as it is complete, while the current one sounds", async () => {
    const h = harness();
    const speaker = createSpeaker(h.speakerOptions);
    speaker.handle(text("One. T"));
    await settle();
    expect(h.requests).toEqual(["One."]);

    speaker.handle(text("wo. Three. X"));
    await settle();

    expect(h.audio.plays).toHaveLength(1);
    expect(h.requests).toEqual(["One.", "Two."]);
  });

  it("asks the browser to unlock the sound before each sentence", async () => {
    const h = harness();
    const speaker = createSpeaker(h.speakerOptions);
    speaker.handle(text("A. B. X"));
    await settle();
    h.audio.plays[0]?.end();
    await settle();
    h.audio.plays[1]?.end();
    await settle();

    expect(h.audio.mock.unlock).toHaveBeenCalledTimes(2);
  });
});

describe("createSpeaker: stop", () => {
  it("aborts the sentence that sounds and the request ahead, empties the queue and drops the order", async () => {
    const h = harness();
    const speaker = createSpeaker(h.speakerOptions);
    speaker.handle(text("One. Two. Three. X"));
    await settle();
    const first = h.audio.plays[0];

    speaker.stop();
    await settle();
    speaker.handle(text(" Four. "));
    await settle();

    expect(first?.signal.aborted).toBe(true);
    expect(h.requests).toEqual(["One.", "Two."]);
    expect(h.sentences.at(-1)).toBeNull();
  });

  it("is idempotent and says nothing when there was nothing to say", () => {
    const h = harness();
    const speaker = createSpeaker(h.speakerOptions);

    speaker.stop();
    speaker.stop();

    expect(h.sentences).toEqual([]);
    expect(h.notices).toEqual([]);
  });

  it("does not report its own abort as an error", async () => {
    const h = harness();
    const speaker = createSpeaker(h.speakerOptions);
    speaker.handle(text("Long answer. X"));
    await settle();

    speaker.stop();
    await settle();

    expect(h.notices).toEqual([]);
  });

  it("stops everything when disposed", async () => {
    const h = harness();
    const speaker = createSpeaker(h.speakerOptions);
    speaker.handle(text("Talking. More"));
    await settle();

    speaker.dispose();
    speaker.handle(text("Late. "));
    await settle();

    expect(h.audio.plays[0]?.signal.aborted).toBe(true);
    expect(h.requests).toEqual(["Talking."]);
  });
});

describe("createSpeaker: errors", () => {
  it("skips a sentence the backend refuses with 400 or 500, and goes on", async () => {
    const h = harness({
      speak: async (sentence) => {
        if (sentence === "Bad.") {
          throw new ApiError(400, "HTTP 400", "invalid_text");
        }
        return new ArrayBuffer(8);
      },
    });
    const speaker = createSpeaker(h.speakerOptions);

    speaker.handle(text("Bad. Good. X"));
    await settle();
    h.audio.plays[0]?.end();
    await settle();

    expect(h.audio.plays).toHaveLength(1);
    expect(h.notices).toEqual([]);
    expect(h.audio.plays[0]?.wav.byteLength).toBe(8);
  });

  it("skips a sentence whose WAV cannot be decoded", async () => {
    const h = harness();
    const speaker = createSpeaker(h.speakerOptions);
    (h.audio.mock.play as unknown as Mock).mockImplementationOnce(async () => {
      throw new AudioDecodeError();
    });

    speaker.handle(text("Broken. Fine. X"));
    await settle();
    h.audio.plays[0]?.end();
    await settle();

    expect(h.notices).toEqual([]);
    expect(h.requests).toEqual(["Broken.", "Fine."]);
  });

  it("stops and gives one notice when the voice cannot speak", async () => {
    const h = harness({
      speak: async () => {
        throw new ApiError(503, "HTTP 503", "voice_not_ready");
      },
    });
    const speaker = createSpeaker(h.speakerOptions);

    speaker.handle(text("Hello. Again. X"));
    await settle();

    expect(h.notices).toEqual([UNAVAILABLE_NOTICE]);
    expect(h.sentences.at(-1)).toBeNull();
  });

  it("stops with the blocked notice when the browser does not unlock the sound", async () => {
    const h = harness({ audio: { unlock: vi.fn(async () => false) } });
    const speaker = createSpeaker(h.speakerOptions);

    speaker.handle(text("Hello. X"));
    await settle();

    expect(h.notices).toEqual([BLOCKED_NOTICE]);
    expect(h.audio.plays).toEqual([]);
  });
});
