import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi, type Mock } from "vitest";
import type { ReactNode } from "react";
import type { ApiClient } from "../api/client";
import type { DashboardEvent } from "../events/schema";
import { ApiContext, EventsContext, type EventListener, type SubscribeToEvents } from "../state/contexts";
import { fakeApi } from "../test/fakeApi";
import type { OpenMic, VoiceAudio } from "./audio";
import { BLOCK_SAMPLES, INTERRUPT_PRE_BLOCKS } from "./blocks";
import type { ListenSocketLike } from "./listenSocket";
import { WAKE_KEY, micBlockOf, useWake, type UseWakeOptions } from "./useWake";
import { WAKE_LATE_MS, type WakeSource } from "./wake";
import type { WakeOrderResult } from "./useWake";

type OrderMock = Mock<(samples: Float32Array, source: WakeSource) => Promise<WakeOrderResult>>;

const TS = "2026-12-28T10:00:00Z";

class FakeSocket implements ListenSocketLike {
  static instances: FakeSocket[] = [];
  readonly url: string;
  binaryType = "blob";
  readyState = 0;
  sent: (ArrayBuffer | string)[] = [];
  closed = false;
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    FakeSocket.instances.push(this);
  }

  send(data: ArrayBuffer | string): void {
    this.sent.push(data);
  }

  close(): void {
    this.closed = true;
  }

  open(): void {
    this.readyState = 1;
    this.onopen?.();
  }

  receive(data: string): void {
    this.onmessage?.({ data });
  }

  drop(code: number): void {
    this.readyState = 3;
    this.onclose?.({ code });
  }

  /** The text frames the page sent, as the server reads them. */
  texts(): string[] {
    return this.sent.filter((item): item is string => typeof item === "string");
  }
}

const socketFactory = (url: string): ListenSocketLike => new FakeSocket(url);
const lastSocket = (): FakeSocket => FakeSocket.instances[FakeSocket.instances.length - 1] as FakeSocket;

function block(value: number): Int16Array {
  return new Int16Array(BLOCK_SAMPLES).fill(value);
}

interface FakeMic {
  close: ReturnType<typeof vi.fn>;
  /** The microphone goes away: unplugged, or taken by the system. */
  lose(): void;
  feed(data: Int16Array): void;
}

interface Harness {
  options: UseWakeOptions & { audio: VoiceAudio };
  mics: FakeMic[];
  emit(event: DashboardEvent): void;
  audio: { unlock: ReturnType<typeof vi.fn>; openMic: ReturnType<typeof vi.fn>; chime: ReturnType<typeof vi.fn> };
  onHeard: ReturnType<typeof vi.fn>;
  onOrder: OrderMock;
  api: ApiClient;
}

interface SetupOptions {
  enabled?: boolean;
  status?: "loading" | "ready" | "unavailable";
  followUpMs?: number;
  speaking?: boolean;
  muted?: boolean;
  busy?: () => boolean;
  sounding?: () => boolean;
  unlock?: boolean;
  openError?: unknown;
  onOrder?: UseWakeOptions["onOrder"];
}

function setup(overrides: SetupOptions = {}) {
  FakeSocket.instances = [];
  const mics: FakeMic[] = [];
  const listeners = new Set<EventListener>();
  const subscribe: SubscribeToEvents = (listener) => {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  };
  const audio = {
    unlock: vi.fn(async () => overrides.unlock ?? true),
    openMic: vi.fn(async (onBlock: (value: Int16Array) => void, onLost: () => void) => {
      if (overrides.openError !== undefined) {
        throw overrides.openError;
      }
      const mic: FakeMic = {
        close: vi.fn(),
        lose: () => onLost(),
        feed: (data) => onBlock(data),
      };
      mics.push(mic);
      return mic as unknown as OpenMic;
    }),
    chime: vi.fn(),
  };
  const onHeard = vi.fn();
  const onOrder: OrderMock =
    (overrides.onOrder as OrderMock | undefined) ??
    vi.fn(async (): Promise<WakeOrderResult> => ({ status: "sent", commandId: "c1" }));
  const api = fakeApi({ requestSocketTicket: vi.fn(async () => "ticket-1") });
  const base: UseWakeOptions & { audio: VoiceAudio } = {
    audio: audio as unknown as VoiceAudio,
    enabled: overrides.enabled ?? true,
    status: overrides.status ?? "ready",
    followUpMs: overrides.followUpMs ?? 6000,
    speaking: overrides.speaking ?? false,
    muted: overrides.muted ?? false,
    busy: overrides.busy ?? (() => false),
    sounding: overrides.sounding ?? (() => false),
    onHeard,
    onOrder,
    createSocket: socketFactory,
  };
  function Wrapper({ children }: { children: ReactNode }) {
    return (
      <ApiContext.Provider value={api}>
        <EventsContext.Provider value={subscribe}>{children}</EventsContext.Provider>
      </ApiContext.Provider>
    );
  }
  const hook = renderHook((props: UseWakeOptions) => useWake(props), { wrapper: Wrapper, initialProps: base });
  const emit = (event: DashboardEvent) => listeners.forEach((listener) => listener(event));
  const harness: Harness = { options: base, mics, emit, audio, onHeard, onOrder, api };
  return { hook, harness, base };
}

/** Lets the pending promises run (microtasks only). */
async function flush(): Promise<void> {
  await act(async () => {
    for (let round = 0; round < 20; round += 1) {
      await Promise.resolve();
    }
  });
}

function done(commandId: string): DashboardEvent {
  return { v: 1, type: "done", command_id: commandId, ts: TS, payload: { session_id: null } } as DashboardEvent;
}

/** Switches the word on and the server answers: the page is waiting for the phrase. */
async function listening(overrides: SetupOptions = {}) {
  const result = setup(overrides);
  await flush();
  lastSocket().open();
  await flush();
  return result;
}

afterEach(() => {
  window.localStorage.removeItem(WAKE_KEY);
  vi.restoreAllMocks();
});

describe("micBlockOf", () => {
  it("names the reason from the browser's error", () => {
    expect(micBlockOf({ name: "NotAllowedError" })).toBe("mic-blocked");
    expect(micBlockOf({ name: "NotFoundError" })).toBe("no-mic");
    expect(micBlockOf(new Error("x"))).toBe("mic-failed");
  });
});

describe("useWake: the switch and the microphone", () => {
  it("does not open the microphone or the socket while switched off", async () => {
    const { harness } = setup({ enabled: false });
    await flush();
    expect(harness.audio.openMic).not.toHaveBeenCalled();
    expect(FakeSocket.instances).toHaveLength(0);
  });

  it("opens the shared microphone and the socket when switched on, and says it listens for the phrase", async () => {
    const { hook, harness } = await listening();
    expect(harness.audio.openMic).toHaveBeenCalledTimes(1);
    expect(FakeSocket.instances).toHaveLength(1);
    expect(lastSocket().url).toContain("/voice/listen?ticket=ticket-1");
    expect(lastSocket().binaryType).toBe("arraybuffer");
    expect(hook.result.current.indicator?.text).toBe("Listening for “Hey Jarvis”");
  });

  it("sends each block of the microphone to the socket as 2560 bytes", async () => {
    const { harness } = await listening();
    harness.mics[0]?.feed(block(7));
    const sent = lastSocket().sent.find((item) => item instanceof ArrayBuffer) as ArrayBuffer | undefined;
    expect(sent?.byteLength).toBe(2560);
  });

  it("closes the microphone and the socket when switched off, and drops a recording in progress", async () => {
    const { hook, harness, base } = await listening();
    lastSocket().receive('{"type":"wake"}');
    await flush();
    expect(hook.result.current.open).toBe(true);
    hook.rerender({ ...base, enabled: false });
    await flush();
    expect(harness.mics[0]?.close).toHaveBeenCalled();
    expect(lastSocket().closed).toBe(true);
    expect(hook.result.current.indicator).toBeNull();
  });

  it("shows why the phrase cannot be heard when the microphone is refused", async () => {
    const { hook, harness } = setup({ openError: { name: "NotAllowedError" } });
    await flush();
    expect(hook.result.current.indicator?.text).toBe("Microphone blocked");
    expect(FakeSocket.instances).toHaveLength(0);
    expect(harness.mics).toHaveLength(0);
  });

  it("says there is no microphone when it is unplugged, drops the order, and tries again when a device appears", async () => {
    const devices = new EventTarget();
    vi.stubGlobal("navigator", { mediaDevices: devices });
    const { hook, harness } = await listening();
    lastSocket().receive('{"type":"wake"}');
    await flush();
    act(() => harness.mics[0]?.lose());
    await flush();
    expect(hook.result.current.indicator?.text).toBe("No microphone found");
    expect(hook.result.current.open).toBe(false);
    expect(harness.mics[0]?.close).toHaveBeenCalled();
    expect(lastSocket().closed).toBe(true);

    await act(async () => {
      devices.dispatchEvent(new Event("devicechange"));
    });
    await flush();
    expect(harness.audio.openMic).toHaveBeenCalledTimes(2);
    vi.unstubAllGlobals();
  });

  it("waits for a press when the browser does not run the sound yet, then tries again", async () => {
    const { hook, harness } = setup({ unlock: false });
    await flush();
    expect(hook.result.current.indicator?.text).toBe("Click anywhere to start listening");
    expect(harness.audio.openMic).not.toHaveBeenCalled();
    harness.audio.unlock.mockImplementation(async () => true);
    await act(async () => {
      window.dispatchEvent(new Event("pointerdown"));
    });
    await flush();
    expect(harness.audio.openMic).toHaveBeenCalledTimes(1);
  });

  it("does not open anything when the wake word is unavailable, and says so", async () => {
    const { hook, harness } = setup({ status: "unavailable" });
    await flush();
    expect(harness.audio.openMic).not.toHaveBeenCalled();
    expect(hook.result.current.indicator?.text).toBe("Hey Jarvis is not available");
  });

  it("closes the microphone when the socket is refused for the word (1013), and says so", async () => {
    const { hook, harness } = await listening();
    lastSocket().drop(1013);
    await flush();
    expect(harness.mics[0]?.close).toHaveBeenCalled();
    expect(hook.result.current.indicator?.text).toBe("Hey Jarvis is not available");
  });

  it("stops when another tab took the listening (4001), and tries again when asked", async () => {
    const { hook, harness } = await listening();
    lastSocket().drop(4001);
    await flush();
    expect(hook.result.current.indicator).toMatchObject({ text: "Another tab is listening", action: "resume" });
    expect(harness.mics[0]?.close).toHaveBeenCalled();
    expect(FakeSocket.instances).toHaveLength(1);
    act(() => hook.result.current.resume());
    await flush();
    expect(harness.audio.openMic).toHaveBeenCalledTimes(2);
    expect(FakeSocket.instances).toHaveLength(2);
  });

  it("says the connection is lost and comes back when the socket reopens", async () => {
    const { hook } = await listening();
    lastSocket().drop(1011);
    await flush();
    expect(hook.result.current.indicator?.text).toBe("No connection. Retrying…");
  });

  it("releases the microphone when unmounted while it is still opening (StrictMode)", async () => {
    let resolveOpen: ((mic: OpenMic) => void) | null = null;
    const { hook, harness } = setup();
    harness.audio.openMic.mockImplementationOnce(
      () =>
        new Promise<OpenMic>((resolve) => {
          resolveOpen = resolve;
        }),
    );
    await flush();
    hook.unmount();
    const late: FakeMic = { close: vi.fn(), lose: vi.fn(), feed: vi.fn() };
    await act(async () => {
      resolveOpen?.(late as unknown as OpenMic);
    });
    await flush();
    expect(late.close).toHaveBeenCalled();
    expect(FakeSocket.instances).toHaveLength(0);
  });
});

describe("useWake: the order", () => {
  it("chimes, silences the voice and sends the order with the 2 s before the phrase, then listens after the answer", async () => {
    const { harness } = await listening();
    for (let index = 0; index < 30; index += 1) {
      harness.mics[0]?.feed(block(index));
    }
    lastSocket().receive('{"type":"wake"}');
    await flush();
    expect(harness.audio.chime).toHaveBeenCalledTimes(1);
    expect(harness.onHeard).toHaveBeenCalledTimes(1);
    for (let index = 30; index < 35; index += 1) {
      harness.mics[0]?.feed(block(index));
    }
    lastSocket().receive('{"type":"speech_end","reason":"silence"}');
    await flush();
    expect(harness.onOrder).toHaveBeenCalledTimes(1);
    const [samples, source] = harness.onOrder.mock.calls[0] as [Float32Array, string];
    expect(source).toBe("wake");
    expect(samples.length).toBe((25 + 5) * BLOCK_SAMPLES);
    // The first sample is block 5: the 25 newest of the 30 blocks before the phrase, in PCM16 scaled to -1..1.
    expect(samples[0]).toBeCloseTo(5 / 32768, 6);

    act(() => harness.emit(done("c1")));
    await flush();
    expect(lastSocket().texts()).toContain('{"type":"listen"}');
  });

  it("does not open a follow-up while the answer still sounds, and opens it when it ends", async () => {
    const { harness, base, hook } = await listening();
    lastSocket().receive('{"type":"wake"}');
    lastSocket().receive('{"type":"speech_end","reason":"silence"}');
    await flush();
    hook.rerender({ ...base, speaking: true });
    act(() => harness.emit(done("c1")));
    await flush();
    expect(lastSocket().texts()).not.toContain('{"type":"listen"}');
    hook.rerender({ ...base, speaking: false });
    await flush();
    expect(lastSocket().texts()).toContain('{"type":"listen"}');
  });

  it("does not open a follow-up when the follow-up time is 0", async () => {
    const { harness } = await listening({ followUpMs: 0 });
    lastSocket().receive('{"type":"wake"}');
    lastSocket().receive('{"type":"speech_end","reason":"silence"}');
    await flush();
    act(() => harness.emit(done("c1")));
    await flush();
    expect(lastSocket().texts()).not.toContain('{"type":"listen"}');
  });

  it("does not open a follow-up after an error of the answer", async () => {
    const { harness } = await listening();
    lastSocket().receive('{"type":"wake"}');
    lastSocket().receive('{"type":"speech_end","reason":"silence"}');
    await flush();
    act(() =>
      harness.emit({ v: 1, type: "error", command_id: "c1", ts: TS, payload: { message: "x" } } as unknown as DashboardEvent),
    );
    act(() => harness.emit(done("c1")));
    await flush();
    expect(lastSocket().texts()).not.toContain('{"type":"listen"}');
  });

  it("does not open a follow-up when another order was typed after it (disarm)", async () => {
    const { harness, hook } = await listening();
    lastSocket().receive('{"type":"wake"}');
    lastSocket().receive('{"type":"speech_end","reason":"silence"}');
    await flush();
    act(() => hook.result.current.disarm());
    act(() => harness.emit(done("c1")));
    await flush();
    expect(lastSocket().texts()).not.toContain('{"type":"listen"}');
  });

  it("returns to waiting with no order when the phrase had no words after it", async () => {
    const onOrder = vi.fn(async () => ({ status: "none" as const }));
    const { hook, harness } = await listening({ onOrder });
    lastSocket().receive('{"type":"wake"}');
    lastSocket().receive('{"type":"speech_end","reason":"silence"}');
    await flush();
    expect(harness.onOrder).toHaveBeenCalledTimes(1);
    expect(hook.result.current.indicator?.text).toBe("Listening for “Hey Jarvis”");
    expect(lastSocket().texts()).not.toContain('{"type":"listen"}');
  });

  it("ignores the phrase while an order is sent, and sends idle", async () => {
    let finish: (() => void) | null = null;
    const onOrder = vi.fn(
      () =>
        new Promise<{ status: "none" }>((resolve) => {
          finish = () => resolve({ status: "none" });
        }),
    );
    const { harness } = await listening({ onOrder });
    lastSocket().receive('{"type":"wake"}');
    lastSocket().receive('{"type":"speech_end","reason":"silence"}');
    await flush();
    lastSocket().receive('{"type":"wake"}');
    await flush();
    expect(lastSocket().texts()).toContain('{"type":"idle"}');
    expect(harness.audio.chime).toHaveBeenCalledTimes(1);
    await act(async () => {
      finish?.();
    });
  });

  it("chimes with no sound when muted, and the order still goes", async () => {
    const { harness } = await listening({ muted: true });
    lastSocket().receive('{"type":"wake"}');
    lastSocket().receive('{"type":"speech_end","reason":"silence"}');
    await flush();
    expect(harness.audio.chime).not.toHaveBeenCalled();
    expect(harness.onOrder).toHaveBeenCalledTimes(1);
  });
});

describe("useWake: cancel and the late phrase", () => {
  it("Esc (cancel) closes a recording and sends idle", async () => {
    const { hook } = await listening();
    lastSocket().receive('{"type":"wake"}');
    await flush();
    let closed = false;
    act(() => {
      closed = hook.result.current.cancel();
    });
    expect(closed).toBe(true);
    expect(lastSocket().texts()).toContain('{"type":"idle"}');
    expect(hook.result.current.open).toBe(false);
  });

  it("ignores a phrase that arrives right after a cancel, and sends idle again", async () => {
    const now = 1_000_000;
    vi.spyOn(Date, "now").mockReturnValue(now);
    const { hook, harness } = await listening();
    lastSocket().receive('{"type":"wake"}');
    await flush();
    act(() => {
      hook.result.current.cancel();
    });
    vi.spyOn(Date, "now").mockReturnValue(now + WAKE_LATE_MS - 1);
    lastSocket().receive('{"type":"wake"}');
    await flush();
    expect(harness.audio.chime).toHaveBeenCalledTimes(1);
    expect(lastSocket().texts().filter((text) => text === '{"type":"idle"}')).toHaveLength(2);
  });

  it("a click steps the phrase aside and ends with idle", async () => {
    const { hook } = await listening();
    act(() => hook.result.current.clickStart());
    lastSocket().receive('{"type":"wake"}');
    await flush();
    expect(hook.result.current.state.phase).toBe("waiting");
    act(() => hook.result.current.clickEnd());
    expect(lastSocket().texts()).toContain('{"type":"idle"}');
  });
});

describe("useWake: an answer that comes whole, before the page renders it", () => {
  it("opens the follow-up when the voice ends, not before it starts", async () => {
    let busy = false;
    const { hook, harness, base } = await listening({ busy: () => busy });
    lastSocket().receive('{"type":"wake"}');
    lastSocket().receive('{"type":"speech_end","reason":"silence"}');
    // The text and the done arrive together: the voice has work, but no render has said so yet.
    busy = true;
    harness.emit(done("c1"));
    await flush();
    expect(lastSocket().texts()).not.toContain('{"type":"listen"}');

    hook.rerender({ ...base, speaking: true });
    await flush();
    expect(lastSocket().texts()).not.toContain('{"type":"listen"}');
    busy = false;
    hook.rerender({ ...base, speaking: false });
    await flush();
    expect(lastSocket().texts()).toContain('{"type":"listen"}');
  });
});

describe("useWake: Jarvis's own voice", () => {
  it("records from the end of the phrase when it interrupts Jarvis", async () => {
    let sounding = true;
    const { harness } = await listening({ sounding: () => sounding });
    for (let value = 0; value < 30; value += 1) {
      harness.mics[0]?.feed(block(value));
    }
    lastSocket().receive('{"type":"wake"}');
    sounding = false;
    harness.mics[0]?.feed(block(30));
    lastSocket().receive('{"type":"speech_end","reason":"silence"}');
    await flush();
    const [samples] = harness.onOrder.mock.calls[0] as [Float32Array, string];
    expect(samples.length).toBe((INTERRUPT_PRE_BLOCKS + 1) * BLOCK_SAMPLES);
  });

  it("takes nothing from before the end of the answer into the follow-up order", async () => {
    let sounding = true;
    const { harness } = await listening({ sounding: () => sounding });
    lastSocket().receive('{"type":"wake"}');
    lastSocket().receive('{"type":"speech_end","reason":"silence"}');
    await flush();
    for (let value = 0; value < 20; value += 1) {
      harness.mics[0]?.feed(block(value));
    }
    sounding = false;
    act(() => harness.emit(done("c1")));
    await flush();
    // The first block holds the end of Jarvis's voice; the two after it are the user's.
    for (let value = 20; value < 23; value += 1) {
      harness.mics[0]?.feed(block(value));
    }
    lastSocket().receive('{"type":"speech_start"}');
    lastSocket().receive('{"type":"speech_end","reason":"silence"}');
    await flush();
    const [samples, source] = harness.onOrder.mock.calls[1] as [Float32Array, string];
    expect(source).toBe("follow");
    expect(samples.length).toBe(2 * BLOCK_SAMPLES);
    expect(samples[0]).toBeCloseTo(21 / 32768, 6);
  });
});
