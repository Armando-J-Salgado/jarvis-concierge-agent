/**
 * The text the voice says and shows (plan phase 6, D-107, D-120). Pure: no browser, so the rules
 * are tested alone. `speakable` strips what a listener would hear as noise; `createPieceFeed` cuts
 * the streamed answer into the pieces that are sent to the voice one at a time, each with the
 * original text that the caption shows when its voice starts.
 */

/** The longest piece the voice gets. A longer sentence is split at a comma, a space or the limit. */
export const MAX_SPOKEN = 200;
/** A short sentence joins the next one of its paragraph until it has this many characters. */
export const MIN_PIECE = 40;

/** Abbreviations whose period does not end a sentence (matched without the period). */
const ABBREVIATION = /(?:^|[^A-Za-z])(?:Mr|Mrs|Ms|Dr|St|vs|e\.g|i\.e)$/i;
const TERMINATORS = new Set([".", "!", "?", "…"]);
/** Closing marks that may follow a sentence end and stay with it, Markdown marks included. */
const CLOSERS = new Set(['"', "'", "”", "’", ")", "]", "*", "_", "`"]);
const SPLIT_PUNCTUATION = new Set([",", ";", ":"]);

/**
 * Turns a piece of the answer into words for the voice: Markdown marks, links and URLs, control
 * characters and repeated spaces go. Applied to whole sentences, never to one delta, because a
 * mark can arrive split between two deltas.
 */
export function speakable(text: string): string {
  return text
    .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/https?:\/\/[^\s]*[^\s.,;:!?)\]"']/g, "link")
    .replace(/^[ \t]*#{1,6}[ \t]+/gm, "")
    .replace(/^[ \t]*(?:[-*+]|\d+[.)])[ \t]+/gm, "")
    .replace(/\*\*([^*\n]+)\*\*/g, "$1")
    .replace(/\*([^*\n]+)\*/g, "$1")
    .replace(/(^|[^A-Za-z0-9])_([^_\n]+)_(?![A-Za-z0-9])/g, "$1$2")
    .replace(/`([^`\n]*)`/g, "$1")
    .replace(/[\u0000-\u001f\u007f]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function hasWordCharacter(text: string): boolean {
  return /[\p{L}\p{N}]/u.test(text);
}

function isWhitespace(char: string): boolean {
  return /\s/.test(char);
}

/** Where the sentence in the buffer ends, where the next one starts, and whether a paragraph ends. */
interface Cut {
  /** The end of the sentence, after its terminator and closing marks. */
  end: number;
  /** Where the next sentence starts (after the whitespace that followed). */
  next: number;
  /** The whitespace after the sentence has a line break: a paragraph ends here. */
  paragraph: boolean;
}

/**
 * The first complete sentence end. Null while the answer does not show one yet: the next
 * character has not arrived, or the text has no end at all.
 */
function findCut(buffer: string): Cut | null {
  let i = 0;
  while (i < buffer.length) {
    const char = buffer.charAt(i);
    if (char === "\n") {
      return { end: i, next: i + 1, paragraph: true };
    }
    if (!TERMINATORS.has(char)) {
      i += 1;
      continue;
    }
    let j = i;
    while (j < buffer.length && TERMINATORS.has(buffer.charAt(j))) {
      j += 1;
    }
    let k = j;
    while (k < buffer.length && CLOSERS.has(buffer.charAt(k))) {
      k += 1;
    }
    if (k >= buffer.length) {
      return null;
    }
    const after = buffer.charAt(k);
    if (!isWhitespace(after)) {
      i = k;
      continue;
    }
    let m = k;
    while (m < buffer.length && isWhitespace(buffer.charAt(m))) {
      m += 1;
    }
    if (m >= buffer.length) {
      return null;
    }
    const gap = buffer.slice(k, m);
    const isSingleDot = char === "." && j === i + 1;
    const abbreviated = isSingleDot && ABBREVIATION.test(buffer.slice(0, i));
    const continues = !gap.includes("\n") && /\p{Ll}/u.test(buffer.charAt(m));
    if (!abbreviated && !continues) {
      return { end: k, next: m, paragraph: gap.includes("\n") };
    }
    i = m;
  }
  return null;
}

/** Where to split a text longer than the limit: after the last comma, else at a space, else at the limit. */
function splitPoint(text: string, limit: number): number {
  const head = text.slice(0, limit);
  for (let i = head.length - 1; i > 0; i -= 1) {
    if (SPLIT_PUNCTUATION.has(head.charAt(i))) {
      return i + 1;
    }
  }
  const space = head.lastIndexOf(" ");
  return space > 0 ? space : limit;
}

/** One sentence of the answer: the original text, what the voice says, and whether a paragraph ends. */
interface Sentence {
  /** The original text (trimmed) for the caption; empty when the sentence has no words. */
  raw: string;
  /** What the voice says; empty when the sentence has no letters or digits. */
  speak: string;
  paragraphEnd: boolean;
}

function pushSentence(raw: string, paragraphEnd: boolean, out: Sentence[]): void {
  const spoken = speakable(raw);
  const words = hasWordCharacter(spoken);
  out.push({ raw: words ? raw.trim() : "", speak: words ? spoken : "", paragraphEnd });
}

/** Cuts a finished sentence into parts no longer than MAX_SPOKEN; the paragraph ends with the last part. */
function sentencesOf(raw: string, paragraphEnd: boolean, out: Sentence[]): void {
  let rest = raw;
  while (rest.length > MAX_SPOKEN) {
    const cut = splitPoint(rest, MAX_SPOKEN);
    pushSentence(rest.slice(0, cut), false, out);
    rest = rest.slice(cut);
  }
  pushSentence(rest, paragraphEnd, out);
}

/** Cuts the streamed text into sentences, as soon as each one is complete. */
function createSentenceCutter(): { push(delta: string): Sentence[]; flush(): Sentence[] } {
  let buffer = "";
  return {
    push(delta: string): Sentence[] {
      buffer += delta;
      const out: Sentence[] = [];
      for (;;) {
        const cut = findCut(buffer);
        if (cut !== null) {
          sentencesOf(buffer.slice(0, cut.end), cut.paragraph, out);
          buffer = buffer.slice(cut.next);
          continue;
        }
        if (buffer.length > MAX_SPOKEN) {
          const cutAt = splitPoint(buffer, MAX_SPOKEN);
          sentencesOf(buffer.slice(0, cutAt), false, out);
          buffer = buffer.slice(cutAt);
          continue;
        }
        return out;
      }
    },
    flush(): Sentence[] {
      const out: Sentence[] = [];
      sentencesOf(buffer, true, out);
      buffer = "";
      return out;
    },
  };
}

/**
 * A piece of the answer: one request to the voice. `speak` is what it says; `shown` is the original
 * text (the caption shows it, so no words are lost); `paragraphEnd` marks the end of a paragraph,
 * which the voice pauses longer after (D-120).
 */
export interface Piece {
  speak: string;
  shown: string;
  paragraphEnd: boolean;
}

export interface PieceFeed {
  /** Adds a delta of the answer; returns the pieces that are complete now, in order. */
  push(delta: string): Piece[];
  /** Returns what is left at the end of the answer, and empties the feed. */
  flush(): Piece[];
}

/**
 * Makes the pieces of an answer. One sentence is one piece, except that a short sentence (under
 * MIN_PIECE characters) joins the next sentence of its paragraph while the result stays within
 * MAX_SPOKEN. A paragraph end always closes the piece, so a paragraph never joins the next one.
 */
export function createPieceFeed(): PieceFeed {
  const cutter = createSentenceCutter();
  let pending: Piece | null = null;

  function take(sentence: Sentence, out: Piece[]): void {
    if (sentence.speak === "") {
      if (sentence.paragraphEnd && pending !== null) {
        pending.paragraphEnd = true;
        out.push(pending);
        pending = null;
      }
      return;
    }
    if (pending !== null && pending.speak.length + 1 + sentence.speak.length <= MAX_SPOKEN) {
      pending = {
        speak: `${pending.speak} ${sentence.speak}`,
        shown: `${pending.shown} ${sentence.raw}`,
        paragraphEnd: sentence.paragraphEnd,
      };
    } else {
      if (pending !== null) {
        out.push(pending);
      }
      pending = { speak: sentence.speak, shown: sentence.raw, paragraphEnd: sentence.paragraphEnd };
    }
    if (pending.paragraphEnd || pending.speak.length >= MIN_PIECE) {
      out.push(pending);
      pending = null;
    }
  }

  return {
    push(delta: string): Piece[] {
      const out: Piece[] = [];
      for (const sentence of cutter.push(delta)) {
        take(sentence, out);
      }
      return out;
    },
    flush(): Piece[] {
      const out: Piece[] = [];
      for (const sentence of cutter.flush()) {
        take(sentence, out);
      }
      if (pending !== null) {
        out.push(pending);
        pending = null;
      }
      return out;
    },
  };
}
