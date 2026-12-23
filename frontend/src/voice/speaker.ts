/**
 * Speaks the answers sentence by sentence (D-107). No React here: the hook gives it the events
 * and the audio, and the tests give it fakes. At most one sentence sounds and one more is asked
 * for in advance.
 */
import { ApiError } from "../api/client";
import type { DashboardEvent } from "../events/schema";
import { AudioDecodeError } from "./errors";
import type { VoiceAudio } from "./audio";
import { createSentenceFeed, type SentenceFeed } from "./text";

export const BLOCKED_NOTICE = "The browser blocked the sound. Click the page and Jarvis will speak from the next answer.";
export const UNAVAILABLE_NOTICE = "Jarvis cannot speak right now. Answers stay as text.";

export interface SpeakerOptions {
  speak(text: string, signal: AbortSignal): Promise<ArrayBuffer>;
  audio: VoiceAudio;
  /** False while the user records or the voice is off: the answer is then not spoken. */
  accepting(): boolean;
  /** The sentence that starts to sound, then null when the queue is empty. */
  onSentence(sentence: string | null): void;
  /** A sentence for the user when the voice stops working. */
  onNotice(text: string): void;
}

export interface Speaker {
  handle(event: DashboardEvent): void;
  /** Cuts what sounds, empties the queue and drops the answer in progress. Idempotent. */
  stop(): void;
  dispose(): void;
}

/** What a sentence's audio request came back with. */
type Fetched = { kind: "wav"; wav: ArrayBuffer } | { kind: "skip" } | { kind: "fatal" };

interface Item {
  text: string;
  controller: AbortController;
  fetched: Promise<Fetched> | null;
}

/** The statuses that mean a sentence is refused, not that the voice is broken (plan phase 6). */
function isSkippable(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 400 || error.status === 500);
}

export function createSpeaker(options: SpeakerOptions): Speaker {
  const { speak, audio, accepting, onSentence, onNotice } = options;
  let queue: Item[] = [];
  let feed: SentenceFeed | null = null;
  let currentId: string | null = null;
  const discarded = new Set<string>();
  const sounding = new Set<Item>();
  let draining = false;
  let disposed = false;
  /** The sentence on the screen now; null means none. Empty is only reported once. */
  let showing: string | null = null;

  function show(sentence: string | null): void {
    if (sentence === null && showing === null) {
      return;
    }
    showing = sentence;
    onSentence(sentence);
  }

  function fetchFor(item: Item): Promise<Fetched> {
    if (item.fetched === null) {
      item.fetched = new Promise<ArrayBuffer>((resolve) => {
        resolve(speak(item.text, item.controller.signal));
      }).then(
        (wav): Fetched => ({ kind: "wav", wav }),
        (error: unknown): Fetched => {
          if (item.controller.signal.aborted) {
            return { kind: "skip" };
          }
          return isSkippable(error) ? { kind: "skip" } : { kind: "fatal" };
        },
      );
    }
    return item.fetched;
  }

  /** The sentence after the one that sounds is asked for at once: one ahead, never more. */
  function prefetchNext(): void {
    const next = queue[0];
    if (next !== undefined) {
      void fetchFor(next);
    }
  }

  function enqueue(sentences: string[]): void {
    for (const text of sentences) {
      queue.push({ text, controller: new AbortController(), fetched: null });
    }
    prefetchNext();
  }

  /** Empties the feed of the answer in progress into the queue. */
  function finishFeed(): void {
    if (feed !== null) {
      enqueue(feed.flush());
    }
    feed = null;
    currentId = null;
  }

  function fail(text: string): void {
    stop();
    onNotice(text);
  }

  function stop(): void {
    for (const item of queue) {
      item.controller.abort();
    }
    for (const item of sounding) {
      item.controller.abort();
    }
    queue = [];
    if (currentId !== null) {
      discarded.add(currentId);
    }
    feed = null;
    currentId = null;
    show(null);
  }

  async function playItem(item: Item): Promise<void> {
    const fetched = await fetchFor(item);
    if (item.controller.signal.aborted || disposed) {
      return;
    }
    if (fetched.kind === "fatal") {
      fail(UNAVAILABLE_NOTICE);
      return;
    }
    if (fetched.kind === "skip") {
      return;
    }
    sounding.add(item);
    try {
      await audio.play(fetched.wav, item.controller.signal);
    } catch (error: unknown) {
      if (error instanceof AudioDecodeError) {
        return;
      }
      if (!item.controller.signal.aborted) {
        fail(UNAVAILABLE_NOTICE);
      }
    } finally {
      sounding.delete(item);
    }
  }

  async function drain(): Promise<void> {
    if (draining) {
      return;
    }
    draining = true;
    try {
      while (queue.length > 0 && !disposed) {
        const item = queue.shift();
        if (item === undefined) {
          break;
        }
        if (item.controller.signal.aborted) {
          continue;
        }
        // Asked before each sentence: after a suspend the context may be stopped, and play would
        // never end. It is at once when the context is running.
        if (!(await audio.unlock())) {
          fail(BLOCKED_NOTICE);
          return;
        }
        if (item.controller.signal.aborted || disposed) {
          continue;
        }
        void fetchFor(item);
        prefetchNext();
        show(item.text);
        await playItem(item);
      }
      if (queue.length === 0 && !disposed) {
        show(null);
      }
    } finally {
      draining = false;
    }
  }

  return {
    handle(event: DashboardEvent): void {
      if (disposed) {
        return;
      }
      const id = event.command_id;
      if (event.type === "text") {
        if (id === null) {
          return;
        }
        if (discarded.has(id) || !accepting()) {
          discarded.add(id);
          return;
        }
        if (id !== currentId) {
          finishFeed();
          currentId = id;
          feed = createSentenceFeed();
        }
        if (feed !== null) {
          enqueue(feed.push(event.payload.delta));
        }
        void drain();
        return;
      }
      if ((event.type === "done" || event.type === "error") && id !== null && id === currentId) {
        finishFeed();
        void drain();
        return;
      }
      if (event.type === "status") {
        const state = event.payload.state;
        if (state === "idle" || ((state === "thinking" || state === "acting") && id !== currentId)) {
          finishFeed();
          void drain();
        }
      }
    },
    stop,
    dispose(): void {
      stop();
      disposed = true;
    },
  };
}
