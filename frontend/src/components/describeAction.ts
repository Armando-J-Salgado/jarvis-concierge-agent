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
};

export function statusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status;
}
