// The fake microphone of the "Hey Jarvis" scenarios (plan 6B, § 6). Chromium plays this WAV as the
// microphone (`--use-file-for-fake-audio-capture`). The backend's fake detector (JARVIS_VOICE=fake)
// fires on a block whose peak is at least 0.5 after a quieter one, and counts a block as voice when
// its RMS is at least 0.01. So the file holds: a second of silence, the phrase (a loud burst), a
// voice for the order, and a long silence, so that the loop of the file never says the phrase again
// while a scenario runs.
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

export const WAKE_RATE = 16_000;
/** Where the file lives: in the Playwright output folder (never in the repo, it is generated). */
export const WAKE_WAV_PATH = fileURLToPath(new URL("../test-results/wake/phrase.wav", import.meta.url));

interface Segment {
  seconds: number;
  amplitude: number;
  hz: number;
}

/** The segments in order: silence, the phrase, a gap, the order's voice, and a long silence. */
const SEGMENTS: readonly Segment[] = [
  { seconds: 1, amplitude: 0, hz: 0 },
  { seconds: 0.16, amplitude: 0.6, hz: 300 },
  { seconds: 0.2, amplitude: 0, hz: 0 },
  { seconds: 1.6, amplitude: 0.2, hz: 200 },
  { seconds: 60, amplitude: 0, hz: 0 },
];

/** A mono 16-bit PCM WAV of the segments above, at 16 kHz. */
export function wakeWavBytes(): Buffer {
  const samples: number[] = [];
  for (const segment of SEGMENTS) {
    const count = Math.round(segment.seconds * WAKE_RATE);
    for (let index = 0; index < count; index += 1) {
      const t = index / WAKE_RATE;
      const value = segment.amplitude * Math.sin(2 * Math.PI * segment.hz * t);
      samples.push(Math.round(Math.max(-1, Math.min(1, value)) * 32767));
    }
  }
  const data = Buffer.alloc(samples.length * 2);
  samples.forEach((sample, index) => data.writeInt16LE(sample, index * 2));
  const header = Buffer.alloc(44);
  header.write("RIFF", 0, "ascii");
  header.writeUInt32LE(36 + data.length, 4);
  header.write("WAVE", 8, "ascii");
  header.write("fmt ", 12, "ascii");
  header.writeUInt32LE(16, 16);
  header.writeUInt16LE(1, 20);
  header.writeUInt16LE(1, 22);
  header.writeUInt32LE(WAKE_RATE, 24);
  header.writeUInt32LE(WAKE_RATE * 2, 28);
  header.writeUInt16LE(2, 32);
  header.writeUInt16LE(16, 34);
  header.write("data", 36, "ascii");
  header.writeUInt32LE(data.length, 40);
  return Buffer.concat([header, data]);
}

/** Writes the file where the browser's fake microphone reads it. Called before the browser starts. */
export function writeWakeWav(): void {
  mkdirSync(dirname(WAKE_WAV_PATH), { recursive: true });
  writeFileSync(WAKE_WAV_PATH, wakeWavBytes());
}
