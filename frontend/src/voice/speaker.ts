/**
 * Speaks the answers piece by piece (plan phase 6, D-107, D-120). No React here: the hook gives it
 * the events and the audio, and the tests give it fakes.
 *
 * An answer is cut into pieces (one sentence each, see text.ts). The pieces are asked for one at a
 * time, in order. The voice starts when `mayStart` allows it, then each piece is scheduled on the
 * sound clock after the last one, with a short pause between pieces and a longer one between
 * paragraphs. A piece's text appears when its audio starts, and stays on screen. The whole text
 * shows at once only when there is no voice (silence, unavailable, failure), when the user stops
 * it, or when the user asks for it; never by time.
 */
import { ApiError } from "../api/client";
import type { DashboardEvent } from "../events/schema";
import { AudioDecodeError } from "./errors";
import type { Clip, VoiceAudio } from "./audio";
import { MAX_WAIT_MS, mayStart, type StartInput } from "./start";
import { createPieceFeed, type Piece, type PieceFeed } from "./text";

export const BLOCKED_NOTICE = "The browser blocked the sound. Click the page and Jarvis will speak from the next answer.";
export const UNAVAILABLE_NOTICE = "Jarvis cannot speak right now. Answers stay as text.";
/** A piece scheduled now starts this many seconds later, so the schedule is never in the past. */
export const LEAD_SECONDS = 0.05;
/** The pause after a piece, on the sound clock, when the next one is in the same paragraph. */
export const PIECE_GAP_S = 0.2;
/** The pause after a piece that ends a paragraph (D-120). */
export const PARAGRAPH_GAP_S = 0.7;
/** Once the sound runs out, a piece that is still not ready for this long shows the "preparing" mark. */
export const LAG_MS = 1_000;
/** Ten seconds of preparing with text received: the offer of "Show the text" (D-120). */
export const OFFER_MS = 10_000;

/** The phases of the voice: nothing, the answer being made ready, or the voice sounding. */
export type SpeechPhase = "idle" | "preparing" | "speaking";

/** A piece on screen: the original text, and whether a paragraph ends after it. */
export interface ShownPiece {
  readonly text: string;
  readonly paragraphEnd: boolean;
}

export interface SpeechState {
  phase: SpeechPhase;
  /** The pieces of the latest answer that have started, in order. */
  pieces: readonly ShownPiece[];
  /** The index in `pieces` of the piece that sounds now, or -1. */
  current: number;
  /** The whole text of the latest answer is shown at once (silence, a failure, a stop, the offer). */
  full: boolean;
  /** The next piece is late: show a discreet mark that Jarvis is still preparing. */
  lagging: boolean;
  /** Ten seconds of preparing with text received: the "Show the text" button may be shown. */
  offerFull: boolean;
}

export interface SpeakerOptions {
  speak(text: string, signal: AbortSignal): Promise<ArrayBuffer>;
  audio: Pick<VoiceAudio, "unlock" | "decode" | "now" | "schedule">;
  /** False while the user records or the voice is off: the answer is then not spoken. */
  accepting(): boolean;
  /** Called when the phase, the pieces or the flags change (never per frame). */
  onState(state: SpeechState): void;
  /** A sentence for the user when the voice stops working. */
  onNotice(text: string): void;
  /** Milliseconds, for the speed of the generation. Tests inject a clock. */
  clock?: () => number;
}

export interface Speaker {
  handle(event: DashboardEvent): void;
  /** Shows the whole text of the latest answer; the voice goes on. */
  showAll(): void;
  /**
   * Plays a short clip before the answer's text (a waiting phrase). Returns when it ends, or null
   * when it cannot play: an answer already runs. The answer's pieces wait for it (D-121).
   */
  sayFirst(clip: Clip): Promise<void> | null;
  /** Cuts what sounds, drops the answers in progress and shows their text. Idempotent. */
  stop(): void;
  /** True while a piece is being generated or waits to be. */
  busy(): boolean;
  /** Jarvis sounds now: a piece of an answer (or its pauses) or a waiting phrase. */
  sounding(): boolean;
  dispose(): void;
}

type PartStatus = "waiting" | "fetching" | "ready" | "refused";

/** One request to the voice, as the speaker keeps it. */
interface Part {
  answer: Answer;
  speak: string;
  paragraphEnd: boolean;
  controller: AbortController;
  status: PartStatus;
  clip: Clip | null;
  view: ShownPiece;
}

interface Answer {
  id: string;
  feed: PieceFeed;
  parts: Part[];
  finished: boolean;
  started: boolean;
  /** The index of the next part to schedule. */
  next: number;
  /** The pieces that have started, in order. */
  shown: ShownPiece[];
  /** The piece that sounds now, or null. */
  playing: ShownPiece | null;
  /** At least one piece has sounded. */
  sounded: boolean;
  full: boolean;
  lagging: boolean;
  offerFull: boolean;
  firstReadyAt: number | null;
  measuredSeconds: number;
  measuredChars: number;
  /** Timers of this answer, cancelled when it ends or is cut. */
  timers: Set<number>;
  startTimer: number | null;
  lagTimer: number | null;
  offerTimer: number | null;
}

/** The statuses that mean a piece is refused, not that the voice is broken (plan phase 6). */
function isSkippable(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 400 || error.status === 500);
}

function newAnswer(id: string): Answer {
  return {
    id,
    feed: createPieceFeed(),
    parts: [],
    finished: false,
    started: false,
    next: 0,
    shown: [],
    playing: null,
    sounded: false,
    full: false,
    lagging: false,
    offerFull: false,
    firstReadyAt: null,
    measuredSeconds: 0,
    measuredChars: 0,
    timers: new Set(),
    startTimer: null,
    lagTimer: null,
    offerTimer: null,
  };
}

function sameState(a: SpeechState | null, b: SpeechState): boolean {
  if (a === null) {
    return false;
  }
  if (a.phase !== b.phase || a.current !== b.current || a.full !== b.full || a.lagging !== b.lagging || a.offerFull !== b.offerFull) {
    return false;
  }
  if (a.pieces.length !== b.pieces.length) {
    return false;
  }
  return a.pieces.every((piece, index) => piece === b.pieces[index]);
}

export function createSpeaker(options: SpeakerOptions): Speaker {
  const { speak, audio, accepting, onState, onNotice } = options;
  const clock = options.clock ?? (() => performance.now());

  /** The answers not yet fully scheduled, in order. The first one is the one that speaks next. */
  let answers: Answer[] = [];
  /** The answer that still receives text, or null. */
  let open: Answer | null = null;
  /** The latest answer: its pieces are on screen, or its text is shown whole. */
  let latest: Answer | null = null;
  let fetchQueue: Part[] = [];
  let fetching = false;
  /** The parts whose sound is scheduled and has not ended. */
  const scheduled = new Set<Part>();
  /** The sound clock time at which the last scheduled clip ends, with its pause. */
  let playhead = 0;
  const discarded = new Set<string>();
  const timers = new Set<number>();
  let fillerController: AbortController | null = null;
  let generation = 0;
  let pumping = false;
  let pumpAgain = false;
  let disposed = false;
  let last: SpeechState | null = null;

  function emit(): void {
    const phase: SpeechPhase = scheduled.size > 0 ? "speaking" : answers.length > 0 ? "preparing" : "idle";
    const shown = latest?.shown ?? [];
    const state: SpeechState = {
      phase,
      pieces: [...shown],
      current: latest?.playing ? shown.indexOf(latest.playing) : -1,
      full: latest?.full ?? false,
      lagging: latest?.lagging ?? false,
      offerFull: latest?.offerFull ?? false,
    };
    if (sameState(last, state)) {
      return;
    }
    last = state;
    onState(state);
  }

  /** Runs `fn` after `ms`, and keeps the handle so that a stop or the end of the answer can cancel it. */
  function later(fn: () => void, ms: number, owner: Answer | null): number {
    const set = owner?.timers ?? timers;
    const handle = window.setTimeout(() => {
      set.delete(handle);
      fn();
    }, Math.max(0, ms));
    set.add(handle);
    return handle;
  }

  /** Cancels the timers that decide when the answer starts, shows its lag and offers its whole text. */
  function clearControlTimers(answer: Answer): void {
    for (const handle of [answer.startTimer, answer.lagTimer, answer.offerTimer]) {
      if (handle !== null) {
        window.clearTimeout(handle);
        answer.timers.delete(handle);
      }
    }
    answer.startTimer = null;
    answer.lagTimer = null;
    answer.offerTimer = null;
  }

  function cancelAnswerTimers(answer: Answer): void {
    for (const handle of answer.timers) {
      window.clearTimeout(handle);
    }
    answer.timers.clear();
    answer.startTimer = null;
    answer.lagTimer = null;
    answer.offerTimer = null;
  }

  function showAnswerFully(answer: Answer): void {
    answer.full = true;
    answer.offerFull = false;
    if (answer.offerTimer !== null) {
      window.clearTimeout(answer.offerTimer);
      answer.timers.delete(answer.offerTimer);
      answer.offerTimer = null;
    }
  }

  function startOffer(answer: Answer): void {
    answer.offerTimer = later(
      () => {
        answer.offerTimer = null;
        if (!answer.started && !answer.full) {
          answer.offerFull = true;
          emit();
        }
      },
      OFFER_MS,
      answer,
    );
  }

  function enqueue(answer: Answer, pieces: Piece[]): void {
    for (const piece of pieces) {
      const part: Part = {
        answer,
        speak: piece.speak,
        paragraphEnd: piece.paragraphEnd,
        controller: new AbortController(),
        status: "waiting",
        clip: null,
        view: { text: piece.shown, paragraphEnd: piece.paragraphEnd },
      };
      answer.parts.push(part);
      fetchQueue.push(part);
    }
  }

  /** The facts `mayStart` needs, from the parts as they are now. */
  function startInput(answer: Answer): StartInput {
    let pendingChars = 0;
    let readySeconds = 0;
    for (const part of answer.parts.slice(answer.next)) {
      if (part.status === "waiting" || part.status === "fetching") {
        pendingChars += part.speak.length;
      } else if (part.status === "ready" && part.clip !== null) {
        readySeconds += part.clip.seconds;
      }
    }
    const waitedMs = answer.firstReadyAt === null ? 0 : clock() - answer.firstReadyAt;
    // An answer that ended with nothing to wait for starts too (it is retired at once).
    const firstReady = answer.firstReadyAt !== null || (answer.finished && pendingChars === 0);
    return {
      firstReady,
      waitedMs,
      pendingChars,
      secondsPerChar: answer.measuredChars > 0 ? answer.measuredSeconds / answer.measuredChars : null,
      readySeconds,
    };
  }

  function fail(text: string): void {
    stop();
    onNotice(text);
  }

  /** Asks for the parts one at a time: the engine takes one request at once (its lock). */
  async function runFetches(): Promise<void> {
    if (fetching) {
      return;
    }
    fetching = true;
    try {
      for (;;) {
        const part = fetchQueue.shift();
        if (part === undefined || disposed) {
          return;
        }
        if (part.controller.signal.aborted) {
          continue;
        }
        part.status = "fetching";
        const startedAt = clock();
        let clip: Clip | null = null;
        let fatal = false;
        try {
          const wav = await speak(part.speak, part.controller.signal);
          clip = await options.audio.decode(wav);
        } catch (error: unknown) {
          if (part.controller.signal.aborted) {
            continue;
          }
          if (isSkippable(error) || error instanceof AudioDecodeError) {
            part.status = "refused";
          } else {
            fatal = true;
          }
        }
        if (part.controller.signal.aborted) {
          continue;
        }
        if (fatal) {
          fail(UNAVAILABLE_NOTICE);
          return;
        }
        if (clip !== null) {
          part.clip = clip;
          part.status = "ready";
          const answer = part.answer;
          if (answer.firstReadyAt === null) {
            answer.firstReadyAt = clock();
          }
          answer.measuredSeconds += (clock() - startedAt) / 1000;
          answer.measuredChars += part.speak.length;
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

  /** Shows a piece when its audio starts: its text appears with the sound. */
  function showPart(answer: Answer, part: Part): void {
    if (part.controller.signal.aborted) {
      return;
    }
    // The caption follows the answer that sounds.
    latest = answer;
    answer.shown.push(part.view);
    answer.playing = part.view;
    emit();
  }

  function schedulePart(answer: Answer, part: Part, clip: Clip, when: number): void {
    scheduled.add(part);
    // Scheduled, not yet shown: the answer is not retired as unsounded before its first text appears.
    answer.sounded = true;
    later(() => showPart(answer, part), (when - audio.now()) * 1000, answer);
    audio.schedule(clip, when, part.controller.signal).then(
      () => {
        if (part.controller.signal.aborted) {
          return;
        }
        scheduled.delete(part);
        if (answer.playing === part.view) {
          answer.playing = null;
        }
        emit();
      },
      () => {
        if (!part.controller.signal.aborted) {
          fail(UNAVAILABLE_NOTICE);
        }
      },
    );
    emit();
  }

  /** A piece that is not ready when the sound is about to run out: after LAG_MS the mark shows. */
  function watchLag(answer: Answer): void {
    if (answer.lagTimer !== null) {
      return;
    }
    const runsOutIn = Math.max(0, playhead - audio.now()) * 1000;
    answer.lagTimer = later(
      () => {
        answer.lagTimer = null;
        const next = answer.parts[answer.next];
        if (next !== undefined && next.status !== "ready" && next.status !== "refused") {
          answer.lagging = true;
          emit();
        }
      },
      runsOutIn + LAG_MS,
      answer,
    );
  }

  function clearLag(answer: Answer): void {
    if (answer.lagTimer !== null) {
      window.clearTimeout(answer.lagTimer);
      answer.timers.delete(answer.lagTimer);
      answer.lagTimer = null;
    }
    if (answer.lagging) {
      answer.lagging = false;
      emit();
    }
  }

  /** Schedules the ready parts of the first answer, in order, from the playhead. */
  function scheduleReady(answer: Answer): void {
    while (answer.next < answer.parts.length) {
      const part = answer.parts[answer.next];
      if (part === undefined) {
        return;
      }
      if (part.status === "refused") {
        answer.next += 1;
        continue;
      }
      if (part.status !== "ready" || part.clip === null) {
        watchLag(answer);
        return;
      }
      clearLag(answer);
      const when = Math.max(playhead, audio.now() + LEAD_SECONDS);
      const pause = part.paragraphEnd ? PARAGRAPH_GAP_S : PIECE_GAP_S;
      playhead = when + part.clip.seconds + pause;
      answer.next += 1;
      schedulePart(answer, part, part.clip, when);
    }
  }

  /** The first answer is done with: when no piece ever sounded, its text is shown whole. */
  function retire(answer: Answer): void {
    answers = answers.filter((item) => item !== answer);
    // The timers that show the pieces stay: the last piece is still to appear.
    clearControlTimers(answer);
    if (!answer.sounded) {
      showAnswerFully(answer);
    }
  }

  /**
   * Moves the first answer on: it starts when `mayStart` says so (after the audio unlocks), its
   * ready parts are scheduled, and it leaves the line when all of them are.
   */
  async function advance(): Promise<void> {
    for (;;) {
      const head = answers[0];
      if (head === undefined) {
        return;
      }
      if (!head.started) {
        const input = startInput(head);
        if (!mayStart(input)) {
          if (head.startTimer === null && input.firstReady) {
            const remaining = MAX_WAIT_MS - input.waitedMs;
            head.startTimer = later(
              () => {
                head.startTimer = null;
                void pump();
              },
              remaining,
              head,
            );
          }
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
        if (head.offerTimer !== null) {
          window.clearTimeout(head.offerTimer);
          head.timers.delete(head.offerTimer);
          head.offerTimer = null;
        }
        head.offerFull = false;
        emit();
      }
      scheduleReady(head);
      if (head.finished && head.next >= head.parts.length) {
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

  /** Ends the answer that receives text: its last piece is asked for, and it leaves when played. */
  function finishOpen(): void {
    const answer = open;
    if (answer === null) {
      return;
    }
    open = null;
    enqueue(answer, answer.feed.flush());
    answer.finished = true;
    kickFetches();
    void pump();
    emit();
  }

  function stop(): void {
    generation += 1;
    for (const answer of answers) {
      discarded.add(answer.id);
      answer.parts.forEach((part) => part.controller.abort());
      cancelAnswerTimers(answer);
    }
    // The answer that was cut is dropped for good: its later text must not start it again, even
    // when all its pieces were already scheduled and it has left the line.
    if (open !== null) {
      discarded.add(open.id);
    }
    if (latest !== null) {
      discarded.add(latest.id);
      showAnswerFully(latest);
      cancelAnswerTimers(latest);
    }
    for (const part of fetchQueue) {
      part.controller.abort();
    }
    for (const part of scheduled) {
      discarded.add(part.answer.id);
      part.controller.abort();
    }
    fillerController?.abort();
    fillerController = null;
    for (const handle of timers) {
      window.clearTimeout(handle);
    }
    timers.clear();
    fetchQueue = [];
    scheduled.clear();
    answers = [];
    open = null;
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
            const silent = newAnswer(id);
            silent.full = true;
            latest = silent;
            emit();
            return;
          }
          open = newAnswer(id);
          answers.push(open);
          latest = open;
          startOffer(open);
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

    showAll(): void {
      if (latest !== null && !latest.full) {
        showAnswerFully(latest);
        emit();
      }
    },

    sayFirst(clip: Clip): Promise<void> | null {
      if (disposed || answers.length > 0) {
        return null;
      }
      const when = Math.max(playhead, audio.now() + LEAD_SECONDS);
      playhead = when + clip.seconds;
      const controller = new AbortController();
      fillerController = controller;
      const played = audio.schedule(clip, when, controller.signal);
      const ended = (): void => {
        if (fillerController === controller) {
          fillerController = null;
        }
      };
      played.then(ended, ended);
      return played;
    },

    stop,

    busy(): boolean {
      return fetching || fetchQueue.length > 0;
    },

    sounding(): boolean {
      return scheduled.size > 0 || fillerController !== null;
    },

    dispose(): void {
      stop();
      disposed = true;
    },
  };
}
