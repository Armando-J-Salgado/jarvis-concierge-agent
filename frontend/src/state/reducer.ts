import type { DashboardEvent, QuotaPayload, StatusPayload } from "../events/schema";

export type ConnectionState = "connecting" | "open" | "reconnecting" | "unauthorized" | "no-token";

export interface DashboardState {
  connection: ConnectionState;
  status: StatusPayload;
  /** The text of the current answer, shown under the sphere. */
  reply: string;
  replyCommandId: string | null;
  /** An error of the last order or job, as the backend words it (fixed English text, D-051). */
  error: string | null;
  /** The order waiting in the queue, with its position; null once it leaves the queue. */
  queued: { commandId: string; position: number | null } | null;
  quota: QuotaPayload | null;
  /** Bumped by every action event, so the actions panel reloads GET /actions. */
  actionsVersion: number;
  /** The reason of an action's last change, by action id (GET /actions does not carry it). */
  actionReasons: Record<number, string>;
  /** A rejected undo, accept or reject, shown in the actions panel. */
  actionError: string | null;
}

export type DashboardAction =
  | { type: "socket"; state: ConnectionState }
  | { type: "event"; event: DashboardEvent }
  | { type: "quota"; quota: QuotaPayload | null };

export function initialState(connection: ConnectionState): DashboardState {
  return {
    connection,
    status: { state: "idle", position: null },
    reply: "",
    replyCommandId: null,
    error: null,
    queued: null,
    quota: null,
    actionsVersion: 0,
    actionReasons: {},
    actionError: null,
  };
}

function clearIfSame(
  queued: DashboardState["queued"],
  commandId: string | null,
): DashboardState["queued"] {
  return queued !== null && queued.commandId === commandId ? null : queued;
}

function applyEvent(state: DashboardState, event: DashboardEvent): DashboardState {
  switch (event.type) {
    case "status": {
      const startsOrder = event.payload.state === "queued" || event.payload.state === "thinking";
      const isNewOrder = startsOrder && event.command_id !== state.replyCommandId;
      const queued =
        event.payload.state === "queued" && event.command_id !== null
          ? { commandId: event.command_id, position: event.payload.position }
          : null;
      return {
        ...state,
        status: event.payload,
        queued,
        error: event.payload.state === "queued" ? null : state.error,
        reply: isNewOrder ? "" : state.reply,
        replyCommandId: isNewOrder ? event.command_id : state.replyCommandId,
      };
    }
    case "text": {
      const isNewReply = event.command_id !== state.replyCommandId;
      return {
        ...state,
        reply: (isNewReply ? "" : state.reply) + event.payload.delta,
        replyCommandId: event.command_id,
      };
    }
    case "quota":
      return { ...state, quota: event.payload };
    case "error": {
      const queued = clearIfSame(state.queued, event.command_id);
      if (event.payload.kind === "action_rejected") {
        return { ...state, queued, actionError: event.payload.message };
      }
      return { ...state, queued, error: event.payload.message };
    }
    case "action": {
      const reasons =
        event.payload.reason === null
          ? state.actionReasons
          : { ...state.actionReasons, [event.payload.action_id]: event.payload.reason };
      return {
        ...state,
        actionsVersion: state.actionsVersion + 1,
        actionReasons: reasons,
        actionError: null,
      };
    }
    case "done":
      return { ...state, queued: clearIfSame(state.queued, event.command_id) };
    case "tool":
    case "panel":
      return state;
  }
}

export function dashboardReducer(state: DashboardState, action: DashboardAction): DashboardState {
  switch (action.type) {
    case "socket":
      return { ...state, connection: action.state };
    case "event":
      return applyEvent(state, action.event);
    case "quota":
      return { ...state, quota: action.quota };
  }
}
