import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { DashboardEvent } from "../events/schema";
import { ApiError } from "../api/client";
import { parseSummaryData } from "../summary/model";
import { probe } from "../test/probe";
import { Harness } from "../test/harness";
import { fakeApi } from "../test/fakeApi";
import { Dashboard } from "./Dashboard";

describe("Dashboard: the inbox cleanup", () => {
  it("opens the cleanup view from its button, outside the four panels", async () => {
    const api = fakeApi({ getMailCleanup: vi.fn(async () => ({ updated_at: null, writes_allowed: true, runs: [] })) });
    render(
      <Harness api={api}>
        <Dashboard />
      </Harness>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Inbox cleanup" }));

    expect(await screen.findByRole("dialog", { name: "Inbox cleanup" })).toBeTruthy();
    expect(api.getMailCleanup).toHaveBeenCalled();
  });
});

/** A `summary` panel event, as the backend sends it at the start and the end of a summary. */
function summaryPanel(data: Record<string, unknown>) {
  const event = {
    v: 1,
    type: "panel",
    command_id: null,
    ts: "2026-12-23T12:00:00Z",
    payload: { panel: "summary", data },
  } as unknown as DashboardEvent;
  act(() => {
    probe.dispatch?.({ type: "event", event });
  });
}

const DONE_SUMMARY = {
  id: 1,
  status: "done",
  created_at: "2026-12-23T12:00:00+00:00",
  text: "Good morning.",
  fallback: false,
  stale_sections: [],
  sections: {
    dates: { items: [], total: 0, stale: false, stale_reason: null },
    mail: { items: [], total: 0, stale: false, stale_reason: null },
    todos: { items: [], total: 0, stale: false, stale_reason: null },
    cleanup: { read: 0, trashed: 0, labeled: 0, doubtful: 0, questions: 0, stale: false, stale_reason: null },
    news: { topics: [], stale: false, stale_reason: null },
  },
};

describe("Dashboard: the daily summary", () => {
  it("starts a summary from its button and shows Preparing until it is done", async () => {
    const api = fakeApi();
    render(
      <Harness api={api}>
        <Dashboard />
      </Harness>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Daily summary" }));

    const preparing = await screen.findByRole("button", { name: "Preparing…" });
    expect(api.runSummary).toHaveBeenCalledTimes(1);
    expect((preparing as HTMLButtonElement).disabled).toBe(true);

    summaryPanel({ ...DONE_SUMMARY, id: 2, status: "done" });

    expect(await screen.findByRole("button", { name: "Daily summary" })).toBeTruthy();
  });

  it("does not start a second summary while one runs", async () => {
    const api = fakeApi({ getSummary: vi.fn(async () => parseSummaryData({ id: 3, status: "running" })) });
    render(
      <Harness api={api}>
        <Dashboard />
      </Harness>,
    );

    const button = await screen.findByRole("button", { name: "Preparing…" });
    fireEvent.click(button);

    expect(api.runSummary).not.toHaveBeenCalled();
    expect((button as HTMLButtonElement).disabled).toBe(true);
  });

  it("keeps Preparing on a 409 summary_running, with no error", async () => {
    const api = fakeApi({
      runSummary: vi.fn(async () => {
        throw new ApiError(409, "a daily summary is already running", "summary_running");
      }),
    });
    render(
      <Harness api={api}>
        <Dashboard />
      </Harness>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Daily summary" }));

    expect(await screen.findByRole("button", { name: "Preparing…" })).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("reactivates the button with a short notice when the summary fails", async () => {
    const api = fakeApi();
    render(
      <Harness api={api}>
        <Dashboard />
      </Harness>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Daily summary" }));
    await screen.findByRole("button", { name: "Preparing…" });
    summaryPanel({ id: 5, status: "failed", reason: "error", stale_sections: [] });

    expect(await screen.findByRole("button", { name: "Daily summary" })).toBeTruthy();
    expect(screen.getByText("The last daily summary failed. Try again.")).toBeTruthy();
  });

  it("shows the error and stays active when the start is refused for another reason", async () => {
    const api = fakeApi({
      runSummary: vi.fn(async () => {
        throw new ApiError(500, "HTTP 500");
      }),
    });
    render(
      <Harness api={api}>
        <Dashboard />
      </Harness>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Daily summary" }));

    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Daily summary" })).toBeTruthy();
  });

  it("offers View summary only when the last summary is done, and opens it", async () => {
    const api = fakeApi({ getSummary: vi.fn(async () => parseSummaryData(DONE_SUMMARY)) });
    render(
      <Harness api={api}>
        <Dashboard />
      </Harness>,
    );

    fireEvent.click(await screen.findByRole("button", { name: "View summary" }));

    expect(await screen.findByRole("dialog", { name: "Summary" })).toBeTruthy();
  });

  it("hides View summary when there is no summary yet", async () => {
    render(
      <Harness api={fakeApi()}>
        <Dashboard />
      </Harness>,
    );

    await screen.findByRole("button", { name: "Daily summary" });
    expect(screen.queryByRole("button", { name: "View summary" })).toBeNull();
  });
});

describe("Dashboard: the voice", () => {
  it("offers the microphone at the centre and the mute control, and sends a spoken order", async () => {
    const api = fakeApi();
    const audio = {
      unlock: vi.fn(async () => true),
      startCapture: vi.fn(async () => ({
        stop: async () => new Float32Array(1600),
        cancel: () => undefined,
      })),
      play: vi.fn(async () => undefined),
      level: () => 0,
    };
    render(
      <Harness api={api}>
        <Dashboard audio={audio} />
      </Harness>,
    );

    // The button is off until GET /voice says ready.
    await waitFor(() => expect((screen.getByRole("button", { name: "Talk to Jarvis" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "Talk to Jarvis" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Send order" })).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Send order" }));

    await waitFor(() => expect(api.postCommand).toHaveBeenCalledWith("open my mail"));
    expect(screen.getByRole("button", { name: "Mute voice" })).toBeTruthy();
  });
});
