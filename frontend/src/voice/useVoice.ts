/**
 * The voice of the dashboard (plan phase 6, feature 3, D-100, D-103, D-104, D-107): records an
 * order, sends it through the normal route, and speaks the answer sentence by sentence. The
 * components only read the state and call the actions; the browser audio is injected in tests.
 */
import { useCallback, useEffect, useLayoutEffect, useReducer, useRef, useState } from "react";
import { ApiError, describeError, type VoiceStatus, type WakeAvailability } from "../api/client";
import { useApi, useDashboard, useDashboardEvents } from "../state/contexts";
import { CAPTURE_RATE, createVoiceAudio, type Capture, type VoiceAudio } from "./audio";
import { voiceKeyAction, type KeyTarget } from "./keys";
import { IDLE, activityLabel, activityReducer } from "./activity";
import { LISTEN_RATE } from "./blocks";
import { createPhraseCache, type PhraseCache } from "./phrases";
import { createSpeaker, type Speaker, type SpeechState } from "./speaker";
import { stripWakePhrase } from "./wakeText";
import type { WakeIndicator } from "./wake";
import { readWakeOn, useWake, writeWakeOn, type WakeOrderResult } from "./useWake";
import { useActivityLabel } from "./useActivityLabel";
import { createWaiting, type Waiting } from "./waiting";
import { encodeWav } from "./wav";

export type VoicePhase = "idle" | "starting" | "listening" | "transcribing";

const NO_ORDER: WakeOrderResult = { status: "none" };

/** The key of the mute setting in localStorage (plan phase 6: it is remembered). */
export const MUTED_KEY = "jarvis.voice.muted";
/** The longest order the voice sends, as the order bar does. */
export const MAX_ORDER = 4000;
/** A recording sends itself at this length (D-107). */
export const AUTO_SEND_MS = 30_000;
const POLL_MS = 2_000;

export const MIC_BLOCKED = "Microphone blocked. Allow it in the browser's site settings, or type your order.";
export const MIC_MISSING = "No microphone found. Connect one, or type your order.";
export const MIC_FAILED = "The microphone could not start. Type your order instead.";
export const NO_WORDS = "Jarvis did not hear any words. Try again.";
export const TRANSCRIBE_FAILED = "The recording could not be transcribed. Try again.";

export interface UseVoiceOptions {
  /** Tests inject a fake; the dashboard uses the browser's audio. */
  audio?: VoiceAudio;
}

export interface UseVoice {
  phase: VoicePhase;
  /** What the voice does: the pieces on screen, the piece that sounds, and the flags (D-120). */
  speech: SpeechState;
  /** What Jarvis does now, in simple words (D-121), held at least 900 ms; null when nothing. */
  label: string | null;
  /** A short message for the user; cleared when a recording starts or an order is sent. */
  notice: string | null;
  /** The seconds recorded so far. */
  seconds: number;
  muted: boolean;
  available: VoiceStatus;
  /** The microphone or sound level, 0 to 1. Read on every frame; no render. */
  getLevel: () => number;
  start: () => Promise<void>;
  send: () => Promise<void>;
  cancel: () => void;
  stopSpeaking: () => void;
  /** Shows the whole text of the answer at once; the voice goes on (D-120). */
  showAllText: () => void;
  toggleMuted: () => void;
  /** The "Hey Jarvis" switch (plan 6B): on, remembered, off by default. */
  wakeOn: boolean;
  wakeStatus: WakeAvailability;
  /** What the listening says now (null while switched off). */
  wakeIndicator: WakeIndicator | null;
  /** The listening for the phrase or for the follow-up is open: Esc and ⓧ close it. */
  wakeOpen: boolean;
  toggleWake: () => void;
  /** Tries the listening again (another tab had it, or the sound was blocked). */
  wakeResume: () => void;
}

/** The sentence a user reads when the voice is off, or null when it is ready. */
export function availabilityMessage(available: VoiceStatus): string | null {
  if (available.status === "ready") {
    return null;
  }
  if (available.status === "loading") {
    return "Voice loading…";
  }
  return available.reason === "models_missing"
    ? "Voice is off: the voice models are not installed. Type your order."
    : "Voice is off: the voice models could not load. Type your order.";
}

/** The message for a microphone that did not start, by the browser's error name. */
export function microphoneMessage(error: unknown): string {
  const name = typeof error === "object" && error !== null && "name" in error ? String(error.name) : "";
  if (name === "NotAllowedError") {
    return MIC_BLOCKED;
  }
  if (name === "NotFoundError") {
    return MIC_MISSING;
  }
  return MIC_FAILED;
}

function readMuted(): boolean {
  try {
    return window.localStorage.getItem(MUTED_KEY) === "1";
  } catch {
    return false;
  }
}

function writeMuted(muted: boolean): void {
  try {
    if (muted) {
      window.localStorage.setItem(MUTED_KEY, "1");
    } else {
      window.localStorage.removeItem(MUTED_KEY);
    }
  } catch {
    // No storage (private mode, full): the setting holds for this page only.
  }
}

/** Where a key press lands, for the keys rule (plan phase 6). */
function keyTargetOf(target: EventTarget | null): KeyTarget {
  if (!(target instanceof HTMLElement)) {
    return "other";
  }
  if (target.closest("[data-voice-mic]") !== null) {
    return "mic";
  }
  const tag = target.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target.isContentEditable) {
    return "text";
  }
  if (target.closest("a") !== null) {
    return "link";
  }
  return tag === "BUTTON" ? "button" : "other";
}

interface Timers {
  tick: number | undefined;
  autoSend: number | undefined;
  poll: number | undefined;
}

export function useVoice({ audio: injected }: UseVoiceOptions = {}): UseVoice {
  const api = useApi();
  const { state, dispatch } = useDashboard();
  const subscribe = useDashboardEvents();
  const [audio] = useState<VoiceAudio>(() => injected ?? createVoiceAudio());

  const [phase, setPhaseState] = useState<VoicePhase>("idle");
  const phaseRef = useRef<VoicePhase>("idle");
  const [available, setAvailableState] = useState<VoiceStatus>({ status: "loading", reason: null });
  const availableRef = useRef(available);
  const [speech, setSpeech] = useState<SpeechState>({
    phase: "idle",
    pieces: [],
    current: -1,
    full: false,
    lagging: false,
    offerFull: false,
  });
  const [activity, dispatchActivity] = useReducer(activityReducer, IDLE);
  const waitingRef = useRef<Waiting | null>(null);
  const phrasesRef = useRef<PhraseCache | null>(null);
  // A notice belongs to the orders sent when it appeared: a new order (typed, spoken or the
  // summary) ends it, because the count moves on (D-107).
  const [noticeState, setNoticeState] = useState<{ text: string; sent: number } | null>(null);
  const { ordersSent, summaryStarting } = state;
  const ordersRef = useRef(ordersSent);
  // The orders sent so far, as the activity has seen them (the effect below sends the new ones).
  const sentRef = useRef(ordersSent);
  const notice = noticeState !== null && noticeState.sent === ordersSent ? noticeState.text : null;
  const [seconds, setSeconds] = useState(0);
  const [muted, setMutedState] = useState<boolean>(readMuted);
  const mutedRef = useRef(muted);
  const [wakeOn, setWakeOn] = useState<boolean>(readWakeOn);
  const wakeOnRef = useRef(wakeOn);
  // The orders this page sent from the microphone: a new order of another kind cuts the follow-up.
  const ownOrdersRef = useRef(new Set<number>());
  const speakingRef = useRef(false);
  // "Hey Jarvis" takes an order now: an answer that comes meanwhile is shown, never spoken over it.
  const wakeOpenRef = useRef(false);
  const wakeWordsRef = useRef(false);
  speakingRef.current = speech.phase !== "idle";

  const captureRef = useRef<Capture | null>(null);
  const attemptRef = useRef(0);
  const speakerRef = useRef<Speaker | null>(null);
  const controllerRef = useRef<AbortController | null>(null);
  const aliveRef = useRef(false);
  const timers = useRef<Timers>({ tick: undefined, autoSend: undefined, poll: undefined });

  const setPhase = useCallback((next: VoicePhase) => {
    phaseRef.current = next;
    setPhaseState(next);
  }, []);

  const setAvailable = useCallback((next: VoiceStatus) => {
    availableRef.current = next;
    setAvailableState(next);
  }, []);

  useEffect(() => {
    ordersRef.current = ordersSent;
  }, [ordersSent]);

  const showNotice = useCallback((text: string, sent: number = ordersRef.current) => {
    setNoticeState({ text, sent });
  }, []);

  function clearRecordingTimers(): void {
    window.clearInterval(timers.current.tick);
    window.clearTimeout(timers.current.autoSend);
    timers.current.tick = undefined;
    timers.current.autoSend = undefined;
  }

  /** Reads GET /voice; while it says loading, asks again every 2 s. */
  const checkVoice = useCallback(
    async function check(): Promise<void> {
      window.clearTimeout(timers.current.poll);
      let next: VoiceStatus;
      try {
        next = await api.getVoice();
      } catch {
        next = { status: "unavailable", reason: null };
      }
      if (!aliveRef.current) {
        return;
      }
      setAvailable(next);
      if (next.status === "loading" || next.wake === "loading") {
        timers.current.poll = window.setTimeout(() => void check(), POLL_MS);
      }
    },
    [api, setAvailable],
  );

  const accepting = useCallback(
    () =>
      availableRef.current.status === "ready" &&
      !mutedRef.current &&
      phaseRef.current === "idle" &&
      !wakeOpenRef.current &&
      !wakeWordsRef.current,
    [],
  );

  // The speaker: one per mounted page; it hears the live events and speaks the answers.
  useEffect(() => {
    const speaker = createSpeaker({
      speak: (text, signal) =>
        api.speak(text, signal).catch((error: unknown) => {
          if (error instanceof ApiError && error.code === "voice_not_ready") {
            void checkVoice();
          }
          throw error;
        }),
      audio,
      accepting,
      onState: setSpeech,
      onNotice: (text) => showNotice(text),
    });
    speakerRef.current = speaker;
    const unsubscribe = subscribe((event) => speaker.handle(event));
    return () => {
      unsubscribe();
      speaker.dispose();
      speakerRef.current = null;
    };
  }, [api, audio, accepting, checkVoice, showNotice, subscribe]);

  // Mounted: the state of the voice is read now, and again when the socket opens.
  useEffect(() => {
    aliveRef.current = true;
    void checkVoice();
    const pollTimers = timers.current;
    return () => {
      aliveRef.current = false;
      window.clearTimeout(pollTimers.poll);
    };
  }, [checkVoice]);

  const connection = state.connection;
  const lastConnection = useRef(connection);
  useEffect(() => {
    if (connection === "open" && lastConnection.current !== "open") {
      void checkVoice();
    }
    lastConnection.current = connection;
  }, [connection, checkVoice]);


  // What Jarvis does: the events of the page, and the send of an order (D-121).
  useEffect(() => {
    const unsubscribe = subscribe((event) => dispatchActivity({ type: "event", at: Date.now(), event }));
    return unsubscribe;
  }, [subscribe]);

  useEffect(() => {
    if (ordersSent === sentRef.current) {
      return;
    }
    sentRef.current = ordersSent;
    dispatchActivity({ type: "sent", at: Date.now(), summary: summaryStarting });
  }, [ordersSent, summaryStarting]);

  // The waiting phrases and the soft sound: one of each per page (D-121).
  useEffect(() => {
    const phrases = createPhraseCache({
      speak: (text, signal) => api.speak(text, signal),
      decode: (wav) => audio.decode(wav),
      busy: () => speakerRef.current?.busy() ?? false,
    });
    const waiting = createWaiting({
      now: () => Date.now(),
      clip: (key) => phrases.clip(key),
      sayFirst: (clip) => speakerRef.current?.sayFirst(clip) ?? null,
      pulse: audio.pulse(),
    });
    phrasesRef.current = phrases;
    waitingRef.current = waiting;
    return () => {
      waiting.dispose();
      phrases.dispose();
      phrasesRef.current = null;
      waitingRef.current = null;
    };
  }, [api, audio]);

  useEffect(() => {
    if (available.status === "ready") {
      phrasesRef.current?.load();
    }
  }, [available.status]);

  const working = activity.kind !== "idle" || speech.phase === "preparing";
  const allowed = available.status === "ready" && !muted && phase === "idle";
  const speakingNow = speech.phase === "speaking";
  useEffect(() => {
    waitingRef.current?.update({
      sentAt: activity.kind === "idle" ? null : activity.sentAt,
      summary: activity.summary,
      topic: activity.topic,
      topicAt: activity.topicAt,
      hasText: activity.hasText,
      working,
      allowed,
      speaking: speakingNow,
    });
  }, [activity, working, allowed, speakingNow]);
  const label = useActivityLabel(activityLabel(activity, speech.phase === "preparing"));

  // The first press on the page unlocks the sound: browsers only allow it after a gesture.
  useEffect(() => {
    const unlock = (): void => {
      void audio.unlock();
      window.removeEventListener("pointerdown", unlock);
      window.removeEventListener("keydown", unlock);
    };
    window.addEventListener("pointerdown", unlock);
    window.addEventListener("keydown", unlock);
    return () => {
      window.removeEventListener("pointerdown", unlock);
      window.removeEventListener("keydown", unlock);
    };
  }, [audio]);

  /**
   * An order taken by "Hey Jarvis" (plan 6B): the same route as a typed or a clicked order, with the
   * opening phrase taken off the words. Nothing is said when no words are left.
   */
  const submitWake = useCallback(
    async (samples: Float32Array): Promise<WakeOrderResult> => {
      const controller = new AbortController();
      controllerRef.current = controller;
      let heard: string;
      wakeWordsRef.current = true;
      try {
        heard = await api.transcribe(encodeWav(samples, LISTEN_RATE), controller.signal);
      } catch (error: unknown) {
        if (controller.signal.aborted) {
          return NO_ORDER;
        }
        if (error instanceof ApiError && error.code === "voice_not_ready") {
          void checkVoice();
        }
        showNotice(TRANSCRIBE_FAILED);
        return NO_ORDER;
      } finally {
        wakeWordsRef.current = false;
      }
      const order = stripWakePhrase(heard).slice(0, MAX_ORDER);
      if (order === "") {
        return NO_ORDER;
      }
      const sent = ordersRef.current + 1;
      ownOrdersRef.current.add(sent);
      dispatch({ type: "order-sent", spoken: order });
      try {
        const accepted = await api.postCommand(order);
        return { status: "sent", commandId: accepted.command_id };
      } catch (error: unknown) {
        showNotice(describeError(error), sent);
        return NO_ORDER;
      }
    },
    [api, checkVoice, dispatch, showNotice],
  );

  // Without the voice an order cannot be transcribed, so the phrase is not listened for either.
  const wakeStatus: WakeAvailability = available.status === "ready" ? (available.wake ?? "unavailable") : available.status;
  const wake = useWake({
    audio,
    enabled: wakeOn,
    status: wakeStatus,
    followUpMs: available.wakeFollowUpMs ?? 0,
    speaking: speech.phase !== "idle",
    busy: () => speakerRef.current?.busy() ?? false,
    sounding: () => speakerRef.current?.sounding() ?? false,
    muted,
    onHeard: () => {
      speakerRef.current?.stop();
      waitingRef.current?.silence();
    },
    onOrder: submitWake,
  });
  const { clickStart, clickEnd, cancel: cancelWake, disarm: disarmWake } = wake;

  // A new order cuts what sounds (D-107): a typed one, a spoken one or the summary. An order of
  // another kind also closes the follow-up of "Hey Jarvis" (plan 6B): its answer must be spoken, and
  // what is said in the room meanwhile is not an order.
  useEffect(() => {
    speakerRef.current?.stop();
    if (!ownOrdersRef.current.has(state.ordersSent)) {
      cancelWake();
      disarmWake();
    }
  }, [state.ordersSent, cancelWake, disarmWake]);

  const finish = useCallback(
    (message: string | null) => {
      setPhase("idle");
      clickEnd();
      if (message !== null) {
        showNotice(message);
      }
    },
    [clickEnd, setPhase, showNotice],
  );


  const send = useCallback(async (): Promise<void> => {
    const capture = captureRef.current;
    if (phaseRef.current !== "listening" || capture === null) {
      return;
    }
    captureRef.current = null;
    clickEnd();
    clearRecordingTimers();
    setNoticeState(null);
    setPhase("transcribing");
    const controller = new AbortController();
    controllerRef.current = controller;

    let samples: Float32Array;
    try {
      samples = await capture.stop();
    } catch {
      finish(TRANSCRIBE_FAILED);
      return;
    }
    if (samples.length === 0) {
      finish(NO_WORDS);
      return;
    }
    let heard: string;
    try {
      heard = await api.transcribe(encodeWav(samples, CAPTURE_RATE), controller.signal);
    } catch (error: unknown) {
      if (controller.signal.aborted) {
        return;
      }
      if (error instanceof ApiError && error.code === "voice_not_ready") {
        void checkVoice();
      }
      finish(TRANSCRIBE_FAILED);
      return;
    }
    const order = heard.trim().slice(0, MAX_ORDER);
    if (order === "") {
      finish(NO_WORDS);
      return;
    }
    // The order is on its way: the voice listens again now, so the answer that comes on the
    // socket before the POST returns is spoken (D-107).
    const sent = ordersRef.current + 1;
    dispatch({ type: "order-sent", spoken: order });
    setPhase("idle");
    try {
      await api.postCommand(order);
    } catch (error: unknown) {
      showNotice(describeError(error), sent);
    }
  }, [api, checkVoice, clickEnd, dispatch, finish, setPhase, showNotice]);

  const start = useCallback(async (): Promise<void> => {
    if (phaseRef.current !== "idle") {
      return;
    }
    // A click takes the microphone: a listening for the phrase steps aside (plan 6B).
    clickStart();
    speakerRef.current?.stop();
    setNoticeState(null);
    const attempt = attemptRef.current + 1;
    attemptRef.current = attempt;
    setPhase("starting");
    let capture: Capture;
    try {
      capture = await audio.startCapture();
    } catch (error: unknown) {
      if (attempt === attemptRef.current) {
        finish(microphoneMessage(error));
      }
      return;
    }
    if (attempt !== attemptRef.current) {
      // Cancelled while the browser asked for the microphone: the recording is thrown away.
      capture.cancel();
      return;
    }
    captureRef.current = capture;
    setPhase("listening");
    setSeconds(0);
    const startedAt = Date.now();
    timers.current.tick = window.setInterval(() => {
      setSeconds(Math.floor((Date.now() - startedAt) / 1000));
    }, 1000);
    timers.current.autoSend = window.setTimeout(() => void send(), AUTO_SEND_MS);
  }, [audio, clickStart, finish, send, setPhase]);

  const cancel = useCallback((): void => {
    // Esc and ⓧ close a listening for the phrase or the follow-up first (plan 6B).
    if (cancelWake()) {
      return;
    }
    if (phaseRef.current === "starting") {
      attemptRef.current += 1;
      clickEnd();
      setPhase("idle");
      return;
    }
    if (phaseRef.current !== "listening") {
      return;
    }
    clearRecordingTimers();
    captureRef.current?.cancel();
    captureRef.current = null;
    finish(null);
  }, [cancelWake, clickEnd, finish, setPhase]);

  const stopSpeaking = useCallback((): void => {
    speakerRef.current?.stop();
    waitingRef.current?.silence();
    disarmWake();
  }, [disarmWake]);

  const showAllText = useCallback((): void => {
    speakerRef.current?.showAll();
  }, []);

  const toggleMuted = useCallback((): void => {
    const next = !mutedRef.current;
    mutedRef.current = next;
    setMutedState(next);
    writeMuted(next);
    if (next) {
      // Muting while the answer sounds cuts it: its end is no longer followed (plan 6B).
      if (speakingRef.current) {
        disarmWake();
      }
      speakerRef.current?.stop();
      waitingRef.current?.silence();
    }
  }, [disarmWake]);

  const toggleWake = useCallback((): void => {
    const next = !wakeOnRef.current;
    wakeOnRef.current = next;
    writeWakeOn(next);
    setWakeOn(next);
  }, []);

  const getLevel = useCallback(() => audio.level(), [audio]);

  // Keys: Space or Enter sends, Escape cancels or silences, while the voice is busy (D-107).
  const speaking = speech.phase !== "idle";
  const wakeOpen = wake.open;
  useLayoutEffect(() => {
    wakeOpenRef.current = wakeOpen;
  }, [wakeOpen]);
  useEffect(() => {
    const active = phase === "starting" || phase === "listening" || speaking || wakeOpen;
    if (!active) {
      return;
    }
    const onKey = (event: KeyboardEvent): void => {
      const action = voiceKeyAction({
        key: event.key,
        repeat: event.repeat,
        target: keyTargetOf(event.target),
        dialogOpen: document.querySelector('[role="dialog"]') !== null,
        phase: phaseRef.current,
        speaking,
        wakeOpen,
      });
      if (action === null) {
        return;
      }
      event.preventDefault();
      if (action === "send") {
        void send();
      } else if (action === "cancel") {
        cancel();
      } else {
        stopSpeaking();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
    };
  }, [phase, speaking, wakeOpen, send, cancel, stopSpeaking]);

  // Unmount: the microphone, the timers and the requests are released (also under StrictMode).
  useEffect(() => {
    return () => {
      clearRecordingTimers();
      captureRef.current?.cancel();
      captureRef.current = null;
      controllerRef.current?.abort();
      attemptRef.current += 1;
    };
  }, []);

  return {
    phase,
    speech,
    label,
    notice,
    seconds,
    muted,
    available,
    getLevel,
    start,
    send,
    cancel,
    stopSpeaking,
    showAllText,
    toggleMuted,
    wakeOn,
    wakeStatus,
    wakeIndicator: wake.indicator,
    wakeOpen,
    toggleWake,
    wakeResume: wake.resume,
  };
}
