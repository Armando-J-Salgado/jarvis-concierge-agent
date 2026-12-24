import { describe, expect, it } from "vitest";
import { MAX_SPOKEN, createChunkFeed, createSentenceFeed, speakable } from "./text";

/** Feeds the deltas one by one and collects every sentence, flush included. */
function speakAll(...deltas: string[]): string[] {
  const feed = createSentenceFeed();
  const out: string[] = [];
  for (const delta of deltas) {
    out.push(...feed.push(delta));
  }
  out.push(...feed.flush());
  return out;
}

describe("speakable", () => {
  it("removes the emphasis, code and heading marks of Markdown", () => {
    expect(speakable("**Bold** and *soft* and _under_ and `code`")).toBe("Bold and soft and under and code");
    expect(speakable("## Today")).toBe("Today");
  });

  it("removes the bullets and the numbers at the start of a line", () => {
    expect(speakable("- first\n2. second\n* third")).toBe("first second third");
  });

  it("keeps the text of a link and says a bare URL as link", () => {
    expect(speakable("See [the agenda](https://example.com/a) or https://example.com/b.")).toBe(
      "See the agenda or link.",
    );
  });

  it("turns control characters into spaces and collapses the spaces", () => {
    expect(speakable("one\u0007   two\t\tthree")).toBe("one two three");
  });

  it("keeps the underscores inside a word", () => {
    expect(speakable("snake_case_name")).toBe("snake_case_name");
  });
});

describe("createSentenceFeed", () => {
  it("returns each sentence when its end and the space after it have arrived", () => {
    expect(speakAll("Hello there. How are you? Fine!")).toEqual(["Hello there.", "How are you?", "Fine!"]);
  });

  it("waits while the next character has not arrived", () => {
    const feed = createSentenceFeed();
    expect(feed.push("Hello there.")).toEqual([]);
    expect(feed.push(" ")).toEqual([]);
    expect(feed.push("Bye.")).toEqual(["Hello there."]);
    expect(feed.flush()).toEqual(["Bye."]);
  });

  it("ends a sentence at a line break", () => {
    expect(speakAll("Title\nFirst item\n")).toEqual(["Title", "First item"]);
  });

  it("keeps closing quotes and brackets with the sentence", () => {
    expect(speakAll('He said "stop." Then (left). Next')).toEqual(['He said "stop."', "Then (left).", "Next"]);
  });

  it("does not cut after common abbreviations", () => {
    expect(speakAll("Dr. Smith and Mrs. Lee met vs. the team, e.g. at noon. Done")).toEqual([
      "Dr. Smith and Mrs. Lee met vs. the team, e.g. at noon.",
      "Done",
    ]);
  });

  it("does not cut when the next word is lowercase (10 a.m. tomorrow)", () => {
    expect(speakAll("Meet at 10 a.m. tomorrow. Ok")).toEqual(["Meet at 10 a.m. tomorrow.", "Ok"]);
  });

  it("does not cut inside a number", () => {
    expect(speakAll("Pi is 3.14 now. Yes")).toEqual(["Pi is 3.14 now.", "Yes"]);
  });

  it("joins a sentence whose end arrives in a later delta", () => {
    expect(speakAll("It is ", "ready", ". Go", " now.")).toEqual(["It is ready.", "Go now."]);
  });

  it("does not cut an abbreviation split across deltas", () => {
    expect(speakAll("Ask Dr", ". Smith today. ")).toEqual(["Ask Dr. Smith today."]);
  });

  it("speaks Markdown without its marks, even when a mark arrives in another delta", () => {
    expect(speakAll("**Impor", "tant.** Next one. ")).toEqual(["Important.", "Next one."]);
  });

  it("speaks a link split across deltas as its text", () => {
    expect(speakAll("See [the ag", "enda](https://x.y) now. ")).toEqual(["See the agenda now."]);
  });

  it("drops pieces without any letter or digit", () => {
    expect(speakAll("...  ! Real text.")).toEqual(["Real text."]);
  });

  it("splits a long sentence at the last comma before the limit, losing no text", () => {
    const head = "a".repeat(200) + ", " + "b".repeat(60);
    const sentences = speakAll(head + " end.");
    expect(sentences.length).toBe(2);
    expect(sentences.every((sentence) => sentence.length <= MAX_SPOKEN)).toBe(true);
    expect(sentences.join(" ").replace(/\s+/g, "")).toBe((head + " end.").replace(/\s+/g, ""));
  });

  it("splits a long text without punctuation at a space, and never loses a word", () => {
    const words = Array.from({ length: 80 }, (_, i) => `word${i}`).join(" ");
    const sentences = speakAll(words);
    expect(sentences.every((sentence) => sentence.length <= MAX_SPOKEN)).toBe(true);
    expect(sentences.join(" ")).toBe(words);
  });

  it("splits a long text with no break at all at the limit", () => {
    const solid = "x".repeat(MAX_SPOKEN * 2 + 10);
    const sentences = speakAll(solid);
    expect(sentences.map((sentence) => sentence.length)).toEqual([MAX_SPOKEN, MAX_SPOKEN, 10]);
  });

  it("flush returns what is left and then nothing", () => {
    const feed = createSentenceFeed();
    feed.push("Unfinished thought");
    expect(feed.flush()).toEqual(["Unfinished thought"]);
    expect(feed.flush()).toEqual([]);
  });
});

/** Feeds the deltas one by one and collects every chunk, flush included. */
function chunksOf(...deltas: string[]): string[] {
  const feed = createChunkFeed();
  const out: string[] = [];
  for (const delta of deltas) {
    out.push(...feed.push(delta));
  }
  out.push(...feed.flush());
  return out;
}

describe("createChunkFeed", () => {
  it("joins whole sentences into one chunk while they fit in 400 characters", () => {
    expect(chunksOf("One sentence. Another one. ")).toEqual(["One sentence. Another one."]);
  });

  it("starts a new chunk when the next sentence would pass 400 characters, and never cuts a sentence", () => {
    const first = `${"A".repeat(199)}.`;
    const second = `${"B".repeat(198)}.`;
    const third = `${"C".repeat(50)}.`;
    const chunks = chunksOf(`${first} ${second} ${third}`);

    expect(chunks).toEqual([`${first} ${second}`, third]);
    for (const chunk of chunks) {
      expect(chunk.length).toBeLessThanOrEqual(400);
    }
  });

  it("emits a full chunk while the answer is still streaming", () => {
    const feed = createChunkFeed();
    const sentence = `${"X".repeat(238)}.`;
    expect(feed.push(`${sentence} `)).toEqual([]);
    expect(feed.push(`${sentence} `)).toEqual([]);
    // The second sentence is complete now, but it does not fit next to the first: the first is full.
    expect(feed.push(`${sentence} `)).toEqual([sentence]);
  });

  it("keeps the order and returns the rest at the end", () => {
    expect(chunksOf("First. ", "Second. ", "Third")).toEqual(["First. Second. Third"]);
  });

  it("returns nothing for an empty answer or one of symbols only", () => {
    expect(chunksOf("")).toEqual([]);
    expect(chunksOf("** -- ** `` ")).toEqual([]);
  });
});
