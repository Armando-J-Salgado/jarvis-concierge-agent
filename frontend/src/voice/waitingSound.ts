/**
 * The waiting sound (plan phase 6, D-124): three quick notes that rise and a short rest, like the
 * dots of "typing…", so it feels like something is loading. Pure: it gives the samples of one
 * loop, and `audio.ts` plays them. It is never a steady tone, which sounds like a dial tone.
 */

/** One loop: the three notes and the rest. */
export const LOOP_S = 7 / 6;
interface Note {
  at: number;
  hz: number;
  gain: number;
  /** How fast the note falls (seconds to about a third). */
  decay: number;
}
/** G4, B4 and D5. The last one rings a little longer, and closes the group. */
const NOTES: readonly Note[] = [
  { at: 0, hz: 392, gain: 0.8, decay: 0.09 },
  { at: 0.17 / 1.2, hz: 493.88, gain: 0.9, decay: 0.09 },
  { at: 0.34 / 1.2, hz: 587.33, gain: 1, decay: 0.13 },
];
/** The loudest sample. The voice peaks near 0.37, so the notes stay well behind it. */
export const PEAK = 0.0185;
/** Short, so the notes feel quick, but not zero: without it each note has a click. */
const ATTACK_S = 0.012;
/** A little of the octave gives warmth; it falls faster than the note. */
const OCTAVE = 0.15;

/** One note `t` seconds after its start: silent at both ends, smooth in between. */
function noteAt(note: Note, t: number): number {
  const length = note.decay * 7;
  if (t >= length) {
    return 0;
  }
  const attack = t < ATTACK_S ? 0.5 - 0.5 * Math.cos((Math.PI * t) / ATTACK_S) : 1;
  const tail = 0.5 + 0.5 * Math.cos((Math.PI * t) / length);
  const phase = 2 * Math.PI * note.hz * t;
  const tone = Math.sin(phase) + OCTAVE * Math.exp(-t / (note.decay * 0.4)) * Math.sin(2 * phase);
  return note.gain * attack * Math.exp(-t / note.decay) * tail * tone;
}

export function renderWaitingSound(rate: number): Float32Array<ArrayBuffer> {
  const samples = new Float32Array(Math.round(LOOP_S * rate));
  let loudest = 0;
  for (let i = 0; i < samples.length; i += 1) {
    const now = i / rate;
    // The end of a note that crosses the loop sounds at its start, so the loop has no seam.
    const value = NOTES.reduce((sum, note) => sum + noteAt(note, (now - note.at + LOOP_S) % LOOP_S), 0);
    samples[i] = value;
    loudest = Math.max(loudest, Math.abs(value));
  }
  return samples.map((value) => (value * PEAK) / loudest);
}
