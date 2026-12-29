/**
 * The opening phrase of an order said after "Hey Jarvis" (plan 6B, § 6): "Hey Jarvis", "Hey, Jarvis",
 * "Hi Jarvis" or "Jarvis" at the very start. The same words later in the text are kept.
 */
const OPENING = /^\s*(?:(?:hey|hi)[\s,.!-]+)?jarvis\b[\s,.!?;:-]*/i;

/** The order without the opening phrase, trimmed; empty when the phrase was all that was said. */
export function stripWakePhrase(text: string): string {
  return text.replace(OPENING, "").trim();
}
