/**
 * How long the answer under the orb stays before it fades (D-119). Pure: the caption counts the
 * time with these numbers, and the tests check them alone.
 */

/** After the voice ends (or, without voice, from the first showing at least this long). */
export const VOICE_FADE_MS = 20_000;
/** A silent answer stays this long per character, between the two bounds below. */
const SILENT_MS_PER_CHAR = 60;
const SILENT_MIN_MS = 20_000;
const SILENT_MAX_MS = 90_000;
/** The fade itself, and the step of the count (the count moves only when the caption needs it). */
export const FADE_TRANSITION_MS = 600;
export const FADE_TICK_MS = 250;

/** How long a silent answer of `chars` characters stays: clamp(20 s, 60 ms × characters, 90 s). */
export function silentFadeMs(chars: number): number {
  return Math.min(SILENT_MAX_MS, Math.max(SILENT_MIN_MS, SILENT_MS_PER_CHAR * chars));
}
