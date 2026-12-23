import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ReactElement } from "react";
import { ApiError, type ApiClient } from "../api/client";
import { ApiContext, DashboardContext } from "../state/contexts";
import { initialState, type DashboardState } from "../state/reducer";
import { fakeApi } from "../test/fakeApi";
import { CommandBar } from "./CommandBar";

function tree(api: ApiClient, state: DashboardState, dispatch = vi.fn()): ReactElement {
  return (
    <ApiContext.Provider value={api}>
      <DashboardContext.Provider value={{ state, dispatch }}>
        <CommandBar />
      </DashboardContext.Provider>
    </ApiContext.Provider>
  );
}

function renderBar(api: ApiClient = fakeApi(), state: DashboardState = initialState("open")) {
  return render(tree(api, state));
}

describe("CommandBar", () => {
  it("tells the dashboard an order is sent before it goes to POST /command", () => {
    const dispatch = vi.fn();
    const api = fakeApi();
    render(tree(api, initialState("open"), dispatch));

    fireEvent.change(screen.getByLabelText("Order for Jarvis"), { target: { value: "hola" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(dispatch).toHaveBeenCalledWith({ type: "order-sent", spoken: null });
    expect(api.postCommand).toHaveBeenCalledWith("hola");
  });

  it("sends the trimmed order to POST /command", async () => {
    const api = fakeApi();
    renderBar(api);

    fireEvent.change(screen.getByLabelText("Order for Jarvis"), { target: { value: "  hola  " } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(api.postCommand).toHaveBeenCalledWith("hola");
    await waitFor(() => {
      expect((screen.getByLabelText("Order for Jarvis") as HTMLInputElement).value).toBe("");
    });
  });

  it("shows the queue position while the order is queued", () => {
    renderBar(fakeApi(), {
      ...initialState("open"),
      queued: { commandId: "c9", position: 2 },
    });

    expect(screen.getByRole("status").textContent).toBe("Queued at position 2");
  });

  it("clears the queue position when the order leaves the queue", () => {
    const api = fakeApi();
    const queued = { ...initialState("open"), queued: { commandId: "c9", position: 1 } };
    const { rerender } = renderBar(api, queued);
    expect(screen.getByRole("status").textContent).toBe("Queued at position 1");

    rerender(tree(api, { ...queued, queued: null }));

    expect(screen.getByRole("status").textContent).toBe("");
  });

  it("stays disabled while the text is empty or only spaces", () => {
    renderBar();
    const button = screen.getByRole("button", { name: "Send" });

    expect(button.hasAttribute("disabled")).toBe(true);
    fireEvent.change(screen.getByLabelText("Order for Jarvis"), { target: { value: "   " } });
    expect(button.hasAttribute("disabled")).toBe(true);
    fireEvent.change(screen.getByLabelText("Order for Jarvis"), { target: { value: "a" } });
    expect(button.hasAttribute("disabled")).toBe(false);
  });

  it("shows the refusal sentence when the queue is full", async () => {
    const api = fakeApi({
      postCommand: vi.fn(async () => {
        throw new ApiError(429, "the command queue is full");
      }),
    });
    renderBar(api);

    fireEvent.change(screen.getByLabelText("Order for Jarvis"), { target: { value: "hola" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() => {
      expect(screen.getByRole("status").textContent).toBe("the command queue is full");
    });
  });
});
