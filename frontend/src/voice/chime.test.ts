import { describe, expect, it } from "vitest";
import { CHIME_MS, CHIME_PEAK, renderChime } from "./chime";

describe("renderChime", () => {
  it("is at most 150 ms long and quiet", () => {
    const samples = renderChime(48000);
    expect(samples.length / 48000).toBeLessThanOrEqual(0.15);
    const loudest = samples.reduce((max, value) => Math.max(max, Math.abs(value)), 0);
    expect(loudest).toBeGreaterThan(0.05);
    expect(loudest).toBeLessThanOrEqual(CHIME_PEAK + 1e-9);
  });

  it("starts and ends in silence, so it makes no click", () => {
    const samples = renderChime(16000);
    expect(Math.abs(samples[0] ?? 1)).toBeLessThan(1e-6);
    expect(Math.abs(samples[samples.length - 1] ?? 1)).toBeLessThan(1e-3);
    expect(samples.length).toBe(Math.round((16000 * CHIME_MS) / 1000));
  });

  it("is the same for the same rate", () => {
    expect(Array.from(renderChime(16000).slice(0, 50))).toEqual(Array.from(renderChime(16000).slice(0, 50)));
  });
});
