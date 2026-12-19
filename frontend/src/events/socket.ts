import { parseEvent, type DashboardEvent } from "./schema";

/** The backend closes a socket with 1008 when the ticket is refused or used (D-046, D-063). */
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
  /** The page origin; the socket URL is built on it with the `ws` scheme. */
  origin: string;
  onEvent: (event: DashboardEvent) => void;
  onState: (state: SocketState) => void;
  createSocket?: SocketFactory;
  /**
   * Asks for a new one-time ticket (`POST /ws/ticket`, D-063). Called before every attempt, so the
   * token never goes into a WebSocket URL and a used ticket is never reused.
   */
  requestTicket: () => Promise<string>;
  /**
   * True when a failed ticket request means the token is refused (a 401). That stops the client
   * with `unauthorized`. Any other failure (the server is down) keeps the backoff.
   */
  isRefused: (error: unknown) => boolean;
}

export interface EventSocket {
  close(): void;
}

/** The `/ws` URL of the page's origin, with a one-time ticket in the query (D-063). */
export function buildSocketUrl(origin: string, ticket: string): string {
  const url = new URL("/ws", origin);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.search = `ticket=${encodeURIComponent(ticket)}`;
  return url.toString();
}

/** Backoff: 500 ms, then doubling, capped at 10 s. */
export function retryDelay(attempt: number): number {
  return Math.min(RECONNECT.maxMs, RECONNECT.initialMs * 2 ** attempt);
}

const browserSocket: SocketFactory = (url) => new WebSocket(url) as unknown as SocketLike;

/**
 * Keeps one WebSocket to the backend open. Each attempt first asks for a ticket. Events that do
 * not parse are dropped. After a failure it retries with backoff; a refused ticket (401) or a
 * 1008 close means the token is refused, so it stops and reports `unauthorized`.
 */
export function createEventSocket(options: EventSocketOptions): EventSocket {
  const createSocket = options.createSocket ?? browserSocket;
  let attempt = 0;
  let current: SocketLike | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let closedByCaller = false;

  function scheduleRetry(): void {
    timer = setTimeout(connect, retryDelay(attempt));
    attempt += 1;
  }

  function open(ticket: string): void {
    const socket = createSocket(buildSocketUrl(options.origin, ticket));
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
      scheduleRetry();
    };
  }

  function connect(): void {
    timer = null;
    new Promise<string>((resolve) => resolve(options.requestTicket())).then(
      (ticket) => {
        if (!closedByCaller) {
          open(ticket);
        }
      },
      (error: unknown) => {
        if (closedByCaller) {
          return;
        }
        if (options.isRefused(error)) {
          options.onState("unauthorized");
          return;
        }
        options.onState("reconnecting");
        scheduleRetry();
      },
    );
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
