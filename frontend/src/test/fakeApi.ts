import { vi } from "vitest";
import type { ApiClient } from "../api/client";
import { parseTodosData } from "../todos/model";

/** An ApiClient whose calls resolve at once; tests override what they need. */
export function fakeApi(overrides: Partial<ApiClient> = {}): ApiClient {
  return {
    postCommand: vi.fn(async () => ({ command_id: "c1", position: 1 })),
    getQuota: vi.fn(async () => null),
    requestSocketTicket: vi.fn(async () => "ticket-1"),
    getActions: vi.fn(async () => []),
    undoAction: vi.fn(async () => ({ command_id: "c2", position: 1 })),
    acceptAction: vi.fn(async () => ({ command_id: "c3", position: 1 })),
    rejectAction: vi.fn(async () => ({ command_id: "c4", position: 1 })),
    refreshTodos: vi.fn(async () => ({ command_id: "c5", position: 1 })),
    getTodos: vi.fn(async () => parseTodosData({})),
    setTodoStatus: vi.fn(async () => undefined),
    syncTodos: vi.fn(async () => ({ command_id: "c6", position: 1 })),
    ...overrides,
  };
}
