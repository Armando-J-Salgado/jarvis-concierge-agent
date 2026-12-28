import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { SpeechState } from "../voice/speaker";
import { ReplyCaption, type ReplyCaptionProps } from "./ReplyCaption";

/** The voice is off or the answer is silent: the whole text shows (full), nothing is spoken. */
const idle: SpeechState = { phase: "idle", pieces: [], current: -1, full: true, lagging: false, offerFull: false };

/** The voice has spoken: its pieces stay on screen, none sounds now. */
const spokenIdle = (pieces: { text: string; paragraphEnd: boolean }[]): SpeechState => ({
  phase: "idle",
  pieces,
  current: -1,
  full: false,
  lagging: false,
  offerFull: false,
});

const base: ReplyCaptionProps = {
  phase: "idle",
  seconds: 0,
  speech: idle,
  notice: null,
  unavailable: null,
  reply: "",
  spokenOrder: null,
  error: null,
};

function caption(overrides: Partial<ReplyCaptionProps>) {
  return render(<ReplyCaption {...base} {...overrides} />);
}

/** The element that fades: the wrapper of the answer, found from its text or its notice. */
function fadingWrapper(container: HTMLElement): HTMLElement {
  const wrapper = container.firstElementChild?.firstElementChild;
  if (!(wrapper instanceof HTMLElement)) {
    throw new Error("no fading wrapper");
  }
  return wrapper;
}

async function passSeconds(seconds: number): Promise<void> {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(seconds * 1000);
  });
}

describe("ReplyCaption: what it shows", () => {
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

  it("holds the text while the voice prepares it: only the spoken order shows, the label says the rest", () => {
    const { container } = caption({
      speech: { phase: "preparing", pieces: [], current: -1, full: false, lagging: false, offerFull: false },
      reply: "The whole answer, not yet.",
      spokenOrder: "open my mail",
    });

    expect(screen.getByText("“open my mail”")).toBeTruthy();
    expect(screen.queryByText("Preparing the answer…")).toBeNull();
    expect(screen.queryByText("The whole answer, not yet.")).toBeNull();
    expect(container.textContent).not.toContain("The whole answer");
  });

  it("shows the whole answer while it speaks, and turns its live region off", () => {
    const { container } = caption({
      speech: { phase: "speaking", pieces: [], current: -1, full: true, lagging: false, offerFull: false },
      reply: "Done.",
    });

    expect(screen.getByText("Done.").className).toContain("text-lg");
    expect(container.querySelector('[aria-live="off"]')).not.toBeNull();
  });

  it("shows a short answer centred, and a long one small, left aligned and scrollable", () => {
    const { rerender, container } = caption({ reply: "Done." });
    expect(screen.getByText("Done.").className).toContain("text-lg");
    expect(container.firstElementChild?.className).toContain("overflow-y-auto");

    const long = "word ".repeat(40).trim();
    rerender(<ReplyCaption {...base} reply={long} />);
    expect(screen.getByText(long).className).toContain("text-left");
  });

  it("keeps a fixed height that scales between 4 and 15 rem narrow, and 7 to 14 rem wide", () => {
    const { container } = caption({ reply: "Done." });
    const className = container.firstElementChild?.className ?? "";

    expect(className).toContain("h-[clamp(4rem,22dvh,15rem)]");
    expect(className).toContain("lg:h-[clamp(7rem,22dvh,14rem)]");
  });

  it("keeps 18 px of padding on each side, so the text stays 32 px from the side panels with the grid gap", () => {
    const { container } = caption({ reply: "Done." });
    const className = container.firstElementChild?.className ?? "";

    expect(className).toContain("px-[18px]");
    expect(className).toContain("max-w-xl");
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

describe("ReplyCaption: the answer fades (D-119)", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("fades a silent answer after clamp(20 s, 60 ms × characters, 90 s): 100 characters take 20 s", async () => {
    const { container } = caption({ reply: "x".repeat(100) });

    await passSeconds(19.5);
    expect(fadingWrapper(container).className).not.toContain("invisible");

    await passSeconds(1);
    expect(fadingWrapper(container).className).toContain("invisible");
    expect(fadingWrapper(container).className).toContain("opacity-0");
  });

  it("fades a long silent answer later: 1000 characters take 60 s", async () => {
    const { container } = caption({ reply: "x".repeat(1000) });

    await passSeconds(59);
    expect(fadingWrapper(container).className).not.toContain("invisible");

    await passSeconds(1);
    expect(fadingWrapper(container).className).toContain("invisible");
  });

  it("fades a spoken answer 20 s after the voice ends, not while it speaks", async () => {
    const { container, rerender } = caption({
      speech: {
        phase: "speaking",
        pieces: [{ text: "Spoken answer.", paragraphEnd: true }],
        current: 0,
        full: false,
        lagging: false,
        offerFull: false,
      },
      reply: "Spoken answer.",
    });
    await passSeconds(60);
    expect(fadingWrapper(container).className).not.toContain("invisible");

    rerender(<ReplyCaption {...base} speech={spokenIdle([{ text: "Spoken answer.", paragraphEnd: true }])} reply="Spoken answer." />);
    await passSeconds(19.5);
    expect(fadingWrapper(container).className).not.toContain("invisible");

    await passSeconds(0.5);
    expect(fadingWrapper(container).className).toContain("invisible");
  });

  it("does not run the time while the pointer is on the caption", async () => {
    const { container } = caption({ reply: "Hover me.".repeat(10) });
    const caption0 = container.firstElementChild;
    if (!(caption0 instanceof HTMLElement)) {
      throw new Error("no caption");
    }

    fireEvent.mouseEnter(caption0);
    await passSeconds(60);
    expect(fadingWrapper(container).className).not.toContain("invisible");

    fireEvent.mouseLeave(caption0);
    await passSeconds(19.5);
    expect(fadingWrapper(container).className).not.toContain("invisible");

    await passSeconds(0.5);
    expect(fadingWrapper(container).className).toContain("invisible");
  });

  it("does not run the time while the focus is on the caption", async () => {
    const { container } = caption({ reply: "Focused.".repeat(10) });
    const button = screen.queryByRole("button");
    expect(button).toBeNull();
    const caption0 = container.firstElementChild;
    if (!(caption0 instanceof HTMLElement)) {
      throw new Error("no caption");
    }
    caption0.setAttribute("tabindex", "-1");

    fireEvent.focus(caption0);
    await passSeconds(60);
    expect(fadingWrapper(container).className).not.toContain("invisible");
  });

  it("does not run the time while the user records", async () => {
    const { container, rerender } = caption({ reply: "Recording test.".repeat(10) });
    rerender(<ReplyCaption {...base} phase="listening" seconds={1} reply={"Recording test.".repeat(10)} />);
    await passSeconds(60);
    expect(screen.getByText("Listening… 0:01 / 0:30")).toBeTruthy();

    rerender(<ReplyCaption {...base} reply={"Recording test.".repeat(10)} />);
    await passSeconds(19);
    expect(fadingWrapper(container).className).not.toContain("invisible");
  });

  it("never fades an error, nor the notice that the voice is off", async () => {
    const { container } = caption({ error: "Server busy", reply: "" });
    await passSeconds(120);
    expect(screen.getByRole("alert").textContent).toBe("Server busy");
    expect(container.querySelector(".invisible")).toBeNull();

    const other = caption({ unavailable: "Voice is off: the voice models are not installed. Type your order." });
    await passSeconds(120);
    expect(other.container.querySelector(".invisible")).toBeNull();
    expect(screen.getByText("Voice is off: the voice models are not installed. Type your order.")).toBeTruthy();
  });

  it("fades a passing notice with the answer", async () => {
    const { container } = caption({ notice: "Jarvis cannot speak right now. Answers stay as text.", reply: "Answer." });
    await passSeconds(20);

    expect(fadingWrapper(container).className).toContain("invisible");
  });
});

describe("ReplyCaption: the lyrics follow the voice (D-120)", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  function speakingWith(pieces: { text: string; paragraphEnd: boolean }[], current: number): SpeechState {
    return { phase: "speaking", pieces, current, full: false, lagging: false, offerFull: false };
  }

  it("shows the pieces that started: the one that sounds is bright, the earlier ones grey", () => {
    const pieces = [
      { text: "First line.", paragraphEnd: false },
      { text: "Second line.", paragraphEnd: true },
      { text: "Third line.", paragraphEnd: false },
    ];
    const { rerender } = caption({ reply: "First line. Second line. Third line.", speech: speakingWith(pieces.slice(0, 2), 1) });
    expect(screen.getByText("Second line.").className).toContain("text-slate-100");
    expect(screen.getByText("First line.").className).toContain("text-slate-400");
    rerender(<ReplyCaption {...base} reply="First line. Second line. Third line." speech={speakingWith(pieces, 2)} />);
    expect(screen.getByText("Third line.").className).toContain("text-slate-100");
    expect(screen.getByText("Second line.").className).toContain("text-slate-400");
  });

  it("does not show a piece before it has started", () => {
    const { container } = caption({ reply: "First line. Second line.", speech: speakingWith([{ text: "First line.", paragraphEnd: false }], 0) });
    expect(container.textContent).not.toContain("Second line.");
  });

  it("marks a late piece with a discreet sign that Jarvis is still preparing", () => {
    const { container } = caption({
      reply: "First line.",
      speech: { ...speakingWith([{ text: "First line.", paragraphEnd: false }], 0), lagging: true },
    });
    expect(container.textContent).toContain("Still preparing");
  });

  it("offers Show the text while the voice prepares, and shows the whole answer when asked", () => {
    const onShowText = vi.fn();
    caption({
      reply: "Whole answer.",
      speech: { phase: "preparing", pieces: [], current: -1, full: false, lagging: false, offerFull: true },
      onShowText,
    });
    fireEvent.click(screen.getByRole("button", { name: "Show the text" }));
    expect(onShowText).toHaveBeenCalledTimes(1);
  });

  it("keeps the sounding piece in view by scrolling the caption", () => {
    const scrollTo = vi.fn();
    HTMLElement.prototype.scrollTo = scrollTo;
    caption({ reply: "First line. Second line.", speech: speakingWith([{ text: "First line.", paragraphEnd: false }, { text: "Second line.", paragraphEnd: false }], 1) });
    expect(scrollTo).toHaveBeenCalled();
    Reflect.deleteProperty(HTMLElement.prototype, "scrollTo");
  });

  it("leaves the scroll to the user once the user has scrolled", () => {
    const scrollTo = vi.fn();
    HTMLElement.prototype.scrollTo = scrollTo;
    const { container, rerender } = caption({ reply: "First line. Second line.", speech: speakingWith([{ text: "First line.", paragraphEnd: false }], 0) });
    scrollTo.mockClear();
    const root = container.firstElementChild;
    if (!(root instanceof HTMLElement)) {
      throw new Error("no caption");
    }
    fireEvent.wheel(root);
    rerender(<ReplyCaption {...base} reply="First line. Second line." speech={speakingWith([{ text: "First line.", paragraphEnd: false }, { text: "Second line.", paragraphEnd: false }], 1)} />);
    expect(scrollTo).not.toHaveBeenCalled();
    Reflect.deleteProperty(HTMLElement.prototype, "scrollTo");
  });
});
