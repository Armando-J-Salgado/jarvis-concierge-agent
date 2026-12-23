/**
 * Pure geometry for the orb: Fibonacci points, a seeded random generator and the specs of the
 * orbiting particles and filaments. No Math.random and no three.js: the same input always gives
 * the same output, so the tests can check it.
 */

const GOLDEN_ANGLE = Math.PI * (3 - Math.sqrt(5));
/** Radial variation of the sphere points (±3 %, plan § 5). */
const RADIAL_VARIATION = 0.03;
const FILAMENT_INNER = 0.35;
const FILAMENT_OUTER = 0.95;
const ORBIT_MIN = 1.08;
const ORBIT_MAX = 1.36;
const TWO_PI = Math.PI * 2;

/** Seed of the sphere points: the same orb every time. */
export const SPHERE_SEED = 20261223;

/** A deterministic generator in [0, 1) (mulberry32). */
export function seededRandom(seed: number): () => number {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Unit direction of point `index` of `count` on the Fibonacci sphere (midpoint variant). */
function unitDirection(index: number, count: number): [number, number, number] {
  const y = 1 - ((2 * index + 1) / count);
  const ring = Math.sqrt(Math.max(0, 1 - y * y));
  const theta = index * GOLDEN_ANGLE;
  return [Math.cos(theta) * ring, y, Math.sin(theta) * ring];
}

/**
 * `count` points on a sphere of `radius`, Fibonacci-distributed, with a deterministic radial
 * variation of ±3 %. Returns xyz triplets in a Float32Array.
 */
export function fibonacciSphere(count: number, radius: number, seed: number = SPHERE_SEED): Float32Array {
  const out = new Float32Array(Math.max(0, count) * 3);
  const random = seededRandom(seed);
  for (let i = 0; i < count; i++) {
    const [x, y, z] = unitDirection(i, count);
    const scale = radius * (1 + (random() * 2 - 1) * RADIAL_VARIATION);
    out[i * 3] = x * scale;
    out[i * 3 + 1] = y * scale;
    out[i * 3 + 2] = z * scale;
  }
  return out;
}

/** One value per particle, in [0, 1): the per-particle seed used by the shaders. */
export function particleSeeds(count: number, seed: number = SPHERE_SEED): Float32Array {
  const random = seededRandom(seed + 1);
  const out = new Float32Array(Math.max(0, count));
  for (let i = 0; i < count; i++) {
    out[i] = random();
  }
  return out;
}

export interface OrbitSpec {
  /** Distance from the centre (sphere radius 1). */
  radius: number;
  /** Tilt of the orbit plane around the x axis, in radians. */
  tilt: number;
  /** Starting angle, in radians. */
  phase: number;
  /** Multiplies the shared orbit phase: each particle has its own speed. */
  ratio: number;
}

/** The orbiting particles: their radius, tilt, phase and speed. */
export function orbitSpecs(count: number, seed: number = SPHERE_SEED): OrbitSpec[] {
  const random = seededRandom(seed + 2);
  const specs: OrbitSpec[] = [];
  for (let i = 0; i < count; i++) {
    specs.push({
      radius: ORBIT_MIN + random() * (ORBIT_MAX - ORBIT_MIN),
      tilt: (random() * 2 - 1) * 1.1,
      phase: random() * TWO_PI,
      ratio: 0.6 + random() * 0.8,
    });
  }
  return specs;
}

export interface FilamentSegments {
  /** Two points per segment (inner then outer), xyz triplets. */
  positions: Float32Array;
  /** One seed per point: both points of a segment share it. */
  seeds: Float32Array;
}

/** `count` segments that run from radius 0.35 to radius 0.95, each towards its own direction. */
export function filamentSegments(count: number, seed: number = SPHERE_SEED): FilamentSegments {
  const random = seededRandom(seed + 3);
  const positions = new Float32Array(count * 2 * 3);
  const seeds = new Float32Array(count * 2);
  // Shuffle the directions so the filaments do not follow the spiral order of the points.
  const order = Array.from({ length: count }, (_, i) => i);
  for (let i = order.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    const held = order[i] ?? 0;
    order[i] = order[j] ?? 0;
    order[j] = held;
  }
  for (let i = 0; i < count; i++) {
    const [x, y, z] = unitDirection(order[i] ?? i, Math.max(count, 1));
    const segmentSeed = random();
    for (let end = 0; end < 2; end++) {
      const r = end === 0 ? FILAMENT_INNER : FILAMENT_OUTER;
      const point = i * 2 + end;
      positions[point * 3] = x * r;
      positions[point * 3 + 1] = y * r;
      positions[point * 3 + 2] = z * r;
      seeds[point] = segmentSeed;
    }
  }
  return { positions, seeds };
}
