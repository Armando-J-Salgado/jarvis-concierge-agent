import { describe, expect, it } from "vitest";
import type { ActionOut } from "../api/client";
import { describeAction, statusLabel } from "./describeAction";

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
