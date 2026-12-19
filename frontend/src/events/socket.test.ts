import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const ignore = (): void => undefined;
import { RECONNECT, buildSocketUrl, createEventSocket, retryDelay, type SocketFactory } from "./socket";
import type { DashboardEvent } from "./schema";

class FakeSocket {
  static instances: FakeSocket[] = [];
  readonly url: string;
  closed = false;
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    FakeSocket.instances.push(this);
  }

  close(): void {
    this.closed = true;
  }

  open(): void {
    this.onopen?.();
  }

  receive(data: unknown): void {
    this.onmessage?.({ data });
  }

  drop(code: number): void {
    this.onclose?.({ code });
  }
}

const factory: SocketFactory = (url) => new FakeSocket(url) as unknown as ReturnType<SocketFactory>;

function latest(): FakeSocket {
  const socket = FakeSocket.instances.at(-1);
  if (!socket) throw new Error("no socket was created");
  return socket;
}

beforeEach(() => {
  FakeSocket.instances = [];
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("buildSocketUrl", () => {
  it("uses the page origin with the ws scheme and the token in the query", () => {
    expect(buildSocketUrl("http://127.0.0.1:8765", "tok en")).toBe(
      "ws://127.0.0.1:8765/ws?token=tok%20en",
    );
    expect(buildSocketUrl("https://example.test", "t")).toBe("wss://example.test/ws?token=t");
  });
});

describe("retryDelay", () => {
  it("doubles from the initial delay and stops at the cap", () => {
    expect(retryDelay(0)).toBe(RECONNECT.initialMs);
    expect(retryDelay(1)).toBe(RECONNECT.initialMs * 2);
    expect(retryDelay(50)).toBe(RECONNECT.maxMs);
  });
});

describe("createEventSocket", () => {
  it("connects to the URL with the token and reports open", () => {
    const states: string[] = [];
    createEventSocket({
      url: "ws://127.0.0.1:8765/ws?token=abc",
      onEvent: ignore,
      onState: (state) => states.push(state),
      createSocket: factory,
    });

    latest().open();

    expect(latest().url).toBe("ws://127.0.0.1:8765/ws?token=abc");
    expect(states).toEqual(["open"]);
  });

  it("reconnects with backoff after a drop", () => {
    const states: string[] = [];
    createEventSocket({
      url: "ws://x/ws?token=t",
      onEvent: ignore,
      onState: (state) => states.push(state),
      createSocket: factory,
    });
    latest().open();

    latest().drop(1006);
    expect(states.at(-1)).toBe("reconnecting");
    vi.advanceTimersByTime(RECONNECT.initialMs - 1);
    expect(FakeSocket.instances).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(FakeSocket.instances).toHaveLength(2);

    latest().drop(1006);
    vi.advanceTimersByTime(RECONNECT.initialMs * 2 - 1);
    expect(FakeSocket.instances).toHaveLength(2);
    vi.advanceTimersByTime(1);
    expect(FakeSocket.instances).toHaveLength(3);
  });

  it("does not reconnect after a close with code 1008 (token refused)", () => {
    const states: string[] = [];
    createEventSocket({
      url: "ws://x/ws?token=bad",
      onEvent: ignore,
      onState: (state) => states.push(state),
      createSocket: factory,
    });

    latest().drop(1008);
    vi.advanceTimersByTime(RECONNECT.maxMs * 2);

    expect(states).toEqual(["unauthorized"]);
    expect(FakeSocket.instances).toHaveLength(1);
  });

  it("passes parsed events and ignores malformed messages", () => {
    const received: DashboardEvent[] = [];
    createEventSocket({
      url: "ws://x/ws?token=t",
      onEvent: (event) => received.push(event),
      onState: ignore,
      createSocket: factory,
    });

    latest().receive("garbage");
    latest().receive(
      JSON.stringify({
        v: 1,
        type: "done",
        command_id: null,
        ts: "2026-12-19T15:00:00Z",
        payload: { session_id: null },
      }),
    );

    expect(received.map((event) => event.type)).toEqual(["done"]);
  });

  it("stops reconnecting once the caller closes it", () => {
    const socket = createEventSocket({
      url: "ws://x/ws?token=t",
      onEvent: ignore,
      onState: ignore,
      createSocket: factory,
    });

    latest().drop(1006);
    socket.close();
    vi.advanceTimersByTime(RECONNECT.maxMs * 2);

    expect(FakeSocket.instances).toHaveLength(1);
  });
});
