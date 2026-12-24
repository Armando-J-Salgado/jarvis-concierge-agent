import { act, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MicWaves } from "./MicWaves";

describe("MicWaves", () => {
  let frames: FrameRequestCallback[];
  let requested: number;

  beforeEach(() => {
    frames = [];
    requested = 0;
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) => {
      frames.push(callback);
      requested += 1;
      return requested;
    });
    vi.spyOn(window, "cancelAnimationFrame").mockImplementation(() => undefined);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  /** Runs the frames that are waiting, once, at the given time in milliseconds. */
  function runFrame(now: number): void {
    const pending = frames;
    frames = [];
    act(() => {
      for (const callback of pending) {
        callback(now);
      }
    });
  }

  it("is hidden from assistive technology and lets every click through", () => {
    const { container } = render(<MicWaves getLevel={() => 0} />);

    const root = container.firstElementChild;
    expect(root?.getAttribute("aria-hidden")).toBe("true");
    expect(root?.classList.contains("pointer-events-none")).toBe(true);
    expect(container.querySelectorAll("[data-mic-wave]")).toHaveLength(3);
  });

  it("alternates the two colours of the orb, starting with the primary one", () => {
    const { container } = render(<MicWaves getLevel={() => 0} />);

    const colours = Array.from(container.querySelectorAll<HTMLElement>("[data-mic-wave]")).map(
      (ring) => ring.style.borderColor,
    );
    expect(colours).toEqual(["var(--jv-primary)", "var(--jv-secondary)", "var(--jv-primary)"]);
  });

  it("writes the scale and the opacity of the rings on each frame, from the level", () => {
    let level = 0.8;
    const { container } = render(<MicWaves getLevel={() => level} />);

    runFrame(1000);
    runFrame(1100);

    const ring = container.querySelector<HTMLElement>("[data-mic-wave]");
    expect(ring?.style.transform).toMatch(/^scale\(/);
    expect(Number(ring?.style.opacity)).toBeGreaterThan(0);

    level = 0;
    runFrame(1200);
    expect(Number(ring?.style.opacity)).toBeLessThan(0.2);
  });

  it("keeps one frame request running, and cancels it when it unmounts", () => {
    const { unmount } = render(<MicWaves getLevel={() => 0} />);
    expect(requested).toBe(1);

    runFrame(0);
    expect(requested).toBe(2);

    unmount();
    expect(window.cancelAnimationFrame).toHaveBeenCalledWith(2);
  });
});
