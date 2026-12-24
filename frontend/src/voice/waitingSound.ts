/**
 * The waiting sound (plan phase 6, D-121): soft single notes with silence between them, like a
 * music box far away. Pure: it gives the samples of one loop, and `audio.ts` plays them. It is
 * never a steady tone, which sounds like a dial tone.
 */

/** One loop: two notes, each one with time to fade to silence before the next. */
export const LOOP_S = 6.4;
/** When each note starts, and its pitch: E4 and B3, low and close, so none of them stands out. */
const NOTES: readonly { at: number; hz: number }[] = [
  { at: 0.1, hz: 329.63 },
  { at: 3.3, hz: 246.94 },
];
/** The loudest sample. The voice peaks near 0.37, so the notes stay well behind it. */
export const PEAK = 0.022;
/** A slow start: without it a note has a click, and sounds like an alert. */
const ATTACK_S = 0.16;
const NOTE_S = 2.9;
/** How fast a note falls (seconds to about a third). */
const DECAY_S = 0.75;
/** A little of the octave gives warmth; it falls faster than the note. */
const OCTAVE = 0.12;

/** The loudness of a note `t` seconds after its start: 0 at both ends, smooth in between. */
function envelope(t: number): number {
  if (t <= 0 || t >= NOTE_S) {
    return 0;
  }
  const attack = t < ATTACK_S ? 0.5 - 0.5 * Math.cos((Math.PI * t) / ATTACK_S) : 1;
  const tail = 0.5 + 0.5 * Math.cos((Math.PI * t) / NOTE_S);
  return attack * Math.exp(-t / DECAY_S) * tail;
}

export function renderWaitingSound(rate: number): Float32Array<ArrayBuffer> {
  const samples = new Float32Array(Math.round(LOOP_S * rate));
  let loudest = 0;
  for (let i = 0; i < samples.length; i += 1) {
    let value = 0;
    for (const note of NOTES) {
      const t = i / rate - note.at;
      const level = envelope(t);
      if (level > 0) {
        const phase = 2 * Math.PI * note.hz * t;
        value += level * (Math.sin(phase) + OCTAVE * Math.exp(-t / 0.3) * Math.sin(2 * phase));
      }
    }
    samples[i] = value;
    loudest = Math.max(loudest, Math.abs(value));
  }
  return samples.map((value) => (value * PEAK) / loudest);
}
