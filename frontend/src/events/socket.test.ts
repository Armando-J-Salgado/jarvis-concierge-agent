import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RECONNECT, buildSocketUrl, createEventSocket, retryDelay, type SocketFactory } from "./socket";
import type { DashboardEvent } from "./schema";

const ignore = (): void => undefined;
const TOKEN = "secret-token-value";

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

/** Lets the pending ticket request settle (a promise, not a timer). */
const flush = async (): Promise<void> => {
  await vi.advanceTimersByTimeAsync(0);
};

function latest(): FakeSocket {
  const socket = FakeSocket.instances.at(-1);
  if (!socket) throw new Error("no socket was created");
  return socket;
}

/** A requestTicket that hands out t1, t2, … one per call. */
function counterTickets() {
  let n = 0;
  return vi.fn(async () => {
    n += 1;
    return `t${n}`;
  });
}

beforeEach(() => {
  FakeSocket.instances = [];
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("buildSocketUrl", () => {
  it("uses the page origin with the ws scheme and the ticket in the query", () => {
    expect(buildSocketUrl("http://127.0.0.1:8765", "tic ket")).toBe(
      "ws://127.0.0.1:8765/ws?ticket=tic%20ket",
    );
    expect(buildSocketUrl("https://example.test", "t")).toBe("wss://example.test/ws?ticket=t");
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
  it("asks for a ticket and connects with it, then reports open", async () => {
    const states: string[] = [];
    createEventSocket({
      origin: "http://127.0.0.1:8765",
      onEvent: ignore,
      onState: (state) => states.push(state),
      createSocket: factory,
      requestTicket: counterTickets(),
      isRefused: () => false,
    });
    await flush();

    latest().open();

    expect(latest().url).toBe("ws://127.0.0.1:8765/ws?ticket=t1");
    expect(states).toEqual(["open"]);
  });

  it("asks for a new ticket before every attempt and never puts the token in a URL", async () => {
    const requestTicket = counterTickets();
    createEventSocket({
      origin: "http://127.0.0.1:8765",
      onEvent: ignore,
      onState: ignore,
      createSocket: factory,
      requestTicket,
      isRefused: () => false,
    });
    await flush();
    latest().drop(1006);
    await vi.advanceTimersByTimeAsync(RECONNECT.initialMs);

    expect(requestTicket).toHaveBeenCalledTimes(2);
    expect(FakeSocket.instances.map((socket) => socket.url)).toEqual([
      "ws://127.0.0.1:8765/ws?ticket=t1",
      "ws://127.0.0.1:8765/ws?ticket=t2",
    ]);
    expect(FakeSocket.instances.some((socket) => socket.url.includes(TOKEN))).toBe(false);
  });

  it("reconnects with backoff after a drop", async () => {
    const states: string[] = [];
    createEventSocket({
      origin: "http://x",
      onEvent: ignore,
      onState: (state) => states.push(state),
      createSocket: factory,
      requestTicket: counterTickets(),
      isRefused: () => false,
    });
    await flush();
    latest().open();

    latest().drop(1006);
    expect(states.at(-1)).toBe("reconnecting");
    await vi.advanceTimersByTimeAsync(RECONNECT.initialMs - 1);
    expect(FakeSocket.instances).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(1);
    expect(FakeSocket.instances).toHaveLength(2);

    latest().drop(1006);
    await vi.advanceTimersByTimeAsync(RECONNECT.initialMs * 2 - 1);
    expect(FakeSocket.instances).toHaveLength(2);
    await vi.advanceTimersByTimeAsync(1);
    expect(FakeSocket.instances).toHaveLength(3);
  });

  it("does not reconnect after a close with code 1008 (ticket or token refused)", async () => {
    const states: string[] = [];
    createEventSocket({
      origin: "http://x",
      onEvent: ignore,
      onState: (state) => states.push(state),
      createSocket: factory,
      requestTicket: counterTickets(),
      isRefused: () => false,
    });
    await flush();

    latest().drop(1008);
    await vi.advanceTimersByTimeAsync(RECONNECT.maxMs * 2);

    expect(states).toEqual(["unauthorized"]);
    expect(FakeSocket.instances).toHaveLength(1);
  });

  it("stops with unauthorized when the ticket request is refused, and does not retry", async () => {
    const states: string[] = [];
    const requestTicket = vi.fn(async () => {
      throw new Error("401");
    });
    createEventSocket({
      origin: "http://x",
      onEvent: ignore,
      onState: (state) => states.push(state),
      createSocket: factory,
      requestTicket,
      isRefused: () => true,
    });
    await vi.advanceTimersByTimeAsync(RECONNECT.maxMs * 2);

    expect(states).toEqual(["unauthorized"]);
    expect(requestTicket).toHaveBeenCalledTimes(1);
    expect(FakeSocket.instances).toHaveLength(0);
  });

  it("keeps the backoff when the ticket request fails for a network reason", async () => {
    const states: string[] = [];
    const requestTicket = vi
      .fn<() => Promise<string>>()
      .mockRejectedValueOnce(new TypeError("network down"))
      .mockResolvedValueOnce("t2");
    createEventSocket({
      origin: "http://x",
      onEvent: ignore,
      onState: (state) => states.push(state),
      createSocket: factory,
      requestTicket,
      isRefused: () => false,
    });
    await flush();

    expect(states).toEqual(["reconnecting"]);
    expect(FakeSocket.instances).toHaveLength(0);
    await vi.advanceTimersByTimeAsync(RECONNECT.initialMs);
    expect(requestTicket).toHaveBeenCalledTimes(2);
    expect(latest().url).toBe("ws://x/ws?ticket=t2");
  });

  it("passes parsed events and ignores malformed messages", async () => {
    const received: DashboardEvent[] = [];
    createEventSocket({
      origin: "http://x",
      onEvent: (event) => received.push(event),
      onState: ignore,
      createSocket: factory,
      requestTicket: counterTickets(),
      isRefused: () => false,
    });
    await flush();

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

  it("stops reconnecting once the caller closes it", async () => {
    const socket = createEventSocket({
      origin: "http://x",
      onEvent: ignore,
      onState: ignore,
      createSocket: factory,
      requestTicket: counterTickets(),
      isRefused: () => false,
    });
    await flush();

    latest().drop(1006);
    socket.close();
    await vi.advanceTimersByTimeAsync(RECONNECT.maxMs * 2);

    expect(FakeSocket.instances).toHaveLength(1);
  });

  it("does not open a socket if the caller closes while the ticket is pending", async () => {
    let release: (ticket: string) => void = () => undefined;
    const socket = createEventSocket({
      origin: "http://x",
      onEvent: ignore,
      onState: ignore,
      createSocket: factory,
      requestTicket: () => new Promise<string>((resolve) => (release = resolve)),
      isRefused: () => false,
    });
    socket.close();
    release("late");
    await flush();

    expect(FakeSocket.instances).toHaveLength(0);
  });
});
