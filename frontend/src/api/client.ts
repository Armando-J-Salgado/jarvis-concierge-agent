// The HTTP routes the dashboard uses (`backend/src/jarvis/api/routes.py`). Every request carries
// the token in X-Jarvis-Token (D-046). Orders and action operations answer 202 with their
// command_id and position; the result comes on the WebSocket.

import type { QuotaPayload } from "../events/schema";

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
  getActions(): Promise<ActionOut[]>;
  undoAction(actionId: number): Promise<AcceptedOut>;
  acceptAction(actionId: number): Promise<AcceptedOut>;
  rejectAction(actionId: number): Promise<AcceptedOut>;
  refreshTodos(): Promise<AcceptedOut>;
}

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export interface ApiClientOptions {
  token: string;
  fetch?: FetchLike;
}

function isUnknownQuota(body: unknown): body is { status: "unknown" } {
  return typeof body === "object" && body !== null && "status" in body;
}

async function errorMessage(response: Response): Promise<string> {
  try {
    const body: unknown = await response.json();
    if (typeof body === "object" && body !== null && "detail" in body) {
      const detail = (body as { detail: unknown }).detail;
      if (typeof detail === "string") {
        return detail;
      }
    }
  } catch {
    // The body is not JSON: fall through to the status code.
  }
  return `HTTP ${response.status}`;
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
      throw new ApiError(response.status, await errorMessage(response));
    }
    return (await response.json()) as T;
  }

  return {
    postCommand: (text) => request<AcceptedOut>("POST", "/command", { text }),
    async getQuota() {
      const body = await request<QuotaPayload | { status: "unknown" }>("GET", "/quota");
      return isUnknownQuota(body) ? null : body;
    },
    getActions: () => request<ActionOut[]>("GET", "/actions"),
    undoAction: (id) => request<AcceptedOut>("POST", `/actions/${id}/undo`),
    acceptAction: (id) => request<AcceptedOut>("POST", `/actions/${id}/accept`),
    rejectAction: (id) => request<AcceptedOut>("POST", `/actions/${id}/reject`),
    refreshTodos: () => request<AcceptedOut>("POST", "/todos/refresh"),
  };
}

/** A sentence for the user when a request fails. Never the request itself (D-050). */
export function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  return "The request could not be sent. Check that Jarvis is running.";
}
