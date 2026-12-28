import { createRef } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Button } from "./Button";

describe("Button", () => {
  it("renders a button of type button by default, so it never submits a form", () => {
    render(<Button>Send it</Button>);
    expect(screen.getByRole("button", { name: "Send it" }).getAttribute("type")).toBe("button");
  });

  it("is the secondary variant of the small size by default", () => {
    render(<Button>Plain</Button>);
    const button = screen.getByRole("button", { name: "Plain" });
    expect(button.classList.contains("border-white/[0.14]")).toBe(true);
    expect(button.classList.contains("min-h-7")).toBe(true);
  });

  it("gives the primary variant the accent fill and the medium size", () => {
    render(
      <Button variant="primary" size="md">
        Accept
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Accept" });
    expect(button.classList.contains("bg-accent")).toBe(true);
    expect(button.classList.contains("min-h-10")).toBe(true);
  });

  it("gives the ghost variant no border", () => {
    render(<Button variant="ghost">Keep all</Button>);
    const button = screen.getByRole("button", { name: "Keep all" });
    expect(button.classList.contains("text-slate-300")).toBe(true);
    expect(button.classList.contains("border")).toBe(false);
  });

  it("shows the icon before the text, hidden from assistive technology", () => {
    render(<Button icon={<svg data-testid="icon" />}>Refresh</Button>);
    const icon = screen.getByTestId("icon");
    expect(icon.parentElement?.getAttribute("aria-hidden")).toBe("true");
    expect(screen.getByRole("button", { name: "Refresh" }).textContent).toContain("Refresh");
  });

  it("can be disabled and does not fire its click", () => {
    const onClick = vi.fn();
    render(
      <Button disabled onClick={onClick}>
        Sync
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Sync" });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(button);
    expect(onClick).not.toHaveBeenCalled();
  });

  it("passes aria attributes and the label through", () => {
    render(
      <Button aria-label="Keep: report" aria-busy={true} aria-pressed={false}>
        Keep
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Keep: report" });
    expect(button.getAttribute("aria-busy")).toBe("true");
    expect(button.getAttribute("aria-pressed")).toBe("false");
  });

  it("forwards the ref to the button element", () => {
    const ref = createRef<HTMLButtonElement>();
    render(<Button ref={ref}>Focus me</Button>);
    expect(ref.current).toBe(screen.getByRole("button", { name: "Focus me" }));
  });

  it("calls onClick on a click", () => {
    const onClick = vi.fn();
    render(<Button onClick={onClick}>Go</Button>);
    fireEvent.click(screen.getByRole("button", { name: "Go" }));
    expect(onClick).toHaveBeenCalledTimes(1);
  });
});
