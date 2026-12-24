import { describe, expect, it } from "vitest";
import {
  RING_COUNT,
  RING_SPAN_SECONDS,
  START_SCALE,
  reducedOpacity,
  ringOpacity,
  ringProgress,
  ringScale,
  smoothLevel,
} from "./micWaveMath";

describe("ringProgress", () => {
  it("goes from 0 to 1 over one span, then starts again", () => {
    expect(ringProgress(0, 0)).toBeCloseTo(0);
    expect(ringProgress(RING_SPAN_SECONDS / 2, 0)).toBeCloseTo(0.5);
    expect(ringProgress(RING_SPAN_SECONDS, 0)).toBeCloseTo(0);
  });

  it("spaces the rings evenly along the span", () => {
    const seconds = 0.3;
    const first = ringProgress(seconds, 0);
    const gap = 1 / RING_COUNT;
    expect(ringProgress(seconds, 1)).toBeCloseTo((first + gap) % 1);
    expect(ringProgress(seconds, 2)).toBeCloseTo((first + 2 * gap) % 1);
  });
});

describe("ringScale", () => {
  it("is the icon's size at birth and the full size at the end", () => {
    expect(ringScale(0, 0)).toBeCloseTo(START_SCALE);
    expect(ringScale(1, 0)).toBeCloseTo(1);
  });

  it("grows larger with more volume", () => {
    expect(ringScale(1, 1)).toBeGreaterThan(ringScale(1, 0));
  });

  it("clamps a wrong level", () => {
    expect(ringScale(1, 7)).toBeCloseTo(ringScale(1, 1));
    expect(ringScale(1, Number.NaN)).toBeCloseTo(ringScale(1, 0));
  });
});

describe("ringOpacity", () => {
  it("is invisible at birth and at the end, and faint, but seen, in silence", () => {
    expect(ringOpacity(0, 0)).toBeCloseTo(0);
    expect(ringOpacity(1, 0)).toBeCloseTo(0);
    const peak = Math.max(...Array.from({ length: 101 }, (_, step) => ringOpacity(step / 100, 0)));
    const loud = Math.max(...Array.from({ length: 101 }, (_, step) => ringOpacity(step / 100, 1)));
    expect(peak).toBeGreaterThanOrEqual(0.2);
    expect(peak).toBeLessThan(loud / 2);
  });

  it("is more opaque with more volume", () => {
    expect(ringOpacity(0.5, 1)).toBeGreaterThan(ringOpacity(0.5, 0));
    expect(ringOpacity(0.5, 1)).toBeLessThanOrEqual(1);
  });
});

describe("reducedOpacity", () => {
  it("follows the volume between a faint and a clear ring", () => {
    expect(reducedOpacity(0)).toBeGreaterThan(0);
    expect(reducedOpacity(0)).toBeLessThan(reducedOpacity(1));
    expect(reducedOpacity(1)).toBeLessThanOrEqual(1);
  });
});

describe("smoothLevel", () => {
  it("moves toward the target without jumping to it", () => {
    const next = smoothLevel(0, 1, 1 / 60);
    expect(next).toBeGreaterThan(0);
    expect(next).toBeLessThan(1);
  });

  it("gets to the target after a long time", () => {
    let level = 0;
    for (let frame = 0; frame < 120; frame += 1) {
      level = smoothLevel(level, 1, 1 / 60);
    }
    expect(level).toBeGreaterThan(0.99);
  });

  it("stays put with no time passed, and ignores a wrong time", () => {
    expect(smoothLevel(0.4, 1, 0)).toBeCloseTo(0.4);
    expect(smoothLevel(0.4, 1, -1)).toBeCloseTo(0.4);
  });
});
