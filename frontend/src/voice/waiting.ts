/**
 * The sound and the phrase while Jarvis works (plan phase 6, D-121). Pure timing with injected
 * host functions: the phrase is said through the speaker (so the answer waits for it), and the
 * soft pulse is the browser's sound from `VoiceAudio.pulse()`. The hook gives it the state on
 * every change; the timers here decide when a phrase is due and when the pulse enters.
 */
import type { Clip, Pulse } from "./audio";
import { phraseDue, type PhraseKey, type Topic } from "./phrases";

/** The pulse enters this long after a phrase has ended (D-121). */
export const PULSE_AFTER_PHRASE_MS = 600;
/** Without a phrase, the pulse enters this long after the send. */
export const PULSE_AFTER_SEND_MS = 2_000;
/** Safety cut: the pulse never plays longer than this, whatever the state says. */
export const PULSE_MAX_MS = 180_000;
/** The fade out, before the voice (and on every stop). */
export const PULSE_FADE_OUT_S = 0.25;

export interface WaitingInput {
  /** When the order (or the summary) was sent, on the page clock in ms; null when none. */
  sentAt: number | null;
  summary: boolean;
  topic: Topic | null;
  topicAt: number | null;
  hasText: boolean;
  /** Jarvis works on the order, or its voice prepares the answer. */
  working: boolean;
  /** The voice may sound now: available, not muted, and no recording. */
  allowed: boolean;
  /** The voice sounds the answer now. */
  speaking: boolean;
}

export interface WaitingHost {
  now(): number;
  clip(key: PhraseKey): Clip | null;
  /** Plays a clip before the answer; null when it cannot (an answer already runs). */
  sayFirst(clip: Clip): Promise<void> | null;
  pulse: Pulse;
}

export interface Waiting {
  update(input: WaitingInput): void;
  /** ⓧ or Esc: no phrase and no pulse until the next order. */
  silence(): void;
  dispose(): void;
}

export function createWaiting(host: WaitingHost): Waiting {
  let input: WaitingInput = {
    sentAt: null,
    summary: false,
    topic: null,
    topicAt: null,
    hasText: false,
    working: false,
    allowed: false,
    speaking: false,
  };
  let sentAt: number | null = null;
  let said = false;
  let phrasePlaying = false;
  let phraseEnd: number | null = null;
  let silenced = false;
  let pulsing = false;
  let disposed = false;
  let phraseTimer: number | undefined;
  let pulseTimer: number | undefined;
  let safetyTimer: number | undefined;

  function clearPhraseTimer(): void {
    window.clearTimeout(phraseTimer);
    phraseTimer = undefined;
  }

  function stopPulse(): void {
    window.clearTimeout(pulseTimer);
    pulseTimer = undefined;
    window.clearTimeout(safetyTimer);
    safetyTimer = undefined;
    if (pulsing) {
      pulsing = false;
      host.pulse.stop(PULSE_FADE_OUT_S);
    }
  }

  /** Says a phrase through the speaker, and keeps the time it ends. */
  function sayPhrase(key: PhraseKey, order: number | null): void {
    said = true;
    const clip = host.clip(key);
    if (clip === null) {
      return;
    }
    const played = host.sayFirst(clip);
    if (played === null) {
      return;
    }
    // The phrase is never said over the pulse; the pulse comes back after it.
    stopPulse();
    phrasePlaying = true;
    const end = (): void => {
      if (order !== sentAt) {
        return;
      }
      phrasePlaying = false;
      phraseEnd = host.now();
      evaluatePulse();
    };
    played.then(end, end);
  }

  function evaluatePhrase(): void {
    clearPhraseTimer();
    if (disposed || sentAt === null || said || silenced || !input.allowed || input.summary) {
      return;
    }
    const due = phraseDue({
      sentAt,
      topic: input.topic,
      topicAt: input.topicAt,
      hasText: input.hasText,
      said: false,
    });
    if (due === null) {
      return;
    }
    const wait = due.at - host.now();
    if (wait > 0) {
      phraseTimer = window.setTimeout(() => {
        phraseTimer = undefined;
        evaluatePhrase();
      }, wait);
      return;
    }
    sayPhrase(due.key, sentAt);
    evaluatePulse();
  }

  function evaluatePulse(): void {
    window.clearTimeout(pulseTimer);
    pulseTimer = undefined;
    const wanted = !disposed && input.working && input.allowed && !input.speaking && !silenced;
    if (!wanted) {
      stopPulse();
      return;
    }
    if (pulsing || phrasePlaying) {
      return;
    }
    const startAt = phraseEnd !== null ? phraseEnd + PULSE_AFTER_PHRASE_MS : (sentAt ?? host.now()) + PULSE_AFTER_SEND_MS;
    const wait = startAt - host.now();
    if (wait > 0) {
      pulseTimer = window.setTimeout(() => {
        pulseTimer = undefined;
        evaluatePulse();
      }, wait);
      return;
    }
    pulsing = true;
    host.pulse.start();
    safetyTimer = window.setTimeout(() => {
      safetyTimer = undefined;
      stopPulse();
    }, PULSE_MAX_MS);
  }

  /** A new order starts the count again: its own phrase, and the silence of the last one ends. */
  function newOrder(at: number | null, summary: boolean): void {
    clearPhraseTimer();
    stopPulse();
    sentAt = at;
    said = false;
    phrasePlaying = false;
    phraseEnd = null;
    silenced = false;
    if (at !== null && summary && input.allowed) {
      // The summary has its own answer: only its phrase, from the cache, when it is there (D-121).
      sayPhrase("summary", at);
    }
  }

  return {
    update(next: WaitingInput): void {
      if (disposed) {
        return;
      }
      input = next;
      if (next.sentAt !== sentAt) {
        newOrder(next.sentAt, next.summary);
      }
      evaluatePhrase();
      evaluatePulse();
    },
    silence(): void {
      silenced = true;
      clearPhraseTimer();
      stopPulse();
    },
    dispose(): void {
      disposed = true;
      clearPhraseTimer();
      stopPulse();
    },
  };
}
