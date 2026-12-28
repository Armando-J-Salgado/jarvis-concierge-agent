import { describe, expect, it } from "vitest";
import { MAX_SPOKEN, createPieceFeed, speakable, type Piece } from "./text";

/** Feeds the deltas one by one and collects every piece, flush included. */
function piecesOf(...deltas: string[]): Piece[] {
  const feed = createPieceFeed();
  const out: Piece[] = [];
  for (const delta of deltas) {
    out.push(...feed.push(delta));
  }
  out.push(...feed.flush());
  return out;
}

/** The spoken text of every piece. */
function speakAll(...deltas: string[]): string[] {
  return piecesOf(...deltas).map((piece) => piece.speak);
}

/** A sentence of `length` characters that starts with a capital, so the next one does not join it. */
function sentence(length: number, letter = "A"): string {
  return `${letter.repeat(length - 1)}.`;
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


describe("createPieceFeed: one sentence is one piece", () => {
  it("returns a long sentence as soon as its end and the space after it have arrived", () => {
    const feed = createPieceFeed();
    expect(feed.push(`${sentence(60)} B`)).toEqual([{ speak: sentence(60), shown: sentence(60), paragraphEnd: false }]);
  });

  it("waits while the next character has not arrived", () => {
    const feed = createPieceFeed();
    expect(feed.push(sentence(60))).toEqual([]);
    expect(feed.push(" ")).toEqual([]);
    expect(feed.push("B")).toHaveLength(1);
  });

  it("keeps the original text for the caption, and speaks the cleaned text", () => {
    const pieces = piecesOf("**Bold** text that is long enough to stand alone here. Next.");
    expect(pieces[0]).toEqual({
      speak: "Bold text that is long enough to stand alone here.",
      shown: "**Bold** text that is long enough to stand alone here.",
      paragraphEnd: false,
    });
  });

  it("does not cut after common abbreviations", () => {
    expect(speakAll(`Ask Dr. Lopez about ${sentence(40, "x").slice(0, -1)} tomorrow for the big review. `)).toHaveLength(1);
  });

  it("does not cut when the next word is lowercase (10 a.m. tomorrow)", () => {
    expect(speakAll(`Meet at 10 a.m. tomorrow in the big room with the team. `)).toHaveLength(1);
  });

  it("does not cut inside a number", () => {
    expect(speakAll("The total is 3.50 euros today, for the whole team. ")).toHaveLength(1);
  });

  it("speaks Markdown without its marks, even when a mark arrives in another delta", () => {
    const pieces = piecesOf("A ** fine ** day", "*", "*Bold** end of the sentence here ok. Z");
    expect(pieces[0]?.speak).not.toContain("*");
  });

  it("drops pieces without any letter or digit, and keeps the text of the others", () => {
    expect(piecesOf("--- ")).toEqual([]);
    expect(piecesOf(`${sentence(50)} `).map((piece) => piece.shown)).toEqual([sentence(50)]);
  });

  it("splits a long sentence at the last comma before the limit, losing no text", () => {
    const head = `${"word ".repeat(30).trim()},`;
    const tail = "y".repeat(120);
    const pieces = piecesOf(`${head} ${tail}. End of it.`);
    expect(pieces[0]?.speak.endsWith(",")).toBe(true);
    expect(pieces.every((piece) => piece.speak.length <= MAX_SPOKEN)).toBe(true);
    expect(pieces.map((piece) => piece.speak).join(" ")).toContain(tail);
  });

  it("splits a long text without punctuation at a space, and never loses a word", () => {
    const words = Array.from({ length: 80 }, (_, index) => `w${index}`).join(" ");
    const pieces = piecesOf(`${words}.`);
    expect(pieces.every((piece) => piece.speak.length <= MAX_SPOKEN)).toBe(true);
    expect(pieces.map((piece) => piece.speak).join(" ")).toBe(`${words}.`);
  });

  it("returns what is left at the end of the answer, and then nothing", () => {
    const feed = createPieceFeed();
    feed.push("Unfinished words");
    expect(feed.flush()).toEqual([{ speak: "Unfinished words", shown: "Unfinished words", paragraphEnd: true }]);
    expect(feed.flush()).toEqual([]);
  });

  it("returns nothing for an empty answer or one of symbols only", () => {
    expect(piecesOf("")).toEqual([]);
    expect(piecesOf("* * *")).toEqual([]);
  });
});

describe("createPieceFeed: short sentences join their paragraph", () => {
  it("joins a short sentence with the next one of its paragraph, up to the minimum", () => {
    expect(speakAll("Yes. Sure thing, and here is the rest of the answer. ")).toEqual([
      "Yes. Sure thing, and here is the rest of the answer.",
    ]);
  });

  it("keeps the caption text of joined sentences, in order", () => {
    const pieces = piecesOf("Yes. Sure thing, and here is the rest of the answer. ");
    expect(pieces[0]?.shown).toBe("Yes. Sure thing, and here is the rest of the answer.");
  });

  it("never joins across a paragraph end, and marks the end on the piece", () => {
    const pieces = piecesOf("Short one.\nNext paragraph starts here and goes on for a while.\n");
    expect(pieces[0]).toEqual({ speak: "Short one.", shown: "Short one.", paragraphEnd: true });
    expect(pieces[1]?.paragraphEnd).toBe(true);
  });

  it("does not join a sentence that would pass the maximum", () => {
    const pieces = piecesOf(`Hi. ${sentence(198, "B")} `);
    expect(pieces.map((piece) => piece.speak)).toEqual(["Hi.", sentence(198, "B")]);
  });

  it("closes a short last sentence at the end of the answer, as a paragraph end", () => {
    expect(piecesOf("Done.")).toEqual([{ speak: "Done.", shown: "Done.", paragraphEnd: true }]);
  });
});
