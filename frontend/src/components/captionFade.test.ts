import { describe, expect, it } from "vitest";
import { FADE_TICK_MS, VOICE_FADE_MS, silentFadeMs } from "./captionFade";

describe("silentFadeMs", () => {
  it("keeps a short silent answer for at least 20 s", () => {
    expect(silentFadeMs(0)).toBe(20_000);
    expect(silentFadeMs(100)).toBe(20_000);
  });

  it("adds 60 ms per character between 20 s and 90 s", () => {
    expect(silentFadeMs(500)).toBe(30_000);
    expect(silentFadeMs(1000)).toBe(60_000);
  });

  it("never keeps a silent answer longer than 90 s", () => {
    expect(silentFadeMs(5000)).toBe(90_000);
  });

  it("waits 20 s after a voice answer, counted in steps", () => {
    expect(VOICE_FADE_MS).toBe(20_000);
    expect(VOICE_FADE_MS % FADE_TICK_MS).toBe(0);
  });
});
