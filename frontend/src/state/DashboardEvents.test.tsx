import { act, render, waitFor } from "@testing-library/react";
import { useEffect } from "react";
import { describe, expect, it, vi } from "vitest";
import type { DashboardEvent } from "../events/schema";
import type { SocketFactory, SocketLike } from "../events/socket";
import { fakeApi } from "../test/fakeApi";
import { useDashboardEvents, type EventListener } from "./contexts";
import { DashboardProvider } from "./DashboardProvider";

const TS = "2026-12-23T15:00:00Z";

class FakeSocket implements SocketLike {
  static last: FakeSocket | null = null;
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;
  constructor(readonly url: string) {
    FakeSocket.last = this;
  }
  close(): void {
    // Nothing to release.
  }
  emit(type: string, payload: unknown): void {
    this.onmessage?.({ data: JSON.stringify({ v: 1, type, command_id: "c1", ts: TS, payload }) });
  }
}

const createSocket: SocketFactory = (url) => new FakeSocket(url);

/** Subscribes a listener while mounted; the test gets the subscribe function out. */
function Listener({ listener, onSubscribe }: { listener: EventListener; onSubscribe: (sub: ReturnType<typeof useDashboardEvents>) => void }) {
  const subscribe = useDashboardEvents();
  useEffect(() => {
    onSubscribe(subscribe);
    return subscribe(listener);
  }, [subscribe, listener, onSubscribe]);
  return null;
}

describe("useDashboardEvents", () => {
  it("hands each live event to a listener once, and stops after unsubscribe", async () => {
    const heard: DashboardEvent[] = [];
    const listener: EventListener = (event) => heard.push(event);
    const { unmount } = render(
      <DashboardProvider token="tok" api={fakeApi()} createSocket={createSocket}>
        <Listener listener={listener} onSubscribe={() => undefined} />
      </DashboardProvider>,
    );
    await waitFor(() => expect(FakeSocket.last).not.toBeNull());
    const socket = FakeSocket.last as FakeSocket;

    act(() => socket.emit("text", { delta: "Hi" }));
    expect(heard.map((event) => event.type)).toEqual(["text"]);

    unmount();
    act(() => socket.emit("text", { delta: "later" }));
    expect(heard).toHaveLength(1);
  });

  it("keeps the subscribe function stable across renders", async () => {
    const seen: unknown[] = [];
    const { rerender } = render(
      <DashboardProvider token="tok" api={fakeApi()} createSocket={createSocket}>
        <Listener listener={vi.fn()} onSubscribe={(sub) => seen.push(sub)} />
      </DashboardProvider>,
    );
    await waitFor(() => expect(FakeSocket.last).not.toBeNull());
    rerender(
      <DashboardProvider token="tok" api={fakeApi()} createSocket={createSocket}>
        <Listener listener={vi.fn()} onSubscribe={(sub) => seen.push(sub)} />
      </DashboardProvider>,
    );
    expect(new Set(seen).size).toBe(1);
  });
});
