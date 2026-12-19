// The HTTP routes the dashboard uses (`backend/src/jarvis/api/routes.py`). Every request carries
// the token in X-Jarvis-Token (D-046). Orders and action operations answer 202 with their
// command_id and position; the result comes on the WebSocket.

import type { QuotaPayload } from "../events/schema";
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
}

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
  refreshTodos(): Promise<AcceptedOut>;
  getTodos(): Promise<TodosData>;
  setTodoStatus(todoId: string, status: TodoStatus): Promise<void>;
  syncTodos(): Promise<AcceptedOut>;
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
        if (typeof reason === "string") {
          return { message: reason, code: typeof code === "string" ? code : null };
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
    refreshTodos: () => request<AcceptedOut>("POST", "/todos/refresh"),
    async getTodos() {
      return parseTodosData(await request<unknown>("GET", "/todos"));
    },
    async setTodoStatus(todoId, status) {
      await request<unknown>("POST", `/todos/${encodeURIComponent(todoId)}/status`, { status });
    },
    syncTodos: () => request<AcceptedOut>("POST", "/todos/sync"),
  };
}

/** A sentence for the user when a request fails. Never the request itself (D-050). */
export function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  return "The request could not be sent. Check that Jarvis is running.";
}
