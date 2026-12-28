/**
 * The orb's states and where each one leads (plan § 5, D-105). Pure: the scene only reads these
 * numbers, so the transitions can be tested without WebGL.
 */

export type OrbState = "idle" | "listening" | "thinking" | "speaking";

/** The rate of every transition: each frame moves `1 - exp(-TRANSITION_RATE * dt)` of the way. */
export const TRANSITION_RATE = 5;
const LEVEL_RISE_RATE = 18;
const LEVEL_FALL_RATE = 7;
const MAX_DT = 0.05;

/** Numbers that the scene turns into uniforms. `level*` fields multiply the audio level (0 to 1). */
export interface StateTarget {
  radius: number;
  levelRadius: number;
  /** Radians per second. */
  spin: number;
  /** Amplitude of the breathing, in sphere radius units. */
  breathe: number;
  /** Amplitude of the thinking pulse (1.6 Hz). */
  pulse: number;
  levelJitter: number;
  brightness: number;
  levelBrightness: number;
  /** Multiplier of the ring dash speed. */
  ringSpeed: number;
  filament: number;
  core: number;
  levelCore: number;
}

export const ORB_STATES: readonly OrbState[] = ["idle", "listening", "thinking", "speaking"];

const TARGETS: Record<OrbState, StateTarget> = {
  idle: {
    radius: 1.0,
    levelRadius: 0,
    spin: 0.12,
    breathe: 0.015,
    pulse: 0,
    levelJitter: 0,
    brightness: 0.8,
    levelBrightness: 0,
    ringSpeed: 0.25,
    filament: 0.25,
    core: 0.95,
    levelCore: 0,
  },
  listening: {
    radius: 1.04,
    levelRadius: 0.16,
    spin: 0.16,
    breathe: 0.008,
    pulse: 0,
    levelJitter: 0,
    brightness: 0.95,
    levelBrightness: 0.25,
    ringSpeed: 0.3,
    filament: 0.3,
    core: 1.0,
    levelCore: 0.1,
  },
  thinking: {
    radius: 0.96,
    levelRadius: 0,
    spin: 0.75,
    breathe: 0,
    pulse: 0.05,
    levelJitter: 0,
    brightness: 1.0,
    levelBrightness: 0,
    ringSpeed: 1.4,
    filament: 0.6,
    core: 1.08,
    levelCore: 0,
  },
  speaking: {
    radius: 1.0,
    levelRadius: 0.04,
    spin: 0.22,
    breathe: 0.008,
    pulse: 0,
    levelJitter: 0.09,
    brightness: 0.85,
    levelBrightness: 0.6,
    ringSpeed: 0.4,
    filament: 0.45,
    core: 1.0,
    levelCore: 0.18,
  },
};

/** The orb state for a status of the dashboard: queued, thinking and acting all think. */
export function orbStateFromStatus(status: string): OrbState {
  return status === "queued" || status === "thinking" || status === "acting" ? "thinking" : "idle";
}

/**
 * The destination of a state. In reduced motion the spin and the rings slow down to a tenth, and
 * breathe, pulse and jitter go away; the states stay apart through brightness, filaments and core.
 */
export function targetFor(state: OrbState, reduced: boolean): StateTarget {
  const base = TARGETS[state];
  if (!reduced) {
    return { ...base };
  }
  return {
    ...base,
    spin: base.spin * 0.1,
    ringSpeed: base.ringSpeed * 0.1,
    breathe: 0,
    pulse: 0,
    levelJitter: 0,
  };
}

/** Moves `current` a fraction of the way to `target`, frame-rate independent. */
export function approach(current: number, target: number, dt: number): number {
  return current + (target - current) * (1 - Math.exp(-TRANSITION_RATE * dt));
}

/** Moves every field of a state towards its destination. */
export function lerpTarget(current: StateTarget, target: StateTarget, dt: number): StateTarget {
  return {
    radius: approach(current.radius, target.radius, dt),
    levelRadius: approach(current.levelRadius, target.levelRadius, dt),
    spin: approach(current.spin, target.spin, dt),
    breathe: approach(current.breathe, target.breathe, dt),
    pulse: approach(current.pulse, target.pulse, dt),
    levelJitter: approach(current.levelJitter, target.levelJitter, dt),
    brightness: approach(current.brightness, target.brightness, dt),
    levelBrightness: approach(current.levelBrightness, target.levelBrightness, dt),
    ringSpeed: approach(current.ringSpeed, target.ringSpeed, dt),
    filament: approach(current.filament, target.filament, dt),
    core: approach(current.core, target.core, dt),
    levelCore: approach(current.levelCore, target.levelCore, dt),
  };
}

/** A level from any source: clamped to [0, 1], and NaN (or anything not a number) becomes 0. */
export function clampLevel(value: unknown): number {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return 0;
  }
  return Math.min(1, Math.max(0, value));
}

/** A frame time in seconds, limited to 0.05 s so a pause does not make a jump. */
export function clampDt(dt: number): number {
  if (Number.isNaN(dt) || dt < 0) {
    return 0;
  }
  return Math.min(MAX_DT, dt);
}

/** The audio level as the eye sees it: it rises at 18 and falls at 7 per second. */
export function smoothLevel(current: number, target: number, dt: number): number {
  const rate = target > current ? LEVEL_RISE_RATE : LEVEL_FALL_RATE;
  return current + (target - current) * (1 - Math.exp(-rate * dt));
}
