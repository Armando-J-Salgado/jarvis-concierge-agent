import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createVoiceAudio, joinBlocks, rmsLevel } from "./audio";
import { AudioDecodeError } from "./errors";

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
  currentTime = 0;
  /** What decodeAudioData gives: a buffer of this length, or a refusal when null. */
  static decodes: number | null = 1.5;
  decodeAudioData = vi.fn(async () => {
    if (FakeAudioContext.decodes === null) {
      throw new Error("EncodingError");
    }
    return { duration: FakeAudioContext.decodes };
  });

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

  it("decodes a recording and says its length from the buffer", async () => {
    FakeAudioContext.decodes = 2.25;
    const clip = await createVoiceAudio().decode(new ArrayBuffer(8));

    expect(clip.seconds).toBe(2.25);
  });

  it("refuses with AudioDecodeError a recording the browser cannot decode", async () => {
    FakeAudioContext.decodes = null;

    await expect(createVoiceAudio().decode(new ArrayBuffer(8))).rejects.toBeInstanceOf(AudioDecodeError);
  });

  it("reads the sound clock from the context, and 0 before there is one", () => {
    const audio = createVoiceAudio();
    expect(audio.now()).toBe(0);
    void audio.unlock();
    expect(audio.now()).toBe(0);
  });

  it("reads the level as 0 when nothing records or sounds", () => {
    expect(createVoiceAudio().level()).toBe(0);
  });
});

describe("startCapture and the capture worklet", () => {
  let addModule: (url: string) => Promise<void>;

  beforeEach(() => {
    class WorkletContext {
      static created = 0;
      readonly destination = {};
      readonly sampleRate = 48000;
      readonly audioWorklet: { addModule: (url: string) => Promise<void> };

      constructor() {
        WorkletContext.created += 1;
        this.audioWorklet = { addModule: (url: string) => addModule(url) };
      }

      createAnalyser() {
        return { fftSize: 0, connect: () => undefined, disconnect: () => undefined, getFloatTimeDomainData: () => undefined };
      }

      createMediaStreamSource() {
        return { connect: () => undefined, disconnect: () => undefined };
      }

      createGain() {
        return { gain: { value: 1 }, connect: () => undefined, disconnect: () => undefined };
      }
    }
    class FakeWorkletNode {
      readonly port: { onmessage: unknown } = { onmessage: null };
      connect(): void {
        return undefined;
      }
      disconnect(): void {
        return undefined;
      }
    }
    vi.stubGlobal("AudioContext", WorkletContext);
    vi.stubGlobal("AudioWorkletNode", FakeWorkletNode);
    vi.stubGlobal("navigator", { mediaDevices: { getUserMedia: vi.fn(async () => ({ getTracks: () => [] })) } });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("asks for the worklet again after a load that failed, instead of keeping the failure", async () => {
    addModule = vi.fn<(url: string) => Promise<void>>().mockRejectedValueOnce(new Error("load failed")).mockResolvedValue(undefined);
    const audio = createVoiceAudio();

    await expect(audio.startCapture()).rejects.toThrow("load failed");
    await expect(audio.startCapture()).resolves.toBeDefined();

    expect(addModule).toHaveBeenCalledTimes(2);
  });

  it("shares one load between two captures started at once", async () => {
    addModule = vi.fn<(url: string) => Promise<void>>().mockResolvedValue(undefined);
    const audio = createVoiceAudio();

    await Promise.all([audio.startCapture(), audio.startCapture()]);

    expect(addModule).toHaveBeenCalledTimes(1);
  });
});

describe("blockLevel", () => {
  it("is the level of a block of PCM16, scaled like rmsLevel and limited to 1", async () => {
    const { blockLevel } = await import("./audio");
    expect(blockLevel(new Int16Array(1280))).toBe(0);
    expect(blockLevel(new Int16Array(1280).fill(3277))).toBeCloseTo(0.4, 2);
    expect(blockLevel(new Int16Array(1280).fill(-32768))).toBe(1);
  });
});

describe("openMic", () => {
  it("tells its listener when the microphone goes away, and releases it", async () => {
    const track = Object.assign(new EventTarget(), { stop: vi.fn() });
    const node = () => ({ gain: { value: 1 }, connect: vi.fn(), disconnect: vi.fn() });
    vi.stubGlobal(
      "AudioContext",
      class {
        readonly sampleRate = 48000;
        readonly destination = {};
        readonly audioWorklet = { addModule: async () => undefined };
        createAnalyser = node;
        createMediaStreamSource = node;
        createGain = node;
      },
    );
    vi.stubGlobal(
      "AudioWorkletNode",
      class {
        readonly port = { onmessage: null };
        connect = vi.fn();
        disconnect = vi.fn();
      },
    );
    const getUserMedia = vi.fn(async () => ({ getTracks: () => [track] }));
    vi.stubGlobal("navigator", { mediaDevices: { getUserMedia } });
    const audio = createVoiceAudio();
    const onLost = vi.fn();
    await audio.openMic(() => undefined, onLost);

    track.dispatchEvent(new Event("ended"));

    expect(onLost).toHaveBeenCalledTimes(1);
    await audio.openMic(() => undefined, onLost);
    expect(getUserMedia).toHaveBeenCalledTimes(2);
    vi.unstubAllGlobals();
  });
});
