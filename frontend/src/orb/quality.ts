/**
 * Picks the quality of the orb (plan § 5, D-105): low on a weak machine, on a software renderer,
 * or after the first frames prove too slow. Pure apart from the input it is given.
 */

import type { OrbState } from "./states";

export type OrbQuality = "normal" | "low";

export const PARTICLE_COUNT: Record<OrbQuality, number> = { normal: 2500, low: 1000 };

const LOW_THREADS = 4;
const SAMPLE_FRAMES = 90;
/** The first frames compile the shaders: they are not measured. */
const WARMUP_FRAMES = 10;
/** A frame may come this much early and still count (a 60 Hz monitor's refresh wobbles by a fraction of a ms). */
const FRAME_TOLERANCE_MS = 1;
const SLOW_FRAME_MS = 24;
/** A gap longer than this is the page coming back from the background, not a slow frame. */
const RESUME_GAP_MS = 100;
const SOFTWARE_RENDERER = /swiftshader|llvmpipe|microsoft basic render/i;

export interface MachineInfo {
  hardwareConcurrency?: number | undefined;
  renderer?: string | undefined;
}

/** True for the renderers that run on the CPU (SwiftShader, llvmpipe, Microsoft Basic Render). */
export function isSoftwareRenderer(renderer: string): boolean {
  return SOFTWARE_RENDERER.test(renderer);
}

/** The quality before the first frame: low with 4 threads or fewer, or with a software renderer. */
export function chooseQuality(machine: MachineInfo): OrbQuality {
  if (machine.hardwareConcurrency !== undefined && machine.hardwareConcurrency <= LOW_THREADS) {
    return "low";
  }
  if (machine.renderer !== undefined && isSoftwareRenderer(machine.renderer)) {
    return "low";
  }
  return "normal";
}

/**
 * Watches the frame times of the first 90 frames. `add` returns true once, when their average is
 * over 24 ms: the caller then drops to the low quality. After that it does nothing more.
 */
export class FrameWatch {
  private warmup = 0;
  private samples = 0;
  private total = 0;
  private decided = false;

  add(frameMs: number): boolean {
    if (this.decided || !Number.isFinite(frameMs) || frameMs > RESUME_GAP_MS) {
      return false;
    }
    if (this.warmup < WARMUP_FRAMES) {
      this.warmup += 1;
      return false;
    }
    this.samples += 1;
    this.total += frameMs;
    if (this.samples < SAMPLE_FRAMES) {
      return false;
    }
    this.decided = true;
    return this.total / this.samples > SLOW_FRAME_MS;
  }
}

export interface FrameStep {
  /** True when this refresh should draw a frame. */
  draw: boolean;
  /** The time the next frame is measured from. */
  last: number;
}

/**
 * The frame pacing of the orb: draws at most `1 / gap` frames a second, whatever the monitor. The
 * clock is advanced by `gap` (not reset to `now`), so the wobble of a 60 Hz monitor does not lower
 * the rate, and a 144 Hz monitor is held to the same rate. A frame may come 1 ms early.
 */
export function nextFrame(last: number, now: number, gap: number): FrameStep {
  const base = Number.isFinite(last) ? last : now - gap;
  if (now - base < gap - FRAME_TOLERANCE_MS) {
    return { draw: false, last };
  }
  return { draw: true, last: Math.max(base + gap, now - gap) };
}

/** The frame gap at 60 frames a second, and at 20 while the orb thinks or prepares the voice (D-117). */
export const FRAME_GAP_MS = 1000 / 60;
export const THINKING_FRAME_GAP_MS = 1000 / 20;
/** Reduced motion draws 15 frames a second whatever the state. */
export const REDUCED_FRAME_GAP_MS = 1000 / 15;

/** The time between the frames the orb draws. */
export function frameGapMs(state: OrbState, reduced: boolean): number {
  if (reduced) {
    return REDUCED_FRAME_GAP_MS;
  }
  return state === "thinking" ? THINKING_FRAME_GAP_MS : FRAME_GAP_MS;
}
