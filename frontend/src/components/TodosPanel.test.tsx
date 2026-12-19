import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { ApiContext, DashboardContext } from "../state/contexts";
import { initialState, type DashboardState } from "../state/reducer";
import { fakeApi } from "../test/fakeApi";
import { TodosPanel } from "./TodosPanel";

function renderPanel(state: DashboardState, api = fakeApi()) {
  render(
    <ApiContext.Provider value={api}>
      <DashboardContext.Provider value={{ state, dispatch: vi.fn() }}>
        <TodosPanel />
      </DashboardContext.Provider>
    </ApiContext.Provider>,
  );
  return api;
}

describe("TodosPanel", () => {
  it("shows the empty state and asks for a Notion read only when Refresh is clicked", () => {
    const api = renderPanel(initialState("open"));

    expect(screen.getByText("No TO-DOs loaded yet")).toBeTruthy();
    expect(api.refreshTodos).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    expect(api.refreshTodos).toHaveBeenCalledTimes(1);
  });

  it("is disabled while Jarvis is busy", () => {
    renderPanel({ ...initialState("open"), status: { state: "thinking", position: null } });

    expect(
      (screen.getByRole("button", { name: "Refresh" }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });

  it("shows the sentence when the refresh is refused", async () => {
    const api = fakeApi({
      refreshTodos: vi.fn(async () => {
        throw new ApiError(429, "the command queue is full");
      }),
    });
    renderPanel(initialState("open"), api);

    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));

    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toBe("the command queue is full");
    });
  });
});
