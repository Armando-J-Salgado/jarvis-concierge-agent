/**
 * Picks the quality of the orb (plan § 5, D-105): low on a weak machine, on a software renderer,
 * or after the first frames prove too slow. Pure apart from the input it is given.
 */

export type OrbQuality = "normal" | "low";

export const PARTICLE_COUNT: Record<OrbQuality, number> = { normal: 2500, low: 1000 };

const LOW_THREADS = 4;
const SAMPLE_FRAMES = 90;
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
  private samples = 0;
  private total = 0;
  private decided = false;

  add(frameMs: number): boolean {
    if (this.decided || !Number.isFinite(frameMs) || frameMs > RESUME_GAP_MS) {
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
