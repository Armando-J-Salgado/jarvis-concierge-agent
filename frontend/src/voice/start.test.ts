import { describe, expect, it } from "vitest";
import { MAX_WAIT_MS, mayStart, type StartInput } from "./start";

const base: StartInput = {
  firstReady: true,
  waitedMs: 0,
  pendingChars: 100,
  secondsPerChar: 0.01,
  readySeconds: 0,
};

describe("mayStart", () => {
  it("waits until the first piece is ready", () => {
    expect(mayStart({ ...base, firstReady: false, pendingChars: 0 })).toBe(false);
  });

  it("starts at once when nothing is pending: the rest of the text is still arriving", () => {
    expect(mayStart({ ...base, pendingChars: 0, secondsPerChar: null })).toBe(true);
  });

  it("starts when the ready audio covers the pending text at the measured speed, with a 30 % margin", () => {
    // 100 characters at 0.01 s each, with a margin of 1.3: 1.3 s are needed.
    expect(mayStart({ ...base, readySeconds: 1.3 })).toBe(true);
    expect(mayStart({ ...base, readySeconds: 1.29 })).toBe(false);
  });

  it("waits for a measurement before it estimates the speed", () => {
    expect(mayStart({ ...base, secondsPerChar: null, readySeconds: 99 })).toBe(false);
  });

  it("starts at most MAX_WAIT_MS after the first piece, whatever is generated", () => {
    expect(MAX_WAIT_MS).toBe(4000);
    expect(mayStart({ ...base, waitedMs: 3999 })).toBe(false);
    expect(mayStart({ ...base, waitedMs: 4000 })).toBe(true);
  });
});
