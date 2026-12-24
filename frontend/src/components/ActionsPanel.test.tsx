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

function question(overrides: Partial<ActionOut>): ActionOut {
  return action({
    type: "question",
    capability: "mail",
    description: "Doubtful email: choose what to do with it",
    status: "pending",
    sender: "shop@shop.example.net",
    subject: "Una consulta rápida",
    snippet: "Hola",
    options: ["important", "informational", "junk"],
    answer: null,
    ...overrides,
  });
}

describe("ActionsPanel questions (D-082)", () => {
  it("shows the sender, subject and snippet as plain text, never as markup", async () => {
    renderPanel([question({ id: 3, snippet: "<script>alert(1)</script> hola" })]);

    expect(await screen.findByText("shop@shop.example.net")).toBeTruthy();
    expect(screen.getByText("Una consulta rápida")).toBeTruthy();
    expect(screen.getByText("<script>alert(1)</script> hola")).toBeTruthy();
    expect(document.querySelector("script")).toBeNull();
    expect(document.querySelector("a")).toBeNull();
  });

  it("offers Important, Informational and Junk, and sends the chosen answer", async () => {
    const api = renderPanel([question({ id: 4 })]);

    fireEvent.click(await screen.findByRole("button", { name: "Junk: Una consulta rápida" }));
    await waitFor(() => expect(api.answerAction).toHaveBeenCalledWith(4, "junk"));
    fireEvent.click(screen.getByRole("button", { name: "Important: Una consulta rápida" }));
    await waitFor(() => expect(api.answerAction).toHaveBeenCalledWith(4, "important"));
    fireEvent.click(screen.getByRole("button", { name: "Informational: Una consulta rápida" }));
    await waitFor(() => expect(api.answerAction).toHaveBeenCalledWith(4, "informational"));
  });

  it("offers no answer once the question is answered, and says which one", async () => {
    renderPanel([question({ id: 5, status: "answered", answer: "junk" })]);

    await screen.findByText("Una consulta rápida");
    expect(screen.queryByRole("button", { name: "Junk: Una consulta rápida" })).toBeNull();
    expect(screen.getByText("Answer: junk")).toBeTruthy();
  });

  it("shows the reason a pending question was not answered", async () => {
    renderPanel([question({ id: 6, reason: "read_failed" })]);

    expect(await screen.findByText("Reason: read_failed")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Junk: Una consulta rápida" })).toBeTruthy();
  });
});

describe("ActionsPanel mail actions and Keep (D-091)", () => {
  const mail = (overrides: Partial<ActionOut>): ActionOut =>
    action({
      id: 10,
      description: "Moved to trash",
      sender: "PedidosYa",
      subject: "¿Regalo de último momento?",
      mail_reason: "Promotions",
      undoable: true,
      ...overrides,
    });

  it("shows a mail action as verb, subject, sender and reason, one per line, as plain text", async () => {
    renderPanel([mail({ id: 11, subject: "<b>Factura</b>" })]);

    const subject = await screen.findByText("<b>Factura</b>");
    expect(subject.querySelector("b")).toBeNull();
    expect(screen.getByText("Moved to trash")).toBeTruthy();
    expect(screen.getByText("PedidosYa")).toBeTruthy();
    expect(screen.getByText("Why: Promotions")).toBeTruthy();
  });

  it("shows a mail action from before D-091 with its generic description", async () => {
    renderPanel([action({ id: 12, description: "Moved a message to the trash", undoable: true })]);

    expect(await screen.findByText("Moved a message to the trash")).toBeTruthy();
  });

  it("offers Keep on a done undoable action, named with its context, and sends it", async () => {
    const api = renderPanel([mail({ id: 13 })]);

    const keep = await screen.findByRole("button", {
      name: "Keep: Moved to trash · PedidosYa — ¿Regalo de último momento? · Promotions",
    });
    fireEvent.click(keep);

    await waitFor(() => expect(api.keepAction).toHaveBeenCalledWith(13));
    expect(api.undoAction).not.toHaveBeenCalled();
  });

  it("offers no Keep on a question, a proposal, an undone or a not undoable action", async () => {
    renderPanel([
      question({ id: 20 }),
      action({ id: 21, status: "pending", type: "proposed", description: "Delete a project" }),
      action({ id: 22, status: "undone", description: "Undone move", undoable: false }),
      action({ id: 23, description: "Not undoable", undoable: false }),
    ]);

    await screen.findByText("Undone move");
    expect(screen.queryByRole("button", { name: /^Keep/ })).toBeNull();
  });

  it("offers Keep all with the count of keepable actions, and answers how many were kept", async () => {
    const api = renderPanel([
      mail({ id: 30 }),
      mail({ id: 31, subject: "Otra" }),
      question({ id: 32 }),
    ]);

    fireEvent.click(await screen.findByRole("button", { name: "Keep all: 2 actions shown" }));

    await waitFor(() => expect(api.keepAllActions).toHaveBeenCalledTimes(1));
  });

  it("hides Keep all when no action can be kept", async () => {
    renderPanel([question({ id: 40 })]);

    await screen.findByText("Una consulta rápida");
    expect(screen.queryByRole("button", { name: /^Keep all/ })).toBeNull();
  });
});

describe("ActionsPanel order (D-111)", () => {
  it("shows the waiting actions first, in the order given, even past the 20 shown", async () => {
    const done = Array.from({ length: 22 }, (_, index) =>
      action({ id: 100 + index, description: `Done ${index}`, status: "done" }),
    );
    const waiting = [
      question({ id: 1, subject: "Primera pregunta" }),
      action({ id: 2, type: "proposed", status: "pending", description: "Segunda propuesta" }),
    ];
    renderPanel([...done, ...waiting]);

    await screen.findByText("Primera pregunta");
    const cards = screen.getAllByRole("listitem");
    expect(cards).toHaveLength(20);
    expect(cards[0]?.textContent).toContain("Primera pregunta");
    expect(cards[1]?.textContent).toContain("Segunda propuesta");
    expect(cards[2]?.textContent).toContain("Done 0");
    expect(screen.queryByText("Done 19")).toBeNull();
  });
});
