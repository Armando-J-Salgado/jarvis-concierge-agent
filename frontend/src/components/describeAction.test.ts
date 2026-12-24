import { describe, expect, it } from "vitest";
import type { ActionOut } from "../api/client";
import { actionTag, actionTitle, describeAction, statusLabel } from "./describeAction";

function action(overrides: Partial<ActionOut>): ActionOut {
  return {
    id: 1,
    type: "executed",
    capability: "mail",
    description: "Moved to trash",
    status: "done",
    reason: null,
    created_at: "2026-12-22T10:00:00+00:00",
    updated_at: "2026-12-22T10:00:00+00:00",
    expires_at: null,
    undoable: true,
    ...overrides,
  };
}

describe("describeAction", () => {
  it("reads a mail action as verb · sender — subject · reason", () => {
    const text = describeAction(
      action({
        sender: "PedidosYa",
        subject: "¿Regalo de último momento?",
        mail_reason: "Promotions",
      }),
    );

    expect(text).toBe("Moved to trash · PedidosYa — ¿Regalo de último momento? · Promotions");
  });

  it("leaves out the reason when there is none (a chat write on a read message)", () => {
    const text = describeAction(
      action({ description: "Marked as read", sender: "LinkedIn", subject: "Hola" }),
    );

    expect(text).toBe("Marked as read · LinkedIn — Hola");
  });

  it("keeps a subject with markup as plain text, never as markup", () => {
    const text = describeAction(action({ sender: "a@example.org", subject: "<b>Factura</b>" }));

    expect(text).toBe("Moved to trash · a@example.org — <b>Factura</b>");
  });

  it("keeps the description of an action without a sender", () => {
    expect(describeAction(action({ sender: null, mail_reason: null }))).toBe("Moved to trash");
    expect(describeAction(action({}))).toBe("Moved to trash");
  });

  it("names the kept status", () => {
    expect(statusLabel("kept")).toBe("Kept");
  });
});

describe("actionTag (D-111: the one label of an action card)", () => {
  it("labels a doubtful mail, in amber while it waits for a decision", () => {
    const question = action({ type: "question", status: "pending", sender: "shop@example.net" });

    expect(actionTag(question)).toEqual({ text: "Doubtful email", tone: "warning" });
    expect(actionTag({ ...question, status: "answered" })).toEqual({
      text: "Doubtful email",
      tone: "neutral",
    });
  });

  it("labels a proposal, in amber while it waits for a decision", () => {
    const proposal = action({ type: "proposed", status: "pending" });

    expect(actionTag(proposal)).toEqual({ text: "Proposal", tone: "warning" });
    expect(actionTag({ ...proposal, status: "accepted" })).toEqual({ text: "Proposal", tone: "neutral" });
  });

  it("uses the verb of an executed action that has a sender", () => {
    expect(actionTag(action({ sender: "PedidosYa", description: "Labeled Promotions" }))).toEqual({
      text: "Labeled Promotions",
      tone: "neutral",
    });
  });

  it.each([
    ["calendar", "Calendar"],
    ["mail", "Mail"],
    ["todos_notion", "Notion"],
    ["news", "News"],
    ["system", "Jarvis"],
    ["something_new", "Jarvis"],
  ])("names the capability %s without a sender as %s", (capability, text) => {
    expect(actionTag(action({ capability, description: "Created a task" }))).toEqual({
      text,
      tone: "neutral",
    });
  });
});

describe("actionTitle", () => {
  it("is the subject of a mail action", () => {
    expect(actionTitle(action({ sender: "PedidosYa", subject: "¿Regalo?" }))).toBe("¿Regalo?");
  });

  it("says there is no subject when a mail has a sender but an empty subject", () => {
    expect(actionTitle(action({ sender: "PedidosYa", subject: "" }))).toBe("(no subject)");
    expect(actionTitle(action({ sender: "PedidosYa", subject: null }))).toBe("(no subject)");
  });

  it("is the description when there is neither a sender nor a subject", () => {
    expect(actionTitle(action({ description: "Created a task" }))).toBe("Created a task");
  });

  it("is the description of a proposal", () => {
    expect(actionTitle(action({ type: "proposed", description: "Add to junk" }))).toBe("Add to junk");
  });
});
