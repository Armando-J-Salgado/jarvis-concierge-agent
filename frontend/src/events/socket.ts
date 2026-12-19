import { parseEvent, type DashboardEvent } from "./schema";

/** The backend closes a socket with 1008 when the token is wrong (D-046). */
export const WS_AUTH_FAILED = 1008;

export const RECONNECT = {
  initialMs: 500,
  maxMs: 10_000,
} as const;

export type SocketState = "open" | "reconnecting" | "unauthorized";

/** The part of a WebSocket this client uses; the browser's WebSocket and a fake both fit it. */
export interface SocketLike {
  onopen: (() => void) | null;
  onmessage: ((event: { data: unknown }) => void) | null;
  onclose: ((event: { code: number }) => void) | null;
  close(): void;
}

export type SocketFactory = (url: string) => SocketLike;

export interface EventSocketOptions {
  url: string;
  onEvent: (event: DashboardEvent) => void;
  onState: (state: SocketState) => void;
  createSocket?: SocketFactory;
}

export interface EventSocket {
  close(): void;
}

/** The `/ws` URL of the page's origin, with the token in the query (the backend expects it there). */
export function buildSocketUrl(origin: string, token: string): string {
  const url = new URL("/ws", origin);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.search = `token=${encodeURIComponent(token)}`;
  return url.toString();
}

/** Backoff: 500 ms, then doubling, capped at 10 s. */
export function retryDelay(attempt: number): number {
  return Math.min(RECONNECT.maxMs, RECONNECT.initialMs * 2 ** attempt);
}

const browserSocket: SocketFactory = (url) => new WebSocket(url) as unknown as SocketLike;

/**
 * Keeps one WebSocket to the backend open. Events that do not parse are dropped. After a drop it
 * retries with backoff; a 1008 close means the token is refused, so it stops and reports it.
 */
export function createEventSocket(options: EventSocketOptions): EventSocket {
  const createSocket = options.createSocket ?? browserSocket;
  let attempt = 0;
  let current: SocketLike | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let closedByCaller = false;

  function connect(): void {
    const socket = createSocket(options.url);
    current = socket;
    socket.onopen = () => {
      attempt = 0;
      options.onState("open");
    };
    socket.onmessage = (message) => {
      const event = parseEvent(message.data);
      if (event !== null) {
        options.onEvent(event);
      }
    };
    socket.onclose = (close) => {
      current = null;
      if (closedByCaller) {
        return;
      }
      if (close.code === WS_AUTH_FAILED) {
        options.onState("unauthorized");
        return;
      }
      options.onState("reconnecting");
      timer = setTimeout(connect, retryDelay(attempt));
      attempt += 1;
    };
  }

  connect();

  return {
    close(): void {
      closedByCaller = true;
      if (timer !== null) {
        clearTimeout(timer);
        timer = null;
      }
      current?.close();
    },
  };
}
