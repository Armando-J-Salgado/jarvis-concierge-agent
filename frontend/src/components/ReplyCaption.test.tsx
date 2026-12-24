import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ReplyCaption, type ReplyCaptionProps } from "./ReplyCaption";

const base: ReplyCaptionProps = {
  phase: "idle",
  seconds: 0,
  sentence: null,
  notice: null,
  unavailable: null,
  reply: "",
  spokenOrder: null,
  error: null,
};

function caption(overrides: Partial<ReplyCaptionProps>) {
  return render(<ReplyCaption {...base} {...overrides} />);
}

describe("ReplyCaption", () => {
  it("shows the recording with its clock and the key hint", () => {
    caption({ phase: "listening", seconds: 7 });

    expect(screen.getByText("Listening… 0:07 / 0:30")).toBeTruthy();
    expect(screen.getByText("Space or Enter sends, Esc cancels")).toBeTruthy();
  });

  it("says it waits for the microphone, or transcribes", () => {
    const { rerender } = caption({ phase: "starting" });
    expect(screen.getByText("Waiting for the microphone…")).toBeTruthy();

    rerender(<ReplyCaption {...base} phase="transcribing" />);
    expect(screen.getByText("Transcribing…")).toBeTruthy();
  });

  it("shows only the sentence that sounds, with the spoken order above it", () => {
    caption({ sentence: "Second one.", reply: "First one. Second one.", spokenOrder: "open my mail" });

    expect(screen.getByText("Second one.")).toBeTruthy();
    expect(screen.getByText("“open my mail”")).toBeTruthy();
    expect(screen.queryByText("First one. Second one.")).toBeNull();
  });

  it("shows the whole short answer, centred, and turns its live region off while it speaks", () => {
    const { container, rerender } = caption({ reply: "Done." });
    expect(screen.getByText("Done.").className).toContain("text-lg");
    expect(container.querySelector('[aria-live="polite"]')?.textContent).toBe("Done.");

    rerender(<ReplyCaption {...base} reply="Done." sentence="Done." />);
    expect(container.querySelector('[aria-live="off"]')).not.toBeNull();
  });

  it("shows a long answer small, left aligned and scrollable", () => {
    const long = "word ".repeat(40).trim();
    const { container } = caption({ reply: long });

    const text = screen.getByText(long);
    expect(text.className).toContain("text-base");
    expect(text.className).toContain("text-left");
    expect(container.firstElementChild?.className).toContain("overflow-y-auto");
  });

  it("keeps a fixed height that scales between 4 and 15 rem narrow, and 7 to 14 rem wide", () => {
    const { container } = caption({ reply: "Done." });
    const className = container.firstElementChild?.className ?? "";

    expect(className).toContain("h-[clamp(4rem,22dvh,15rem)]");
    expect(className).toContain("lg:h-[clamp(7rem,22dvh,14rem)]");
  });

  it("keeps the top of a long answer reachable, and clamps the spoken order to two lines", () => {
    const { container } = caption({ reply: "word ".repeat(60), spokenOrder: "open my mail" });

    const className = container.firstElementChild?.className ?? "";
    expect(className).toContain("[justify-content:safe_center]");
    expect(className).not.toContain("justify-center");
    expect(screen.getByText("“open my mail”").className).toContain("line-clamp-2");
  });

  it("shows why the voice is off when there is no answer", () => {
    caption({ unavailable: "Voice is off: the voice models could not load. Type your order." });

    expect(screen.getByText("Voice is off: the voice models could not load. Type your order.")).toBeTruthy();
  });

  it("shows a notice in amber with role status, and an error in rose with role alert", () => {
    caption({ notice: "Jarvis did not hear any words. Try again.", error: "Server busy" });

    expect(screen.getByRole("status").textContent).toBe("Jarvis did not hear any words. Try again.");
    expect(screen.getByRole("alert").textContent).toBe("Server busy");
  });

  it("does not repeat the answer in the page", () => {
    const { container } = caption({ reply: "Only once." });

    expect(container.textContent?.split("Only once.").length).toBe(2);
  });
});

describe("ReplyCaption: Type instead (D-112)", () => {
  it("offers Type instead under a microphone notice that asks to type the order", () => {
    const onTypeInstead = vi.fn();
    caption({ notice: "No microphone found. Connect one, or type your order.", onTypeInstead });

    fireEvent.click(screen.getByRole("button", { name: "Type instead" }));

    expect(onTypeInstead).toHaveBeenCalledTimes(1);
  });

  it("offers it under a voice that is off, and not while the voice loads", () => {
    const { rerender } = caption({
      unavailable: "Voice is off: the voice models are not installed. Type your order.",
      onTypeInstead: vi.fn(),
    });
    expect(screen.getByRole("button", { name: "Type instead" })).toBeTruthy();

    rerender(<ReplyCaption {...base} unavailable="Voice loading…" onTypeInstead={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Type instead" })).toBeNull();
  });

  it("does not offer it while the order bar is already open, or without a handler", () => {
    const { rerender } = caption({ notice: "Microphone blocked. Type your order.", barOpen: true, onTypeInstead: vi.fn() });
    expect(screen.queryByRole("button", { name: "Type instead" })).toBeNull();

    rerender(<ReplyCaption {...base} notice="Microphone blocked. Type your order." />);
    expect(screen.queryByRole("button", { name: "Type instead" })).toBeNull();
  });
});
