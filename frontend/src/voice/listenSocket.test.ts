import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BLOCK_BYTES, LISTEN_RETRY, buildListenUrl, createListenSocket, listenRetryDelay, type ListenSocketLike } from "./listenSocket";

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

  receive(data: unknown): void {
    this.onmessage?.({ data });
  }

  drop(code: number): void {
    this.readyState = 3;
    this.onclose?.({ code });
  }
}

const factory = (url: string): ListenSocketLike => new FakeSocket(url);
const last = (): FakeSocket => FakeSocket.instances[FakeSocket.instances.length - 1] as FakeSocket;

/** Lets the pending ticket request settle (a promise, not a timer). */
async function settle(): Promise<void> {
  for (let round = 0; round < 5; round += 1) {
    await Promise.resolve();
  }
}

describe("buildListenUrl", () => {
  it("uses the /voice/listen route with the ws scheme and the ticket in the query", () => {
    expect(buildListenUrl("http://127.0.0.1:8765", "t 1")).toBe("ws://127.0.0.1:8765/voice/listen?ticket=t%201");
    expect(buildListenUrl("https://example.test", "x")).toBe("wss://example.test/voice/listen?ticket=x");
  });
});

describe("listenRetryDelay", () => {
  it("grows from 1 s and stops at 30 s", () => {
    expect(listenRetryDelay(0)).toBe(1000);
    expect(listenRetryDelay(1)).toBe(2000);
    expect(listenRetryDelay(20)).toBe(30000);
    expect(LISTEN_RETRY).toEqual({ initialMs: 1000, maxMs: 30000 });
  });
});

describe("createListenSocket", () => {
  beforeEach(() => {
    FakeSocket.instances = [];
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("asks for a new ticket for every attempt and never reuses one", async () => {
    let n = 0;
    const requestTicket = vi.fn(async () => `ticket-${(n += 1)}`);
    createListenSocket({ origin: "http://127.0.0.1:8765", requestTicket, isRefused: () => false, onEvent: vi.fn(), onState: vi.fn(), createSocket: factory });
    await settle();
    expect(last().url).toContain("ticket=ticket-1");
    last().drop(1006);
    vi.advanceTimersByTime(1000);
    await settle();
    expect(last().url).toContain("ticket=ticket-2");
  });

  it("sends blocks of exactly 2560 bytes as binary and the commands as text", async () => {
    const socket = createListenSocket({ origin: "http://h", requestTicket: async () => "t", isRefused: () => false, onEvent: vi.fn(), onState: vi.fn(), createSocket: factory });
    await settle();
    last().open();
    const block = new ArrayBuffer(BLOCK_BYTES);
    socket.send(block);
    socket.send(new ArrayBuffer(100));
    socket.listen();
    socket.idle();
    expect(last().sent).toEqual([block, '{"type":"listen"}', '{"type":"idle"}']);
    expect(last().binaryType).toBe("arraybuffer");
  });

  it("passes on the server's events and drops the rest", async () => {
    const onEvent = vi.fn();
    createListenSocket({ origin: "http://h", requestTicket: async () => "t", isRefused: () => false, onEvent, onState: vi.fn(), createSocket: factory });
    await settle();
    last().open();
    last().receive('{"type":"wake"}');
    last().receive('{"type":"speech_end","reason":"silence"}');
    last().receive('{"type":"unknown"}');
    last().receive("not json");
    expect(onEvent.mock.calls.map(([event]) => event)).toEqual(["wake", "speech_end"]);
  });

  it("reconnects after a drop and says so", async () => {
    const onState = vi.fn();
    createListenSocket({ origin: "http://h", requestTicket: async () => "t", isRefused: () => false, onEvent: vi.fn(), onState, createSocket: factory });
    await settle();
    last().open();
    expect(onState).toHaveBeenLastCalledWith("open");
    last().drop(1011);
    expect(onState).toHaveBeenLastCalledWith("reconnecting");
    vi.advanceTimersByTime(1000);
    await settle();
    expect(FakeSocket.instances).toHaveLength(2);
  });

  it("does not reconnect when another tab took the listening (4001) and says so", async () => {
    const onState = vi.fn();
    createListenSocket({ origin: "http://h", requestTicket: async () => "t", isRefused: () => false, onEvent: vi.fn(), onState, createSocket: factory });
    await settle();
    last().open();
    last().drop(4001);
    vi.advanceTimersByTime(60_000);
    await settle();
    expect(FakeSocket.instances).toHaveLength(1);
    expect(onState).toHaveBeenLastCalledWith("replaced");
  });

  it("does not reconnect when the wake word is not ready (1013) and says so", async () => {
    const onState = vi.fn();
    createListenSocket({ origin: "http://h", requestTicket: async () => "t", isRefused: () => false, onEvent: vi.fn(), onState, createSocket: factory });
    await settle();
    last().open();
    last().drop(1013);
    vi.advanceTimersByTime(60_000);
    await settle();
    expect(FakeSocket.instances).toHaveLength(1);
    expect(onState).toHaveBeenLastCalledWith("unavailable");
  });

  it("comes back when an open socket closes with 1008: a page that slept sent its audio at once", async () => {
    const onState = vi.fn();
    createListenSocket({ origin: "http://h", requestTicket: async () => "t", isRefused: () => false, onEvent: vi.fn(), onState, createSocket: factory });
    await settle();
    last().open();
    last().drop(1008);
    expect(onState).toHaveBeenLastCalledWith("reconnecting");
    vi.advanceTimersByTime(1000);
    await settle();
    expect(FakeSocket.instances).toHaveLength(2);
  });

  it("stops with unauthorized when 1008 comes before it opens or the ticket is refused", async () => {
    const onState = vi.fn();
    createListenSocket({ origin: "http://h", requestTicket: async () => "t", isRefused: () => false, onEvent: vi.fn(), onState, createSocket: factory });
    await settle();
    last().drop(1008);
    expect(onState).toHaveBeenLastCalledWith("unauthorized");

    const refused = vi.fn();
    createListenSocket({
      origin: "http://h",
      requestTicket: async () => {
        throw new Error("401");
      },
      isRefused: () => true,
      onEvent: vi.fn(),
      onState: refused,
      createSocket: factory,
    });
    await settle();
    expect(refused).toHaveBeenLastCalledWith("unauthorized");
  });

  it("keeps retrying with the backoff when the server is down", async () => {
    const onState = vi.fn();
    let fail = true;
    createListenSocket({
      origin: "http://h",
      requestTicket: async () => {
        if (fail) {
          throw new Error("down");
        }
        return "t";
      },
      isRefused: () => false,
      onEvent: vi.fn(),
      onState,
      createSocket: factory,
    });
    await settle();
    expect(onState).toHaveBeenLastCalledWith("reconnecting");
    vi.advanceTimersByTime(1000);
    await settle();
    fail = false;
    vi.advanceTimersByTime(2000);
    await settle();
    expect(FakeSocket.instances).toHaveLength(1);
    expect(last().url).toContain("ticket=t");
  });

  it("closes for good when the caller closes, and sends nothing after", async () => {
    const socket = createListenSocket({ origin: "http://h", requestTicket: async () => "t", isRefused: () => false, onEvent: vi.fn(), onState: vi.fn(), createSocket: factory });
    await settle();
    last().open();
    socket.close();
    expect(last().closed).toBe(true);
    last().drop(1006);
    vi.advanceTimersByTime(60_000);
    await settle();
    expect(FakeSocket.instances).toHaveLength(1);
    socket.send(new ArrayBuffer(BLOCK_BYTES));
    expect(last().sent).toEqual([]);
  });
});
