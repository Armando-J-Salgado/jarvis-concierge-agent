/**
 * The WebSocket of the wake word (plan 6B, § 6): the page sends the microphone's blocks and gets
 * the server's events (`wake`, `speech_start`, `speech_end`, `no_speech`). It follows the protocol
 * in `backend/src/jarvis/api/README.md`. Each attempt asks for a new one-time ticket (D-063), and a
 * failed attempt waits 1 s, then 2 s, up to 30 s. The close codes decide whether it retries.
 */
import type { ServerEvent } from "./wake";

/** Exactly one block: 1280 PCM16 samples, 80 ms (the server refuses any other size with 1003). */
export const BLOCK_BYTES = 2560;
export const LISTEN_RETRY = { initialMs: 1000, maxMs: 30_000 } as const;
const OPEN = 1;

/** The server's close codes that end the listening (plan 6B, § 6). */
const CLOSE_UNAUTHORIZED = 1008;
const CLOSE_UNAVAILABLE = 1013;
const CLOSE_REPLACED = 4001;

export type ListenState = "open" | "reconnecting" | "replaced" | "unavailable" | "unauthorized";

/** The part of a WebSocket this client uses; the browser's WebSocket and a fake both fit it. */
export interface ListenSocketLike {
  binaryType: string;
  readonly readyState: number;
  onopen: (() => void) | null;
  onmessage: ((event: { data: unknown }) => void) | null;
  onclose: ((event: { code: number }) => void) | null;
  send(data: ArrayBuffer | string): void;
  close(): void;
}

export interface ListenSocketOptions {
  /** The page origin; the socket URL is built on it with the `ws` scheme. */
  origin: string;
  /** A new one-time ticket for each attempt (`POST /ws/ticket`, D-063). */
  requestTicket: () => Promise<string>;
  /** True when a failed ticket request means the token is refused (a 401): it stops for good. */
  isRefused: (error: unknown) => boolean;
  onEvent: (event: ServerEvent) => void;
  onState: (state: ListenState) => void;
  createSocket?: (url: string) => ListenSocketLike;
}

export interface ListenSocket {
  /** Sends one block of PCM16 (exactly BLOCK_BYTES); nothing is sent unless the socket is open. */
  send(block: ArrayBuffer): void;
  /** Asks for an order without the phrase: the follow-up after an answer. */
  listen(): void;
  /** Goes back to waiting for the phrase. */
  idle(): void;
  close(): void;
}

/** The `/voice/listen` URL of the page's origin, with a one-time ticket in the query. */
export function buildListenUrl(origin: string, ticket: string): string {
  const url = new URL("/voice/listen", origin);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.search = `ticket=${encodeURIComponent(ticket)}`;
  return url.toString();
}

/** The wait before the next attempt: 1 s, doubling, at most 30 s. */
export function listenRetryDelay(attempt: number): number {
  return Math.min(LISTEN_RETRY.maxMs, LISTEN_RETRY.initialMs * 2 ** attempt);
}

const EVENTS: readonly ServerEvent[] = ["wake", "speech_start", "speech_end", "no_speech"];

const browserSocket = (url: string): ListenSocketLike => new WebSocket(url) as unknown as ListenSocketLike;

/** Reads a server event from a text frame; anything else is dropped. */
function parseServerEvent(data: unknown): ServerEvent | null {
  if (typeof data !== "string") {
    return null;
  }
  try {
    const body = JSON.parse(data) as { type?: unknown };
    const known = EVENTS.find((event) => event === body.type);
    return known ?? null;
  } catch {
    return null;
  }
}

export function createListenSocket(options: ListenSocketOptions): ListenSocket {
  const createSocket = options.createSocket ?? browserSocket;
  let attempt = 0;
  let current: ListenSocketLike | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let closedByCaller = false;

  function scheduleRetry(): void {
    timer = setTimeout(connect, listenRetryDelay(attempt));
    attempt += 1;
  }

  function open(ticket: string): void {
    let opened = false;
    const socket = createSocket(buildListenUrl(options.origin, ticket));
    socket.binaryType = "arraybuffer";
    current = socket;
    socket.onopen = () => {
      opened = true;
      attempt = 0;
      options.onState("open");
    };
    socket.onmessage = (message) => {
      const event = parseServerEvent(message.data);
      if (event !== null) {
        options.onEvent(event);
      }
    };
    socket.onclose = (close) => {
      current = null;
      if (closedByCaller) {
        return;
      }
      if (close.code === CLOSE_REPLACED) {
        options.onState("replaced");
        return;
      }
      if (close.code === CLOSE_UNAVAILABLE) {
        options.onState("unavailable");
        return;
      }
      // After it opened, 1008 only means audio above real time (a page that slept sends it at once):
      // a new session starts clean.
      if (close.code === CLOSE_UNAUTHORIZED && !opened) {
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

  function sendText(body: string): void {
    if (current !== null && current.readyState === OPEN) {
      current.send(body);
    }
  }

  connect();

  return {
    send(block: ArrayBuffer): void {
      if (block.byteLength !== BLOCK_BYTES) {
        return;
      }
      if (current !== null && current.readyState === OPEN) {
        current.send(block);
      }
    },
    listen(): void {
      sendText('{"type":"listen"}');
    },
    idle(): void {
      sendText('{"type":"idle"}');
    },
    close(): void {
      closedByCaller = true;
      if (timer !== null) {
        clearTimeout(timer);
        timer = null;
      }
      current?.close();
      current = null;
    },
  };
}
