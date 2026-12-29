import { describe, expect, it } from "vitest";
import { voiceKeyAction, type KeyContext } from "./keys";

function key(overrides: Partial<KeyContext> = {}): KeyContext {
  return { key: " ", repeat: false, target: "other", dialogOpen: false, phase: "listening", speaking: false, ...overrides };
}

describe("voiceKeyAction", () => {
  it("sends with Space or Enter while recording, from the page or the microphone button", () => {
    expect(voiceKeyAction(key({ key: " " }))).toBe("send");
    expect(voiceKeyAction(key({ key: "Enter" }))).toBe("send");
    expect(voiceKeyAction(key({ key: "Enter", target: "mic" }))).toBe("send");
  });

  it("cancels with Escape while starting or recording, from any control", () => {
    expect(voiceKeyAction(key({ key: "Escape", phase: "starting" }))).toBe("cancel");
    expect(voiceKeyAction(key({ key: "Escape", target: "button" }))).toBe("cancel");
  });

  it("silences the voice with Escape while speaking", () => {
    expect(voiceKeyAction(key({ key: "Escape", phase: "idle", speaking: true }))).toBe("stop-speaking");
  });

  it("ignores a repeated key, and any key while a dialog is open", () => {
    expect(voiceKeyAction(key({ repeat: true }))).toBeNull();
    expect(voiceKeyAction(key({ key: "Escape", dialogOpen: true }))).toBeNull();
  });

  it("ignores Space and Enter in a text field, a link or another button", () => {
    expect(voiceKeyAction(key({ target: "text" }))).toBeNull();
    expect(voiceKeyAction(key({ key: "Enter", target: "link" }))).toBeNull();
    expect(voiceKeyAction(key({ key: " ", target: "button" }))).toBeNull();
  });

  it("ignores Escape in a text field or a link", () => {
    expect(voiceKeyAction(key({ key: "Escape", target: "text" }))).toBeNull();
    expect(voiceKeyAction(key({ key: "Escape", target: "link", phase: "starting" }))).toBeNull();
  });

  it("does nothing else: Space while idle or transcribing is not an order", () => {
    expect(voiceKeyAction(key({ phase: "idle" }))).toBeNull();
    expect(voiceKeyAction(key({ phase: "transcribing" }))).toBeNull();
    expect(voiceKeyAction(key({ key: "a" }))).toBeNull();
  });
});

describe("voiceKeyAction: a listening for the phrase (plan 6B)", () => {
  const base = { key: "Escape", repeat: false, target: "other" as const, dialogOpen: false, phase: "idle" as const, speaking: false };

  it("Escape closes it", () => {
    expect(voiceKeyAction({ ...base, wakeOpen: true })).toBe("cancel");
  });

  it("Escape in a text field does not, and nothing happens without it", () => {
    expect(voiceKeyAction({ ...base, wakeOpen: true, target: "text" })).toBeNull();
    expect(voiceKeyAction({ ...base })).toBeNull();
  });
});
