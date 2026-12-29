/**
 * The browser's audio for the voice (plan phase 6, feature 3): the microphone and the sound of
 * the answers. One AudioContext, made at first use. Nothing here is kept after a stop: the
 * recording is handed over once and the tracks are released (the browser's indicator goes off).
 */
import captureWorkletUrl from "./capture-worklet.js?url&no-inline";
import wakeWorkletUrl from "./wake-worklet.js?url&no-inline";
import { blocksToSamples, LIMIT_BLOCKS } from "./blocks";
import { renderChime } from "./chime";
import { AudioDecodeError } from "./errors";
import { renderWaitingSound } from "./waitingSound";

/** The shared microphone for "Hey Jarvis": release it with `close`; it closes with its last listener. */
export interface OpenMic {
  close(): void;
}

interface SharedMic {
  stream: MediaStream;
  source: MediaStreamAudioSourceNode;
  worklet: AudioWorkletNode;
  silence: GainNode;
  listeners: Set<(block: Int16Array) => void>;
  /** Told once when the microphone goes away by itself (unplugged, or taken by the system). */
  lost: Set<() => void>;
}

export interface Capture {
  /** Stops the recording and returns it as mono 16 kHz samples (at most 30 s). */
  stop(): Promise<Float32Array>;
  /** Stops the recording and throws the samples away. */
  cancel(): void;
}

/** A decoded recording: its length in seconds, and the browser buffer to play. */
export interface Clip {
  readonly seconds: number;
}

class DecodedClip implements Clip {
  constructor(
    readonly seconds: number,
    readonly buffer: AudioBuffer,
  ) {}
}

/** The soft sound while Jarvis works (D-121, D-124): three quick notes and a rest, made in `waitingSound.ts`, no file. */
export interface Pulse {
  /** Starts it (its notes start slowly by themselves). Does nothing when it already plays. */
  start(): void;
  /** Fades it out in `fadeSeconds` and frees its nodes. Does nothing when it is not playing. */
  stop(fadeSeconds: number): void;
}

export interface VoiceAudio {
  /** Resumes the AudioContext; true if it is "running" within 250 ms. Never waits without a limit. */
  unlock(): Promise<boolean>;
  /** Asks for the microphone and starts recording. May reject with the getUserMedia DOMException. */
  startCapture(): Promise<Capture>;
  /** Decodes a WAV recording; its length comes from the recording. Rejects with AudioDecodeError. */
  decode(wav: ArrayBuffer): Promise<Clip>;
  /** The sound clock in seconds (the AudioContext time): where a clip is scheduled from. */
  now(): number;
  /** Plays a clip from `when` on the sound clock; resolves when it ends or when the signal aborts. */
  schedule(clip: Clip, when: number, signal: AbortSignal): Promise<void>;
  /** The level from 0 to 1: the microphone while recording, else the sound, else 0. */
  level(): number;
  /** The waiting sound (D-121). It is not part of `level()`: it never moves the orb. */
  pulse(): Pulse;
  /**
   * Opens the shared microphone for "Hey Jarvis" (plan 6B, § 6): no echo cancellation, noise
   * suppression or gain control, the device's rate, and blocks of 80 ms at 16 kHz to `onBlock`.
   * May reject like getUserMedia. While it is open, a click recording shares it. `onLost` is called
   * when the microphone goes away by itself; it is already released then.
   */
  openMic(onBlock: (block: Int16Array) => void, onLost: () => void): Promise<OpenMic>;
  /** The short soft chime for a heard phrase (plan 6B): made here, at most 150 ms. */
  chime(): void;
}

/** The level of one block of PCM16, scaled like `rmsLevel`. */
export function blockLevel(block: Int16Array): number {
  let sum = 0;
  for (const sample of block) {
    const value = sample / 32768;
    sum += value * value;
  }
  return Math.min(1, Math.sqrt(sum / Math.max(1, block.length)) * LEVEL_GAIN);
}

/** The rate of the recordings sent to the backend (the STT model's rate). */
export const CAPTURE_RATE = 16000;
/** The longest recording: 30 s at 16 kHz. The dashboard sends it by itself at this length. */
export const MAX_SAMPLES = CAPTURE_RATE * 30;
/** How long unlock waits for the AudioContext to run (it may never resume without a gesture). */
const UNLOCK_WAIT_MS = 250;
/** Gain applied to the RMS so that normal speech reaches the top of the level scale. */
const LEVEL_GAIN = 4;

/** The root mean square of the analyser's time-domain data, scaled to 0..1. No allocation. */
export function rmsLevel(analyser: AnalyserNode, scratch: Float32Array<ArrayBuffer>): number {
  analyser.getFloatTimeDomainData(scratch);
  let sum = 0;
  for (const sample of scratch) {
    sum += sample * sample;
  }
  const rms = Math.sqrt(sum / scratch.length);
  return Math.min(1, rms * LEVEL_GAIN);
}

/** Joins the worklet's blocks into one array. */
export function joinBlocks(blocks: Float32Array[]): Float32Array {
  const total = blocks.reduce((count, block) => count + block.length, 0);
  const joined = new Float32Array(total);
  let offset = 0;
  for (const block of blocks) {
    joined.set(block, offset);
    offset += block.length;
  }
  return joined;
}

/** Resamples the recording to 16 kHz mono, at most 30 s (the offline renderer does the work). */
async function toCaptureRate(samples: Float32Array, rate: number): Promise<Float32Array> {
  if (samples.length === 0) {
    return new Float32Array(0);
  }
  const length = Math.max(1, Math.ceil((samples.length * CAPTURE_RATE) / rate));
  const offline = new OfflineAudioContext(1, length, CAPTURE_RATE);
  const buffer = offline.createBuffer(1, samples.length, rate);
  buffer.copyToChannel(new Float32Array(samples), 0);
  const source = offline.createBufferSource();
  source.buffer = buffer;
  source.connect(offline.destination);
  source.start();
  const rendered = await offline.startRendering();
  return rendered.getChannelData(0).slice(0, MAX_SAMPLES);
}

export function createVoiceAudio(): VoiceAudio {
  let context: AudioContext | null = null;
  let output: AnalyserNode | null = null;
  let playing = 0;
  let loadingWorklet: Promise<void> | null = null;
  let active: { stop(): Promise<Float32Array>; cancel(): void; analyser: AnalyserNode } | null = null;
  const scratch = new Float32Array(1024);
  // The shared microphone of "Hey Jarvis": one stream for the listening and the click recordings.
  let shared: SharedMic | null = null;
  let opening: Promise<SharedMic> | null = null;
  let loadingWakeWorklet: Promise<void> | null = null;
  let sharedRms = 0;
  let sharedRecording = false;

  function loadWakeWorklet(ctx: AudioContext): Promise<void> {
    if (loadingWakeWorklet === null) {
      loadingWakeWorklet = ctx.audioWorklet.addModule(wakeWorkletUrl).catch((error: unknown) => {
        loadingWakeWorklet = null;
        throw error;
      });
    }
    return loadingWakeWorklet;
  }

  async function openShared(): Promise<SharedMic> {
    const ctx = getContext();
    if (navigator.mediaDevices === undefined) {
      throw new Error("media devices are not available");
    }
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: false },
    });
    try {
      await loadWakeWorklet(ctx);
    } catch (error: unknown) {
      for (const track of stream.getTracks()) {
        track.stop();
      }
      throw error;
    }
    const source = ctx.createMediaStreamSource(stream);
    const worklet = new AudioWorkletNode(ctx, "wake-blocks");
    // A muted gain keeps the worklet in the graph without sending the microphone to the speakers.
    const silence = ctx.createGain();
    silence.gain.value = 0;
    const mic: SharedMic = { stream, source, worklet, silence, listeners: new Set(), lost: new Set() };
    worklet.port.onmessage = (event: MessageEvent<ArrayBuffer>) => {
      const block = new Int16Array(event.data);
      sharedRms = blockLevel(block);
      for (const listener of mic.listeners) {
        listener(block);
      }
    };
    source.connect(worklet);
    worklet.connect(silence);
    silence.connect(ctx.destination);
    for (const track of stream.getTracks()) {
      // Not fired by our own stop(): only when the device goes away.
      track.addEventListener("ended", () => {
        const lost = [...mic.lost];
        mic.lost.clear();
        closeShared(mic);
        for (const tell of lost) {
          tell();
        }
      });
    }
    shared = mic;
    return mic;
  }

  function closeShared(mic: SharedMic): void {
    mic.worklet.port.onmessage = null;
    mic.source.disconnect();
    mic.worklet.disconnect();
    mic.silence.disconnect();
    for (const track of mic.stream.getTracks()) {
      track.stop();
    }
    if (shared === mic) {
      shared = null;
    }
    sharedRms = 0;
  }

  /** A click recording on the shared microphone: its blocks, at most 30 s, joined when stopped. */
  function startSharedCapture(mic: SharedMic): Capture {
    const blocks: Int16Array[] = [];
    let released = false;
    const listener = (block: Int16Array): void => {
      if (blocks.length < LIMIT_BLOCKS) {
        blocks.push(block);
      }
    };
    mic.listeners.add(listener);
    sharedRecording = true;
    const release = (): void => {
      if (released) {
        return;
      }
      released = true;
      sharedRecording = false;
      mic.listeners.delete(listener);
      if (mic.listeners.size === 0) {
        closeShared(mic);
      }
    };
    return {
      async stop(): Promise<Float32Array> {
        release();
        const joined = blocksToSamples(blocks);
        blocks.length = 0;
        return joined.slice(0, MAX_SAMPLES);
      },
      cancel(): void {
        release();
        blocks.length = 0;
      },
    };
  }

  /** The one AudioContext of the page, and the analyser that every answer goes through. */
  function getContext(): AudioContext {
    if (context === null) {
      context = new AudioContext();
      output = context.createAnalyser();
      output.fftSize = 1024;
      output.connect(context.destination);
    }
    return context;
  }

  /** One load for the page: captures started at once share it. A failed load is dropped, so the next try asks again. */
  function loadWorklet(ctx: AudioContext): Promise<void> {
    if (loadingWorklet === null) {
      loadingWorklet = ctx.audioWorklet.addModule(captureWorkletUrl).catch((error: unknown) => {
        loadingWorklet = null;
        throw error;
      });
    }
    return loadingWorklet;
  }

  return {
    async unlock(): Promise<boolean> {
      let ctx: AudioContext;
      try {
        ctx = getContext();
      } catch {
        // No Web Audio in this browser: the answers stay as text.
        return false;
      }
      if (ctx.state === "running") {
        return true;
      }
      let timer: ReturnType<typeof setTimeout> | undefined;
      const waited = new Promise<boolean>((resolve) => {
        timer = setTimeout(() => resolve(false), UNLOCK_WAIT_MS);
      });
      const resumed = ctx.resume().then(
        () => ctx.state === "running",
        () => false,
      );
      try {
        return await Promise.race([resumed, waited]);
      } finally {
        clearTimeout(timer);
      }
    },

    async startCapture(): Promise<Capture> {
      if (shared !== null) {
        // With "Hey Jarvis" on, the recording takes the blocks of the shared microphone.
        return startSharedCapture(shared);
      }
      const ctx = getContext();
      if (navigator.mediaDevices === undefined) {
        throw new Error("media devices are not available");
      }
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
      });
      const blocks: Float32Array[] = [];
      const release = (): void => {
        for (const track of stream.getTracks()) {
          track.stop();
        }
      };
      try {
        await loadWorklet(ctx);
      } catch (error: unknown) {
        release();
        throw error;
      }
      const source = ctx.createMediaStreamSource(stream);
      const worklet = new AudioWorkletNode(ctx, "capture-worklet");
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 1024;
      // A muted gain keeps the worklet in the graph without sending the microphone to the speakers.
      const silence = ctx.createGain();
      silence.gain.value = 0;
      worklet.port.onmessage = (event: MessageEvent<Float32Array>) => {
        blocks.push(event.data);
      };
      source.connect(worklet);
      source.connect(analyser);
      worklet.connect(silence);
      silence.connect(ctx.destination);
      const rate = ctx.sampleRate;

      const teardown = (): void => {
        worklet.port.onmessage = null;
        source.disconnect();
        worklet.disconnect();
        silence.disconnect();
        analyser.disconnect();
        release();
        if (active?.analyser === analyser) {
          active = null;
        }
      };

      const capture = {
        analyser,
        async stop(): Promise<Float32Array> {
          teardown();
          const joined = joinBlocks(blocks);
          blocks.length = 0;
          return toCaptureRate(joined, rate);
        },
        cancel(): void {
          teardown();
          blocks.length = 0;
        },
      };
      active = capture;
      return { stop: () => capture.stop(), cancel: () => capture.cancel() };
    },

    async decode(wav: ArrayBuffer): Promise<Clip> {
      const ctx = getContext();
      try {
        const buffer = await ctx.decodeAudioData(wav.slice(0));
        return new DecodedClip(buffer.duration, buffer);
      } catch {
        throw new AudioDecodeError();
      }
    },

    now(): number {
      return context?.currentTime ?? 0;
    },

    schedule(clip: Clip, when: number, signal: AbortSignal): Promise<void> {
      const ctx = getContext();
      if (!(clip instanceof DecodedClip)) {
        return Promise.reject(new Error("the clip was not decoded by this audio"));
      }
      if (signal.aborted) {
        return Promise.resolve();
      }
      return new Promise<void>((resolve) => {
        const source = ctx.createBufferSource();
        source.buffer = clip.buffer;
        source.connect(output ?? ctx.destination);
        const finish = (): void => {
          signal.removeEventListener("abort", onAbort);
          source.onended = null;
          playing -= 1;
          resolve();
        };
        const onAbort = (): void => {
          try {
            source.stop();
          } catch {
            // Not started yet, or already stopped: nothing to cut.
          }
          finish();
        };
        source.onended = finish;
        signal.addEventListener("abort", onAbort);
        playing += 1;
        source.start(when);
      });
    },

    async openMic(onBlock: (block: Int16Array) => void, onLost: () => void): Promise<OpenMic> {
      if (shared === null && opening === null) {
        opening = openShared().finally(() => {
          opening = null;
        });
      }
      const mic = shared ?? (await (opening ?? openShared()));
      mic.listeners.add(onBlock);
      mic.lost.add(onLost);
      return {
        close(): void {
          mic.lost.delete(onLost);
          mic.listeners.delete(onBlock);
          if (mic.listeners.size === 0) {
            closeShared(mic);
          }
        },
      };
    },

    chime(): void {
      let ctx: AudioContext;
      try {
        ctx = getContext();
      } catch {
        // No Web Audio here: no chime.
        return;
      }
      const samples = renderChime(ctx.sampleRate);
      const buffer = ctx.createBuffer(1, samples.length, ctx.sampleRate);
      buffer.copyToChannel(samples, 0);
      const source = ctx.createBufferSource();
      source.buffer = buffer;
      source.connect(output ?? ctx.destination);
      source.start();
    },

    level(): number {
      if (active !== null) {
        return rmsLevel(active.analyser, scratch);
      }
      if (sharedRecording) {
        return sharedRms;
      }
      if (playing > 0 && output !== null) {
        return rmsLevel(output, scratch);
      }
      return 0;
    },

    pulse(): Pulse {
      let sound: AudioBuffer | null = null;
      let running: { ctx: AudioContext; envelope: GainNode; source: AudioBufferSourceNode } | null = null;
      return {
        start(): void {
          if (running !== null) {
            return;
          }
          let ctx: AudioContext;
          try {
            ctx = getContext();
          } catch {
            // No Web Audio here: there is no waiting sound.
            return;
          }
          if (sound === null) {
            const samples = renderWaitingSound(ctx.sampleRate);
            sound = ctx.createBuffer(1, samples.length, ctx.sampleRate);
            sound.copyToChannel(samples, 0);
          }
          const envelope = ctx.createGain();
          envelope.connect(ctx.destination);
          const source = ctx.createBufferSource();
          source.buffer = sound;
          source.loop = true;
          source.connect(envelope);
          source.start();
          running = { ctx, envelope, source };
        },
        stop(fadeSeconds: number): void {
          if (running === null) {
            return;
          }
          const { ctx, envelope, source } = running;
          running = null;
          const now = ctx.currentTime;
          envelope.gain.setValueAtTime(1, now);
          envelope.gain.linearRampToValueAtTime(0, now + fadeSeconds);
          source.addEventListener("ended", () => envelope.disconnect());
          source.stop(now + fadeSeconds + 0.05);
        },
      };
    },
  };
}
