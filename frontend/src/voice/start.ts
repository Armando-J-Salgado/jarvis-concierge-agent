/**
 * When the voice starts to sound (plan phase 6, D-117). Pure: the speaker asks this with what it
 * knows, and the tests check the rule alone. An answer that is still streaming never starts.
 */

/** An answer up to this many characters starts only when all of it is generated. */
export const SHORT_ANSWER = 600;
/** The margin on the time that is left to generate (30 %). */
const MARGIN = 1.3;

export interface StartInput {
  /** The answer has ended: its text is complete. */
  finished: boolean;
  /** The characters of the whole answer (its chunks). */
  totalChars: number;
  /** Every chunk is generated (or refused by the voice, which skips it). */
  generatedAll: boolean;
  /** The characters of the chunks that are not generated yet. */
  pendingChars: number;
  /** Measured seconds of generation per character in this answer; null until one chunk is measured. */
  secondsPerChar: number | null;
  /** Seconds of audio generated and ready to play. */
  readySeconds: number;
}

export function mayStart(input: StartInput): boolean {
  if (!input.finished) {
    return false;
  }
  if (input.totalChars <= SHORT_ANSWER) {
    return input.generatedAll;
  }
  if (input.generatedAll) {
    return true;
  }
  if (input.secondsPerChar === null) {
    return false;
  }
  return input.pendingChars * input.secondsPerChar * MARGIN <= input.readySeconds;
}
