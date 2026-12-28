/**
 * One frame of the orb's animation, as pure data (plan § 5). The scene gives it the state, the
 * level, the pointer and the time; it gives back the numbers the shaders need. Every phase
 * accumulates (`phase += rate * dt`): changing state never makes a phase jump.
 */
import { createRipples, stepRipples, type RippleState } from "./ripples";
import { approach, clampDt, clampLevel, lerpTarget, smoothLevel, targetFor, type OrbState, type StateTarget } from "./states";

export interface PointerInput {
  /** Pointer position in the canvas, -1 to 1 on both axes. */
  x: number;
  y: number;
  /** True while the pointer is over the orb. */
  inside: boolean;
}

export interface SimInput {
  state: OrbState;
  /** The microphone or audio level; anything that is not 0 to 1 is cleaned. */
  level: unknown;
  pointer: PointerInput;
  reduced: boolean;
}

export interface SimPhases {
  /** Rotation of the whole sphere, radians. */
  spin: number;
  /** Dash phase of each of the four rings, radians. */
  rings: [number, number, number, number];
  breathe: number;
  pulse: number;
  jitter: number;
  /** Slow precession of the rings, radians. */
  precession: number;
  /** Shared orbit phase; each orbiting particle multiplies it by its own ratio. */
  orbit: number;
  flicker: number;
  /** Seconds since the orb started: the twinkle of the particles. */
  time: number;
}

export interface SimState {
  params: StateTarget;
  level: number;
  phases: SimPhases;
  pointer: { x: number; y: number; active: number };
  ripples: RippleState;
}

/** Ring directions: alternating, so the rings turn against each other. */
export const RING_DIRECTIONS = [1, -1, 1, -1] as const;
const TWO_PI = Math.PI * 2;
const BREATHE_HZ = 0.5;
const PULSE_HZ = 1.6;
const JITTER_HZ = 4;
const PRECESSION_RATE = 0.3;
const ORBIT_RATE = 0.8;
const FLICKER_RATE = 3;

export function createSim(): SimState {
  return {
    params: targetFor("idle", false),
    level: 0,
    phases: { spin: 0, rings: [0, 0, 0, 0], breathe: 0, pulse: 0, jitter: 0, precession: 0, orbit: 0, flicker: 0, time: 0 },
    pointer: { x: 0, y: 0, active: 0 },
    ripples: createRipples(),
  };
}

/** The next frame: `dt` seconds later, towards the destination of the input's state. */
export function stepSimulation(sim: SimState, dt: number, input: SimInput): SimState {
  const step = clampDt(dt);
  const params = lerpTarget(sim.params, targetFor(input.state, input.reduced), step);
  const level = smoothLevel(sim.level, clampLevel(input.level), step);
  const phases: SimPhases = {
    spin: sim.phases.spin + params.spin * step,
    rings: [
      sim.phases.rings[0] + params.ringSpeed * RING_DIRECTIONS[0] * step,
      sim.phases.rings[1] + params.ringSpeed * RING_DIRECTIONS[1] * step,
      sim.phases.rings[2] + params.ringSpeed * RING_DIRECTIONS[2] * step,
      sim.phases.rings[3] + params.ringSpeed * RING_DIRECTIONS[3] * step,
    ],
    breathe: sim.phases.breathe + TWO_PI * BREATHE_HZ * step,
    pulse: sim.phases.pulse + TWO_PI * PULSE_HZ * step,
    jitter: sim.phases.jitter + TWO_PI * JITTER_HZ * step,
    precession: sim.phases.precession + PRECESSION_RATE * step,
    orbit: sim.phases.orbit + ORBIT_RATE * step,
    flicker: sim.phases.flicker + FLICKER_RATE * step,
    time: sim.phases.time + step,
  };
  const pointerOn = input.pointer.inside && !input.reduced ? 1 : 0;
  const pointer = {
    x: input.pointer.x,
    y: input.pointer.y,
    active: approach(sim.pointer.active, pointerOn, step),
  };
  const ripples = stepRipples(sim.ripples, step, {
    active: input.state === "listening" && !input.reduced,
    level,
    radius: params.radius + params.levelRadius * level,
  });
  return { params, level, phases, pointer, ripples };
}

/** The numbers of the frame that the rig writes to its uniforms. */
export interface FrameValues {
  /** Scale of the sphere of particles and filaments. */
  sphereScale: number;
  brightness: number;
  coreScale: number;
  filament: number;
  /** Radial shake of the particles (speaking): the amplitude, 0 at rest. */
  jitter: number;
  /** The jitter phase, accumulated. */
  jitterPhase: number;
  /** Tilt of the rings' precession, radians (±0.12). */
  precession: number;
}

const PRECESSION_AMPLITUDE = 0.12;

export function frameValues(sim: SimState): FrameValues {
  const { params, level, phases } = sim;
  return {
    sphereScale:
      params.radius +
      params.levelRadius * level +
      params.breathe * Math.sin(phases.breathe) +
      params.pulse * Math.sin(phases.pulse),
    brightness: params.brightness + params.levelBrightness * level,
    coreScale: params.core + params.levelCore * level,
    filament: params.filament,
    jitter: params.levelJitter * level,
    jitterPhase: phases.jitter,
    precession: PRECESSION_AMPLITUDE * Math.sin(phases.precession),
  };
}
