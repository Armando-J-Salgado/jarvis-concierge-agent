import { describe, expect, it } from "vitest";
import {
  createRipples,
  MAX_RIPPLES,
  RIPPLE_END,
  rippleInterval,
  rippleSpeed,
  stepRipples,
  type RippleState,
} from "./ripples";

const LISTENING = { active: true, level: 0, radius: 1.04 };

/** Runs `seconds` of simulation in steps of `dt` and returns the final state. */
function run(state: RippleState, seconds: number, options: { active: boolean; level: number; radius: number }, dt = 1 / 60): RippleState {
  let current = state;
  for (let t = 0; t < seconds; t += dt) {
    current = stepRipples(current, dt, options);
  }
  return current;
}

describe("stepRipples", () => {
  it("is born only while listening, at the edge of the sphere", () => {
    const state = stepRipples(createRipples(), 0.01, LISTENING);
    expect(state.ripples.length).toBe(1);
    expect(state.ripples[0]?.radius).toBeCloseTo(1.04, 5);
    const idle = stepRipples(createRipples(), 1, { ...LISTENING, active: false });
    expect(idle.ripples.length).toBe(0);
  });

  it("is born every 0.42 s at level 0 and every 0.14 s at level 1", () => {
    expect(rippleInterval(0)).toBeCloseTo(0.42, 10);
    expect(rippleInterval(1)).toBeCloseTo(0.14, 10);
    // Born at 0 s, 0.42 s and 0.84 s; all still on the way out at 1 s.
    expect(run(createRipples(), 1, { active: true, level: 0, radius: 1 }, 0.01).ripples.length).toBe(3);
    // Louder: faster births, but the fast ones leave the stage sooner.
    expect(run(createRipples(), 1, { active: true, level: 1, radius: 1 }, 0.01).ripples.length).toBe(6);
  });

  it("moves faster with a louder level: 0.35 at level 0 and 0.6 at level 1", () => {
    expect(rippleSpeed(0)).toBeCloseTo(0.35, 10);
    expect(rippleSpeed(1)).toBeCloseTo(0.6, 10);
  });

  it("moves each ripple out at 0.35 to 0.6 units per second", () => {
    const born = stepRipples(createRipples(), 0.001, LISTENING);
    // A step is at most 0.05 s, so one second takes twenty steps.
    const later = run(born, 1, { active: false, level: 0, radius: 1.04 }, 0.05);
    const moved = (later.ripples[0]?.radius ?? 0) - (born.ripples[0]?.radius ?? 0);
    expect(moved).toBeGreaterThanOrEqual(0.35 - 1e-6);
    expect(moved).toBeLessThanOrEqual(0.6 + 1e-6);
  });

  it("fades the alpha to 0 before radius 1.5 and removes the ripple there", () => {
    const state = run(createRipples(), 6, { active: true, level: 0.5, radius: 1 });
    for (const ripple of state.ripples) {
      expect(ripple.radius).toBeLessThan(RIPPLE_END);
      expect(ripple.alpha).toBeGreaterThan(0);
    }
    const fading = stepRipples(
      { ripples: [{ radius: 1.49, speed: 0.5, alpha: 0.2 }], cooldown: 9 },
      0.05,
      { active: false, level: 0, radius: 1 },
    );
    expect(fading.ripples.length).toBe(0);
  });

  it("never holds more than 12 ripples", () => {
    const state = run(createRipples(), 30, { active: true, level: 0, radius: 1 });
    expect(state.ripples.length).toBeLessThanOrEqual(MAX_RIPPLES);
    expect(MAX_RIPPLES).toBe(12);
  });

  it("lets the ripples already born die out after listening stops, with no new ones", () => {
    const listening = run(createRipples(), 0.5, LISTENING);
    expect(listening.ripples.length).toBeGreaterThan(0);
    const stopped = run(listening, 3, { active: false, level: 0, radius: 1 });
    expect(stopped.ripples.length).toBe(0);
    const midway = run(listening, 0.2, { active: false, level: 0, radius: 1 });
    expect(midway.ripples.length).toBeGreaterThan(0);
  });

  it("does not change the state it receives", () => {
    const before = run(createRipples(), 0.3, LISTENING);
    const snapshot = JSON.stringify(before);
    stepRipples(before, 0.1, LISTENING);
    expect(JSON.stringify(before)).toBe(snapshot);
  });
});
