import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { reloadPage } from "../config/page";

vi.mock("../config/page", () => ({ reloadPage: vi.fn() }));
import { Dashboard } from "../components/Dashboard";
import type { SocketFactory, SocketLike } from "../events/socket";
import { fakeApi } from "../test/fakeApi";
import { DashboardProvider } from "./DashboardProvider";

const TS = "2026-12-19T15:00:00Z";

class FakeSocket implements SocketLike {
  static last: FakeSocket | null = null;
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;
  readonly url: string;

  constructor(url: string) {
    this.url = url;
    FakeSocket.last = this;
  }

  close(): void {
    // The fake has nothing to release.
  }

  emit(type: string, payload: unknown, commandId: string | null = "c1"): void {
    this.onmessage?.({
      data: JSON.stringify({ v: 1, type, command_id: commandId, ts: TS, payload }),
    });
  }
}

const createSocket: SocketFactory = (url) => new FakeSocket(url);

function mountDashboard(token: string | null = "tok-123", api = fakeApi()) {
  render(
    <DashboardProvider token={token} api={api} createSocket={createSocket}>
      <Dashboard />
    </DashboardProvider>,
  );
  return api;
}

/** Mounts the dashboard and waits until its socket exists (the ticket request comes first). */
async function renderDashboard(token: string | null = "tok-123", api = fakeApi()) {
  mountDashboard(token, api);
  if (token !== null) {
    await waitFor(() => expect(FakeSocket.last).not.toBeNull());
  }
  return api;
}

beforeEach(() => {
  FakeSocket.last = null;
});

function socket(): FakeSocket {
  if (FakeSocket.last === null) throw new Error("no socket");
  return FakeSocket.last;
}

describe("dashboard with the WebSocket", () => {
  it("connects with a one-time ticket, never the token, and never reads Notion on open (D-057)", async () => {
    const api = await renderDashboard();

    act(() => {
      socket().onopen?.();
    });

    expect(socket().url).toContain("/ws?ticket=ticket-1");
    expect(socket().url).not.toContain("tok-123");
    await waitFor(() => expect(api.getQuota).toHaveBeenCalled());
    expect(api.refreshTodos).not.toHaveBeenCalled();
  });

  it("shows the answer under the sphere and the thinking state (the voice is off, so the text is not held)", async () => {
    await renderDashboard("tok-123", fakeApi({ getVoice: async () => ({ status: "unavailable", reason: null }) }));
    act(() => {
      socket().onopen?.();
    });

    act(() => {
      socket().emit("status", { state: "thinking", position: null });
      socket().emit("text", { delta: "Hola, Jarvis" });
    });

    expect(screen.getByRole("img", { name: "Jarvis is thinking" })).toBeTruthy();
    expect(screen.getByText("Hola, Jarvis")).toBeTruthy();

    act(() => {
      socket().emit("status", { state: "idle", position: null }, null);
    });
    expect(screen.getByRole("img", { name: "Jarvis is idle" })).toBeTruthy();
    expect(screen.getByText("Hola, Jarvis")).toBeTruthy();
  });

  it("sends an order from the bar and shows its queue position", async () => {
    const api = await renderDashboard();
    act(() => {
      socket().onopen?.();
    });

    fireEvent.click(screen.getByRole("button", { name: "Type an order" }));
    fireEvent.change(screen.getByLabelText("Order for Jarvis"), { target: { value: "hola" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() => expect(api.postCommand).toHaveBeenCalledWith("hola"));
    act(() => {
      socket().emit("status", { state: "queued", position: 1 }, "c1");
    });
    expect(screen.getByText("Queued at position 1")).toBeTruthy();
    act(() => {
      socket().emit("status", { state: "thinking", position: null }, "c1");
    });
    expect(screen.queryByText("Queued at position 1")).toBeNull();
  });

  it("says it is reconnecting after a drop", async () => {
    await renderDashboard();
    act(() => {
      socket().onopen?.();
    });

    act(() => {
      socket().onclose?.({ code: 1006 });
    });

    expect(screen.getByText("Reconnecting…")).toBeTruthy();
  });

  it("explains a refused token and does not retry", async () => {
    await renderDashboard();
    act(() => {
      socket().onclose?.({ code: 1008 });
    });

    expect(screen.getByText("Session expired — reload the page")).toBeTruthy();
  });

  it("says there is no token when the page has none", async () => {
    await renderDashboard(null);

    expect(screen.getByText(/No session token in this page/)).toBeTruthy();
  });

  it("enables the Daily summary button (phase 5)", async () => {
    await renderDashboard();

    const button = screen.getByRole("button", { name: "Daily summary" });
    expect(button.hasAttribute("disabled")).toBe(false);
  });
});

describe("ticket after a drop", () => {
  async function dropped(api: ReturnType<typeof fakeApi>) {
    await renderDashboard("tok-123", api);
    act(() => {
      socket().onclose?.({ code: 1006 });
    });
  }

  it("stops and shows a persistent message with Reload when POST /ws/ticket answers 401", async () => {
    const api = fakeApi({
      requestSocketTicket: vi.fn(async () => {
        throw new ApiError(401, "missing or invalid token");
      }),
    });
    mountDashboard("tok-123", api);

    await waitFor(() => {
      expect(screen.getByText("Session expired — reload the page")).toBeTruthy();
    });
    fireEvent.click(screen.getByRole("button", { name: "Reload" }));
    expect(reloadPage).toHaveBeenCalledTimes(1);
  });

  it("keeps reconnecting when POST /ws/ticket cannot reach the server", async () => {
    const api = fakeApi({
      requestSocketTicket: vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    });
    mountDashboard("tok-123", api);

    await waitFor(() => expect(api.requestSocketTicket).toHaveBeenCalledTimes(1));
    await act(async () => {
      await Promise.resolve();
    });
    expect(screen.getByText("Reconnecting…")).toBeTruthy();
    expect(screen.queryByText("Session expired — reload the page")).toBeNull();
  });

  it("asks for a new ticket after a drop and never shows the token", async () => {
    const api = fakeApi();
    await dropped(api);

    await waitFor(() => expect(api.requestSocketTicket).toHaveBeenCalledTimes(2));
    expect(FakeSocket.last?.url).toContain("ticket=ticket-1");
    expect(FakeSocket.last?.url).not.toContain("tok-123");
    expect(screen.getByText("Reconnecting…")).toBeTruthy();
  });
});
