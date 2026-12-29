import { describe, expect, it, vi } from "vitest";
import { ApiError, createApiClient } from "./client";

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function recordingFetch(response: Response) {
  const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async () => response.clone());
  return fetchMock;
}

describe("createApiClient", () => {
  it("sends the token in X-Jarvis-Token and the order as JSON to POST /command", async () => {
    const fetchMock = recordingFetch(jsonResponse(202, { command_id: "c1", position: 1 }));
    const api = createApiClient({ token: "tok", fetch: fetchMock });

    const accepted = await api.postCommand("hola");

    const [url, init] = fetchMock.mock.calls[0] ?? [];
    expect(url).toBe("/command");
    expect(init?.method).toBe("POST");
    expect(new Headers(init?.headers).get("X-Jarvis-Token")).toBe("tok");
    expect(JSON.parse(String(init?.body))).toEqual({ text: "hola" });
    expect(accepted).toEqual({ command_id: "c1", position: 1 });
  });

  it("answers a doubtful mail with the chosen answer (D-082)", async () => {
    const fetchMock = recordingFetch(jsonResponse(202, { command_id: "c5", position: 1 }));
    const api = createApiClient({ token: "tok", fetch: fetchMock });

    const accepted = await api.answerAction(10, "junk");

    expect(accepted).toEqual({ command_id: "c5", position: 1 });
    expect(fetchMock.mock.calls[0]?.[0]).toBe("/actions/10/answer");
    expect(fetchMock.mock.calls[0]?.[1]?.body).toBe(JSON.stringify({ answer: "junk" }));
  });

  it("calls the undo, accept and reject routes of an action", async () => {
    const fetchMock = recordingFetch(jsonResponse(202, { command_id: "c2", position: 1 }));
    const api = createApiClient({ token: "tok", fetch: fetchMock });

    await api.undoAction(7);
    await api.acceptAction(8);
    await api.rejectAction(9);

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/actions/7/undo",
      "/actions/8/accept",
      "/actions/9/reject",
    ]);
  });

  it("only refreshes TO-DOs with an explicit POST /todos/refresh", async () => {
    const fetchMock = recordingFetch(jsonResponse(202, { command_id: "c3", position: 1 }));
    const api = createApiClient({ token: "tok", fetch: fetchMock });

    await api.refreshTodos();

    expect(fetchMock.mock.calls[0]?.[0]).toBe("/todos/refresh");
    expect(fetchMock.mock.calls[0]?.[1]?.method).toBe("POST");
  });

  it("reads the actions and the quota with GET", async () => {
    const fetchMock = vi
      .fn<(url: string, init?: RequestInit) => Promise<Response>>()
      .mockResolvedValueOnce(jsonResponse(200, []))
      .mockResolvedValueOnce(jsonResponse(200, { status: "unknown" }));
    const api = createApiClient({ token: "tok", fetch: fetchMock });

    expect(await api.getActions()).toEqual([]);
    expect(await api.getQuota()).toBeNull();
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual(["/actions", "/quota"]);
  });

  it("turns a refused request into an ApiError with the server's fixed sentence", async () => {
    const api = createApiClient({
      token: "tok",
      fetch: recordingFetch(jsonResponse(429, { detail: "the command queue is full" })),
    });

    await expect(api.postCommand("hola")).rejects.toMatchObject({
      name: "ApiError",
      status: 429,
      message: "the command queue is full",
    });
    await expect(api.postCommand("hola")).rejects.toBeInstanceOf(ApiError);
  });

  it("falls back to the status code when the body has no sentence", async () => {
    const api = createApiClient({
      token: "tok",
      fetch: recordingFetch(new Response("x", { status: 500 })),
    });

    await expect(api.getActions()).rejects.toMatchObject({ status: 500, message: "HTTP 500" });
  });
});

describe("createApiClient: TO-DO routes", () => {
  it("reads GET /todos and drops malformed items", async () => {
    const fetchMock = recordingFetch(
      jsonResponse(200, {
        today: [
          { id: "a", name: "Pagar luz", project: null, status: "pending", end_estimated: null, overdue: false, url: "u", pending_sync: false },
          { id: "b", name: 3 },
        ],
        tomorrow: [],
        updated_at: null,
        pending_sync: 0,
        stale: false,
      }),
    );
    const api = createApiClient({ token: "tok", fetch: fetchMock });

    const data = await api.getTodos();

    expect(fetchMock.mock.calls[0]?.[0]).toBe("/todos");
    expect(data.today.map((item) => item.id)).toEqual(["a"]);
  });

  it("sends a status change and the sync to their routes", async () => {
    const fetchMock = recordingFetch(jsonResponse(200, { id: "a", status: "finished" }));
    const api = createApiClient({ token: "tok", fetch: fetchMock });

    await api.setTodoStatus("a", "finished");
    await api.syncTodos();

    const [statusUrl, statusInit] = fetchMock.mock.calls[0] ?? [];
    expect(statusUrl).toBe("/todos/a/status");
    expect(JSON.parse(String(statusInit?.body))).toEqual({ status: "finished" });
    expect(fetchMock.mock.calls[1]?.[0]).toBe("/todos/sync");
  });

  it("keeps the code and the reason of a writes-blocked refusal", async () => {
    const refused = jsonResponse(403, {
      detail: { code: "todos_writes_blocked", reason: "todos_notion is not released" },
    });
    const api = createApiClient({ token: "tok", fetch: recordingFetch(refused) });

    const failure = await api.setTodoStatus("a", "finished").catch((error: unknown) => error);

    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({ status: 403, code: "todos_writes_blocked", message: "todos_notion is not released" });
  });
});

describe("requestSocketTicket", () => {
  it("POSTs /ws/ticket with the token and returns only the ticket (D-063)", async () => {
    const fetchMock = recordingFetch(jsonResponse(200, { ticket: "abc", expires_in: 30 }));
    const api = createApiClient({ token: "tok", fetch: fetchMock });

    const ticket = await api.requestSocketTicket();

    const [url, init] = fetchMock.mock.calls[0] ?? [];
    expect(url).toBe("/ws/ticket");
    expect(init?.method).toBe("POST");
    expect(new Headers(init?.headers).get("X-Jarvis-Token")).toBe("tok");
    expect(ticket).toBe("abc");
  });
});

describe("createApiClient: Dates and News routes", () => {
  it("reads GET /dates and GET /news, and drops what is malformed", async () => {
    const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async (url) =>
      url === "/dates"
        ? jsonResponse(200, { timezone: "America/El_Salvador", events: [{ id: 1 }], calendars: [] })
        : jsonResponse(200, { topics: [{ name: "Tennis", error: null, headlines: [{ title: "t" }] }] }),
    );
    const api = createApiClient({ token: "tok", fetch: fetchMock });

    const dates = await api.getDates();
    const news = await api.getNews();

    expect(fetchMock.mock.calls.map((call) => call[0])).toEqual(["/dates", "/news"]);
    expect(dates.events).toEqual([]);
    expect(dates.timezone).toBe("America/El_Salvador");
    expect(news.topics[0]?.headlines).toEqual([]);
  });

  it("starts a Dates or News Refresh with POST and returns the command_id", async () => {
    const fetchMock = recordingFetch(jsonResponse(202, { command_id: "j1", position: 1 }));
    const api = createApiClient({ token: "tok", fetch: fetchMock });

    const dates = await api.refreshDates();
    await api.refreshNews();

    expect(dates).toEqual({ command_id: "j1", position: 1 });
    expect(fetchMock.mock.calls[0]).toMatchObject([
      "/dates/refresh",
      { method: "POST", headers: { "X-Jarvis-Token": "tok" } },
    ]);
    expect(fetchMock.mock.calls[1]?.[0]).toBe("/news/refresh");
    expect(fetchMock.mock.calls[1]?.[1]).toMatchObject({ method: "POST" });
  });
});

describe("createApiClient: inbox cleanup and mail routes", () => {
  it("reads GET /mail/cleanup and GET /mail, and parses them", async () => {
    const fetchMock = vi
      .fn<(url: string, init?: RequestInit) => Promise<Response>>()
      .mockResolvedValueOnce(jsonResponse(200, { writes_allowed: true, runs: [] }))
      .mockResolvedValueOnce(jsonResponse(200, { status: "none", counts: { read: 2 } }));
    const api = createApiClient({ token: "tok", fetch: fetchMock });

    const cleanup = await api.getMailCleanup();
    const mail = await api.getMail();

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual(["/mail/cleanup", "/mail"]);
    expect(cleanup.writes_allowed).toBe(true);
    expect(mail.counts.read).toBe(2);
  });

  it("pages the messages of a category with its action filter", async () => {
    const fetchMock = recordingFetch(jsonResponse(200, { total: 0, offset: 50, limit: 50, items: [] }));
    const api = createApiClient({ token: "tok", fetch: fetchMock });

    await api.getCleanupMessages("promotions", { action: "trash", offset: 50, limit: 50 });

    expect(fetchMock.mock.calls[0]?.[0]).toBe("/mail/cleanup/promotions/messages?action=trash&offset=50&limit=50");
  });

  it("sends the category to the simulation and the id list to exclude", async () => {
    const fetchMock = recordingFetch(jsonResponse(202, { command_id: "c9", position: 1 }));
    const api = createApiClient({ token: "tok", fetch: fetchMock });

    await api.simulateCleanup("social");
    await api.excludeCleanupMessages("promotions", ["m1", "m2"], true);

    const [simulate, exclude] = fetchMock.mock.calls;
    expect(simulate?.[0]).toBe("/mail/cleanup/simulate");
    expect(JSON.parse(String(simulate?.[1]?.body))).toEqual({ category: "social" });
    expect(exclude?.[0]).toBe("/mail/cleanup/promotions/exclude");
    expect(JSON.parse(String(exclude?.[1]?.body))).toEqual({ ids: ["m1", "m2"], excluded: true });
  });

  it("approves, executes and undoes a batch on their routes", async () => {
    const fetchMock = vi
      .fn<(url: string, init?: RequestInit) => Promise<Response>>()
      .mockResolvedValueOnce(jsonResponse(200, { writes_allowed: true, runs: [] }))
      .mockResolvedValueOnce(jsonResponse(202, { command_id: "c10", position: 1 }))
      .mockResolvedValueOnce(jsonResponse(202, { command_id: "c11", position: 1 }));
    const api = createApiClient({ token: "tok", fetch: fetchMock });

    await api.approveCleanup("promotions");
    await api.executeCleanup("promotions");
    await api.undoCleanupBatch("b1");

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/mail/cleanup/promotions/approve",
      "/mail/cleanup/promotions/execute",
      "/mail/cleanup/batches/b1/undo",
    ]);
  });

  it("gives the code and the reason of a 409 refusal, so the view can show them", async () => {
    const refused = new Response(
      JSON.stringify({ detail: { code: "mail_not_released", reason: "mail is not released for this profile" } }),
      { status: 409, headers: { "content-type": "application/json" } },
    );
    const api = createApiClient({ token: "tok", fetch: recordingFetch(refused) });

    const failure = await api.executeCleanup("promotions").catch((error: unknown) => error);

    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({ status: 409, code: "mail_not_released", message: "mail is not released for this profile" });
  });
});

describe("createApiClient: the daily summary", () => {
  it("reads GET /summary with the token and parses it tolerantly", async () => {
    const fetchMock = recordingFetch(jsonResponse(200, { id: 2, status: "done", text: "Hi", sections: null }));
    const api = createApiClient({ token: "tok", fetch: fetchMock });

    const summary = await api.getSummary();

    expect(fetchMock.mock.calls[0]?.[0]).toBe("/summary");
    expect(new Headers(fetchMock.mock.calls[0]?.[1]?.headers).get("X-Jarvis-Token")).toBe("tok");
    expect(summary.status).toBe("done");
    expect(summary.text).toBe("Hi");
  });

  it("posts POST /summary and gives the accepted order", async () => {
    const fetchMock = recordingFetch(jsonResponse(202, { command_id: "c9", position: 1 }));
    const api = createApiClient({ token: "tok", fetch: fetchMock });

    const accepted = await api.runSummary();

    expect(accepted).toEqual({ command_id: "c9", position: 1 });
    expect(fetchMock.mock.calls[0]?.[0]).toBe("/summary");
    expect(fetchMock.mock.calls[0]?.[1]?.method).toBe("POST");
  });

  it("raises the 409 summary_running refusal with its code", async () => {
    const fetchMock = recordingFetch(
      jsonResponse(409, { detail: { code: "summary_running", reason: "a daily summary is already running" } }),
    );
    const api = createApiClient({ token: "tok", fetch: fetchMock });

    const failure = await api.runSummary().catch((error: unknown) => error);

    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({ status: 409, code: "summary_running" });
  });
});

describe("voice routes", () => {
  it("reads the voice status and reads anything unknown as unavailable", async () => {
    const ready = createApiClient({
      token: "tok",
      fetch: recordingFetch(jsonResponse(200, { status: "ready", reason: null, voice: "am_liam" })),
    });
    expect(await ready.getVoice()).toEqual({ status: "ready", reason: null, wake: "unavailable", wakeFollowUpMs: 0 });

    const odd = createApiClient({
      token: "tok",
      fetch: recordingFetch(jsonResponse(200, { status: "dancing", reason: 7 })),
    });
    expect(await odd.getVoice()).toEqual({ status: "unavailable", reason: null, wake: "unavailable", wakeFollowUpMs: 0 });
  });

  it("posts the WAV bytes with audio/wav and reads the text", async () => {
    const fetchMock = recordingFetch(jsonResponse(200, { text: "open my mail" }));
    const api = createApiClient({ token: "tok", fetch: fetchMock });
    const wav = new ArrayBuffer(44);

    const text = await api.transcribe(wav);

    const [url, init] = fetchMock.mock.calls[0] ?? [];
    expect(url).toBe("/voice/transcribe");
    expect(init?.method).toBe("POST");
    expect(new Headers(init?.headers).get("Content-Type")).toBe("audio/wav");
    expect(new Headers(init?.headers).get("X-Jarvis-Token")).toBe("tok");
    expect(init?.body).toBe(wav);
    expect(text).toBe("open my mail");
  });

  it("posts the text as JSON to /voice/speak and returns the WAV bytes", async () => {
    const wav = new Uint8Array([1, 2, 3]).buffer;
    const fetchMock = recordingFetch(new Response(wav, { status: 200, headers: { "content-type": "audio/wav" } }));
    const api = createApiClient({ token: "tok", fetch: fetchMock });

    const audio = await api.speak("Hello.");

    expect(fetchMock.mock.calls[0]?.[0]).toBe("/voice/speak");
    expect(fetchMock.mock.calls[0]?.[1]?.body).toBe(JSON.stringify({ text: "Hello." }));
    expect(new Uint8Array(audio)).toEqual(new Uint8Array([1, 2, 3]));
  });

  it("keeps the code of a voice refusal that has no reason, with the status as message", async () => {
    const api = createApiClient({
      token: "tok",
      fetch: recordingFetch(jsonResponse(503, { detail: { code: "voice_not_ready", status: "loading" } })),
    });

    const failure = await api.speak("Hi").catch((error: unknown) => error);

    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({ status: 503, code: "voice_not_ready", message: "HTTP 503" });
  });
});

describe("parseVoiceStatus: the wake word (plan 6B)", () => {
  it("reads the wake state and the follow-up time", async () => {
    const { parseVoiceStatus } = await import("./client");
    expect(parseVoiceStatus({ status: "ready", reason: null, wake: "ready", wake_follow_up_ms: 6000 })).toEqual({
      status: "ready",
      reason: null,
      wake: "ready",
      wakeFollowUpMs: 6000,
    });
  });

  it("counts an unknown wake state as unavailable, and a bad follow-up as 0", async () => {
    const { parseVoiceStatus } = await import("./client");
    expect(parseVoiceStatus({ status: "ready", reason: null, wake: "maybe", wake_follow_up_ms: -5 })).toMatchObject({
      wake: "unavailable",
      wakeFollowUpMs: 0,
    });
    expect(parseVoiceStatus({ status: "ready", reason: null })).toMatchObject({ wake: "unavailable", wakeFollowUpMs: 0 });
  });
});
