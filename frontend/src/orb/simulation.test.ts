import { describe, expect, it } from "vitest";
import { createSim, frameValues, stepSimulation, type SimInput } from "./simulation";
import { targetFor } from "./states";

const CALM: SimInput = { state: "idle", level: 0, pointer: { x: 0, y: 0, inside: false }, reduced: false };

function runFor(sim: ReturnType<typeof createSim>, seconds: number, input: SimInput, dt = 0.05) {
  let current = sim;
  for (let t = 0; t < seconds - 1e-9; t += dt) {
    current = stepSimulation(current, dt, input);
  }
  return current;
}

describe("stepSimulation", () => {
  it("starts at the idle destination", () => {
    expect(createSim().params).toEqual(targetFor("idle", false));
  });

  it("converges to the destination of the state, whatever the frame rate", () => {
    const thinking: SimInput = { ...CALM, state: "thinking" };
    const coarse = runFor(createSim(), 3, thinking, 0.05);
    const fine = runFor(createSim(), 3, thinking, 0.01);
    expect(coarse.params.spin).toBeCloseTo(targetFor("thinking", false).spin, 3);
    expect(Math.abs(coarse.params.spin - fine.params.spin)).toBeLessThan(0.01);
  });

  it("accumulates the phases: a change of state does not make them jump", () => {
    // The spin phase moves by the spin of this frame times dt, never by time times the new speed.
    const sim = createSim();
    const next = stepSimulation(sim, 0.05, { ...CALM, state: "thinking" });
    const step = next.phases.spin - sim.phases.spin;
    expect(step).toBeCloseTo(next.params.spin * 0.05, 10);
    expect(step).toBeLessThan(0.05 * targetFor("thinking", false).spin);
  });

  it("never makes a phase go backwards", () => {
    let sim = createSim();
    let last = sim.phases.spin;
    for (let i = 0; i < 100; i++) {
      sim = stepSimulation(sim, 0.05, { ...CALM, state: i % 2 === 0 ? "thinking" : "idle" });
      expect(sim.phases.spin).toBeGreaterThanOrEqual(last);
      last = sim.phases.spin;
    }
  });

  it("clamps dt to 0.05 s, so a long pause makes no jump", () => {
    const sim = createSim();
    const jump = stepSimulation(sim, 30, CALM);
    const normal = stepSimulation(sim, 0.05, CALM);
    expect(jump.phases.spin).toBeCloseTo(normal.phases.spin, 10);
  });

  it("follows the level: NaN and out-of-range values are cleaned", () => {
    const base = { ...CALM, state: "speaking" as const };
    const high = runFor(createSim(), 2, { ...base, level: 2 });
    const nan = runFor(createSim(), 2, { ...base, level: Number.NaN });
    const negative = runFor(createSim(), 2, { ...base, level: -1 });
    expect(high.level).toBeCloseTo(1, 2);
    expect(nan.level).toBe(0);
    expect(negative.level).toBe(0);
  });

  it("births ripples only while listening, and never in reduced motion", () => {
    const listening = stepSimulation(createSim(), 0.05, { ...CALM, state: "listening" });
    expect(listening.ripples.ripples.length).toBe(1);
    const reduced = runFor(createSim(), 2, { ...CALM, state: "listening", reduced: true });
    expect(reduced.ripples.ripples.length).toBe(0);
  });

  it("moves the pointer activity with a lerp, and not at all in reduced motion", () => {
    const pointer = { x: 0.2, y: -0.1, inside: true };
    const one = stepSimulation(createSim(), 0.05, { ...CALM, pointer });
    expect(one.pointer.active).toBeGreaterThan(0);
    expect(one.pointer.active).toBeLessThan(1);
    const reduced = runFor(createSim(), 1, { ...CALM, pointer, reduced: true });
    expect(reduced.pointer.active).toBe(0);
  });
});

describe("frameValues", () => {
  it("gives the sphere its state radius at rest and the level expansion on top", () => {
    const rest = runFor(createSim(), 3, { ...CALM, reduced: true });
    expect(frameValues(rest).sphereScale).toBeCloseTo(1, 2);
    const listening = runFor(createSim(), 3, { ...CALM, state: "listening", level: 1, reduced: true });
    expect(frameValues(listening).sphereScale).toBeCloseTo(1.04 + 0.16, 2);
  });

  it("keeps the jitter out of the sphere scale: it goes to the particles, as its own value", () => {
    const speaking = runFor(createSim(), 3, { ...CALM, state: "speaking", level: 1, reduced: false });
    const values = frameValues(speaking);
    expect(values.jitter).toBeCloseTo(speaking.params.levelJitter, 2);
    // Without the jitter, the scale is the radius, the level expansion and the breathing, only.
    const expected =
      speaking.params.radius +
      speaking.params.levelRadius +
      speaking.params.breathe * Math.sin(speaking.phases.breathe) +
      speaking.params.pulse * Math.sin(speaking.phases.pulse);
    expect(values.sphereScale).toBeCloseTo(expected, 10);
  });

  it("precesses the rings slowly, within ±0.12 rad", () => {
    let sim = createSim();
    let lowest = 0;
    let highest = 0;
    for (let i = 0; i < 400; i++) {
      sim = stepSimulation(sim, 0.05, CALM);
      lowest = Math.min(lowest, frameValues(sim).precession);
      highest = Math.max(highest, frameValues(sim).precession);
    }
    expect(highest).toBeGreaterThan(0.1);
    expect(lowest).toBeLessThan(-0.1);
    expect(highest).toBeLessThanOrEqual(0.12 + 1e-9);
    expect(lowest).toBeGreaterThanOrEqual(-0.12 - 1e-9);
  });

  it("adds the level to the brightness and to the core size", () => {
    const quiet = runFor(createSim(), 3, { ...CALM, state: "speaking", level: 0 });
    const loud = runFor(createSim(), 3, { ...CALM, state: "speaking", level: 1 });
    expect(frameValues(loud).brightness).toBeGreaterThan(frameValues(quiet).brightness);
    expect(frameValues(loud).coreScale).toBeGreaterThan(frameValues(quiet).coreScale);
  });
});
