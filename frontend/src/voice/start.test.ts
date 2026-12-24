import { describe, expect, it } from "vitest";
import { mayStart, SHORT_ANSWER, type StartInput } from "./start";

/** An answer that has ended, with nothing generated yet, unless the test says so. */
function input(overrides: Partial<StartInput> = {}): StartInput {
  return {
    finished: true,
    totalChars: 300,
    generatedAll: false,
    pendingChars: 300,
    secondsPerChar: null,
    readySeconds: 0,
    ...overrides,
  };
}

describe("mayStart", () => {
  it("waits while the answer is still streaming, whatever is ready", () => {
    expect(mayStart(input({ finished: false, generatedAll: true }))).toBe(false);
  });

  it("starts a short answer (up to 600 characters) only when all its chunks are generated", () => {
    expect(SHORT_ANSWER).toBe(600);
    expect(mayStart(input({ totalChars: 600, generatedAll: false }))).toBe(false);
    expect(mayStart(input({ totalChars: 600, generatedAll: true }))).toBe(true);
  });

  it("starts a long answer when the rest, estimated at the measured speed with a 30 % margin, fits in the ready audio", () => {
    // 1000 characters left at 0.001 s each: 1 s of generation, 1.3 s with the margin.
    expect(
      mayStart(input({ totalChars: 2000, pendingChars: 1000, secondsPerChar: 0.001, readySeconds: 1.3 })),
    ).toBe(true);
    expect(
      mayStart(input({ totalChars: 2000, pendingChars: 1000, secondsPerChar: 0.001, readySeconds: 1.29 })),
    ).toBe(false);
  });

  it("needs one measured chunk before it can estimate a long answer", () => {
    expect(mayStart(input({ totalChars: 2000, pendingChars: 1000, secondsPerChar: null, readySeconds: 99 }))).toBe(
      false,
    );
  });

  it("starts a long answer at once when all its chunks are generated", () => {
    expect(mayStart(input({ totalChars: 2000, generatedAll: true, pendingChars: 0, readySeconds: 0 }))).toBe(true);
  });
});
