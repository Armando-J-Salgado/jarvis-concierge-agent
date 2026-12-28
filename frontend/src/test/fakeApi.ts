import { vi } from "vitest";
import type { ApiClient } from "../api/client";
import { parseDatesData } from "../dates/model";
import { parseCleanupData, parseCleanupPage, parseMailSummary } from "../mail/model";
import { parseNewsData } from "../news/model";
import { parseSummaryData } from "../summary/model";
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
    answerAction: vi.fn(async () => ({ command_id: "c5", position: 1 })),
    keepAction: vi.fn(async (id: number) => ({ id, status: "kept" })),
    keepAllActions: vi.fn(async () => ({ kept: 0 })),
    refreshTodos: vi.fn(async () => ({ command_id: "c5", position: 1 })),
    getTodos: vi.fn(async () => parseTodosData({})),
    setTodoStatus: vi.fn(async () => undefined),
    syncTodos: vi.fn(async () => ({ command_id: "c6", position: 1 })),
    getDates: vi.fn(async () => parseDatesData({})),
    refreshDates: vi.fn(async () => ({ command_id: "c7", position: 1 })),
    getNews: vi.fn(async () => parseNewsData({})),
    refreshNews: vi.fn(async () => ({ command_id: "c8", position: 1 })),
    getMail: vi.fn(async () => parseMailSummary({})),
    getMailCleanup: vi.fn(async () => parseCleanupData({})),
    getCleanupMessages: vi.fn(async () => parseCleanupPage({})),
    simulateCleanup: vi.fn(async () => ({ command_id: "c9", position: 1 })),
    excludeCleanupMessages: vi.fn(async (_category, ids) => ({ changed: ids.length })),
    approveCleanup: vi.fn(async () => parseCleanupData({})),
    executeCleanup: vi.fn(async () => ({ command_id: "c10", position: 1 })),
    undoCleanupBatch: vi.fn(async () => ({ command_id: "c11", position: 1 })),
    getSummary: vi.fn(async () => parseSummaryData({})),
    runSummary: vi.fn(async () => ({ command_id: "c12", position: 1 })),
    getVoice: vi.fn(async () => ({ status: "ready" as const, reason: null })),
    transcribe: vi.fn(async () => "open my mail"),
    speak: vi.fn(async () => new ArrayBuffer(44)),
    ...overrides,
  };
}
