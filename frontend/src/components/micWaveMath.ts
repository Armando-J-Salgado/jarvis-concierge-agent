/**
 * The math of the waves around the microphone (D-115). Pure: MicWaves calls these on every frame and
 * writes the results into the styles of the rings, so nothing here touches React or the DOM.
 */
import { clampLevel } from "../orb/states";

/** Three rings, born one after another. */
export const RING_COUNT = 3;
/** Seconds for one ring to go from the edge of the icon to its full size. */
export const RING_SPAN_SECONDS = 1.8;
/** The diameter of a ring at its full size, in px (about 150 px at rest). */
export const RING_DIAMETER = 150;
/** The icon's button is 56 px: a ring born at that size starts on its edge. */
export const ICON_DIAMETER = 56;
/** The scale at which a ring has the size of the icon (its birth). */
export const START_SCALE = ICON_DIAMETER / RING_DIAMETER;
/** The level changes this fast: a time constant in seconds, so the rings do not jump. */
const SMOOTHING_SECONDS = 0.12;
/** A frame that took longer than this (a tab in the background) counts as this long. */
const MAX_STEP_SECONDS = 0.25;

/** Moves the smoothed level toward the target level, by the time since the last frame. */
export function smoothLevel(previous: number, target: number, dt: number): number {
  const step = Number.isNaN(dt) || dt < 0 ? 0 : Math.min(dt, MAX_STEP_SECONDS);
  const alpha = 1 - Math.exp(-step / SMOOTHING_SECONDS);
  return previous + (clampLevel(target) - previous) * alpha;
}

/** Where ring `index` is in its life, from 0 (born at the icon) to 1 (full size, gone). */
export function ringProgress(seconds: number, index: number): number {
  const cycle = seconds / RING_SPAN_SECONDS + index / RING_COUNT;
  return cycle - Math.floor(cycle);
}

/** The scale of a ring: from the icon's size to full size, and a little larger with more volume. */
export function ringScale(progress: number, level: number): number {
  const full = 1 + 0.2 * clampLevel(level);
  return START_SCALE + (full - START_SCALE) * progress;
}

/** The opacity of a ring: it fades in at birth and out at the end; more with volume, faint in silence. */
export function ringOpacity(progress: number, level: number): number {
  const fade = progress < 0.15 ? progress / 0.15 : (1 - progress) / 0.85;
  return Math.max(0, fade) * (0.12 + 0.5 * clampLevel(level));
}

/** With reduced motion: the one fixed ring, whose opacity follows the volume. */
export function reducedOpacity(level: number): number {
  return 0.1 + 0.55 * clampLevel(level);
}
