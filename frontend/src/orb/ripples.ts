/**
 * The ripples of the microphone (plan § 5, D-101): rings born on the edge of the sphere while the
 * orb listens, which spread out and fade before radius 1.5. Pure: the caller keeps the state.
 */
import { clampDt, clampLevel } from "./states";

export interface Ripple {
  radius: number;
  /** Units per second, fixed when the ripple is born. */
  speed: number;
  alpha: number;
}

export interface RippleState {
  ripples: Ripple[];
  /** Seconds until the next ripple may be born. */
  cooldown: number;
}

export interface RippleOptions {
  /** True only while listening. */
  active: boolean;
  /** The microphone level, 0 to 1. */
  level: number;
  /** The radius of the sphere, where ripples are born. */
  radius: number;
}

export const MAX_RIPPLES = 12;
/** A ripple is gone when it reaches this radius; its alpha reaches 0 just before. */
export const RIPPLE_END = 1.5;
const PEAK_ALPHA = 0.9;
const FADE_SPAN = 0.5;

export function createRipples(): RippleState {
  return { ripples: [], cooldown: 0 };
}

/** Seconds between births: 0.42 at level 0, 0.14 at level 1. */
export function rippleInterval(level: number): number {
  return 0.42 + (0.14 - 0.42) * clampLevel(level);
}

/** Units per second: 0.35 at level 0, 0.6 at level 1. */
export function rippleSpeed(level: number): number {
  return 0.35 + 0.25 * clampLevel(level);
}

/** Advances the ripples by `dt` seconds: moves and fades them, drops the spent ones, and births new ones while listening. */
export function stepRipples(state: RippleState, dt: number, options: RippleOptions): RippleState {
  const step = clampDt(dt);
  const level = clampLevel(options.level);
  const moved: Ripple[] = [];
  for (const ripple of state.ripples) {
    const radius = ripple.radius + ripple.speed * step;
    const alpha = PEAK_ALPHA * Math.min(1, Math.max(0, (RIPPLE_END - radius) / FADE_SPAN));
    if (radius < RIPPLE_END && alpha > 0) {
      moved.push({ radius, speed: ripple.speed, alpha });
    }
  }
  if (!options.active) {
    // Listening stopped: the ones already born finish their way out, and the next listen starts at once.
    return { ripples: moved, cooldown: 0 };
  }
  let cooldown = state.cooldown - step;
  if (cooldown <= 0 && moved.length < MAX_RIPPLES) {
    moved.push({ radius: options.radius, speed: rippleSpeed(level), alpha: PEAK_ALPHA });
    // Adding (not resetting) keeps the rhythm exact: the overshoot of this step counts for the next.
    cooldown += rippleInterval(level);
  }
  return { ripples: moved, cooldown };
}
