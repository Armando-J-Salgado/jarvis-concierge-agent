/**
 * Pure geometry for the orb: Fibonacci points, a seeded random generator and the specs of the
 * orbiting particles and filaments. No Math.random and no three.js: the same input always gives
 * the same output, so the tests can check it.
 */

const GOLDEN_ANGLE = Math.PI * (3 - Math.sqrt(5));
/** Radial variation of the sphere points (±5 %). */
const RADIAL_VARIATION = 0.05;
/** Angular offset of the points, as a fraction of the mean spacing: hides the grid of the spiral. */
const ANGULAR_OFFSET = 0.6;
const FILAMENT_INNER = 0.35;
const FILAMENT_OUTER = 0.95;
const ORBIT_MIN = 1.08;
const ORBIT_MAX = 1.36;
const ORBIT_TILT = 1.3;
const TWO_PI = Math.PI * 2;
const BRIGHT_SHARE = 0.08;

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
export function fibonacciDirection(index: number, count: number): [number, number, number] {
  const y = 1 - (2 * index + 1) / count;
  const ring = Math.sqrt(Math.max(0, 1 - y * y));
  const theta = index * GOLDEN_ANGLE;
  return [Math.cos(theta) * ring, y, Math.sin(theta) * ring];
}

function cross(a: readonly number[], b: readonly number[]): [number, number, number] {
  const [ax, ay, az] = [a[0] ?? 0, a[1] ?? 0, a[2] ?? 0];
  const [bx, by, bz] = [b[0] ?? 0, b[1] ?? 0, b[2] ?? 0];
  return [ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx];
}

function normalize(v: readonly number[]): [number, number, number] {
  const length = Math.hypot(v[0] ?? 0, v[1] ?? 0, v[2] ?? 0) || 1;
  return [(v[0] ?? 0) / length, (v[1] ?? 0) / length, (v[2] ?? 0) / length];
}

/**
 * `count` points on a sphere of `radius`: Fibonacci-distributed, each pushed off the grid by up to
 * 0.6 of the mean spacing and then by a radial variation of ±5 %. Returns xyz triplets.
 */
export function fibonacciSphere(count: number, radius: number, seed: number = SPHERE_SEED): Float32Array {
  const out = new Float32Array(Math.max(0, count) * 3);
  const random = seededRandom(seed);
  const reach = ANGULAR_OFFSET * Math.sqrt((4 * Math.PI) / Math.max(count, 1));
  for (let i = 0; i < count; i++) {
    const direction = fibonacciDirection(i, count);
    // A tangent basis at the point; the offset is a random point of a disc of radius `reach`.
    const reference: [number, number, number] = Math.abs(direction[1]) < 0.9 ? [0, 1, 0] : [1, 0, 0];
    const t1 = normalize(cross(direction, reference));
    const t2 = cross(direction, t1);
    const angle = random() * TWO_PI;
    const distance = Math.sqrt(random()) * reach;
    const u = distance * Math.cos(angle);
    const v = distance * Math.sin(angle);
    const dir = normalize([
      direction[0] + t1[0] * u + t2[0] * v,
      direction[1] + t1[1] * u + t2[1] * v,
      direction[2] + t1[2] * u + t2[2] * v,
    ]);
    const scale = radius * (1 + (random() * 2 - 1) * RADIAL_VARIATION);
    out[i * 3] = dir[0] * scale;
    out[i * 3 + 1] = dir[1] * scale;
    out[i * 3 + 2] = dir[2] * scale;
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

/**
 * The point size of a particle in CSS pixels, from its seed: most are 1.4 to 2.6 px, and the top
 * 8 % are the bright ones, 4 to 5 px.
 */
export function particleSize(seed: number): number {
  if (seed >= 1 - BRIGHT_SHARE) {
    return 4 + ((seed - (1 - BRIGHT_SHARE)) / BRIGHT_SHARE);
  }
  return 1.4 + (seed / (1 - BRIGHT_SHARE)) * 1.2;
}

export interface OrbitSpec {
  /** Distance from the centre (sphere radius 1). */
  radius: number;
  /** Tilt of the orbit plane around the x axis, in radians (±1.3). */
  tilt: number;
  /** Rotation around the y axis after the tilt, in radians (0 to 2π): each orbit crosses the sides elsewhere. */
  node: number;
  /** Starting angle, in radians. */
  phase: number;
  /** Multiplies the shared orbit phase: each particle has its own speed. */
  ratio: number;
}

/** The orbiting particles: their radius, tilt, node, phase and speed. */
export function orbitSpecs(count: number, seed: number = SPHERE_SEED): OrbitSpec[] {
  const random = seededRandom(seed + 2);
  const specs: OrbitSpec[] = [];
  for (let i = 0; i < count; i++) {
    specs.push({
      radius: ORBIT_MIN + random() * (ORBIT_MAX - ORBIT_MIN),
      tilt: (random() * 2 - 1) * ORBIT_TILT,
      node: random() * TWO_PI,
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
    const [x, y, z] = fibonacciDirection(order[i] ?? i, Math.max(count, 1));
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
