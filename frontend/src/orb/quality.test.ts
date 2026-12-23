import { describe, expect, it } from "vitest";
import { chooseQuality, FrameWatch, isSoftwareRenderer, PARTICLE_COUNT } from "./quality";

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

describe("FrameWatch", () => {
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
