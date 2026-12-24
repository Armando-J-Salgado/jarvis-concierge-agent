import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { OrbPalette } from "../orb/palette";
import type { OrbState } from "../orb/states";
import { Sphere } from "./Sphere";

// framer-motion needs a real browser for its animations: here the motion element is a plain div
// that keeps the props it was given, so the test can read the keyframes of each state.
vi.mock("framer-motion", () => ({
  motion: {
    div: (props: { children?: React.ReactNode; className?: string; "data-state"?: string; animate?: unknown; transition?: unknown }) => (
      <div
        data-testid="sphere"
        data-state={props["data-state"]}
        data-animate={JSON.stringify(props.animate ?? null)}
        data-transition={JSON.stringify(props.transition ?? null, (_key, value: unknown) => (value === Infinity ? "forever" : value))}
        className={props.className}
      >
        {props.children}
      </div>
    ),
  },
  useReducedMotion: () => false,
}));

const PALETTE: OrbPalette = { primary: "#22d3ee", secondary: "#0e7490" };
const STATES: OrbState[] = ["idle", "listening", "thinking", "speaking"];

describe("Sphere", () => {
  it.each(STATES)("animates the same properties in %s, so no state change leaves a transform behind", (state) => {
    render(<Sphere state={state} palette={PALETTE} />);
    const animate = JSON.parse(screen.getByTestId("sphere").getAttribute("data-animate") ?? "null") as Record<
      string,
      unknown
    >;

    expect(Object.keys(animate).sort()).toEqual(["rotate", "scale"]);
  });

  it.each(STATES)("in %s, a property that only goes back to its resting value does it once", (state) => {
    render(<Sphere state={state} palette={PALETTE} />);
    const sphere = screen.getByTestId("sphere");
    const transition = JSON.parse(sphere.getAttribute("data-transition") ?? "null") as Record<string, { repeat?: unknown }>;
    const [loops, settles] = state === "thinking" ? ["rotate", "scale"] : ["scale", "rotate"];

    expect(transition[loops]?.repeat).toBe("forever");
    expect(transition[settles]).toBeDefined();
    expect(transition[settles]?.repeat).toBeUndefined();
  });

  it("is positioned, so the rings stay inside the sphere when the animation is off", () => {
    render(<Sphere state="idle" palette={PALETTE} reduced />);

    expect(screen.getByTestId("sphere").className).toContain("relative");
  });
});
