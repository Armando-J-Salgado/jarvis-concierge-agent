import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useReducer, type Dispatch, type ReactNode } from "react";
import { ApiError, type ApiClient } from "../api/client";
import type { DashboardEvent } from "../events/schema";
import { ApiContext, DashboardContext, EventsContext, type EventListener, type SubscribeToEvents } from "../state/contexts";
import { dashboardReducer, initialState, type DashboardAction } from "../state/reducer";
import { fakeApi } from "../test/fakeApi";
import type { Capture, VoiceAudio } from "./audio";
import { UNAVAILABLE_NOTICE } from "./speaker";
import { PHRASES } from "./phrases";
import { WAKE_KEY } from "./useWake";
import { AUTO_SEND_MS, MAX_ORDER, MIC_BLOCKED, MIC_FAILED, MIC_MISSING, MUTED_KEY, NO_WORDS, TRANSCRIBE_FAILED, availabilityMessage, useVoice } from "./useVoice";

const TS = "2026-12-23T15:00:00Z";

function capture(samples = new Float32Array(1600).fill(0.1)): Capture & { stop: ReturnType<typeof vi.fn>; cancel: ReturnType<typeof vi.fn> } {
  return { stop: vi.fn(async () => samples), cancel: vi.fn() } as unknown as Capture & {
    stop: ReturnType<typeof vi.fn>;
    cancel: ReturnType<typeof vi.fn>;
  };
}

/** Audio that holds each clip until the speaker aborts it; every clip is one second long. */
function fakeAudio(recording: Capture = capture()): VoiceAudio & { recording: Capture } {
  return {
    recording,
    unlock: vi.fn(async () => true),
    startCapture: vi.fn(async () => recording),
    decode: vi.fn(async () => ({ seconds: 1 })),
    now: vi.fn(() => 0),
    schedule: vi.fn((_clip: unknown, _when: number, signal: AbortSignal) => new Promise<void>((resolve) => signal.addEventListener("abort", () => resolve()))),
    level: vi.fn(() => 0.5),
    pulse: vi.fn(() => ({ start: vi.fn(), stop: vi.fn() })),
  } as unknown as VoiceAudio & { recording: Capture };
}

/** The requests to the voice for the answer's text: the waiting phrases are asked for too (D-121). */
function answerSpeaks(api: ApiClient): unknown[][] {
  const phrases = new Set<unknown>(Object.values(PHRASES));
  return vi.mocked(api.speak).mock.calls.filter(([text]) => !phrases.has(text));
}

function done(): DashboardEvent {
  return { v: 1, type: "done", command_id: "c1", ts: TS, payload: { session_id: null } } as DashboardEvent;
}

function setup(options: { api?: ApiClient; audio?: VoiceAudio } = {}) {
  const api = options.api ?? fakeApi({ getVoice: vi.fn(async () => ({ status: "ready" as const, reason: null })) });
  const audio = options.audio ?? fakeAudio();
  const listeners = new Set<EventListener>();
  const subscribe: SubscribeToEvents = (listener) => {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  };
  const dispatchRef: { current: Dispatch<DashboardAction> | null } = { current: null };
  function Wrapper({ children }: { children: ReactNode }) {
    const [state, dispatch] = useReducer(dashboardReducer, initialState("open"));
    dispatchRef.current = dispatch;
    return (
      <ApiContext.Provider value={api}>
        <DashboardContext.Provider value={{ state, dispatch }}>
          <EventsContext.Provider value={subscribe}>{children}</EventsContext.Provider>
        </DashboardContext.Provider>
      </ApiContext.Provider>
    );
  }
  const hook = renderHook(() => useVoice({ audio }), { wrapper: Wrapper });
  const emit = (event: DashboardEvent) => listeners.forEach((listener) => listener(event));
  return { api, audio, hook, emit, dispatchRef };
}

function text(delta: string): DashboardEvent {
  return { v: 1, type: "text", command_id: "c1", ts: TS, payload: { delta } } as DashboardEvent;
}

/** Lets the pending promises run. Microtasks only, so fake timers stay frozen. */
async function flush(): Promise<void> {
  await act(async () => {
    for (let i = 0; i < 30; i += 1) {
      await Promise.resolve();
    }
  });
}

afterEach(() => {
  vi.useRealTimers();
  window.localStorage.clear();
});

describe("useVoice: the state of the voice", () => {
  it("reads GET /voice on mount and asks again every 2 s while it loads", async () => {
    vi.useFakeTimers();
    const getVoice = vi
      .fn<() => Promise<{ status: "loading" | "ready"; reason: string | null }>>()
      .mockResolvedValueOnce({ status: "loading", reason: null })
      .mockResolvedValueOnce({ status: "ready", reason: null });
    const { hook } = setup({ api: fakeApi({ getVoice }) });
    await flush();
    expect(hook.result.current.available.status).toBe("loading");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });

    expect(getVoice).toHaveBeenCalledTimes(2);
    expect(hook.result.current.available.status).toBe("ready");
  });

  it("reads an unreachable voice as unavailable", async () => {
    const { hook } = setup({ api: fakeApi({ getVoice: vi.fn(async () => Promise.reject(new Error("down"))) }) });

    await waitFor(() => expect(hook.result.current.available.status).toBe("unavailable"));
  });

  it("explains why the voice is off, in English", () => {
    expect(availabilityMessage({ status: "loading", reason: null })).toBe("Voice loading…");
    expect(availabilityMessage({ status: "unavailable", reason: "models_missing" })).toBe(
      "Voice is off: the voice models are not installed. Type your order.",
    );
    expect(availabilityMessage({ status: "unavailable", reason: "load_failed" })).toBe(
      "Voice is off: the voice models could not load. Type your order.",
    );
    expect(availabilityMessage({ status: "ready", reason: null })).toBeNull();
  });
});

describe("useVoice: recording and sending an order", () => {
  it("records, then sends the transcribed order through POST /command", async () => {
    const { api, hook } = setup();
    await flush();

    await act(() => hook.result.current.start());
    expect(hook.result.current.phase).toBe("listening");
    await act(() => hook.result.current.send());

    expect(api.transcribe).toHaveBeenCalledTimes(1);
    const [wav] = vi.mocked(api.transcribe).mock.calls[0] ?? [];
    expect(wav).toBeInstanceOf(ArrayBuffer);
    expect(api.postCommand).toHaveBeenCalledWith("open my mail");
    expect(hook.result.current.phase).toBe("idle");
  });

  it("sends once when send is pressed twice", async () => {
    const { api, hook } = setup();
    await flush();
    await act(() => hook.result.current.start());

    await act(async () => {
      void hook.result.current.send();
      void hook.result.current.send();
    });

    expect(api.transcribe).toHaveBeenCalledTimes(1);
    expect(api.postCommand).toHaveBeenCalledTimes(1);
  });

  it("sends itself after 30 s", async () => {
    vi.useFakeTimers();
    const { api, hook } = setup();
    await flush();
    await act(() => hook.result.current.start());

    await act(async () => {
      await vi.advanceTimersByTimeAsync(AUTO_SEND_MS);
    });

    expect(api.transcribe).toHaveBeenCalledTimes(1);
  });

  it("counts the seconds recorded", async () => {
    vi.useFakeTimers();
    const { hook } = setup();
    await flush();
    await act(() => hook.result.current.start());

    await act(async () => {
      await vi.advanceTimersByTimeAsync(7000);
    });

    expect(hook.result.current.seconds).toBe(7);
  });

  it("cancels with no transcription when cancel is pressed while the browser asks for the microphone", async () => {
    let grant: (value: Capture) => void = () => undefined;
    const late = new Promise<Capture>((resolve) => {
      grant = resolve;
    });
    const audio = fakeAudio();
    audio.startCapture = vi.fn(() => late);
    const { api, hook } = setup({ audio });
    await flush();

    let starting: Promise<void> = Promise.resolve();
    act(() => {
      starting = hook.result.current.start();
    });
    expect(hook.result.current.phase).toBe("starting");
    act(() => hook.result.current.cancel());
    expect(hook.result.current.phase).toBe("idle");
    const recording = capture();
    await act(async () => {
      grant(recording);
      await starting;
    });

    expect(recording.cancel).toHaveBeenCalledTimes(1);
    expect(api.transcribe).not.toHaveBeenCalled();
    expect(hook.result.current.phase).toBe("idle");
  });

  it("cancels a recording without sending it", async () => {
    const audio = fakeAudio();
    const { api, hook } = setup({ audio });
    await flush();
    await act(() => hook.result.current.start());

    act(() => hook.result.current.cancel());

    expect(audio.recording.cancel).toHaveBeenCalledTimes(1);
    expect(api.transcribe).not.toHaveBeenCalled();
    expect(hook.result.current.phase).toBe("idle");
  });

  it("sends with Space and cancels with Escape while recording", async () => {
    const { api, hook } = setup();
    await flush();
    await act(() => hook.result.current.start());

    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: " " }));
    });
    await flush();
    expect(api.postCommand).toHaveBeenCalledTimes(1);

    await act(() => hook.result.current.start());
    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    });
    await flush();
    expect(api.transcribe).toHaveBeenCalledTimes(1);
  });

  it("releases the microphone when the page goes away while recording", async () => {
    const audio = fakeAudio();
    const { hook } = setup({ audio });
    await flush();
    await act(() => hook.result.current.start());

    hook.unmount();

    expect(audio.recording.cancel).toHaveBeenCalled();
  });
});

describe("useVoice: notices", () => {
  it.each([
    ["NotAllowedError", MIC_BLOCKED],
    ["NotFoundError", MIC_MISSING],
    ["SecurityError", MIC_FAILED],
  ])("gives the notice for a microphone that fails with %s, and stays in text", async (name, message) => {
    const audio = fakeAudio();
    audio.startCapture = vi.fn(async () => {
      throw new DOMException("refused", name);
    });
    const { hook } = setup({ audio });
    await flush();

    await act(() => hook.result.current.start());

    expect(hook.result.current.notice).toBe(message);
    expect(hook.result.current.phase).toBe("idle");
  });

  it("says Jarvis heard no words when the recording is empty", async () => {
    const audio = fakeAudio(capture(new Float32Array(0)));
    const { api, hook } = setup({ audio });
    await flush();
    await act(() => hook.result.current.start());

    await act(() => hook.result.current.send());

    expect(api.transcribe).not.toHaveBeenCalled();
    expect(hook.result.current.notice).toBe(NO_WORDS);
  });

  it("says no words when the transcription is blank", async () => {
    const { api, hook } = setup({
      api: fakeApi({ transcribe: vi.fn(async () => "   ") }),
    });
    await flush();
    await act(() => hook.result.current.start());

    await act(() => hook.result.current.send());

    expect(api.postCommand).not.toHaveBeenCalled();
    expect(hook.result.current.notice).toBe(NO_WORDS);
  });

  it("says the recording could not be transcribed when the backend refuses it", async () => {
    const { hook } = setup({
      api: fakeApi({ transcribe: vi.fn(async () => Promise.reject(new ApiError(400, "HTTP 400", "invalid_audio"))) }),
    });
    await flush();
    await act(() => hook.result.current.start());

    await act(() => hook.result.current.send());

    expect(hook.result.current.notice).toBe(TRANSCRIBE_FAILED);
  });

  it("shows the words of an order the server refused, with its message", async () => {
    const { hook } = setup({
      api: fakeApi({ postCommand: vi.fn(async () => Promise.reject(new ApiError(503, "Server busy"))) }),
    });
    await flush();
    await act(() => hook.result.current.start());

    await act(() => hook.result.current.send());

    expect(hook.result.current.notice).toBe("Server busy");
  });

  it("caps an order at 4000 characters", async () => {
    const long = "a".repeat(MAX_ORDER + 50);
    const { api, hook } = setup({ api: fakeApi({ transcribe: vi.fn(async () => long) }) });
    await flush();
    await act(() => hook.result.current.start());

    await act(() => hook.result.current.send());

    expect(vi.mocked(api.postCommand).mock.calls[0]?.[0]).toHaveLength(MAX_ORDER);
  });
});

describe("useVoice: speaking", () => {
  it("holds the text while the answer is prepared, speaks it, and cuts it when a new order is sent", async () => {
    const audio = fakeAudio();
    const { api, hook, emit, dispatchRef } = setup({ audio });
    await flush();

    act(() => emit(text("Hello there.")));
    await flush();
    expect(hook.result.current.speech).toEqual({ phase: "preparing", pieces: [], current: -1, full: false, lagging: false, offerFull: false });

    act(() => emit(done()));
    await flush();
    expect(api.speak).toHaveBeenCalledWith("Hello there.", expect.any(AbortSignal));
    expect(hook.result.current.speech.phase).toBe("speaking");

    const playSignal = vi.mocked(audio.schedule).mock.calls[0]?.[2];
    act(() => dispatchRef.current?.({ type: "order-sent", spoken: null }));
    await flush();

    expect(playSignal?.aborted).toBe(true);
    expect(hook.result.current.speech.phase).toBe("idle");
  });

  it("stops speaking when asked, and speaks nothing more of that answer", async () => {
    const { api, hook, emit } = setup();
    await flush();
    act(() => emit(text("One. Two. Three.")));
    act(() => emit(done()));
    await flush();

    act(() => hook.result.current.stopSpeaking());
    act(() => emit(text(" Four.")));
    await flush();

    expect(answerSpeaks(api)).toHaveLength(1);
    expect(hook.result.current.speech.full).toBe(true);
  });

  it("does not speak while the user records", async () => {
    const { api, hook, emit } = setup();
    await flush();
    await act(() => hook.result.current.start());

    act(() => emit(text("Ignored.")));
    act(() => emit(done()));
    await flush();

    expect(answerSpeaks(api)).toHaveLength(0);
  });

  it("silences the voice and remembers it, and does not crash without storage", async () => {
    const { api, hook, emit } = setup();
    await flush();
    act(() => hook.result.current.toggleMuted());
    expect(window.localStorage.getItem(MUTED_KEY)).toBe("1");

    act(() => emit(text("Quiet.")));
    act(() => emit(done()));
    await flush();

    expect(answerSpeaks(api)).toHaveLength(0);
  });

  it("reads the silence back from storage, and survives storage that throws", async () => {
    window.localStorage.setItem(MUTED_KEY, "1");
    const { hook } = setup();
    expect(hook.result.current.muted).toBe(true);
    hook.unmount();

    const spy = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("full");
    });
    const second = setup();
    expect(() => act(() => second.hook.result.current.toggleMuted())).not.toThrow();
    spy.mockRestore();
  });

  it("speaks the answer of a later order even after an earlier one was silenced", async () => {
    const { api, hook, emit } = setup();
    await flush();
    act(() => hook.result.current.toggleMuted());
    act(() => hook.result.current.toggleMuted());

    act(() => emit(text("Back.")));
    act(() => emit(done()));
    await flush();

    expect(api.speak).toHaveBeenCalledWith("Back.", expect.any(AbortSignal));
  });
});

describe("useVoice: the page", () => {
  it("reads the voice state again when a voice refusal comes, and says it cannot speak", async () => {
    const getVoice = vi
      .fn<() => Promise<{ status: "loading" | "ready" | "unavailable"; reason: string | null }>>()
      .mockResolvedValue({ status: "ready", reason: null });
    const api = fakeApi({
      getVoice,
      speak: vi.fn(async () => Promise.reject(new ApiError(503, "HTTP 503", "voice_not_ready"))),
    });
    const { hook, emit } = setup({ api });
    await flush();
    getVoice.mockClear();

    act(() => emit(text("Hi there.")));
    act(() => emit(done()));
    await flush();

    expect(getVoice).toHaveBeenCalled();
    expect(hook.result.current.notice).toBe(UNAVAILABLE_NOTICE);
  });
});

describe("useVoice: the answer while the order is posted", () => {
  it("speaks an answer that arrives before postCommand resolves", async () => {
    let accept: () => void = () => undefined;
    const posting = new Promise<{ command_id: string; position: number }>((resolve) => {
      accept = () => resolve({ command_id: "c1", position: 1 });
    });
    const { api, hook, emit } = setup({ api: fakeApi({ postCommand: vi.fn(() => posting) }) });
    await flush();
    await act(() => hook.result.current.start());

    act(() => {
      void hook.result.current.send();
    });
    await flush();
    expect(hook.result.current.phase).toBe("idle");
    act(() => emit(text("Answer here.")));
    act(() => emit(done()));
    await flush();

    expect(api.speak).toHaveBeenCalledWith("Answer here.", expect.any(AbortSignal));
    await act(async () => {
      accept();
      await posting;
    });
  });
});

describe("useVoice: notices end with the next order", () => {
  it("clears a notice when a typed order or the summary is sent", async () => {
    const { hook, dispatchRef } = setup({
      api: fakeApi({ transcribe: vi.fn(async () => Promise.reject(new ApiError(400, "HTTP 400", "invalid_audio"))) }),
    });
    await flush();
    await act(() => hook.result.current.start());
    await act(() => hook.result.current.send());
    expect(hook.result.current.notice).toBe(TRANSCRIBE_FAILED);

    act(() => dispatchRef.current?.({ type: "order-sent", spoken: null }));
    expect(hook.result.current.notice).toBeNull();

    await act(() => hook.result.current.start());
    await act(() => hook.result.current.send());
    expect(hook.result.current.notice).toBe(TRANSCRIBE_FAILED);
    act(() => dispatchRef.current?.({ type: "summary-starting" }));
    expect(hook.result.current.notice).toBeNull();
  });
});

interface WakeSocket {
  sent: unknown[];
  onopen: (() => void) | null;
  onmessage: ((event: { data: unknown }) => void) | null;
}

/** The voice with "Hey Jarvis" on: the sockets it opens, and what the server says through the first. */
async function setupWake(voice: { status?: "ready" | "unavailable"; heard?: string } = {}) {
  window.localStorage.setItem(WAKE_KEY, "1");
  const sockets: WakeSocket[] = [];
  vi.stubGlobal(
    "WebSocket",
    class implements WakeSocket {
      readyState = 1;
      binaryType = "";
      sent: unknown[] = [];
      onopen: (() => void) | null = null;
      onmessage: ((event: { data: unknown }) => void) | null = null;
      onclose: (() => void) | null = null;
      constructor() {
        sockets.push(this);
      }
      send(data: unknown): void {
        this.sent.push(data);
      }
      close(): void {
        return undefined;
      }
    },
  );
  const audio = Object.assign(fakeAudio(), { openMic: vi.fn(async () => ({ close: vi.fn() })), chime: vi.fn() });
  const heard = voice.heard;
  const api = fakeApi({
    getVoice: vi.fn(async () => ({ status: voice.status ?? ("ready" as const), reason: null, wake: "ready" as const, wakeFollowUpMs: 6000 })),
    requestSocketTicket: vi.fn(async () => "t"),
    ...(heard !== undefined ? { transcribe: vi.fn(async () => heard) } : {}),
  });
  const made = setup({ api, audio });
  await flush();
  act(() => sockets[0]?.onopen?.());
  const server = (data: string): void => act(() => sockets[0]?.onmessage?.({ data }));
  /** An order with the phrase, sent and answered with no voice: the follow-up opens. */
  const followUp = async (): Promise<void> => {
    server('{"type":"wake"}');
    server('{"type":"speech_end","reason":"silence"}');
    await flush();
    act(() => made.emit(done()));
    await flush();
  };
  return { ...made, audio, sockets, server, followUp };
}

describe("useVoice: \"Hey Jarvis\" and the rest of the voice", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows an answer that comes while an order is taken, and does not speak it; the next one is spoken", async () => {
    const { api, hook, emit, server } = await setupWake();
    server('{"type":"wake"}');
    expect(hook.result.current.wakeOpen).toBe(true);

    act(() => emit({ ...text("The old answer, from the order before this one. "), command_id: "old" } as DashboardEvent));
    act(() => emit({ ...done(), command_id: "old" } as DashboardEvent));
    await flush();
    expect(answerSpeaks(api)).toHaveLength(0);
    expect(hook.result.current.speech.full).toBe(true);

    server('{"type":"speech_end","reason":"silence"}');
    await flush();
    act(() => emit(text("The new answer, long enough to be a piece of its own. ")));
    act(() => emit(done()));
    await flush();
    expect(answerSpeaks(api)).toHaveLength(1);
  });

  it("closes the follow-up when an order is typed, and speaks its answer", async () => {
    const { api, hook, emit, sockets, dispatchRef, followUp } = await setupWake();
    await followUp();
    expect(hook.result.current.wakeOpen).toBe(true);

    act(() => dispatchRef.current?.({ type: "order-sent", spoken: null }));
    await flush();
    expect(hook.result.current.wakeOpen).toBe(false);
    expect(sockets[0]?.sent).toContain('{"type":"idle"}');

    act(() => emit({ ...text("The answer to the typed order, which must be spoken. "), command_id: "typed" } as DashboardEvent));
    act(() => emit({ ...done(), command_id: "typed" } as DashboardEvent));
    await flush();
    expect(answerSpeaks(api)).toHaveLength(1);
  });

  it("takes the phrase off a follow-up order too", async () => {
    const { api, server, followUp } = await setupWake({ heard: "Hey Jarvis, open my mail." });
    await followUp();
    server('{"type":"speech_start"}');
    server('{"type":"speech_end","reason":"silence"}');
    await flush();
    expect(vi.mocked(api.postCommand).mock.calls).toEqual([["open my mail."], ["open my mail."]]);
  });

  it("does not listen for the phrase when the voice cannot transcribe an order", async () => {
    const { audio, hook } = await setupWake({ status: "unavailable" });
    expect(audio.openMic).not.toHaveBeenCalled();
    expect(hook.result.current.wakeStatus).toBe("unavailable");
  });
});
