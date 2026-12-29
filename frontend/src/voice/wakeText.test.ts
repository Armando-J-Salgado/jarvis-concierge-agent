import { describe, expect, it } from "vitest";
import { stripWakePhrase } from "./wakeText";

describe("stripWakePhrase", () => {
  it.each([
    ["Hey Jarvis, what's on my calendar?", "what's on my calendar?"],
    ["Hey, Jarvis what time is it", "what time is it"],
    ["Hi Jarvis. Read my mail", "Read my mail"],
    ["Jarvis read my mail", "read my mail"],
    ["HEY JARVIS list the news", "list the news"],
  ])("removes the opening phrase from %j", (said, order) => {
    expect(stripWakePhrase(said)).toBe(order);
  });

  it("removes only the opening phrase, not the word elsewhere", () => {
    expect(stripWakePhrase("Hey Jarvis, Jarvis you there?")).toBe("Jarvis you there?");
    expect(stripWakePhrase("tell me about Jarvis")).toBe("tell me about Jarvis");
  });

  it("does not take a word that only starts with Jarvis", () => {
    expect(stripWakePhrase("Jarvisito is a dog")).toBe("Jarvisito is a dog");
  });

  it("gives an empty text when only the phrase was said", () => {
    expect(stripWakePhrase("Hey Jarvis.")).toBe("");
    expect(stripWakePhrase("  ")).toBe("");
  });
});
