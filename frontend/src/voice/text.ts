/**
 * The text the voice says (plan phase 6, D-107). Pure: no browser, so the rules are tested alone.
 * `speakable` strips what a listener would hear as noise; `createSentenceFeed` cuts the streamed
 * answer into the sentences that are sent to the voice one at a time.
 */

/** The longest sentence the voice gets. A longer one is split at a comma, a space or the limit. */
export const MAX_SPOKEN = 240;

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

/** Where the sentence in `buffer` ends and where the rest starts, or null if it is not complete. */
interface Cut {
  /** The end of the sentence, after its terminator and closing marks. */
  end: number;
  /** Where the next sentence starts (after the whitespace that followed). */
  next: number;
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
      return { end: i, next: i + 1 };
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
    const spacedOver = buffer.slice(k, m).includes("\n");
    const isSingleDot = char === "." && j === i + 1;
    const abbreviated = isSingleDot && ABBREVIATION.test(buffer.slice(0, i));
    const continues = !spacedOver && /\p{Ll}/u.test(buffer.charAt(m));
    if (!abbreviated && !continues) {
      return { end: k, next: m };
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

export interface SentenceFeed {
  /** Adds a delta of the answer; returns the sentences that are complete now, already speakable. */
  push(delta: string): string[];
  /** Returns what is left at the end of the answer, and empties the feed. */
  flush(): string[];
}

/** Cuts a finished sentence into pieces no longer than MAX_SPOKEN, and speaks each one. */
function emitSentence(sentence: string, out: string[]): void {
  let rest = sentence;
  while (rest.length > MAX_SPOKEN) {
    const cut = splitPoint(rest, MAX_SPOKEN);
    pushSpeakable(rest.slice(0, cut), out);
    rest = rest.slice(cut);
  }
  pushSpeakable(rest, out);
}

function pushSpeakable(raw: string, out: string[]): void {
  const spoken = speakable(raw);
  if (hasWordCharacter(spoken)) {
    out.push(spoken);
  }
}

export function createSentenceFeed(): SentenceFeed {
  let buffer = "";

  return {
    push(delta: string): string[] {
      buffer += delta;
      const out: string[] = [];
      for (;;) {
        const cut = findCut(buffer);
        if (cut !== null) {
          emitSentence(buffer.slice(0, cut.end), out);
          buffer = buffer.slice(cut.next);
          continue;
        }
        if (buffer.length > MAX_SPOKEN) {
          const cutAt = splitPoint(buffer, MAX_SPOKEN);
          emitSentence(buffer.slice(0, cutAt), out);
          buffer = buffer.slice(cutAt);
          continue;
        }
        return out;
      }
    },
    flush(): string[] {
      const out: string[] = [];
      emitSentence(buffer, out);
      buffer = "";
      return out;
    },
  };
}

/** The longest chunk the voice asks for: whole sentences joined up to this length (the backend takes 600). */
export const MAX_CHUNK = 400;

export interface ChunkFeed {
  /** Adds a delta; returns the chunks that are full now (complete sentences, in order). */
  push(delta: string): string[];
  /** Returns the chunk that is left at the end of the answer, and empties the feed. */
  flush(): string[];
}

/**
 * Joins the sentences of an answer into chunks of up to MAX_CHUNK characters, in order. A chunk
 * leaves as soon as the next sentence would not fit in it, so the voice gets its text while the
 * answer still streams; a sentence is never cut between two chunks.
 */
export function createChunkFeed(): ChunkFeed {
  const sentences = createSentenceFeed();
  let current = "";

  function add(sentence: string, out: string[]): void {
    if (current === "") {
      current = sentence;
    } else if (current.length + 1 + sentence.length <= MAX_CHUNK) {
      current = `${current} ${sentence}`;
    } else {
      out.push(current);
      current = sentence;
    }
  }

  return {
    push(delta: string): string[] {
      const out: string[] = [];
      for (const sentence of sentences.push(delta)) {
        add(sentence, out);
      }
      return out;
    },
    flush(): string[] {
      const out: string[] = [];
      for (const sentence of sentences.flush()) {
        add(sentence, out);
      }
      if (current !== "") {
        out.push(current);
      }
      current = "";
      return out;
    },
  };
}
