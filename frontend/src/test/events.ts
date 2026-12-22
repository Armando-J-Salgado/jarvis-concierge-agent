import type { DashboardEvent } from "../events/schema";
import { probe } from "./probe";

/** Sends an `error` event of a command to the harness under render, as the queue does (D-050). */
export function sendCommandError(commandId: string, message = "internal error"): void {
  const event = {
    v: 1,
    type: "error",
    command_id: commandId,
    ts: "2026-12-22T15:00:00Z",
    payload: { kind: "internal_error", message },
  } as unknown as DashboardEvent;
  probe.dispatch?.({ type: "event", event });
}
