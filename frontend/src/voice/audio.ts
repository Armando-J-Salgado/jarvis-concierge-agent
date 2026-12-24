/**
 * The browser's audio for the voice (plan phase 6, feature 3): the microphone and the sound of
 * the answers. One AudioContext, made at first use. Nothing here is kept after a stop: the
 * recording is handed over once and the tracks are released (the browser's indicator goes off).
 */
import captureWorkletUrl from "./capture-worklet.js?url&no-inline";
import { AudioDecodeError } from "./errors";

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

/** The soft sound while Jarvis works (D-121): two sines that swell slowly, made here, no file. */
export interface Pulse {
  /** Starts it with a fade in. Does nothing when it already plays. */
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
}

/** The rate of the recordings sent to the backend (the STT model's rate). */
export const CAPTURE_RATE = 16000;
/** The longest recording: 30 s at 16 kHz. The dashboard sends it by itself at this length. */
export const MAX_SAMPLES = CAPTURE_RATE * 30;
/** How long unlock waits for the AudioContext to run (it may never resume without a gesture). */
const UNLOCK_WAIT_MS = 250;
/** Gain applied to the RMS so that normal speech reaches the top of the level scale. */
const LEVEL_GAIN = 4;
/** The waiting sound: two tones, a slow swell of PULSE_PERIOD_S, a peak near 0.04 (D-121). */
export const PULSE_TONES_HZ = [220, 330] as const;
export const PULSE_PERIOD_S = 2.4;
export const PULSE_FADE_IN_S = 0.4;
const PULSE_BASE_GAIN = 0.02;
const PULSE_DEPTH = 0.02;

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

    level(): number {
      if (active !== null) {
        return rmsLevel(active.analyser, scratch);
      }
      if (playing > 0 && output !== null) {
        return rmsLevel(output, scratch);
      }
      return 0;
    },

    pulse(): Pulse {
      let running: { ctx: AudioContext; envelope: GainNode; sources: AudioScheduledSourceNode[] } | null = null;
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
          const now = ctx.currentTime;
          const envelope = ctx.createGain();
          envelope.gain.setValueAtTime(0, now);
          envelope.gain.linearRampToValueAtTime(1, now + PULSE_FADE_IN_S);
          const body = ctx.createGain();
          body.gain.value = PULSE_BASE_GAIN;
          // The swell: a slow sine moves the body's gain between 0 and the peak.
          const lfo = ctx.createOscillator();
          lfo.frequency.value = 1 / PULSE_PERIOD_S;
          const depth = ctx.createGain();
          depth.gain.value = PULSE_DEPTH;
          lfo.connect(depth);
          depth.connect(body.gain);
          const sources: AudioScheduledSourceNode[] = [lfo];
          for (const frequency of PULSE_TONES_HZ) {
            const tone = ctx.createOscillator();
            tone.frequency.value = frequency;
            const level = ctx.createGain();
            level.gain.value = 0.5;
            tone.connect(level);
            level.connect(body);
            tone.start(now);
            sources.push(tone);
          }
          body.connect(envelope);
          envelope.connect(ctx.destination);
          lfo.start(now);
          running = { ctx, envelope, sources };
        },
        stop(fadeSeconds: number): void {
          if (running === null) {
            return;
          }
          const { ctx, envelope, sources } = running;
          running = null;
          const now = ctx.currentTime;
          envelope.gain.cancelScheduledValues(now);
          envelope.gain.setValueAtTime(envelope.gain.value, now);
          envelope.gain.linearRampToValueAtTime(0, now + fadeSeconds);
          const end = now + fadeSeconds + 0.05;
          for (const source of sources) {
            source.stop(end);
          }
          sources[sources.length - 1]?.addEventListener("ended", () => envelope.disconnect());
        },
      };
    },
  };
}
