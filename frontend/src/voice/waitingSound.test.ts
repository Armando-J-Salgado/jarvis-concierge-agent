import { describe, expect, it } from "vitest";
import { LOOP_S, PEAK, renderWaitingSound } from "./waitingSound";

const RATE = 24_000;
const sound = renderWaitingSound(RATE);

/** The loudest sample between two times. */
function peak(from: number, to: number): number {
  return sound.slice(Math.round(from * RATE), Math.round(to * RATE)).reduce((top, value) => Math.max(top, Math.abs(value)), 0);
}

describe("renderWaitingSound", () => {
  it("is one short loop, never louder than its peak, far below the voice", () => {
    expect(sound.length).toBe(Math.round(LOOP_S * RATE));
    expect(LOOP_S).toBeLessThan(1.5);
    expect(peak(0, LOOP_S)).toBeCloseTo(PEAK, 4);
    expect(PEAK).toBeLessThan(0.37 / 10);
  });

  it("has three quick notes, each one a little louder than the one before", () => {
    const first = peak(0, 0.08);
    const second = peak(0.142, 0.222);
    const third = peak(0.284, 0.364);
    expect(first).toBeGreaterThan(PEAK * 0.5);
    expect(second).toBeGreaterThan(first);
    expect(third).toBeGreaterThan(second);
  });

  it("rests after the third note, so it is a rhythm and not a steady tone", () => {
    expect(peak(0.9, LOOP_S)).toBeLessThan(PEAK * 0.05);
  });

  it("starts each note without a click, and the loop has no seam", () => {
    expect(peak(0, 0.002)).toBeLessThan(PEAK * 0.1);
    expect(peak(LOOP_S - 0.002, LOOP_S)).toBeLessThan(PEAK * 0.01);
  });
});
