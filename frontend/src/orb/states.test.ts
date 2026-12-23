import { describe, expect, it } from "vitest";
import {
  approach,
  clampDt,
  clampLevel,
  lerpTarget,
  orbStateFromStatus,
  smoothLevel,
  targetFor,
  TRANSITION_RATE,
} from "./states";

describe("orbStateFromStatus", () => {
  it("maps queued, thinking and acting to thinking", () => {
    expect(orbStateFromStatus("queued")).toBe("thinking");
    expect(orbStateFromStatus("thinking")).toBe("thinking");
    expect(orbStateFromStatus("acting")).toBe("thinking");
  });

  it("maps every other status to idle", () => {
    expect(orbStateFromStatus("idle")).toBe("idle");
    expect(orbStateFromStatus("")).toBe("idle");
    expect(orbStateFromStatus("something-new")).toBe("idle");
  });
});

describe("targetFor", () => {
  it("uses the table of plan § 5 for each state", () => {
    expect(targetFor("idle", false)).toMatchObject({ radius: 1, spin: 0.12, breathe: 0.015, core: 0.95 });
    expect(targetFor("listening", false)).toMatchObject({ radius: 1.04, levelRadius: 0.16, brightness: 0.95 });
    expect(targetFor("thinking", false)).toMatchObject({ radius: 0.96, spin: 0.75, pulse: 0.05, ringSpeed: 1.4 });
    expect(targetFor("speaking", false)).toMatchObject({ levelJitter: 0.09, levelBrightness: 0.6, levelCore: 0.18 });
  });

  it("in reduced motion slows the spin and the rings and drops breathe, pulse and jitter", () => {
    const normal = targetFor("speaking", false);
    const reduced = targetFor("speaking", true);
    expect(reduced.spin).toBeCloseTo(normal.spin * 0.1, 10);
    expect(reduced.ringSpeed).toBeCloseTo(normal.ringSpeed * 0.1, 10);
    expect(reduced.levelJitter).toBe(0);
    expect(targetFor("idle", true).breathe).toBe(0);
    expect(targetFor("thinking", true).pulse).toBe(0);
  });

  it("keeps the states distinguishable in reduced motion through brightness, filaments and core size", () => {
    const idle = targetFor("idle", true);
    const thinking = targetFor("thinking", true);
    expect(thinking.brightness).not.toBe(idle.brightness);
    expect(thinking.filament).not.toBe(idle.filament);
    expect(thinking.core).not.toBe(idle.core);
  });
});

describe("approach", () => {
  it("moves a fraction 1 - exp(-5 dt) of the way to the target", () => {
    expect(approach(0, 1, 0.1)).toBeCloseTo(1 - Math.exp(-0.5), 10);
  });

  it("converges and does not depend on the frame rate: one step of 0.05 ≈ five of 0.01", () => {
    const one = approach(0, 1, 0.05);
    let five = 0;
    for (let i = 0; i < 5; i++) {
      five = approach(five, 1, 0.01);
    }
    expect(Math.abs(one - five)).toBeLessThan(0.01);
  });

  it("gets close to the target after a second", () => {
    let value = 0;
    for (let i = 0; i < 60; i++) {
      value = approach(value, 10, 1 / 60);
    }
    expect(value).toBeGreaterThan(9.9);
  });
});

describe("lerpTarget", () => {
  it("moves every field towards the target and keeps the rest of the state", () => {
    const next = lerpTarget(targetFor("idle", false), targetFor("thinking", false), 0.05);
    const idle = targetFor("idle", false);
    const thinking = targetFor("thinking", false);
    expect(next.spin).toBeGreaterThan(idle.spin);
    expect(next.spin).toBeLessThan(thinking.spin);
    expect(next.radius).toBeLessThan(idle.radius);
    expect(TRANSITION_RATE).toBe(5);
  });
});

describe("clampLevel and clampDt", () => {
  it("limits the level to [0, 1] and turns NaN into 0", () => {
    expect(clampLevel(-1)).toBe(0);
    expect(clampLevel(2)).toBe(1);
    expect(clampLevel(0.4)).toBe(0.4);
    expect(clampLevel(Number.NaN)).toBe(0);
    expect(clampLevel(Number.POSITIVE_INFINITY)).toBe(1);
  });

  it("limits dt to 0.05 s and ignores negative or NaN values", () => {
    expect(clampDt(0.2)).toBe(0.05);
    expect(clampDt(0.016)).toBeCloseTo(0.016, 10);
    expect(clampDt(-1)).toBe(0);
    expect(clampDt(Number.NaN)).toBe(0);
  });
});

describe("smoothLevel", () => {
  it("rises faster than it falls (constants 18 and 7)", () => {
    const up = smoothLevel(0, 1, 0.05) - 0;
    const down = 1 - smoothLevel(1, 0, 0.05);
    expect(up).toBeGreaterThan(down);
    expect(smoothLevel(0, 1, 0.05)).toBeCloseTo(1 - Math.exp(-18 * 0.05), 10);
    expect(smoothLevel(1, 0, 0.05)).toBeCloseTo(Math.exp(-7 * 0.05), 10);
  });
});
