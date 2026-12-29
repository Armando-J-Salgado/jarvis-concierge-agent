// The HTTP routes the dashboard uses (`backend/src/jarvis/api/routes.py`). Every request carries
// the token in X-Jarvis-Token (D-046). Orders and action operations answer 202 with their
// command_id and position; the result comes on the WebSocket.

import type { QuotaPayload } from "../events/schema";
import { parseDatesData, type DatesData } from "../dates/model";
import { parseNewsData, type NewsData } from "../news/model";
import {
  parseCleanupData,
  parseCleanupPage,
  parseMailSummary,
  type CleanupAction,
  type CleanupCategory,
  type CleanupData,
  type CleanupPage,
  type MailSummary,
} from "../mail/model";
import { parseSummaryData, type SummaryData } from "../summary/model";
import { parseTodosData, type TodoStatus, type TodosData } from "../todos/model";

export const TOKEN_HEADER = "X-Jarvis-Token";

export interface AcceptedOut {
  command_id: string;
  position: number;
}

/** An action as GET /actions returns it. `reason` is always null there (see the API README). */
export interface ActionOut {
  id: number;
  type: string;
  capability: string;
  description: string;
  status: string;
  reason: string | null;
  created_at: string;
  updated_at: string;
  expires_at: string | null;
  undoable: boolean;
  /** A question's fields (D-082): plain text only. Absent or null for every other action. */
  sender?: string | null;
  subject?: string | null;
  snippet?: string | null;
  options?: string[] | null;
  answer?: string | null;
  /** A mail action's sender, subject and reason of its decision (D-091): plain text, or null. */
  mail_reason?: string | null;
}

/** The answer to a Keep (`POST /actions/{id}/keep`, D-091). */
export interface KeepOut {
  id: number;
  status: string;
}

/** The three answers to a doubtful mail (D-082). */
export type QuestionAnswer = "important" | "informational" | "junk";

export type FetchLike = (url: string, init?: RequestInit) => Promise<Response>;

export interface ApiClient {
  postCommand(text: string): Promise<AcceptedOut>;
  getQuota(): Promise<QuotaPayload | null>;
  /** A one-time ticket for the WebSocket (`POST /ws/ticket`, D-063). */
  requestSocketTicket(): Promise<string>;
  getActions(): Promise<ActionOut[]>;
  undoAction(actionId: number): Promise<AcceptedOut>;
  acceptAction(actionId: number): Promise<AcceptedOut>;
  rejectAction(actionId: number): Promise<AcceptedOut>;
  /** POST /actions/{id}/answer: answers a doubtful mail (D-082). */
  answerAction(actionId: number, answer: QuestionAnswer): Promise<AcceptedOut>;
  /** Keeps a done action: it leaves the panel and cannot be undone (D-091). Not queued. */
  keepAction(actionId: number): Promise<KeepOut>;
  /** Keeps every visible done action that can be undone; answers how many (D-091). */
  keepAllActions(): Promise<{ kept: number }>;
  refreshTodos(): Promise<AcceptedOut>;
  getTodos(): Promise<TodosData>;
  setTodoStatus(todoId: string, status: TodoStatus): Promise<void>;
  syncTodos(): Promise<AcceptedOut>;
  /** GET /dates: the cache of the calendars (no read of Google Calendar, D-057). */
  getDates(): Promise<DatesData>;
  /** POST /dates/refresh: reads the calendars; the result comes as a `panel` event (D-071). */
  refreshDates(): Promise<AcceptedOut>;
  getNews(): Promise<NewsData>;
  refreshNews(): Promise<AcceptedOut>;
  /** GET /mail: the counts of the last triage pass (plan phase 4). */
  getMail(): Promise<MailSummary>;
  /** GET /mail/cleanup: each category's run, counts, approval, results and batches. */
  getMailCleanup(): Promise<CleanupData>;
  /** GET /mail/cleanup/{category}/messages: one page of a category, optionally by action. */
  getCleanupMessages(
    category: CleanupCategory,
    query: { action?: CleanupAction; offset: number; limit: number },
  ): Promise<CleanupPage>;
  /** POST /mail/cleanup/simulate: starts or resumes the simulation (writes nothing in Gmail). */
  simulateCleanup(category: CleanupCategory): Promise<AcceptedOut>;
  /** POST /mail/cleanup/{category}/exclude: excludes or includes messages of a simulated run. */
  excludeCleanupMessages(
    category: CleanupCategory,
    ids: string[],
    excluded: boolean,
  ): Promise<{ changed: number }>;
  /** POST /mail/cleanup/{category}/approve: freezes the counts the user sees (D-088). */
  approveCleanup(category: CleanupCategory): Promise<CleanupData>;
  /** POST /mail/cleanup/{category}/execute: runs the approved run, or resumes it. */
  executeCleanup(category: CleanupCategory): Promise<AcceptedOut>;
  /** POST /mail/cleanup/batches/{batch_id}/undo: undoes every action of one batch (D-086). */
  undoCleanupBatch(batchId: string): Promise<AcceptedOut>;
  /** GET /summary: the last daily summary, or status "none" (plan phase 5, D-097). */
  getSummary(): Promise<SummaryData>;
  /** POST /summary: schedules a daily summary; 409 `summary_running` while one runs (D-097). */
  runSummary(): Promise<AcceptedOut>;
  /** GET /voice: whether the voice can hear and speak (plan phase 6). Never loads anything. */
  getVoice(): Promise<VoiceStatus>;
  /** POST /voice/transcribe: a WAV recording in, the words out. */
  transcribe(wav: ArrayBuffer, signal?: AbortSignal): Promise<string>;
  /** POST /voice/speak: a text in, a WAV recording out (PCM16, 24 kHz). */
  speak(text: string, signal?: AbortSignal): Promise<ArrayBuffer>;
}

export type VoiceStatusValue = "loading" | "ready" | "unavailable";

/** Whether the "Hey Jarvis" word can listen (plan 6B): from GET /voice, `wake`. */
export type WakeAvailability = "loading" | "ready" | "unavailable";

/**
 * The voice's state. `reason` is a short fixed word (models_missing, load_failed) or null. `wake`
 * and `wakeFollowUpMs` (plan 6B) are optional: an answer without them means the word is unavailable
 * and there is no follow-up.
 */
export interface VoiceStatus {
  status: VoiceStatusValue;
  reason: string | null;
  wake?: WakeAvailability;
  wakeFollowUpMs?: number;
}

const VOICE_STATUSES: readonly VoiceStatusValue[] = ["loading", "ready", "unavailable"];
const WAKE_STATUSES: readonly WakeAvailability[] = ["loading", "ready", "unavailable"];

/** Reads the voice status; anything unknown counts as unavailable, never as a crash. */
export function parseVoiceStatus(body: unknown): VoiceStatus {
  if (typeof body !== "object" || body === null) {
    return { status: "unavailable", reason: null };
  }
  const { status, reason, wake, wake_follow_up_ms: followUp } = body as {
    status?: unknown;
    reason?: unknown;
    wake?: unknown;
    wake_follow_up_ms?: unknown;
  };
  const known = VOICE_STATUSES.find((value) => value === status);
  if (known === undefined) {
    return { status: "unavailable", reason: null, wake: "unavailable", wakeFollowUpMs: 0 };
  }
  const wakeKnown = WAKE_STATUSES.find((value) => value === wake) ?? "unavailable";
  const followUpMs = typeof followUp === "number" && Number.isFinite(followUp) && followUp > 0 ? followUp : 0;
  return {
    status: known,
    reason: typeof reason === "string" ? reason : null,
    wake: wakeKnown,
    wakeFollowUpMs: followUpMs,
  };
}

/** The code of a refusal that has one (e.g. `todos_writes_blocked`, D-028). */
export const WRITES_BLOCKED_CODE = "todos_writes_blocked";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string | null;

  constructor(status: number, message: string, code: string | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

export interface ApiClientOptions {
  token: string;
  fetch?: FetchLike;
}

function isUnknownQuota(body: unknown): body is { status: "unknown" } {
  return typeof body === "object" && body !== null && "status" in body;
}

interface Refusal {
  message: string;
  code: string | null;
}

/** The sentence and the code of a refusal. A detail may be a text or {code, reason}. */
async function refusal(response: Response): Promise<Refusal> {
  try {
    const body: unknown = await response.json();
    if (typeof body === "object" && body !== null && "detail" in body) {
      const detail = (body as { detail: unknown }).detail;
      if (typeof detail === "string") {
        return { message: detail, code: null };
      }
      if (typeof detail === "object" && detail !== null) {
        const { code, reason } = detail as { code?: unknown; reason?: unknown };
        const codeText = typeof code === "string" ? code : null;
        if (typeof reason === "string") {
          return { message: reason, code: codeText };
        }
        if (codeText !== null) {
          return { message: `HTTP ${response.status}`, code: codeText };
        }
      }
    }
  } catch {
    // The body is not JSON: fall through to the status code.
  }
  return { message: `HTTP ${response.status}`, code: null };
}

export function createApiClient(options: ApiClientOptions): ApiClient {
  const doFetch: FetchLike = options.fetch ?? ((url, init) => fetch(url, init));

  async function request<T>(method: "GET" | "POST", path: string, body?: unknown): Promise<T> {
    const headers: Record<string, string> = { [TOKEN_HEADER]: options.token };
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    const init: RequestInit = {
      method,
      headers,
      ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
    };
    const response = await doFetch(path, init);
    if (!response.ok) {
      const failed = await refusal(response);
      throw new ApiError(response.status, failed.message, failed.code);
    }
    return (await response.json()) as T;
  }

  return {
    postCommand: (text) => request<AcceptedOut>("POST", "/command", { text }),
    async getQuota() {
      const body = await request<QuotaPayload | { status: "unknown" }>("GET", "/quota");
      return isUnknownQuota(body) ? null : body;
    },
    async requestSocketTicket() {
      const body = await request<{ ticket: string; expires_in: number }>("POST", "/ws/ticket");
      return body.ticket;
    },
    getActions: () => request<ActionOut[]>("GET", "/actions"),
    undoAction: (id) => request<AcceptedOut>("POST", `/actions/${id}/undo`),
    acceptAction: (id) => request<AcceptedOut>("POST", `/actions/${id}/accept`),
    rejectAction: (id) => request<AcceptedOut>("POST", `/actions/${id}/reject`),
    answerAction: (id, answer) => request<AcceptedOut>("POST", `/actions/${id}/answer`, { answer }),
    keepAction: (id) => request<KeepOut>("POST", `/actions/${id}/keep`),
    keepAllActions: () => request<{ kept: number }>("POST", "/actions/keep-all"),
    refreshTodos: () => request<AcceptedOut>("POST", "/todos/refresh"),
    async getTodos() {
      return parseTodosData(await request<unknown>("GET", "/todos"));
    },
    async setTodoStatus(todoId, status) {
      await request<unknown>("POST", `/todos/${encodeURIComponent(todoId)}/status`, { status });
    },
    syncTodos: () => request<AcceptedOut>("POST", "/todos/sync"),
    async getDates() {
      return parseDatesData(await request<unknown>("GET", "/dates"));
    },
    refreshDates: () => request<AcceptedOut>("POST", "/dates/refresh"),
    async getNews() {
      return parseNewsData(await request<unknown>("GET", "/news"));
    },
    refreshNews: () => request<AcceptedOut>("POST", "/news/refresh"),
    async getMail() {
      return parseMailSummary(await request<unknown>("GET", "/mail"));
    },
    async getMailCleanup() {
      return parseCleanupData(await request<unknown>("GET", "/mail/cleanup"));
    },
    async getCleanupMessages(category, query) {
      const params = new URLSearchParams();
      if (query.action !== undefined) {
        params.set("action", query.action);
      }
      params.set("offset", String(query.offset));
      params.set("limit", String(query.limit));
      const path = `/mail/cleanup/${category}/messages?${params.toString()}`;
      return parseCleanupPage(await request<unknown>("GET", path));
    },
    simulateCleanup: (category) =>
      request<AcceptedOut>("POST", "/mail/cleanup/simulate", { category }),
    excludeCleanupMessages: (category, ids, excluded) =>
      request<{ changed: number }>("POST", `/mail/cleanup/${category}/exclude`, { ids, excluded }),
    async approveCleanup(category) {
      return parseCleanupData(await request<unknown>("POST", `/mail/cleanup/${category}/approve`));
    },
    executeCleanup: (category) => request<AcceptedOut>("POST", `/mail/cleanup/${category}/execute`),
    undoCleanupBatch: (batchId) =>
      request<AcceptedOut>("POST", `/mail/cleanup/batches/${encodeURIComponent(batchId)}/undo`),
    async getSummary() {
      return parseSummaryData(await request<unknown>("GET", "/summary"));
    },
    runSummary: () => request<AcceptedOut>("POST", "/summary"),
    async getVoice() {
      return parseVoiceStatus(await request<unknown>("GET", "/voice"));
    },
    async transcribe(wav, signal) {
      const body = await sendRaw("POST", "/voice/transcribe", wav, "audio/wav", signal);
      const parsed: unknown = await body.json();
      const text = typeof parsed === "object" && parsed !== null ? (parsed as { text?: unknown }).text : undefined;
      return typeof text === "string" ? text : "";
    },
    async speak(text, signal) {
      const response = await sendRaw("POST", "/voice/speak", JSON.stringify({ text }), "application/json", signal);
      return response.arrayBuffer();
    },
  };

  /** A request with a body that is not JSON-encoded here (the WAV bytes), or JSON already encoded. */
  async function sendRaw(
    method: "POST",
    path: string,
    body: ArrayBuffer | string,
    contentType: string,
    signal?: AbortSignal,
  ): Promise<Response> {
    const init: RequestInit = {
      method,
      headers: { [TOKEN_HEADER]: options.token, "Content-Type": contentType },
      body,
      ...(signal !== undefined ? { signal } : {}),
    };
    const response = await doFetch(path, init);
    if (!response.ok) {
      const failed = await refusal(response);
      throw new ApiError(response.status, failed.message, failed.code);
    }
    return response;
  }
}

/** A sentence for the user when a request fails. Never the request itself (D-050). */
export function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  return "The request could not be sent. Check that Jarvis is running.";
}
