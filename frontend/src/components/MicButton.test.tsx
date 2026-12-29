import type { SpeechState } from "../voice/speaker";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { UseVoice, VoicePhase } from "../voice/useVoice";
import { MicButton } from "./MicButton";

/** The speech of the voice in one phase, with nothing on screen. */
function speechOf(phase: "idle" | "preparing" | "speaking"): SpeechState {
  return { phase, pieces: [], current: -1, full: false, lagging: false, offerFull: false };
}

function voiceWith(overrides: Partial<UseVoice> = {}): UseVoice {
  return {
    phase: "idle" as VoicePhase,
    speech: { phase: "idle", pieces: [], current: -1, full: false, lagging: false, offerFull: false },
    label: null,
    showAllText: () => undefined,
    notice: null,
    seconds: 0,
    muted: false,
    available: { status: "ready", reason: null },
    getLevel: () => 0,
    start: vi.fn(async () => undefined),
    send: vi.fn(async () => undefined),
    cancel: vi.fn(),
    stopSpeaking: vi.fn(),
    toggleMuted: vi.fn(),
    wakeOn: false,
    wakeStatus: "unavailable",
    wakeIndicator: null,
    wakeOpen: false,
    toggleWake: vi.fn(),
    wakeResume: vi.fn(),
    ...overrides,
  };
}

/** The classes that paint a surface behind the icon: a border, a fill or a blur (D-115). */
function surfaceClasses(element: HTMLElement): string[] {
  return element.className.split(/\s+/).filter((token) => /^(border|bg-|backdrop-)/.test(token));
}

describe("MicButton", () => {
  it("is 'Talk to Jarvis' at rest, and a click starts the recording", () => {
    const voice = voiceWith();
    render(<MicButton voice={voice} />);

    fireEvent.click(screen.getByRole("button", { name: "Talk to Jarvis" }));

    expect(voice.start).toHaveBeenCalledTimes(1);
  });

  it("becomes 'Send order' while recording, and a click sends", () => {
    const voice = voiceWith({ phase: "listening" });
    render(<MicButton voice={voice} />);

    fireEvent.click(screen.getByRole("button", { name: "Send order" }));

    expect(voice.send).toHaveBeenCalledTimes(1);
    expect(voice.start).not.toHaveBeenCalled();
  });

  it("is disabled and busy while the microphone starts, and while transcribing", () => {
    const { rerender } = render(<MicButton voice={voiceWith({ phase: "starting" })} />);
    const starting = screen.getByRole("button", { name: "Starting the microphone" });
    expect(starting.getAttribute("aria-disabled")).toBe("true");
    expect(starting.getAttribute("aria-busy")).toBe("true");

    rerender(<MicButton voice={voiceWith({ phase: "transcribing" })} />);
    expect(screen.getByRole("button", { name: "Transcribing" }).getAttribute("aria-disabled")).toBe("true");
  });

  it("keeps the focus on the microphone while it is busy, and a click does nothing", () => {
    const voice = voiceWith({ phase: "transcribing" });
    const { rerender } = render(<MicButton voice={voice} />);
    const mic = screen.getByRole("button", { name: "Transcribing" });
    mic.focus();

    fireEvent.click(mic);
    rerender(<MicButton voice={voiceWith({ phase: "transcribing" })} />);

    expect(voice.start).not.toHaveBeenCalled();
    expect(voice.send).not.toHaveBeenCalled();
    expect(mic.hasAttribute("disabled")).toBe(false);
    expect(document.activeElement).toBe(mic);
  });

  it("is off with the reason as its title while the voice is off", () => {
    render(<MicButton voice={voiceWith({ available: { status: "unavailable", reason: "models_missing" } })} />);

    const mic = screen.getByRole("button", { name: "Talk to Jarvis" });
    expect(mic.getAttribute("aria-disabled")).toBe("true");
    expect(mic.getAttribute("title")).toBe("Voice is off: the voice models are not installed. Type your order.");
  });

  it("shows ⓧ to cancel while starting or recording, and not at rest", () => {
    const { rerender } = render(<MicButton voice={voiceWith({ phase: "starting" })} />);
    expect(screen.getByRole("button", { name: "Cancel recording" })).toBeTruthy();

    rerender(<MicButton voice={voiceWith({ phase: "listening" })} />);
    expect(screen.getByRole("button", { name: "Cancel recording" })).toBeTruthy();

    rerender(<MicButton voice={voiceWith()} />);
    expect(screen.queryByRole("button", { name: "Cancel recording" })).toBeNull();
  });

  it("calls cancel from ⓧ while recording", () => {
    const voice = voiceWith({ phase: "listening" });
    render(<MicButton voice={voice} />);

    fireEvent.click(screen.getByRole("button", { name: "Cancel recording" }));

    expect(voice.cancel).toHaveBeenCalledTimes(1);
  });

  it("while it speaks, a click cuts the voice and starts recording, and ⓧ stops speaking", () => {
    const voice = voiceWith({ speech: { ...speechOf("speaking") } });
    render(<MicButton voice={voice} />);

    fireEvent.click(screen.getByRole("button", { name: "Stop speaking" }));
    expect(voice.stopSpeaking).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Talk to Jarvis" }));
    expect(voice.start).toHaveBeenCalledTimes(1);
  });

  it("gives the focus back to the microphone when ⓧ goes away with it", () => {
    const { rerender } = render(<MicButton voice={voiceWith({ phase: "listening" })} />);
    const close = screen.getByRole("button", { name: "Cancel recording" });
    close.focus();

    rerender(<MicButton voice={voiceWith({ phase: "idle" })} />);

    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Talk to Jarvis" }));
  });

  it.each([
    ["cancelling while starting", { phase: "starting" as VoicePhase }, "Cancel recording"],
    ["cancelling while recording", { phase: "listening" as VoicePhase }, "Cancel recording"],
    ["silencing the voice while it speaks", { speech: speechOf("speaking") }, "Stop speaking"],
    ["silencing the voice while it prepares the answer", { speech: speechOf("preparing") }, "Stop speaking"],
  ])("moves the focus from ⓧ to the microphone when ⓧ is used from the keyboard: %s", (_name, overrides, close) => {
    render(<MicButton voice={voiceWith(overrides)} />);
    const mic = screen.getByRole("button", { name: /^(Talk to Jarvis|Send order|Starting the microphone)$/ });
    const closeButton = screen.getByRole("button", { name: close });
    closeButton.focus();

    fireEvent.click(closeButton);

    expect(document.activeElement).toBe(mic);
  });

  it("keeps the same microphone element while the phase changes", () => {
    const { rerender } = render(<MicButton voice={voiceWith()} />);
    const before = screen.getByRole("button", { name: "Talk to Jarvis" });

    rerender(<MicButton voice={voiceWith({ phase: "listening" })} />);

    expect(screen.getByRole("button", { name: "Send order" })).toBe(before);
  });

  it("is only the icon: no border, fill or blur, at rest, recording and busy", () => {
    const { rerender } = render(<MicButton voice={voiceWith()} />);
    const mic = (): HTMLElement => screen.getByRole("button", { name: /Talk to Jarvis|Send order|Transcribing/ });
    expect(surfaceClasses(mic())).toEqual([]);

    rerender(<MicButton voice={voiceWith({ phase: "listening" })} />);
    expect(surfaceClasses(mic())).toEqual([]);

    rerender(<MicButton voice={voiceWith({ phase: "transcribing" })} />);
    expect(surfaceClasses(mic())).toEqual([]);
  });

  it("draws the microphone icon at about 30 px, with a shadow that keeps it readable", () => {
    render(<MicButton voice={voiceWith()} />);
    const icon = screen.getByRole("button", { name: "Talk to Jarvis" }).querySelector("[data-mic-icon]");

    expect(icon?.querySelector("svg")?.getAttribute("width")).toBe("30");
    expect(icon?.className).toContain("drop-shadow");
  });

  it("pulses the icon while it is busy, and not at rest", () => {
    const { rerender } = render(<MicButton voice={voiceWith({ phase: "transcribing" })} />);
    const busyIcon = screen.getByRole("button", { name: "Transcribing" }).querySelector("[data-mic-icon]");
    expect(busyIcon?.className).toContain("animate-pulse");

    rerender(<MicButton voice={voiceWith()} />);
    const restIcon = screen.getByRole("button", { name: "Talk to Jarvis" }).querySelector("[data-mic-icon]");
    expect(restIcon?.className).not.toContain("animate-pulse");
  });

  it("has the waves only while it records", () => {
    const { container, rerender } = render(<MicButton voice={voiceWith()} />);
    expect(container.querySelector("[data-mic-wave]")).toBeNull();

    rerender(<MicButton voice={voiceWith({ phase: "listening" })} />);
    expect(container.querySelector("[data-mic-wave]")).not.toBeNull();

    rerender(<MicButton voice={voiceWith({ phase: "idle" })} />);
    expect(container.querySelector("[data-mic-wave]")).toBeNull();
  });

  it("keeps ⓧ as the icon alone, without a surface", () => {
    render(<MicButton voice={voiceWith({ phase: "listening" })} />);

    expect(surfaceClasses(screen.getByRole("button", { name: "Cancel recording" }))).toEqual([]);
  });

  it("keeps the focus ring on ⓧ and on the microphone", () => {
    render(<MicButton voice={voiceWith({ phase: "listening" })} />);

    expect(screen.getByRole("button", { name: "Send order" }).className).toContain("focus-visible:ring-2");
    expect(screen.getByRole("button", { name: "Cancel recording" }).className).toContain("focus-visible:ring-2");
  });
});
