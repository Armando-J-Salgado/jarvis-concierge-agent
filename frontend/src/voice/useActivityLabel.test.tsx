import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LABEL_HOLD_MS } from "./activity";
import { useActivityLabel } from "./useActivityLabel";

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

describe("useActivityLabel", () => {
  it("shows a label at once when nothing was shown before", () => {
    const { result } = renderHook(({ target }) => useActivityLabel(target), { initialProps: { target: "Thinking…" as string | null } });
    expect(result.current).toBe("Thinking…");
  });

  it("keeps each label at least 900 ms, then changes", () => {
    const { result, rerender } = renderHook(({ target }) => useActivityLabel(target), { initialProps: { target: "Thinking…" as string | null } });
    rerender({ target: "Using tools…" });
    expect(result.current).toBe("Thinking…");
    act(() => {
      vi.advanceTimersByTime(LABEL_HOLD_MS - 1);
    });
    expect(result.current).toBe("Thinking…");
    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(result.current).toBe("Using tools…");
  });

  it("keeps the label for the hold time when the work ends", () => {
    const { result, rerender } = renderHook(({ target }) => useActivityLabel(target), { initialProps: { target: "Thinking…" as string | null } });
    rerender({ target: null });
    expect(result.current).toBe("Thinking…");
    act(() => {
      vi.advanceTimersByTime(LABEL_HOLD_MS);
    });
    expect(result.current).toBeNull();
  });
});
