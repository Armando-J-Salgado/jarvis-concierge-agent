import type { ActionOut } from "../api/client";

export const STATUS_LABELS: Record<string, string> = {
  pending: "Waiting for your decision",
  done: "Done",
  undone: "Undone",
  undo_failed: "Undo failed",
  accepted: "Accepted",
  rejected: "Rejected",
  expired: "Expired",
  failed: "Failed",
  answered: "Answered",
  dismissed: "Dismissed",
  kept: "Kept",
};

export function statusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status;
}

/**
 * The text of an action in the panel, as plain text (D-091). A mail action reads
 * `<verb> · <sender> — <subject> · <reason>`, for example
 * `Moved to trash · PedidosYa — ¿Regalo de último momento? · Promotions`. An action without a
 * sender (any other action, or a mail action from before D-091) keeps its description.
 */
export function describeAction(action: ActionOut): string {
  const sender = action.sender;
  if (sender === null || sender === undefined || sender === "") {
    return action.description;
  }
  const subject = action.subject ?? "";
  const head = `${action.description} · ${sender}`;
  const withSubject = subject === "" ? head : `${head} — ${subject}`;
  const reason = action.mail_reason ?? "";
  return reason === "" ? withSubject : `${withSubject} · ${reason}`;
}
