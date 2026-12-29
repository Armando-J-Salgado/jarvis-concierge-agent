/**
 * "Hey Jarvis" in the dashboard (plan 6B, § 6): keeps the shared microphone and the listening
 * WebSocket open while the switch is on, and runs the state machine of `wake.ts`. The server
 * decides when the phrase, the speech start and the speech end happen; this hook only carries out
 * the commands: it keeps 2 s of blocks, records an order, and hands it over to `onOrder`.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, type WakeAvailability } from "../api/client";
import { useApi, useDashboardEvents } from "../state/contexts";
import type { OpenMic, VoiceAudio } from "./audio";
import { blocksBefore, blocksToSamples, createBlockBuffer, LIMIT_BLOCKS, MAX_ORDER_BLOCKS, PRE_ROLL_BLOCKS, type BlockBuffer } from "./blocks";
import { createListenSocket, type ListenSocket, type ListenSocketLike, type ListenState } from "./listenSocket";
import {
  wakeIndicator,
  wakeInitial,
  wakeReduce,
  type ServerEvent,
  type WakeBlock,
  type WakeCommand,
  type WakeEvent,
  type WakeIndicator,
  type WakeSource,
  type WakeState,
} from "./wake";

/** The key of the "Hey Jarvis" switch in localStorage (plan 6B: it is remembered; off by default). */
export const WAKE_KEY = "jarvis.voice.wake";

/** What happened to an order that came from the microphone. */
export type WakeOrderResult = { status: "sent"; commandId: string } | { status: "none" };

export interface UseWakeOptions {
  audio: VoiceAudio;
  /** The switch: on or off. */
  enabled: boolean;
  /** GET /voice: `wake`. "unavailable" turns the switch off with the reason shown. */
  status: WakeAvailability;
  /** GET /voice: `wake_follow_up_ms`; 0 means no follow-up. */
  followUpMs: number;
  /** The voice is busy (preparing or speaking the answer): the answer's end waits for it. */
  speaking: boolean;
  /** The same, asked to the voice itself: `speaking` is one render late when an answer comes whole. */
  busy(): boolean;
  /** Jarvis sounds now (an answer or a waiting phrase): the microphone hears it. */
  sounding(): boolean;
  muted: boolean;
  /** The phrase was heard: the voice and the waiting sound stop. */
  onHeard(): void;
  /** Sends an order taken from the microphone (transcribed, and posted like a typed one). */
  onOrder(samples: Float32Array, source: WakeSource): Promise<WakeOrderResult>;
  /** Tests inject a socket; the dashboard uses the browser's WebSocket. */
  createSocket?: (url: string) => ListenSocketLike;
}

export interface UseWake {
  state: WakeState;
  indicator: WakeIndicator | null;
  /** A recording or the follow-up is open: Esc and ⓧ close it. */
  open: boolean;
  /** Closes the open listening (Esc, ⓧ) and sends idle. True when there was one. */
  cancel(): boolean;
  /** A click recording starts: the listening for the phrase steps aside. */
  clickStart(): void;
  clickEnd(): void;
  /** The answer that the follow-up waits for is no longer the one to follow (a new order, a cut). */
  disarm(): void;
  /** Tries again after another tab took the listening, or after a press when the sound was blocked. */
  resume(): void;
}

/** The microphone's reason when it cannot open, by the browser's error name. */
export function micBlockOf(error: unknown): WakeBlock {
  const name = typeof error === "object" && error !== null && "name" in error ? String(error.name) : "";
  if (name === "NotAllowedError") {
    return "mic-blocked";
  }
  if (name === "NotFoundError") {
    return "no-mic";
  }
  return "mic-failed";
}

/** An answer to an order from the microphone: its command, and whether its `done` has come. */
interface Pending {
  commandId: string;
  done: boolean;
}

/** The socket and the microphone that are open now. */
interface Live {
  socket: ListenSocket | null;
  mic: OpenMic | null;
}

const DONE_KEEP = 32;

export function useWake(options: UseWakeOptions): UseWake {
  const api = useApi();
  const subscribe = useDashboardEvents();
  const [state, setState] = useState<WakeState>(wakeInitial);
  const stateRef = useRef<WakeState>(wakeInitial());
  const optionsRef = useRef(options);
  const [attempt, setAttempt] = useState(0);
  const [tick, setTick] = useState(0);
  const live = useRef<Live>({ socket: null, mic: null });
  const ring = useRef<BlockBuffer>(createBlockBuffer(PRE_ROLL_BLOCKS));
  const order = useRef<BlockBuffer | null>(null);
  /** Whole blocks since Jarvis last sounded; -1 while it sounds. */
  const quiet = useRef(Infinity);
  const pending = useRef<Pending | null>(null);
  const doneIds = useRef<Set<string>>(new Set());
  const mounted = useRef(false);
  const dispatchRef = useRef<(event: WakeEvent) => void>(() => undefined);
  const runRef = useRef<(commands: WakeCommand[]) => void>(() => undefined);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  /** Sends the recorded order; the machine hears "sent" or "dropped", and the follow-up waits for the answer. */
  const finishOrder = (source: WakeSource, samples: Float32Array): void => {
    void (async () => {
      let result: WakeOrderResult;
      try {
        result = await optionsRef.current.onOrder(samples, source);
      } catch {
        result = { status: "none" };
      }
      if (!mounted.current) {
        return;
      }
      if (result.status === "sent") {
        pending.current = { commandId: result.commandId, done: doneIds.current.has(result.commandId) };
        dispatchRef.current({ type: "sent" });
        setTick((value) => value + 1);
      } else {
        pending.current = null;
        dispatchRef.current({ type: "dropped" });
      }
    })();
  };

  /** Carries out what the machine asks: the socket, the sound, the recording and the order. */
  const run = (commands: WakeCommand[]): void => {
    for (const command of commands) {
      switch (command.type) {
        case "listen":
          live.current.socket?.listen();
          break;
        case "idle":
          live.current.socket?.idle();
          break;
        case "chime":
          if (!optionsRef.current.muted) {
            optionsRef.current.audio.chime();
          }
          break;
        case "silence":
          optionsRef.current.onHeard();
          pending.current = null;
          break;
        case "record": {
          const recorded = createBlockBuffer(MAX_ORDER_BLOCKS);
          for (const block of ring.current.tail(blocksBefore(command.source, quiet.current))) {
            recorded.push(block);
          }
          order.current = recorded;
          break;
        }
        case "send": {
          const recorded = order.current;
          order.current = null;
          finishOrder(command.source, blocksToSamples(recorded?.tail(LIMIT_BLOCKS) ?? []));
          break;
        }
        case "drop":
          order.current = null;
          break;
      }
    }
  };

  const dispatch = useCallback((event: WakeEvent): void => {
    const step = wakeReduce(stateRef.current, event);
    stateRef.current = step.state;
    setState(step.state);
    runRef.current(step.commands);
  }, []);

  // The latest options and the dispatcher, for the callbacks that run later. Declared before the
  // effects that use them, so it runs first.
  useEffect(() => {
    optionsRef.current = options;
    dispatchRef.current = dispatch;
    runRef.current = run;
  });

  // The events of the page: the answer's `done` (or `error`) decides whether the follow-up opens.
  useEffect(() => {
    return subscribe((event) => {
      const id = event.command_id;
      if (id === null) {
        return;
      }
      if (event.type === "done") {
        doneIds.current.add(id);
        if (doneIds.current.size > DONE_KEEP) {
          doneIds.current = new Set([...doneIds.current].slice(-DONE_KEEP / 2));
        }
        if (pending.current?.commandId === id) {
          pending.current.done = true;
          setTick((value) => value + 1);
        }
      } else if (event.type === "error" && pending.current?.commandId === id) {
        pending.current = null;
        dispatchRef.current({ type: "disarm" });
      }
    });
  }, [subscribe]);

  // The follow-up opens when the answer has finished sounding by itself (never when it was cut).
  const speaking = options.speaking;
  useEffect(() => {
    const waiting = pending.current;
    if (waiting === null || !waiting.done || speaking || optionsRef.current.busy()) {
      return;
    }
    pending.current = null;
    dispatchRef.current({ type: "answer-ended" });
  }, [tick, speaking]);

  // The microphone and the socket live while the switch is on and the word is available. Each run
  // of this effect has its own flag, so a late step of an earlier run (StrictMode) does nothing.
  const { enabled, status } = options;
  useEffect(() => {
    let active = true;
    const held = live.current;
    const buffer = ring.current;
    const release = (): void => {
      held.socket?.close();
      held.socket = null;
      held.mic?.close();
      held.mic = null;
    };
    if (!enabled || status === "loading") {
      if (!enabled) {
        dispatchRef.current({ type: "disable" });
      }
      return () => {
        active = false;
      };
    }
    dispatchRef.current({ type: "enable" });
    if (status === "unavailable") {
      dispatchRef.current({ type: "block", block: "unavailable" });
      return () => {
        active = false;
      };
    }

    // Without a microphone, a device that appears tries again (a headset plugged back in).
    const devices = (navigator as { mediaDevices?: MediaDevices }).mediaDevices;
    let removeDevices: (() => void) | null = null;
    const retryOnDevice = (): void => {
      const onChange = (): void => {
        removeDevices?.();
        removeDevices = null;
        setAttempt((value) => value + 1);
      };
      removeDevices?.();
      devices?.addEventListener("devicechange", onChange);
      removeDevices = () => devices?.removeEventListener("devicechange", onChange);
    };

    let removeGesture: (() => void) | null = null;
    const onGesture = (): void => {
      removeGesture?.();
      removeGesture = null;
      setAttempt((value) => value + 1);
    };

    void (async () => {
      const running = await optionsRef.current.audio.unlock();
      if (!active) {
        return;
      }
      if (!running) {
        // The browser does not run the sound before a press: the first press on the page tries again.
        dispatchRef.current({ type: "block", block: "needs-click" });
        window.addEventListener("pointerdown", onGesture);
        window.addEventListener("keydown", onGesture);
        removeGesture = () => {
          window.removeEventListener("pointerdown", onGesture);
          window.removeEventListener("keydown", onGesture);
        };
        return;
      }
      let mic: OpenMic;
      try {
        mic = await optionsRef.current.audio.openMic(
          (block) => {
            ring.current.push(block);
            quiet.current = optionsRef.current.sounding() ? -1 : quiet.current + 1;
            order.current?.push(block);
            live.current.socket?.send(block.buffer as ArrayBuffer);
          },
          () => {
            if (active) {
              release();
              dispatchRef.current({ type: "block", block: "no-mic" });
              retryOnDevice();
            }
          },
        );
      } catch (error: unknown) {
        if (active) {
          const block = micBlockOf(error);
          dispatchRef.current({ type: "block", block });
          if (block !== "mic-blocked") {
            retryOnDevice();
          }
        }
        return;
      }
      if (!active) {
        mic.close();
        return;
      }
      held.mic = mic;
      const createSocket = optionsRef.current.createSocket;
      held.socket = createListenSocket({
        origin: window.location.origin,
        requestTicket: () => api.requestSocketTicket(),
        isRefused: (error) => error instanceof ApiError && error.status === 401,
        ...(createSocket !== undefined ? { createSocket } : {}),
        onEvent: (event: ServerEvent) => {
          if (active) {
            dispatchRef.current({ type: "server", event, at: Date.now() });
          }
        },
        onState: (next: ListenState) => {
          if (!active) {
            return;
          }
          if (next === "open") {
            dispatchRef.current({ type: "ready", followUpMs: optionsRef.current.followUpMs });
          } else if (next === "reconnecting") {
            dispatchRef.current({ type: "lost" });
          } else {
            // Another tab took it, or the server has no word: nothing listens now, so the microphone closes.
            release();
            dispatchRef.current({ type: "block", block: next === "replaced" ? "other-tab" : next === "unauthorized" ? "expired" : "unavailable" });
          }
        },
      });
    })();

    return () => {
      active = false;
      removeGesture?.();
      removeDevices?.();
      release();
      buffer.clear();
      order.current = null;
    };
    // The socket and the microphone follow the switch, the availability of the word and a retry.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, status, attempt]);

  const cancel = useCallback((): boolean => {
    const current = stateRef.current;
    if (current.phase !== "recording" && current.phase !== "following") {
      return false;
    }
    pending.current = null;
    dispatch({ type: "cancel", at: Date.now() });
    return true;
  }, [dispatch]);

  const clickStart = useCallback((): void => {
    pending.current = null;
    dispatch({ type: "click-start" });
  }, [dispatch]);

  const clickEnd = useCallback((): void => {
    dispatch({ type: "click-end" });
  }, [dispatch]);

  const disarm = useCallback((): void => {
    pending.current = null;
    dispatch({ type: "disarm" });
  }, [dispatch]);

  const resume = useCallback((): void => {
    setAttempt((value) => value + 1);
  }, []);

  return {
    state,
    indicator: wakeIndicator(state),
    open: (state.phase === "recording" || state.phase === "following") && !state.clicking,
    cancel,
    clickStart,
    clickEnd,
    disarm,
    resume,
  };
}

/** The switch's saved choice: "1" is on; anything else, or no storage, is off. */
export function readWakeOn(): boolean {
  try {
    return window.localStorage.getItem(WAKE_KEY) === "1";
  } catch {
    return false;
  }
}

export function writeWakeOn(on: boolean): void {
  try {
    if (on) {
      window.localStorage.setItem(WAKE_KEY, "1");
    } else {
      window.localStorage.removeItem(WAKE_KEY);
    }
  } catch {
    // No storage: the choice holds for this page only.
  }
}
