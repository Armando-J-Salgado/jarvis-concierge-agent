import { describe, expect, it } from "vitest";
import { chooseQuality, FrameWatch, frameGapMs, isSoftwareRenderer, nextFrame, PARTICLE_COUNT } from "./quality";

/** Runs a loop of monitor refreshes on a simulated clock for `ms` and counts the frames drawn. */
function drawsIn(ms: number, period: number, jitter: number, gap: number): number {
  let last = Number.NEGATIVE_INFINITY;
  let draws = 0;
  let tick = 0;
  for (let now = 0; now < ms; now += period) {
    // A deterministic jitter in [-jitter, jitter] that changes from tick to tick.
    const wobble = Math.sin(tick * 12.9898) * jitter;
    tick += 1;
    const step = nextFrame(last, now + wobble, gap);
    last = step.last;
    if (step.draw) {
      draws += 1;
    }
  }
  return draws;
}

describe("chooseQuality", () => {
  it("uses the normal quality on a machine with more than 4 threads and a real GPU", () => {
    expect(chooseQuality({ hardwareConcurrency: 8, renderer: "ANGLE (NVIDIA GeForce RTX 3060)" })).toBe("normal");
  });

  it("uses the low quality with 4 threads or fewer", () => {
    expect(chooseQuality({ hardwareConcurrency: 4, renderer: "ANGLE (Intel UHD)" })).toBe("low");
    expect(chooseQuality({ hardwareConcurrency: 2, renderer: "ANGLE (Intel UHD)" })).toBe("low");
  });

  it("uses the low quality with a software renderer", () => {
    expect(chooseQuality({ hardwareConcurrency: 16, renderer: "ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device))" })).toBe("low");
    expect(chooseQuality({ hardwareConcurrency: 16, renderer: "llvmpipe (LLVM 15.0.7, 256 bits)" })).toBe("low");
    expect(chooseQuality({ hardwareConcurrency: 16, renderer: "Microsoft Basic Render Driver" })).toBe("low");
  });

  it("stays normal when the thread count is unknown", () => {
    expect(chooseQuality({ hardwareConcurrency: undefined, renderer: "ANGLE (NVIDIA)" })).toBe("normal");
  });

  it("gives 2500 particles normally and 1000 when low", () => {
    expect(PARTICLE_COUNT.normal).toBe(2500);
    expect(PARTICLE_COUNT.low).toBe(1000);
  });
});

describe("isSoftwareRenderer", () => {
  it("recognises the software renderers and not the GPUs", () => {
    expect(isSoftwareRenderer("SwiftShader")).toBe(true);
    expect(isSoftwareRenderer("Mesa llvmpipe")).toBe(true);
    expect(isSoftwareRenderer("Radeon RX 6700")).toBe(false);
  });
});

describe("nextFrame (the frame pacing of the orb)", () => {
  it("draws at 60 fps on a 60 Hz monitor with ±0.3 ms of jitter", () => {
    const draws = drawsIn(2000, 1000 / 60, 0.3, 1000 / 60);
    expect(draws).toBeGreaterThanOrEqual(116);
    expect(draws / 2).toBeLessThanOrEqual(61);
  });

  it("draws 58 to 61 frames a second on a 144 Hz monitor", () => {
    const fps = drawsIn(2000, 1000 / 144, 0.3, 1000 / 60) / 2;
    expect(fps).toBeGreaterThanOrEqual(58);
    expect(fps).toBeLessThanOrEqual(61);
  });

  it("draws 14 to 16 frames a second in reduced motion", () => {
    const fps = drawsIn(2000, 1000 / 60, 0.3, 1000 / 15) / 2;
    expect(fps).toBeGreaterThanOrEqual(14);
    expect(fps).toBeLessThanOrEqual(16);
  });

  it("draws the first frame at once and skips a frame that comes too early", () => {
    const first = nextFrame(Number.NEGATIVE_INFINITY, 100, 1000 / 60);
    expect(first.draw).toBe(true);
    expect(nextFrame(first.last, 100 + 5, 1000 / 60).draw).toBe(false);
  });
});

describe("FrameWatch", () => {
  it("ignores the first 10 frames, which compile the shaders", () => {
    const watch = new FrameWatch();
    let asked = false;
    for (let i = 0; i < 10; i++) {
      asked = watch.add(50) || asked;
    }
    for (let i = 0; i < 90; i++) {
      asked = watch.add(16) || asked;
    }
    expect(asked).toBe(false);
  });

  it("decides on the 90 frames after those 10", () => {
    const watch = new FrameWatch();
    let asked = false;
    for (let i = 0; i < 10; i++) {
      asked = watch.add(5) || asked;
    }
    for (let i = 0; i < 90; i++) {
      asked = watch.add(30) || asked;
    }
    expect(asked).toBe(true);
  });

  it("asks for the low quality once when the first 90 frames average over 24 ms", () => {
    const watch = new FrameWatch();
    let downgrades = 0;
    for (let i = 0; i < 200; i++) {
      if (watch.add(30)) {
        downgrades += 1;
      }
    }
    expect(downgrades).toBe(1);
  });

  it("keeps the quality when the first 90 frames are fast enough", () => {
    const watch = new FrameWatch();
    let asked = false;
    for (let i = 0; i < 200; i++) {
      asked = watch.add(16) || asked;
    }
    expect(asked).toBe(false);
  });

  it("ignores the long gap of a resume after the page was hidden", () => {
    const watch = new FrameWatch();
    expect(watch.add(5000)).toBe(false);
    let asked = false;
    for (let i = 0; i < 90; i++) {
      asked = watch.add(16) || asked;
    }
    expect(asked).toBe(false);
  });
});

describe("frameGapMs", () => {
  it("draws 60 frames a second in the other states", () => {
    expect(frameGapMs("idle", false)).toBeCloseTo(1000 / 60, 5);
    expect(frameGapMs("speaking", false)).toBeCloseTo(1000 / 60, 5);
    expect(frameGapMs("listening", false)).toBeCloseTo(1000 / 60, 5);
  });

  it("draws 20 frames a second while the orb thinks (D-117)", () => {
    expect(frameGapMs("thinking", false)).toBeCloseTo(1000 / 20, 5);
  });

  it("draws 15 frames a second in reduced motion, whatever the state", () => {
    expect(frameGapMs("idle", true)).toBeCloseTo(1000 / 15, 5);
    expect(frameGapMs("thinking", true)).toBeCloseTo(1000 / 15, 5);
  });
});
