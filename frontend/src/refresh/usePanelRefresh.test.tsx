import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type AcceptedOut } from "../api/client";
import { REFRESH_FAILED, usePanelRefresh } from "./usePanelRefresh";

const accepted = (commandId: string) => async (): Promise<AcceptedOut> => ({ command_id: commandId, position: 1 });

describe("usePanelRefresh", () => {
  it("waits for the read of its own Refresh", () => {
    const { result, rerender } = renderHook(
      ({ reads }) => usePanelRefresh(accepted("j1"), reads, {}),
      { initialProps: { reads: 1 } },
    );
    act(() => result.current.refresh());
    expect(result.current.reading).toBe(true);

    rerender({ reads: 2 });

    expect(result.current.reading).toBe(false);
    expect(result.current.error).toBeNull();
  });

  it("stops reading and shows the fixed sentence when its own job fails", async () => {
    const { result, rerender } = renderHook(
      ({ failures }: { failures: Record<string, string> }) => usePanelRefresh(accepted("j1"), 1, failures),
      { initialProps: { failures: {} as Record<string, string> } },
    );
    await act(async () => result.current.refresh());
    expect(result.current.reading).toBe(true);

    rerender({ failures: { j1: "the backend says this, not shown" } });

    expect(result.current.reading).toBe(false);
    expect(result.current.error).toBe(REFRESH_FAILED);
  });

  it("is not affected by the failure of another command", async () => {
    const { result, rerender } = renderHook(
      ({ failures }: { failures: Record<string, string> }) => usePanelRefresh(accepted("j1"), 1, failures),
      { initialProps: { failures: {} as Record<string, string> } },
    );
    await act(async () => result.current.refresh());

    rerender({ failures: { j9: "another job" } });

    expect(result.current.reading).toBe(true);
    expect(result.current.error).toBeNull();
  });

  it("shows the refusal of the request and stops reading", async () => {
    const send = vi.fn(async (): Promise<AcceptedOut> => {
      throw new ApiError(503, "The news search is not reachable right now.");
    });
    const { result } = renderHook(() => usePanelRefresh(send, 1, {}));

    await act(async () => result.current.refresh());

    expect(result.current.reading).toBe(false);
    expect(result.current.error).toBe("The news search is not reachable right now.");
  });

  it("ignores an answer of an older Refresh", async () => {
    let answerFirst: (value: AcceptedOut) => void = () => undefined;
    const send = vi
      .fn<() => Promise<AcceptedOut>>()
      .mockImplementationOnce(() => new Promise<AcceptedOut>((resolve) => (answerFirst = resolve)))
      .mockImplementationOnce(accepted("j2"));
    const { result } = renderHook(() => usePanelRefresh(send, 1, { j1: "old job failed" }));

    act(() => result.current.refresh());
    await act(async () => result.current.refresh());
    await act(async () => answerFirst({ command_id: "j1", position: 1 }));

    expect(result.current.error).toBeNull();
    expect(result.current.reading).toBe(true);
  });
});
