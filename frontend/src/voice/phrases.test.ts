import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { AudioDecodeError } from "./errors";
import {
  GENERIC_WAIT_MS,
  PHRASES,
  TOPIC_WAIT_MS,
  createPhraseCache,
  phraseDue,
  topicOfStep,
  topicOfTool,
  type PhraseInput,
} from "./phrases";

const base: PhraseInput = { sentAt: 10_000, topic: null, topicAt: null, hasText: false, said: false };

describe("topicOfTool", () => {
  it.each([
    ["Google_Calendar__list_events", "calendar"],
    ["mcp__jarvis__news_read", "news"],
    ["WebSearch", "news"],
    ["mcp__jarvis__todos_read", "todos"],
    ["mcp__jarvis__project_list", "todos"],
    ["Notion__search", "todos"],
    ["Gmail__search_messages", "mail"],
    ["mcp__jarvis__mail_triage", "mail"],
    // The names the real connectors have.
    ["mcp__claude_ai_Google_Calendar__list_events", "calendar"],
    ["mcp__claude_ai_Notion__notion-query-data-sources", "todos"],
    ["mcp__claude_ai_Gmail__search_threads", "mail"],
    ["Bash", null],
  ])("maps %s to %s", (name, topic) => {
    expect(topicOfTool(name)).toBe(topic);
  });
});

describe("topicOfStep", () => {
  it("maps the four topics and has none for writing or an unknown step", () => {
    expect(topicOfStep("calendar")).toBe("calendar");
    expect(topicOfStep("news")).toBe("news");
    expect(topicOfStep("writing")).toBeNull();
    expect(topicOfStep("something_new")).toBeNull();
    expect(topicOfStep(null)).toBeNull();
  });
});

describe("phraseDue", () => {
  it("says the topic's phrase once the topic is known, but not before 1.2 s after the send", () => {
    expect(phraseDue({ ...base, topic: "calendar", topicAt: base.sentAt + 300 })).toEqual({
      at: base.sentAt + TOPIC_WAIT_MS,
      key: "calendar",
    });
    expect(phraseDue({ ...base, topic: "mail", topicAt: base.sentAt + 2_000 })).toEqual({
      at: base.sentAt + 2_000,
      key: "mail",
    });
  });

  it("says the generic phrase at 4 s when there is no topic and no text", () => {
    expect(phraseDue(base)).toEqual({ at: base.sentAt + GENERIC_WAIT_MS, key: "generic" });
  });

  it("says nothing when the order has text, or already had its phrase", () => {
    expect(phraseDue({ ...base, hasText: true })).toBeNull();
    expect(phraseDue({ ...base, said: true, topic: "news", topicAt: base.sentAt })).toBeNull();
  });
});

describe("createPhraseCache", () => {
  function cache(options: { busy?: () => boolean; speak?: (text: string) => Promise<ArrayBuffer> } = {}) {
    const asked: string[] = [];
    const speak = vi.fn((text: string) => {
      asked.push(text);
      return options.speak ? options.speak(text) : Promise.resolve(new ArrayBuffer(1));
    });
    const decode = vi.fn(async () => ({ seconds: 1 }));
    const phrases = createPhraseCache({ speak, decode, busy: options.busy ?? (() => false), pollMs: 50 });
    return { phrases, asked, speak };
  }

  it("asks for each phrase once, one at a time, and keeps it decoded", async () => {
    const { phrases, asked } = cache();
    phrases.load();
    await vi.waitFor(() => expect(phrases.clip("summary")).not.toBeNull());
    expect(asked).toEqual(Object.values(PHRASES));
    expect(phrases.clip("calendar")).toEqual({ seconds: 1 });
    phrases.dispose();
  });

  it("waits while the voice is busy with an answer", async () => {
    let busy = true;
    const { phrases, asked } = cache({ busy: () => busy });
    phrases.load();
    await new Promise((resolve) => setTimeout(resolve, 120));
    expect(asked).toEqual([]);
    busy = false;
    await vi.waitFor(() => expect(phrases.clip("summary")).not.toBeNull());
    phrases.dispose();
  });

  it("skips a phrase the voice refuses, and stops at a voice that is not ready", async () => {
    const { phrases, asked } = cache({
      speak: async (text) => {
        if (text === PHRASES.calendar) {
          throw new ApiError(400, "refused");
        }
        if (text === PHRASES.mail) {
          throw new ApiError(503, "not ready");
        }
        return new ArrayBuffer(1);
      },
    });
    phrases.load();
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(asked).toEqual([PHRASES.calendar, PHRASES.mail]);
    expect(phrases.clip("calendar")).toBeNull();
    expect(phrases.clip("mail")).toBeNull();
    phrases.dispose();
  });

  it("skips a phrase that cannot be decoded", async () => {
    const speak = vi.fn(async () => new ArrayBuffer(0));
    const decode = vi.fn(async () => {
      throw new AudioDecodeError();
    });
    const phrases = createPhraseCache({ speak, decode, busy: () => false, pollMs: 50 });
    phrases.load();
    await vi.waitFor(() => expect(speak).toHaveBeenCalledTimes(6));
    expect(phrases.clip("generic")).toBeNull();
    phrases.dispose();
  });

  it("cuts its requests when disposed", async () => {
    const { phrases, speak } = cache({ speak: () => new Promise<ArrayBuffer>(() => undefined) });
    phrases.load();
    await new Promise((resolve) => setTimeout(resolve, 10));
    phrases.dispose();
    expect(speak).toHaveBeenCalledTimes(1);
  });
});
