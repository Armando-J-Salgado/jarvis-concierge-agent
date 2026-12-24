import { describe, expect, it } from "vitest";
import { LOOP_S, PEAK, renderWaitingSound } from "./waitingSound";

const RATE = 24_000;
const sound = renderWaitingSound(RATE);

/** The loudest sample between two times. */
function peak(from: number, to: number): number {
  return sound.slice(Math.round(from * RATE), Math.round(to * RATE)).reduce((top, value) => Math.max(top, Math.abs(value)), 0);
}

describe("renderWaitingSound", () => {
  it("is one loop, never louder than its peak, far below the voice", () => {
    expect(sound.length).toBe(Math.round(LOOP_S * RATE));
    expect(peak(0, LOOP_S)).toBeCloseTo(PEAK, 4);
    expect(PEAK).toBeLessThan(0.37 / 10);
  });

  it("starts and ends in silence, so the loop has no click", () => {
    expect(peak(0, 0.1)).toBe(0);
    expect(peak(LOOP_S - 0.1, LOOP_S)).toBe(0);
  });

  it("has two notes with a quiet moment between them, not a steady tone", () => {
    expect(peak(0.1, 1)).toBeGreaterThan(PEAK * 0.8);
    expect(peak(3.3, 4.2)).toBeGreaterThan(PEAK * 0.8);
    expect(peak(2.4, 3.3)).toBeLessThan(PEAK * 0.05);
  });

  it("starts each note slowly", () => {
    expect(peak(0.1, 0.13)).toBeLessThan(PEAK * 0.2);
  });
});
