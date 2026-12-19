import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ActionOut } from "../api/client";
import { ApiContext, DashboardContext } from "../state/contexts";
import { initialState, type DashboardState } from "../state/reducer";
import { fakeApi } from "../test/fakeApi";
import { ActionsPanel } from "./ActionsPanel";

function action(overrides: Partial<ActionOut>): ActionOut {
  return {
    id: 1,
    type: "executed",
    capability: "gmail",
    description: "Moved 3 messages to the trash",
    status: "done",
    reason: null,
    created_at: "2026-12-19T15:00:00+00:00",
    updated_at: "2026-12-19T15:00:00+00:00",
    expires_at: null,
    undoable: false,
    ...overrides,
  };
}

function renderPanel(actions: ActionOut[], state: DashboardState = initialState("open")) {
  const api = fakeApi({ getActions: vi.fn(async () => actions) });
  render(
    <ApiContext.Provider value={api}>
      <DashboardContext.Provider value={{ state, dispatch: vi.fn() }}>
        <ActionsPanel />
      </DashboardContext.Provider>
    </ApiContext.Provider>,
  );
  return api;
}

describe("ActionsPanel buttons", () => {
  it("offers undo only on undoable actions", async () => {
    renderPanel([
      action({ id: 1, description: "Undoable move", undoable: true }),
      action({ id: 2, description: "Final move", undoable: false }),
    ]);

    await screen.findByText("Undoable move");
    expect(screen.getByRole("button", { name: "Undo: Undoable move" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Undo: Final move" })).toBeNull();
  });

  it("offers accept and reject only on pending actions", async () => {
    renderPanel([action({ id: 5, status: "pending", description: "Delete a project" })]);

    await screen.findByText("Delete a project");
    expect(screen.getByRole("button", { name: "Accept: Delete a project" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Reject: Delete a project" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Undo: Delete a project" })).toBeNull();
  });

  it("calls the route of each button with the action id", async () => {
    const api = renderPanel([
      action({ id: 5, status: "pending", description: "Delete a project" }),
      action({ id: 6, status: "done", undoable: true, description: "Created a task" }),
    ]);

    fireEvent.click(await screen.findByRole("button", { name: "Accept: Delete a project" }));
    await waitFor(() => expect(api.acceptAction).toHaveBeenCalledWith(5));
    fireEvent.click(screen.getByRole("button", { name: "Undo: Created a task" }));
    await waitFor(() => expect(api.undoAction).toHaveBeenCalledWith(6));
    fireEvent.click(screen.getByRole("button", { name: "Reject: Delete a project" }));
    await waitFor(() => expect(api.rejectAction).toHaveBeenCalledWith(5));
  });

  it("shows the reason of a failed action", async () => {
    renderPanel(
      [action({ id: 7, status: "failed", description: "Trash batch" })],
      { ...initialState("open"), actionReasons: { 7: "partial" } },
    );

    expect(await screen.findByText("Reason: partial")).toBeTruthy();
  });

  it("shows a rejected undo from the server", async () => {
    renderPanel([], {
      ...initialState("open"),
      actionError: "action not undone: not_found",
    });

    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toBe("action not undone: not_found");
  });
});
