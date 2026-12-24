/**
 * The short phrases Jarvis says while it works (plan phase 6, D-121): "Let me check your calendar."
 * They are fixed, made once and kept decoded. Pure rules first (which phrase, and when); then the
 * cache that asks the voice for them one at a time, only when the voice is not busy with an answer.
 */
import { ApiError } from "../api/client";
import type { Clip } from "./audio";
import { AudioDecodeError } from "./errors";

/** The topics a tool call can belong to, and so a phrase. */
export type Topic = "calendar" | "mail" | "todos" | "news";
export type PhraseKey = Topic | "generic" | "summary";

export const PHRASES: Readonly<Record<PhraseKey, string>> = {
  calendar: "Let me check your calendar.",
  mail: "Let me look at your mail.",
  todos: "Let me look at your to-dos.",
  news: "Let me look at the news.",
  generic: "One moment.",
  summary: "Let me prepare your summary.",
};

/** The phrase of a topic is said once the order has waited this long, if it has no text yet. */
export const TOPIC_WAIT_MS = 1_200;
/** Without a topic, the generic phrase is said at this time, if there is no text yet. */
export const GENERIC_WAIT_MS = 4_000;

/**
 * The topic of a tool, by its full name. The connectors come with the name of their server first
 * ("mcp__claude_ai_Google_Calendar__list_events"), which can change, so only the end is matched.
 */
export function topicOfTool(name: string): Topic | null {
  if (name.includes("Google_Calendar__")) {
    return "calendar";
  }
  if (name.startsWith("mcp__jarvis__news_") || name === "WebSearch") {
    return "news";
  }
  if (name.startsWith("mcp__jarvis__todo") || name.startsWith("mcp__jarvis__project") || name.includes("Notion__")) {
    return "todos";
  }
  if (name.includes("Gmail__") || name.startsWith("mcp__jarvis__mail_")) {
    return "mail";
  }
  return null;
}

/** The topic of a status step (D-121). "writing" and unknown steps have none. */
export function topicOfStep(step: string | null | undefined): Topic | null {
  return step === "calendar" || step === "mail" || step === "todos" || step === "news" ? step : null;
}

export interface PhraseDue {
  /** When the phrase is due, in the same clock as `sentAt`. */
  at: number;
  key: PhraseKey;
}

export interface PhraseInput {
  /** When the order was sent (ms). */
  sentAt: number;
  /** The first topic seen for the order, and when (ms). */
  topic: Topic | null;
  topicAt: number | null;
  /** The order already has text: no phrase is said. */
  hasText: boolean;
  /** A phrase was already said or decided for this order: only one per order. */
  said: boolean;
}

/**
 * Which phrase the order gets, and when. The topic's phrase comes at once when the topic is known
 * (but not before 1.2 s after the send); without a topic, the generic one at 4 s. Null when no
 * phrase is due: the order has text, or it already had its phrase.
 */
export function phraseDue(input: PhraseInput): PhraseDue | null {
  if (input.said || input.hasText) {
    return null;
  }
  if (input.topic !== null && input.topicAt !== null) {
    return { at: Math.max(input.topicAt, input.sentAt + TOPIC_WAIT_MS), key: input.topic };
  }
  return { at: input.sentAt + GENERIC_WAIT_MS, key: "generic" };
}

/** The phrases the cache keeps, in the order they are asked for. */
export const PHRASE_KEYS: readonly PhraseKey[] = ["calendar", "mail", "todos", "news", "generic", "summary"];

export interface PhraseCacheOptions {
  speak(text: string, signal: AbortSignal): Promise<ArrayBuffer>;
  decode(wav: ArrayBuffer): Promise<Clip>;
  /** True while the voice works on an answer: the phrases wait for it. */
  busy(): boolean;
  /** Milliseconds between the checks of `busy`. */
  pollMs?: number;
}

export interface PhraseCache {
  /** Asks for the phrases that are not in the cache, one at a time. Stops at the first refusal of the voice. */
  load(): void;
  clip(key: PhraseKey): Clip | null;
  dispose(): void;
}

export function createPhraseCache(options: PhraseCacheOptions): PhraseCache {
  const clips = new Map<PhraseKey, Clip>();
  const controller = new AbortController();
  let loading = false;
  let disposed = false;
  const pollMs = options.pollMs ?? 300;

  async function run(): Promise<void> {
    for (const key of PHRASE_KEYS) {
      while (options.busy() && !disposed) {
        await new Promise<void>((resolve) => window.setTimeout(resolve, pollMs));
      }
      if (disposed || clips.has(key)) {
        continue;
      }
      try {
        const wav = await options.speak(PHRASES[key], controller.signal);
        clips.set(key, await options.decode(wav));
      } catch (error: unknown) {
        if (disposed) {
          return;
        }
        // The voice is not ready: the phrases are asked again at the next load. A phrase the voice
        // refuses or cannot decode is skipped.
        if (error instanceof ApiError && (error.status === 400 || error.status === 500)) {
          continue;
        }
        if (error instanceof AudioDecodeError) {
          continue;
        }
        return;
      }
    }
  }

  return {
    load(): void {
      if (loading || disposed) {
        return;
      }
      loading = true;
      void run().finally(() => {
        loading = false;
      });
    },
    clip(key: PhraseKey): Clip | null {
      return clips.get(key) ?? null;
    },
    dispose(): void {
      disposed = true;
      controller.abort();
    },
  };
}
