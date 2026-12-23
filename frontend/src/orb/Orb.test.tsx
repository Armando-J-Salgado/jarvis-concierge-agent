import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Orb } from "./Orb";
import { DEFAULT_PALETTE } from "./palette";

vi.mock("./OrbScene", () => ({
  default: function BrokenScene(): never {
    throw new Error("scene failed");
  },
}));

afterEach(() => {
  vi.restoreAllMocks();
  delete (window as unknown as Record<string, unknown>)["WebGL2RenderingContext"];
});

describe("Orb without WebGL", () => {
  it("renders the 2D sphere, with data-renderer 2d and the state for screen readers", () => {
    const { container } = render(<Orb state="idle" palette={DEFAULT_PALETTE} />);
    const root = container.querySelector("[data-renderer]");
    expect(root?.getAttribute("data-renderer")).toBe("2d");
    expect(root?.getAttribute("data-state")).toBe("idle");
    expect(screen.getByRole("img", { name: "Jarvis is idle" })).toBeTruthy();
    expect(screen.getByText("Jarvis is idle", { selector: "p" }).className).toContain("sr-only");
  });

  it("announces each state in the live region", () => {
    const { rerender, container } = render(<Orb state="listening" palette={DEFAULT_PALETTE} />);
    expect(screen.getByText("Jarvis is listening", { selector: "p[aria-live='polite']" })).toBeTruthy();
    rerender(<Orb state="speaking" palette={DEFAULT_PALETTE} />);
    expect(screen.getByText("Jarvis is speaking", { selector: "p[aria-live='polite']" })).toBeTruthy();
    expect(container.querySelector("[data-state='speaking']")).toBeTruthy();
  });

  it("shows the centre slot over the core", () => {
    render(<Orb state="idle" palette={DEFAULT_PALETTE} center={<button type="button">Mic</button>} />);
    expect(screen.getByRole("button", { name: "Mic" })).toBeTruthy();
  });

  it("shows nothing in the centre slot when none is given", () => {
    const { container } = render(<Orb state="idle" palette={DEFAULT_PALETTE} />);
    expect(container.querySelectorAll("button").length).toBe(0);
  });
});

describe("Orb with WebGL", () => {
  it("falls back to the 2D sphere when the 3D scene throws", async () => {
    (window as unknown as Record<string, unknown>)["WebGL2RenderingContext"] = function StubContext() {
      return undefined;
    };
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(
      () => ({}) as unknown as RenderingContext,
    );
    vi.spyOn(console, "error").mockImplementation(() => undefined);

    const { container } = render(<Orb state="thinking" palette={DEFAULT_PALETTE} />);
    await waitFor(() => {
      expect(container.querySelector("[data-renderer]")?.getAttribute("data-renderer")).toBe("2d");
    });
    expect(screen.getByRole("img", { name: "Jarvis is thinking" })).toBeTruthy();
  });
});
