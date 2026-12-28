import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ActivityLabel } from "./ActivityLabel";

describe("ActivityLabel", () => {
  it("says what Jarvis does, in a polite live line", () => {
    const { container } = render(<ActivityLabel label="Checking your calendar…" />);
    expect(screen.getByText("Checking your calendar…")).toBeTruthy();
    expect(container.querySelector('[aria-live="polite"]')).not.toBeNull();
  });

  it("keeps its height with nothing to say, so nothing moves", () => {
    const { container } = render(<ActivityLabel label={null} />);
    expect(container.textContent).toBe("");
    expect(container.querySelector("p")?.className).toContain("h-6");
  });

  it("pulses a dot only when motion is allowed", () => {
    const { container } = render(<ActivityLabel label="Thinking…" />);
    const dot = container.querySelector('[aria-hidden="true"]');
    expect(dot?.className).toContain("motion-safe:animate-pulse");
  });
});
