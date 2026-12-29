/**
 * The opening phrase of an order said after "Hey Jarvis" (plan 6B, § 6): "Hey Jarvis", "Hey, Jarvis",
 * "Hi Jarvis" or "Jarvis" at the very start. The recording begins up to 2 s before the phrase, so
 * the words before a "Hey Jarvis" near the start (Jarvis's own voice when the user interrupts it, or
 * the room) go too. The same words later in the text are kept.
 */
const OPENING = /^\s*jarvis\b[\s,.!?;:-]*/i;
/** At most 60 characters before the phrase: more than anyone says in 2 s. */
const PHRASE = /^[\s\S]{0,60}?\b(?:hey|hi)[\s,.!-]+jarvis\b[\s,.!?;:-]*/i;

/** The order without the opening phrase, trimmed; empty when the phrase was all that was said. */
export function stripWakePhrase(text: string): string {
  return text.replace(PHRASE.test(text) ? PHRASE : OPENING, "").trim();
}
