import { describe, expect, it } from "vitest";
import { filamentSegments, fibonacciSphere, orbitSpecs, seededRandom } from "./particles";

function norm(x: number, y: number, z: number): number {
  return Math.sqrt(x * x + y * y + z * z);
}

describe("fibonacciSphere", () => {
  it("returns no points for a count of 0", () => {
    expect(fibonacciSphere(0, 1).length).toBe(0);
  });

  it("returns one point for a count of 1, without dividing by zero", () => {
    const points = fibonacciSphere(1, 1);
    expect(points.length).toBe(3);
    expect(Number.isFinite(points[0])).toBe(true);
    expect(norm(points[0] ?? NaN, points[1] ?? NaN, points[2] ?? NaN)).toBeCloseTo(1, 1);
  });

  it("places every point within the expected radius band (±3 %)", () => {
    const count = 2500;
    const points = fibonacciSphere(count, 1);
    expect(points.length).toBe(count * 3);
    for (let i = 0; i < count; i++) {
      const r = norm(points[i * 3] ?? NaN, points[i * 3 + 1] ?? NaN, points[i * 3 + 2] ?? NaN);
      expect(r).toBeGreaterThanOrEqual(0.97 - 1e-6);
      expect(r).toBeLessThanOrEqual(1.03 + 1e-6);
    }
  });

  it("is deterministic: the same count gives the same points", () => {
    expect(Array.from(fibonacciSphere(100, 1))).toEqual(Array.from(fibonacciSphere(100, 1)));
  });

  it("covers both hemispheres evenly", () => {
    const count = 1000;
    const points = fibonacciSphere(count, 1);
    let top = 0;
    for (let i = 0; i < count; i++) {
      if ((points[i * 3 + 1] ?? 0) > 0) {
        top += 1;
      }
    }
    expect(top).toBeGreaterThan(count * 0.45);
    expect(top).toBeLessThan(count * 0.55);
  });
});

describe("seededRandom", () => {
  it("gives the same sequence for the same seed, in [0, 1)", () => {
    const a = seededRandom(7);
    const b = seededRandom(7);
    for (let i = 0; i < 50; i++) {
      const value = a();
      expect(value).toBe(b());
      expect(value).toBeGreaterThanOrEqual(0);
      expect(value).toBeLessThan(1);
    }
  });
});

describe("orbitSpecs", () => {
  it("gives 40 orbiting particles at radius 1.08 to 1.36, each with its own tilt, phase and speed", () => {
    const specs = orbitSpecs(40, 3);
    expect(specs.length).toBe(40);
    for (const spec of specs) {
      expect(spec.radius).toBeGreaterThanOrEqual(1.08);
      expect(spec.radius).toBeLessThanOrEqual(1.36);
      expect(spec.ratio).toBeGreaterThan(0);
    }
    expect(new Set(specs.map((spec) => spec.phase)).size).toBeGreaterThan(1);
  });
});

describe("filamentSegments", () => {
  it("gives 48 segments from radius 0.35 to 0.95 (two points each)", () => {
    const segments = filamentSegments(48, 5);
    expect(segments.positions.length).toBe(48 * 2 * 3);
    expect(segments.seeds.length).toBe(48 * 2);
    for (let i = 0; i < 48 * 2; i++) {
      const r = norm(segments.positions[i * 3] ?? NaN, segments.positions[i * 3 + 1] ?? NaN, segments.positions[i * 3 + 2] ?? NaN);
      const inner = i % 2 === 0;
      if (inner) {
        expect(r).toBeCloseTo(0.35, 5);
      } else {
        expect(r).toBeCloseTo(0.95, 5);
      }
    }
  });
});
