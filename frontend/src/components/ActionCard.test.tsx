import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ActionOut } from "../api/client";
import { ActionCard, type ActionHandlers } from "./ActionCard";

function action(overrides: Partial<ActionOut>): ActionOut {
  return {
    id: 1,
    type: "executed",
    capability: "mail",
    description: "Moved to trash",
    status: "done",
    reason: null,
    created_at: "2026-12-19T15:00:00+00:00",
    updated_at: "2026-12-19T15:00:00+00:00",
    expires_at: null,
    undoable: false,
    ...overrides,
  };
}

function handlers(): ActionHandlers {
  return {
    onUndo: vi.fn(),
    onKeep: vi.fn(),
    onAccept: vi.fn(),
    onReject: vi.fn(),
    onAnswer: vi.fn(),
  };
}

function renderCard(item: ActionOut, options: { reason?: string | null; busy?: boolean } = {}) {
  const callbacks = handlers();
  const { container } = render(
    <ul>
      <ActionCard
        action={item}
        reason={options.reason ?? item.reason}
        busy={options.busy ?? false}
        {...callbacks}
      />
    </ul>,
  );
  return { container, callbacks, card: container.querySelector("li") as HTMLLIElement };
}

function question(overrides: Partial<ActionOut>): ActionOut {
  return action({
    type: "question",
    capability: "mail",
    description: "Doubtful email: choose what to do with it",
    status: "pending",
    sender: "shop@shop.example.net",
    subject: "Una consulta rápida",
    snippet: "Hola, ¿tienen stock?",
    options: ["important", "informational", "junk"],
    answer: null,
    ...overrides,
  });
}

/** The text lines of a card, in order: its paragraphs and its tag, without the buttons. */
function lines(card: HTMLElement): string[] {
  return Array.from(card.querySelectorAll("p, span"))
    .filter((el) => el.closest("button") === null)
    .map((el) => el.textContent ?? "");
}

describe("ActionCard: the anatomy of a doubtful mail", () => {
  it("shows the label, the subject, the sender and the snippet, one per line", () => {
    const { card } = renderCard(question({ id: 3, mail_reason: "Unknown sender" }));

    expect(lines(card)).toEqual([
      "Doubtful email",
      "Una consulta rápida",
      "shop@shop.example.net",
      "Hola, ¿tienen stock?",
      "Why: Unknown sender",
      "Waiting for your decision",
    ]);
  });

  it("does not repeat the description of a question", () => {
    const { card } = renderCard(question({}));

    expect(card.textContent).not.toContain("Doubtful email: choose what to do with it");
  });

  it("puts Important, Informational and Junk in one row of three, under the waiting line", () => {
    const { card } = renderCard(question({}));

    const row = within(card).getByRole("button", { name: "Important: Una consulta rápida" }).parentElement;
    expect(row?.className).toContain("grid-cols-[1fr_auto_1fr]");
    expect(row?.children.length).toBe(3);
    const wait = within(card).getByText("Waiting for your decision");
    expect(wait.compareDocumentPosition(row as Element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("sends the chosen answer", () => {
    const { callbacks, card } = renderCard(question({}));

    fireEvent.click(within(card).getByRole("button", { name: "Junk: Una consulta rápida" }));

    expect(callbacks.onAnswer).toHaveBeenCalledWith("junk");
  });

  it("says the answer once the question is answered, without buttons", () => {
    const { card } = renderCard(question({ status: "answered", answer: "junk" }));

    expect(within(card).getByText("Answer: junk")).toBeTruthy();
    expect(within(card).queryByRole("button")).toBeNull();
    expect(within(card).getByText("Answered")).toBeTruthy();
    expect(within(card).getByText("Doubtful email").className).not.toContain("bg-amber-500/20");
  });

  it("shows the reason in amber", () => {
    const { card } = renderCard(question({ reason: "read_failed" }));

    const reason = within(card).getByText("Reason: read_failed");
    expect(reason.className).toContain("text-amber-200");
  });

  it("shows the sender, subject and snippet as plain text, never as markup", () => {
    const { container } = renderCard(question({ snippet: "<script>alert(1)</script> hola" }));

    expect(screen.getByText("<script>alert(1)</script> hola")).toBeTruthy();
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("a")).toBeNull();
  });

  it("clamps the snippet to two lines", () => {
    const { card } = renderCard(question({}));

    const snippet = within(card).getByText("Hola, ¿tienen stock?");
    expect(snippet.className).toContain("line-clamp-2");
  });
});

describe("ActionCard: the title and the sender", () => {
  it("says there is no subject when the mail has a sender and an empty subject", () => {
    const { card } = renderCard(question({ subject: "" }));

    expect(lines(card)[1]).toBe("(no subject)");
  });

  it("reads the description when there is neither a sender nor a subject", () => {
    const { card } = renderCard(
      action({ description: "Created a task", sender: null, subject: null, undoable: true }),
    );

    expect(lines(card)[0]).toBe("Mail");
    expect(lines(card)[1]).toBe("Created a task");
  });

  it("gives a long sender its full text as the title, so it can break", () => {
    const long = "a-very-long-address-that-keeps-going@an.example.org.with.many.labels.example.net";
    const { card } = renderCard(question({ sender: long }));

    const sender = within(card).getByText(long);
    expect(sender.getAttribute("title")).toBe(long);
    expect(sender.className).toContain("break-all");
    expect(sender.className).toContain("text-sm");
    expect(sender.className).toContain("text-slate-400");
  });

  it("does not put a 'From' prefix before the sender", () => {
    const { card } = renderCard(question({}));

    expect(card.textContent).not.toContain("From");
  });
});

describe("ActionCard: the anatomy of a proposal", () => {
  it("shows the label and the title, and Accept and Reject in one row of two", () => {
    const { card, callbacks } = renderCard(
      action({ type: "proposed", status: "pending", description: "Add to junk", undoable: false }),
    );

    expect(lines(card)).toEqual(["Proposal", "Add to junk", "Waiting for your decision"]);
    const accept = within(card).getByRole("button", { name: "Accept: Add to junk" });
    const reject = within(card).getByRole("button", { name: "Reject: Add to junk" });
    expect(accept.parentElement?.className).toContain("grid-cols-2");
    expect(accept.parentElement).toBe(reject.parentElement);
    fireEvent.click(accept);
    expect(callbacks.onAccept).toHaveBeenCalledTimes(1);
    fireEvent.click(reject);
    expect(callbacks.onReject).toHaveBeenCalledTimes(1);
  });

  it("shows an accepted proposal in neutral, with its status and no buttons", () => {
    const { card } = renderCard(action({ type: "proposed", status: "accepted", description: "Add to junk" }));

    expect(within(card).getByText("Proposal").className).not.toContain("bg-amber-500/20");
    expect(within(card).getByText("Accepted")).toBeTruthy();
    expect(within(card).queryByRole("button")).toBeNull();
  });
});

describe("ActionCard: an executed action", () => {
  it("shows its verb as the label, then the subject, the sender and the reason of the mail", () => {
    const { card } = renderCard(
      action({
        description: "Moved to trash",
        sender: "PedidosYa",
        subject: "¿Regalo de último momento?",
        mail_reason: "Promotions",
        status: "done",
        undoable: true,
      }),
    );

    expect(lines(card)).toEqual([
      "Moved to trash",
      "¿Regalo de último momento?",
      "PedidosYa",
      "Why: Promotions",
      "Done",
    ]);
  });

  it.each([
    ["calendar", "Calendar"],
    ["mail", "Mail"],
    ["todos_notion", "Notion"],
    ["news", "News"],
    ["system", "Jarvis"],
  ])("labels a %s action without a sender as %s", (capability, label) => {
    const { card } = renderCard(action({ capability, description: "Did a thing", sender: null }));

    expect(lines(card)[0]).toBe(label);
  });

  it("keeps the names of Undo and Keep as they were", () => {
    const { card, callbacks } = renderCard(
      action({ sender: "PedidosYa", subject: "Regalo", description: "Moved to trash", undoable: true }),
    );

    fireEvent.click(within(card).getByRole("button", { name: "Undo: Moved to trash · PedidosYa — Regalo" }));
    expect(callbacks.onUndo).toHaveBeenCalledTimes(1);
    expect(within(card).getByRole("button", { name: "Keep: Moved to trash · PedidosYa — Regalo" })).toBeTruthy();
  });

  it("puts the status on the left and Undo and Keep on the right, in one row", () => {
    const { card } = renderCard(action({ description: "Created a task", undoable: true, sender: null }));

    const undo = within(card).getByRole("button", { name: "Undo: Created a task" });
    const keep = within(card).getByRole("button", { name: "Keep: Created a task" });
    const row = undo.parentElement;
    expect(row).toBe(keep.parentElement);
    expect(row?.className).toContain("flex");
    expect(row?.firstElementChild?.textContent).toBe("Done");
  });

  it("offers no Keep for an action that cannot be undone", () => {
    const { card } = renderCard(action({ undoable: false, sender: null }));

    expect(within(card).queryByRole("button", { name: /^Keep:/ })).toBeNull();
    expect(within(card).queryByRole("button", { name: /^Undo:/ })).toBeNull();
  });

  it("shows the reason of a failed action in amber", () => {
    const { card } = renderCard(action({ status: "failed", reason: "partial" }));

    expect(within(card).getByText("Reason: partial").className).toContain("text-amber-200");
    expect(within(card).getByText("Failed")).toBeTruthy();
  });

  it("disables its buttons while a request for it runs", () => {
    const { card } = renderCard(action({ undoable: true, sender: null }), { busy: true });

    expect((within(card).getByRole("button", { name: "Undo: Moved to trash" }) as HTMLButtonElement).disabled).toBe(
      true,
    );
  });
});

describe("ActionCard: a card is plain text", () => {
  it("shows a hostile description as text", () => {
    const { container } = renderCard(action({ description: "<img src=x onerror=alert(1)>", sender: null }));

    expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeTruthy();
    expect(container.querySelector("img")).toBeNull();
  });
});
