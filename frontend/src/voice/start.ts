/**
 * When the voice starts to sound (plan phase 6, D-120). Pure: the speaker asks this with what it
 * knows, and the tests check the rule alone. The answer starts when its first piece is ready and
 * what is already generated lets the rest arrive in time; it never waits more than MAX_WAIT_MS
 * after the first piece is ready. The text may still be arriving.
 */

/** At most this long after the first piece is ready, the voice starts anyway. */
export const MAX_WAIT_MS = 4_000;
/** The margin on the time that is left to generate (30 %). */
const MARGIN = 1.3;

export interface StartInput {
  /** The first piece of the answer is generated and ready. */
  firstReady: boolean;
  /** Milliseconds since the first piece became ready. */
  waitedMs: number;
  /** Characters of the pieces asked for that are not generated yet. */
  pendingChars: number;
  /** Measured seconds of generation per character; null until one piece is measured. */
  secondsPerChar: number | null;
  /** Seconds of audio generated and ready, not yet played. */
  readySeconds: number;
}

export function mayStart(input: StartInput): boolean {
  if (!input.firstReady) {
    return false;
  }
  if (input.waitedMs >= MAX_WAIT_MS || input.pendingChars === 0) {
    return true;
  }
  if (input.secondsPerChar === null) {
    return false;
  }
  return input.pendingChars * input.secondsPerChar * MARGIN <= input.readySeconds;
}
