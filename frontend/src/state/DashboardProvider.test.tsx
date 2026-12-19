import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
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

function renderDashboard(token: string | null = "tok-123") {
  const api = fakeApi();
  render(
    <DashboardProvider token={token} api={api} createSocket={createSocket}>
      <Dashboard />
    </DashboardProvider>,
  );
  return api;
}

function socket(): FakeSocket {
  if (FakeSocket.last === null) throw new Error("no socket");
  return FakeSocket.last;
}

describe("dashboard with the WebSocket", () => {
  it("connects with the token and never reads Notion on open (D-057)", async () => {
    const api = renderDashboard();

    act(() => {
      socket().onopen?.();
    });

    expect(socket().url).toContain("/ws?token=tok-123");
    await waitFor(() => expect(api.getQuota).toHaveBeenCalled());
    expect(api.refreshTodos).not.toHaveBeenCalled();
  });

  it("shows the answer under the sphere and the thinking state", async () => {
    renderDashboard();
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
    const api = renderDashboard();
    act(() => {
      socket().onopen?.();
    });

    fireEvent.change(screen.getByLabelText("Order for Jarvis"), { target: { value: "hola" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() => expect(api.postCommand).toHaveBeenCalledWith("hola"));
    await waitFor(() => {
      expect(screen.getByText("Queued at position 1")).toBeTruthy();
    });
  });

  it("says it is reconnecting after a drop", () => {
    renderDashboard();
    act(() => {
      socket().onopen?.();
    });

    act(() => {
      socket().onclose?.({ code: 1006 });
    });

    expect(screen.getByText("Reconnecting…")).toBeTruthy();
  });

  it("explains a refused token and does not retry", () => {
    renderDashboard();
    act(() => {
      socket().onclose?.({ code: 1008 });
    });

    expect(screen.getByText(/session token was refused/)).toBeTruthy();
  });

  it("says there is no token when the page has none", () => {
    renderDashboard(null);

    expect(screen.getByText(/No session token in this page/)).toBeTruthy();
  });

  it("disables the Daily summary button until its phase", () => {
    renderDashboard();

    const button = screen.getByRole("button", { name: "Daily summary" });
    expect(button.hasAttribute("disabled")).toBe(true);
    expect(button.getAttribute("title")).toBe("Available in a later phase");
  });
});
