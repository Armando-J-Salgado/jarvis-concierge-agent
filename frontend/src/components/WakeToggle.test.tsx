import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { WakeToggle, WAKE_UNAVAILABLE } from "./WakeToggle";

const listening = { text: "Listening for “Hey Jarvis”", tone: "listening" as const };

describe("WakeToggle", () => {
  it("shows the switch with its state, and toggles it", () => {
    const onToggle = vi.fn();
    render(<WakeToggle on={false} status="ready" indicator={null} onToggle={onToggle} onResume={vi.fn()} />);
    const button = screen.getByRole("button", { name: "Hey Jarvis" });
    expect(button.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(button);
    expect(onToggle).toHaveBeenCalledTimes(1);
  });

  it("says what it listens for while on", () => {
    render(<WakeToggle on status="ready" indicator={listening} onToggle={vi.fn()} onResume={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Hey Jarvis" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByText("Listening for “Hey Jarvis”")).toBeTruthy();
  });

  it("is disabled and says why when the server has no word", () => {
    render(<WakeToggle on={false} status="unavailable" indicator={null} onToggle={vi.fn()} onResume={vi.fn()} />);
    expect((screen.getByRole("button", { name: "Hey Jarvis" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(WAKE_UNAVAILABLE)).toBeTruthy();
  });

  it("offers to resume when another tab took the listening", () => {
    const onResume = vi.fn();
    render(
      <WakeToggle on status="ready" indicator={{ text: "Another tab is listening", tone: "blocked", action: "resume" }} onToggle={vi.fn()} onResume={onResume} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Resume here" }));
    expect(onResume).toHaveBeenCalledTimes(1);
  });

  it("announces the line politely", () => {
    render(<WakeToggle on status="ready" indicator={listening} onToggle={vi.fn()} onResume={vi.fn()} />);
    expect(screen.getByText("Listening for “Hey Jarvis”").closest("[aria-live]")?.getAttribute("aria-live")).toBe("polite");
  });
});
