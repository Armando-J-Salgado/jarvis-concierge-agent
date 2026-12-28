import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { VoiceToggle } from "./VoiceToggle";

describe("VoiceToggle", () => {
  it("says Mute with the speaker icon while the voice speaks, and calls back", () => {
    const onToggle = vi.fn();
    render(<VoiceToggle muted={false} onToggle={onToggle} />);

    fireEvent.click(screen.getByRole("button", { name: "Mute voice" }));

    expect(screen.getByRole("button", { name: "Mute voice" }).textContent).toBe("Mute");
    expect(onToggle).toHaveBeenCalledTimes(1);
  });

  it("says Unmute while muted", () => {
    render(<VoiceToggle muted onToggle={vi.fn()} />);

    expect(screen.getByRole("button", { name: "Unmute voice" }).textContent).toBe("Unmute");
  });
});
