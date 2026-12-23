/**
 * The browser's audio for the voice: the microphone (capture) and the sound of the answers
 * (play). One AudioContext, made at first use. Implemented in the next step of feature 3; this
 * file holds the contract the speaker and the hook use.
 */

export interface Capture {
  /** Stops the recording and returns it as mono 16 kHz samples (at most 30 s). */
  stop(): Promise<Float32Array>;
  /** Stops the recording and throws the samples away. */
  cancel(): void;
}

export interface VoiceAudio {
  /** Resumes the AudioContext; true if it is "running" within 250 ms. Never waits without a limit. */
  unlock(): Promise<boolean>;
  /** Asks for the microphone and starts recording. May reject with the getUserMedia DOMException. */
  startCapture(): Promise<Capture>;
  /** Plays a WAV recording; resolves when it ends or when the signal aborts. Rejects if it cannot be decoded. */
  play(wav: ArrayBuffer, signal: AbortSignal): Promise<void>;
  /** The level from 0 to 1: the microphone while recording, else the sound, else 0. */
  level(): number;
}
