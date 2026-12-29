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
      decode: vi.fn(async () => ({ seconds: 1 })),
      now: () => 0,
      schedule: vi.fn(async () => undefined),
      level: () => 0,
      pulse: () => ({ start: () => undefined, stop: () => undefined }),
      openMic: async () => ({ close: () => undefined }),
      chime: () => undefined,
    };
    render(
      <Harness api={api}>
        <Dashboard audio={audio} />
      </Harness>,
    );

    // The button is off until GET /voice says ready.
    await waitFor(() => expect(screen.getByRole("button", { name: "Talk to Jarvis" }).getAttribute("aria-disabled")).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "Talk to Jarvis" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Send order" })).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Send order" }));

    await waitFor(() => expect(api.postCommand).toHaveBeenCalledWith("open my mail"));
    expect(screen.getByRole("button", { name: "Mute voice" })).toBeTruthy();
  });
});

/** A `status` event: an order that waits in the queue (position) or runs (no position). */
function statusEvent(payload: Record<string, unknown>) {
  const event = {
    v: 1,
    type: "status",
    command_id: "c1",
    ts: "2026-12-23T12:00:00Z",
    payload,
  } as unknown as DashboardEvent;
  act(() => {
    probe.dispatch?.({ type: "event", event });
  });
}

describe("Dashboard: the order bar (D-112)", () => {
  function renderDashboard() {
    const api = fakeApi();
    render(
      <Harness api={api}>
        <Dashboard />
      </Harness>,
    );
    return api;
  }

  const toggle = () => screen.getByRole("button", { name: /Type an order|Hide/ });
  const field = () => screen.getByLabelText("Order for Jarvis");

  it("starts with the bar hidden, and the button says so", () => {
    renderDashboard();

    expect(toggle().textContent).toBe("Type an order");
    expect(toggle().getAttribute("aria-expanded")).toBe("false");
    expect(toggle().getAttribute("aria-controls")).toBe("command-bar");
    expect((document.getElementById("command-bar") as HTMLFormElement).hidden).toBe(true);
  });

  it("opens the bar from its button with the focus in the field, and the button says Hide", () => {
    renderDashboard();

    fireEvent.click(toggle());

    expect((document.getElementById("command-bar") as HTMLFormElement).hidden).toBe(false);
    expect(document.activeElement).toBe(field());
    expect(toggle().textContent).toBe("Hide");
    expect(toggle().getAttribute("aria-expanded")).toBe("true");
  });

  it("hides the bar from Hide and keeps the focus on the button", () => {
    renderDashboard();
    fireEvent.click(toggle());

    fireEvent.click(toggle());

    expect((document.getElementById("command-bar") as HTMLFormElement).hidden).toBe(true);
    expect(document.activeElement).toBe(toggle());
  });

  it("opens with / and does not type the slash", () => {
    renderDashboard();

    fireEvent.keyDown(document.body, { key: "/" });

    expect(document.activeElement).toBe(field());
    expect((field() as HTMLInputElement).value).toBe("");
  });

  it("only focuses the field with / when the bar is already open", () => {
    renderDashboard();
    fireEvent.click(toggle());
    toggle().focus();

    fireEvent.keyDown(document.body, { key: "/" });

    expect(document.activeElement).toBe(field());
    expect(toggle().textContent).toBe("Hide");
  });

  it("ignores / with a modifier, inside a text field, and in a dialog", () => {
    renderDashboard();
    const input = document.createElement("input");
    document.body.appendChild(input);
    input.focus();
    fireEvent.keyDown(input, { key: "/" });
    expect((document.getElementById("command-bar") as HTMLFormElement).hidden).toBe(true);
    input.remove();

    fireEvent.keyDown(document.body, { key: "/", ctrlKey: true });
    fireEvent.keyDown(document.body, { key: "/", altKey: true });
    fireEvent.keyDown(document.body, { key: "/", metaKey: true });
    expect((document.getElementById("command-bar") as HTMLFormElement).hidden).toBe(true);

    const dialog = document.createElement("div");
    dialog.setAttribute("role", "dialog");
    document.body.appendChild(dialog);
    fireEvent.keyDown(document.body, { key: "/" });
    expect((document.getElementById("command-bar") as HTMLFormElement).hidden).toBe(true);
    dialog.remove();
  });

  it("ignores / while the microphone records", async () => {
    const audio = {
      unlock: vi.fn(async () => true),
      startCapture: vi.fn(async () => ({
        stop: async () => new Float32Array(1600),
        cancel: () => undefined,
      })),
      decode: vi.fn(async () => ({ seconds: 1 })),
      now: () => 0,
      schedule: vi.fn(async () => undefined),
      level: () => 0,
      pulse: () => ({ start: () => undefined, stop: () => undefined }),
      openMic: async () => ({ close: () => undefined }),
      chime: () => undefined,
    };
    render(
      <Harness api={fakeApi()}>
        <Dashboard audio={audio} />
      </Harness>,
    );
    await waitFor(() => expect(screen.getByRole("button", { name: "Talk to Jarvis" }).getAttribute("aria-disabled")).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "Talk to Jarvis" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Send order" })).toBeTruthy());

    fireEvent.keyDown(document.body, { key: "/" });

    expect((document.getElementById("command-bar") as HTMLFormElement).hidden).toBe(true);
  });

  it("hides on Escape in the field and gives the focus back to the button", () => {
    renderDashboard();
    fireEvent.click(toggle());

    fireEvent.keyDown(field(), { key: "Escape" });

    expect((document.getElementById("command-bar") as HTMLFormElement).hidden).toBe(true);
    expect(document.activeElement).toBe(toggle());
  });

  it("shows the queue position in the footer while the bar is hidden", () => {
    renderDashboard();

    statusEvent({ state: "queued", position: 2 });

    expect(screen.getByText("Queued at position 2")).toBeTruthy();
    expect((document.getElementById("command-bar") as HTMLFormElement).hidden).toBe(true);
  });

  it("reads the quota as a plain sentence before the first order", () => {
    renderDashboard();

    expect(screen.getByText("Plan usage appears after the first order")).toBeTruthy();
    expect(screen.queryByText(/quota: no data/)).toBeNull();
  });
});
