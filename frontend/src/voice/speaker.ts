/**
 * Speaks the answers in chunks (plan phase 6, D-107, D-117). No React here: the hook gives it the
 * events and the audio, and the tests give it fakes.
 *
 * An answer is cut into chunks of whole sentences (up to 400 characters). The chunks are asked
 * for one at a time, as soon as they exist. The voice starts when `mayStart` says the answer is
 * ready to be spoken without gaps, and then the chunks are scheduled one after the other on the
 * sound clock. The text of an answer is held back until its voice starts, and is shown at once
 * when there is no voice, when the voice fails, when the user stops it, or after HOLD_MS.
 */
import { ApiError } from "../api/client";
import type { DashboardEvent } from "../events/schema";
import { AudioDecodeError } from "./errors";
import type { Clip, VoiceAudio } from "./audio";
import { mayStart, type StartInput } from "./start";
import { createChunkFeed, type ChunkFeed } from "./text";

export const BLOCKED_NOTICE = "The browser blocked the sound. Click the page and Jarvis will speak from the next answer.";
export const UNAVAILABLE_NOTICE = "Jarvis cannot speak right now. Answers stay as text.";
/** After the answer has ended, its text is shown even if the voice still waits (D-117). */
export const HOLD_MS = 45_000;
/** A clip scheduled now starts this many seconds later, so the schedule is never in the past. */
export const LEAD_SECONDS = 0.05;

/** The phases of the voice: nothing, the answer being made ready, or the voice sounding. */
export type SpeechPhase = "idle" | "preparing" | "speaking";

export interface SpeechState {
  phase: SpeechPhase;
  /** False while the text of the latest answer is held back (the voice is preparing it). */
  textShown: boolean;
  /** The share of the latest spoken answer's characters that have sounded, 0 to 1. */
  progress: number;
}

export interface SpeakerOptions {
  speak(text: string, signal: AbortSignal): Promise<ArrayBuffer>;
  audio: Pick<VoiceAudio, "unlock" | "decode" | "now" | "schedule">;
  /** False while the user records or the voice is off: the answer is then not spoken. */
  accepting(): boolean;
  /** Called when the phase, the text state or the progress changes (never per frame). */
  onState(state: SpeechState): void;
  /** A sentence for the user when the voice stops working. */
  onNotice(text: string): void;
  /** Milliseconds, for the speed of the generation. Tests inject a clock. */
  clock?: () => number;
}

export interface Speaker {
  handle(event: DashboardEvent): void;
  /** Cuts what sounds, drops the answers in progress and shows their text. Idempotent. */
  stop(): void;
  dispose(): void;
}

type ChunkStatus = "waiting" | "fetching" | "ready" | "refused";

interface Chunk {
  answer: Answer;
  text: string;
  chars: number;
  controller: AbortController;
  status: ChunkStatus;
  clip: Clip | null;
}

interface Answer {
  id: string;
  feed: ChunkFeed;
  chunks: Chunk[];
  finished: boolean;
  started: boolean;
  /** The index of the next chunk to schedule. */
  next: number;
  /** A clip of this answer is scheduled (its text is shown when the clip starts). */
  sounded: boolean;
  revealed: boolean;
  holdTimer: number | null;
  spokenChars: number;
  measuredSeconds: number;
  measuredChars: number;
}

/** The statuses that mean a chunk is refused, not that the voice is broken (plan phase 6). */
function isSkippable(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 400 || error.status === 500);
}

function newAnswer(id: string): Answer {
  return {
    id,
    feed: createChunkFeed(),
    chunks: [],
    finished: false,
    started: false,
    next: 0,
    sounded: false,
    revealed: false,
    holdTimer: null,
    spokenChars: 0,
    measuredSeconds: 0,
    measuredChars: 0,
  };
}

export function createSpeaker(options: SpeakerOptions): Speaker {
  const { speak, audio, accepting, onState, onNotice } = options;
  const clock = options.clock ?? (() => performance.now());

  /** The answers not yet fully scheduled, in order. The first one is the one that speaks next. */
  let answers: Answer[] = [];
  /** The answer that still receives text, or null. */
  let open: Answer | null = null;
  /** The latest answer that has text on the screen; null when the text needs no voice wait. */
  let latest: Answer | null = null;
  let fetchQueue: Chunk[] = [];
  let fetching = false;
  /** The chunks whose sound is scheduled and has not ended. */
  const scheduled = new Set<Chunk>();
  /** The sound clock time at which the last scheduled clip ends. */
  let playhead = 0;
  /** The answer whose progress is shown. */
  let progressAnswer: Answer | null = null;
  const discarded = new Set<string>();
  const timers = new Set<number>();
  let generation = 0;
  let pumping = false;
  let pumpAgain = false;
  let disposed = false;
  let last: SpeechState | null = null;

  function emit(): void {
    const phase: SpeechPhase = scheduled.size > 0 ? "speaking" : answers.length > 0 ? "preparing" : "idle";
    const textShown = latest === null || latest.revealed;
    const progress = progressFor(progressAnswer);
    if (last !== null && last.phase === phase && last.textShown === textShown && last.progress === progress) {
      return;
    }
    last = { phase, textShown, progress };
    onState(last);
  }

  function progressFor(answer: Answer | null): number {
    if (answer === null) {
      return 0;
    }
    const total = answer.chunks.reduce((sum, chunk) => sum + chunk.chars, 0);
    return total === 0 ? 0 : Math.min(1, answer.spokenChars / total);
  }

  /** Runs `fn` after `ms`, and keeps the handle so that stop can cancel it. */
  function later(fn: () => void, ms: number): number {
    const handle = window.setTimeout(() => {
      timers.delete(handle);
      fn();
    }, Math.max(0, ms));
    timers.add(handle);
    return handle;
  }

  function cancelTimer(handle: number | null): void {
    if (handle !== null) {
      window.clearTimeout(handle);
      timers.delete(handle);
    }
  }

  function reveal(answer: Answer): void {
    if (answer.revealed) {
      return;
    }
    answer.revealed = true;
    cancelTimer(answer.holdTimer);
    answer.holdTimer = null;
    emit();
  }

  function enqueue(answer: Answer, texts: string[]): void {
    for (const text of texts) {
      const chunk: Chunk = {
        answer,
        text,
        chars: text.length,
        controller: new AbortController(),
        status: "waiting",
        clip: null,
      };
      answer.chunks.push(chunk);
      fetchQueue.push(chunk);
    }
  }

  function measure(answer: Answer, chunk: Chunk, seconds: number): void {
    answer.measuredSeconds += seconds;
    answer.measuredChars += chunk.chars;
  }

  /** The facts `mayStart` needs, from the chunks as they are now. */
  function startInput(answer: Answer): StartInput {
    let totalChars = 0;
    let pendingChars = 0;
    let readySeconds = 0;
    let generatedAll = true;
    for (const chunk of answer.chunks) {
      totalChars += chunk.chars;
      if (chunk.status === "waiting" || chunk.status === "fetching") {
        pendingChars += chunk.chars;
        generatedAll = false;
      } else if (chunk.status === "ready" && chunk.clip !== null) {
        readySeconds += chunk.clip.seconds;
      }
    }
    return {
      finished: answer.finished,
      totalChars,
      generatedAll,
      pendingChars,
      secondsPerChar: answer.measuredChars > 0 ? answer.measuredSeconds / answer.measuredChars : null,
      readySeconds,
    };
  }

  function fail(text: string): void {
    stop();
    onNotice(text);
  }

  /** Asks for the chunks one at a time: the engine takes one request at once (its lock). */
  async function runFetches(): Promise<void> {
    if (fetching) {
      return;
    }
    fetching = true;
    try {
      for (;;) {
        const chunk = fetchQueue.shift();
        if (chunk === undefined || disposed) {
          return;
        }
        if (chunk.controller.signal.aborted) {
          continue;
        }
        chunk.status = "fetching";
        const startedAt = clock();
        let clip: Clip | null = null;
        let fatal = false;
        try {
          const wav = await speak(chunk.text, chunk.controller.signal);
          clip = await options.audio.decode(wav);
        } catch (error: unknown) {
          if (chunk.controller.signal.aborted) {
            continue;
          }
          if (isSkippable(error) || error instanceof AudioDecodeError) {
            chunk.status = "refused";
          } else {
            fatal = true;
          }
        }
        if (chunk.controller.signal.aborted) {
          continue;
        }
        if (fatal) {
          fail(UNAVAILABLE_NOTICE);
          return;
        }
        if (clip !== null) {
          chunk.clip = clip;
          chunk.status = "ready";
          measure(chunk.answer, chunk, (clock() - startedAt) / 1000);
        }
        void pump();
      }
    } finally {
      fetching = false;
    }
  }

  function kickFetches(): void {
    void runFetches();
  }

  /** Schedules the ready chunks of the first answer, in order, from the playhead. */
  function scheduleReady(answer: Answer): void {
    while (answer.next < answer.chunks.length) {
      const chunk = answer.chunks[answer.next];
      if (chunk === undefined) {
        return;
      }
      if (chunk.status === "refused") {
        answer.spokenChars += chunk.chars;
        answer.next += 1;
        continue;
      }
      if (chunk.status !== "ready" || chunk.clip === null) {
        return;
      }
      const when = Math.max(playhead, audio.now() + LEAD_SECONDS);
      playhead = when + chunk.clip.seconds;
      answer.next += 1;
      scheduleChunk(answer, chunk, chunk.clip, when);
    }
  }

  function scheduleChunk(answer: Answer, chunk: Chunk, clip: Clip, when: number): void {
    scheduled.add(chunk);
    progressAnswer = answer;
    if (!answer.sounded) {
      answer.sounded = true;
      later(() => reveal(answer), (when - audio.now()) * 1000);
    }
    audio.schedule(clip, when, chunk.controller.signal).then(
      () => {
        if (chunk.controller.signal.aborted) {
          return;
        }
        scheduled.delete(chunk);
        answer.spokenChars += chunk.chars;
        emit();
      },
      () => {
        if (!chunk.controller.signal.aborted) {
          fail(UNAVAILABLE_NOTICE);
        }
      },
    );
    emit();
  }

  /** The first answer is done with: its text is shown when it was never spoken. */
  function retire(answer: Answer): void {
    answers = answers.filter((item) => item !== answer);
    if (!answer.sounded) {
      reveal(answer);
    }
  }

  /**
   * Moves the first answer on: it starts when `mayStart` says so (after the audio unlocks), its
   * ready chunks are scheduled, and it leaves the line when all of them are.
   */
  async function advance(): Promise<void> {
    for (;;) {
      const head = answers[0];
      if (head === undefined) {
        return;
      }
      if (head.chunks.length === 0) {
        if (!head.finished) {
          return;
        }
        retire(head);
        emit();
        continue;
      }
      if (!head.started) {
        if (!mayStart(startInput(head))) {
          return;
        }
        const current = generation;
        if (!(await options.audio.unlock())) {
          if (current === generation) {
            fail(BLOCKED_NOTICE);
          }
          return;
        }
        if (current !== generation) {
          return;
        }
        head.started = true;
      }
      scheduleReady(head);
      if (head.finished && head.next >= head.chunks.length) {
        retire(head);
        emit();
        continue;
      }
      return;
    }
  }

  async function pump(): Promise<void> {
    if (disposed) {
      return;
    }
    if (pumping) {
      pumpAgain = true;
      return;
    }
    pumping = true;
    try {
      do {
        pumpAgain = false;
        await advance();
      } while (pumpAgain && !disposed);
    } finally {
      pumping = false;
    }
  }

  /** Ends the answer that receives text: its last sentence is asked for, and the hold starts. */
  function finishOpen(): void {
    const answer = open;
    if (answer === null) {
      return;
    }
    open = null;
    enqueue(answer, answer.feed.flush());
    answer.finished = true;
    if (!answer.started && !answer.revealed) {
      answer.holdTimer = later(() => {
        answer.holdTimer = null;
        reveal(answer);
      }, HOLD_MS);
    }
    kickFetches();
    void pump();
    emit();
  }

  function stop(): void {
    generation += 1;
    for (const answer of answers) {
      discarded.add(answer.id);
      answer.chunks.forEach((chunk) => chunk.controller.abort());
    }
    // The answer that was cut is dropped for good: its later text must not start it again, even
    // when all its clips were already scheduled and it has left the line.
    if (open !== null) {
      discarded.add(open.id);
    }
    if (latest !== null) {
      discarded.add(latest.id);
    }
    for (const chunk of fetchQueue) {
      chunk.controller.abort();
    }
    for (const chunk of scheduled) {
      discarded.add(chunk.answer.id);
      chunk.controller.abort();
    }
    for (const handle of timers) {
      window.clearTimeout(handle);
    }
    timers.clear();
    fetchQueue = [];
    scheduled.clear();
    answers = [];
    open = null;
    latest = null;
    progressAnswer = null;
    playhead = 0;
    emit();
  }

  return {
    handle(event: DashboardEvent): void {
      if (disposed) {
        return;
      }
      const id = event.command_id;
      if (event.type === "text") {
        if (id === null || discarded.has(id)) {
          return;
        }
        if (open === null || open.id !== id) {
          finishOpen();
          if (!accepting()) {
            discarded.add(id);
            latest = null;
            emit();
            return;
          }
          open = newAnswer(id);
          answers.push(open);
          latest = open;
        }
        enqueue(open, open.feed.push(event.payload.delta));
        kickFetches();
        emit();
        return;
      }
      if ((event.type === "done" || event.type === "error") && id !== null && open !== null && id === open.id) {
        finishOpen();
        return;
      }
      if (event.type === "status") {
        const state = event.payload.state;
        if (state === "idle" || ((state === "thinking" || state === "acting") && id !== open?.id)) {
          finishOpen();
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
