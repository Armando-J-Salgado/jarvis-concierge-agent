import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createVoiceAudio, joinBlocks, rmsLevel } from "./audio";

/** An analyser whose time-domain data is a constant value. */
function analyserReading(value: number): AnalyserNode {
  return {
    getFloatTimeDomainData(target: Float32Array) {
      target.fill(value);
    },
  } as unknown as AnalyserNode;
}

describe("rmsLevel", () => {
  it("scales the RMS of the samples and limits it to 1", () => {
    expect(rmsLevel(analyserReading(0.1), new Float32Array(64))).toBeCloseTo(0.4, 5);
    expect(rmsLevel(analyserReading(0.9), new Float32Array(64))).toBe(1);
    expect(rmsLevel(analyserReading(0), new Float32Array(64))).toBe(0);
  });
});

describe("joinBlocks", () => {
  it("joins the blocks in order", () => {
    const joined = joinBlocks([new Float32Array([1, 2]), new Float32Array([3])]);
    expect(Array.from(joined)).toEqual([1, 2, 3]);
  });
});

/** A stand-in for the browser's AudioContext: only what unlock and level touch. */
class FakeAudioContext {
  static created = 0;
  /** Whether resume() makes the context run (false: it never resolves, as without a gesture). */
  static resumeRuns = false;
  state: "suspended" | "running" = "suspended";
  readonly destination = {};
  readonly sampleRate = 48000;
  readonly audioWorklet = { addModule: vi.fn(async () => undefined) };

  constructor() {
    FakeAudioContext.created += 1;
  }

  resume(): Promise<void> {
    if (!FakeAudioContext.resumeRuns) {
      return new Promise<void>(() => undefined);
    }
    this.state = "running";
    return Promise.resolve();
  }

  createAnalyser() {
    return { fftSize: 0, connect: () => undefined, getFloatTimeDomainData: () => undefined };
  }
}

describe("createVoiceAudio", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    FakeAudioContext.created = 0;
    FakeAudioContext.resumeRuns = false;
    vi.stubGlobal("AudioContext", FakeAudioContext);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("does not wait forever for a context that never resumes: unlock says false after 250 ms", async () => {
    const audio = createVoiceAudio();

    const unlocked = audio.unlock();
    await vi.advanceTimersByTimeAsync(250);

    await expect(unlocked).resolves.toBe(false);
  });

  it("says true when the context runs after resume", async () => {
    FakeAudioContext.resumeRuns = true;
    const audio = createVoiceAudio();

    await expect(audio.unlock()).resolves.toBe(true);
  });

  it("makes one AudioContext for the page, at first use", async () => {
    const audio = createVoiceAudio();
    expect(FakeAudioContext.created).toBe(0);

    const first = audio.unlock();
    void audio.level();
    await vi.advanceTimersByTimeAsync(250);
    await first;

    expect(FakeAudioContext.created).toBe(1);
  });

  it("says false, and does not throw, where the browser has no Web Audio", async () => {
    vi.stubGlobal("AudioContext", undefined);

    await expect(createVoiceAudio().unlock()).resolves.toBe(false);
  });

  it("reads the level as 0 when nothing records or sounds", () => {
    expect(createVoiceAudio().level()).toBe(0);
  });
});
