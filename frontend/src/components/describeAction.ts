import type { ActionOut } from "../api/client";
import type { TagTone } from "../ui/Tag";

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

const CAPABILITY_LABELS: Record<string, string> = {
  calendar: "Calendar",
  mail: "Mail",
  todos_notion: "Notion",
  news: "News",
};

/**
 * The one label of an action card (D-111). A doubtful mail and a proposal are named by their
 * kind, in amber while they wait for a decision. An executed action with a sender shows its verb;
 * one without a sender shows its capability (`Jarvis` for the rest).
 */
export function actionTag(action: ActionOut): { text: string; tone: TagTone } {
  if (action.type === "question" || action.type === "proposed") {
    const text = action.type === "question" ? "Doubtful email" : "Proposal";
    return { text, tone: action.status === "pending" ? "warning" : "neutral" };
  }
  const sender = action.sender ?? "";
  if (sender !== "") {
    return { text: action.description, tone: "neutral" };
  }
  return { text: CAPABILITY_LABELS[action.capability] ?? "Jarvis", tone: "neutral" };
}

/**
 * The title of an action card (D-111): the subject of a mail. A mail without a subject reads
 * `(no subject)`; with neither a sender nor a subject, the description.
 */
export function actionTitle(action: ActionOut): string {
  const subject = action.subject ?? "";
  if (subject !== "") {
    return subject;
  }
  const sender = action.sender ?? "";
  return sender !== "" ? "(no subject)" : action.description;
}

/** A done action of the chat or the mail that can be undone: Keep can settle it (D-091). */
export function isKeepable(action: ActionOut): boolean {
  return action.type === "executed" && action.status === "done" && action.undoable;
}

/**
 * The actions that wait for a decision come first, in the order the list gives them; the rest
 * follow in the same order. The panel sorts before it cuts the list, so a pending action is never
 * hidden by the cut (D-111).
 */
export function orderActions(list: ActionOut[]): ActionOut[] {
  const waiting = list.filter((action) => action.status === "pending");
  const others = list.filter((action) => action.status !== "pending");
  return [...waiting, ...others];
}
