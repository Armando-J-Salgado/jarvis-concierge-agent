/**
 * The soft chime that says "Hey Jarvis" was heard (plan 6B, § 6): two short notes, made here, no
 * file. At most 150 ms and quiet, so it never reads as an alarm. Pure: it gives the samples.
 */

export const CHIME_MS = 140;
/** The loudest sample: quiet, well behind the voice (which peaks near 0.37). */
export const CHIME_PEAK = 0.12;

interface Note {
  at: number;
  hz: number;
}
const NOTES: readonly Note[] = [
  { at: 0, hz: 880 },
  { at: 0.06, hz: 1318.5 },
];
const ATTACK_S = 0.005;
const DECAY = 30;
const NOTE_S = 0.1;

/** The samples of the chime at `rate`: starts and ends at silence, so there is no click. */
export function renderChime(rate: number): Float32Array<ArrayBuffer> {
  const length = Math.round((rate * CHIME_MS) / 1000);
  const samples = new Float32Array(length);
  for (let index = 0; index < length; index += 1) {
    const t = index / rate;
    let value = 0;
    for (const note of NOTES) {
      const since = t - note.at;
      if (since >= 0 && since < NOTE_S) {
        const envelope = Math.min(1, since / ATTACK_S) * Math.exp(-since * DECAY);
        value += envelope * Math.sin(2 * Math.PI * note.hz * t);
      }
    }
    samples[index] = value * CHIME_PEAK;
  }
  return samples;
}
