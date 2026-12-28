import type { DashboardEvent, QuotaPayload, StatusPayload } from "../events/schema";
import { parseDatesData, type DatesData } from "../dates/model";
import { parseNewsData, type NewsData } from "../news/model";
import {
  parseCleanupData,
  parseMailSummary,
  type CleanupData,
  type MailSummary,
} from "../mail/model";
import { parseSummaryData, type SummaryData } from "../summary/model";
import { parseTodosData, type TodoItem, type TodoStatus, type TodosData } from "../todos/model";

export type ConnectionState = "connecting" | "open" | "reconnecting" | "unauthorized" | "no-token";

export interface DashboardState {
  connection: ConnectionState;
  status: StatusPayload;
  /** The text of the current answer, shown under the sphere. */
  reply: string;
  replyCommandId: string | null;
  /** An error of the last order or job, as the backend words it (fixed English text, D-051). */
  error: string | null;
  /** The order the user spoke last, shown above the answer. Null when it was typed or a summary. */
  spokenOrder: string | null;
  /** How many orders the user sent from this page (typed, spoken or the summary button). */
  ordersSent: number;
  /** The order waiting in the queue, with its position; null once it leaves the queue. */
  queued: { commandId: string; position: number | null } | null;
  quota: QuotaPayload | null;
  /** Bumped by every action event, so the actions panel reloads GET /actions. */
  actionsVersion: number;
  /** The reason of an action's last change, by action id (GET /actions does not carry it). */
  actionReasons: Record<number, string>;
  /** A rejected undo, accept or reject, shown in the actions panel. */
  actionError: string | null;
  /** The TO-DOs panel data (GET /todos, then the `panel` events). Null until the first read. */
  todos: TodosData | null;
  /**
   * The status each TO-DO had in Notion before the change this session made, by TO-DO id. Kept
   * while the change waits to sync, so unchecking it can return it (D-062).
   */
  todoOriginals: Record<string, TodoStatus>;
  /** Bumped by every TO-DO read (GET /todos or a `panel` event): the Sync control waits for it. */
  todosReads: number;
  /** The reason the TO-DO writes are refused (D-028), or null while they are allowed. */
  todosBlocked: string | null;
  /**
   * The last errors of commands, by command_id (at most MAX_COMMAND_ERRORS, the oldest dropped).
   * A Refresh checks its own job here: a failed job never sends a `panel` event.
   */
  commandErrors: Record<string, string>;
  /** The Dates panel (GET /dates, then the `panel` events). Null until the first read. */
  dates: DatesData | null;
  /** Bumped by every Dates read: the Refresh control waits for it (D-071). */
  datesReads: number;
  /** The News panel (GET /news, then the `panel` events). Null until the first read. */
  news: NewsData | null;
  /** Bumped by every News read: the Refresh control waits for it (D-071). */
  newsReads: number;
  /** The last triage pass (GET /mail, then the `mail` panel event). Null until the first read. */
  mail: MailSummary | null;
  /** The inbox cleanup (GET /mail/cleanup, then the `mail_cleanup` panel event). Null until read. */
  mailCleanup: CleanupData | null;
  /** The last daily summary (GET /summary, then the `summary` panel event). Null until read. */
  summary: SummaryData | null;
  /**
   * True from the click on "Daily summary" until the summary is done or failed (or the start was
   * refused for another reason). A 409 keeps it: a summary is already running (D-097).
   */
  summaryStarting: boolean;
}

export type DashboardAction =
  | { type: "socket"; state: ConnectionState }
  | { type: "event"; event: DashboardEvent }
  | { type: "quota"; quota: QuotaPayload | null }
  | { type: "todos-loaded"; data: TodosData }
  | { type: "todo-status"; todoId: string; status: TodoStatus }
  | { type: "todos-blocked"; reason: string }
  | { type: "dates-loaded"; data: DatesData }
  | { type: "news-loaded"; data: NewsData }
  | { type: "mail-loaded"; data: MailSummary }
  | { type: "cleanup-loaded"; data: CleanupData }
  | { type: "summary-loaded"; data: SummaryData }
  | { type: "order-sent"; spoken: string | null }
  | { type: "summary-starting" }
  | { type: "summary-start-failed" };

export function initialState(connection: ConnectionState): DashboardState {
  return {
    connection,
    status: { state: "idle", position: null },
    reply: "",
    replyCommandId: null,
    error: null,
    spokenOrder: null,
    ordersSent: 0,
    queued: null,
    quota: null,
    actionsVersion: 0,
    actionReasons: {},
    actionError: null,
    todos: null,
    todoOriginals: {},
    todosReads: 0,
    todosBlocked: null,
    commandErrors: {},
    dates: null,
    datesReads: 0,
    news: null,
    newsReads: 0,
    mail: null,
    mailCleanup: null,
    summary: null,
    summaryStarting: false,
  };
}

/**
 * A `summary` panel event: a running one keeps a start in progress; a done or failed one ends it.
 * A GET (on load) only shows the last summary: it never ends a start the user just made.
 */
function applySummaryPanel(state: DashboardState, data: SummaryData): DashboardState {
  const running = data.status === "running";
  return { ...state, summary: data, summaryStarting: running && state.summaryStarting };
}

/** The TO-DO under this id in either list of the panel, or null. */
export function findTodo(todos: TodosData | null, todoId: string): TodoItem | null {
  if (todos === null) {
    return null;
  }
  return [...todos.today, ...todos.tomorrow].find((item) => item.id === todoId) ?? null;
}

function mapTodo(todos: TodosData, todoId: string, change: (item: TodoItem) => TodoItem): TodosData {
  const apply = (list: TodoItem[]) => list.map((item) => (item.id === todoId ? change(item) : item));
  return { ...todos, today: apply(todos.today), tomorrow: apply(todos.tomorrow) };
}

/**
 * Shows a status change at once (D-062 mirror): the item keeps its place and reads as waiting to
 * sync. Changing back to the status Notion has cancels the change, as the queue does. The next
 * `panel` event corrects anything this does not foresee.
 */
function changeTodoStatus(
  state: DashboardState,
  todoId: string,
  status: TodoStatus,
): DashboardState {
  const item = findTodo(state.todos, todoId);
  if (state.todos === null || item === null) {
    return state;
  }
  const knownOriginal =
    item.original_status ??
    state.todoOriginals[todoId] ??
    (item.pending_sync ? null : item.status);
  const cancels = knownOriginal !== null && knownOriginal === status;
  const originals = cancels
    ? keepOthers(state.todoOriginals, todoId)
    : knownOriginal === null
      ? state.todoOriginals
      : { ...state.todoOriginals, [todoId]: knownOriginal };
  const pendingDelta = (cancels ? 0 : 1) - (item.pending_sync ? 1 : 0);
  const todos = mapTodo(state.todos, todoId, (current) => ({
    ...current,
    status,
    pending_sync: !cancels,
  }));
  return {
    ...state,
    todos: { ...todos, pending_sync: Math.max(0, todos.pending_sync + pendingDelta) },
    todoOriginals: originals,
  };
}

function keepOthers(originals: Record<string, TodoStatus>, todoId: string): Record<string, TodoStatus> {
  return Object.fromEntries(Object.entries(originals).filter(([id]) => id !== todoId));
}

/** A panel read replaces the panel and forgets the originals of changes that are no longer open. */
function applyTodosRead(state: DashboardState, data: TodosData): DashboardState {
  const open = new Set([...data.today, ...data.tomorrow].filter((i) => i.pending_sync).map((i) => i.id));
  const originals = Object.fromEntries(
    Object.entries(state.todoOriginals).filter(([id]) => open.has(id)),
  );
  return { ...state, todos: data, todoOriginals: originals, todosReads: state.todosReads + 1 };
}

/** A Dates read (GET or a `panel` event) replaces the panel and counts as the result of a Refresh. */
function applyDatesRead(state: DashboardState, data: DatesData): DashboardState {
  return { ...state, dates: data, datesReads: state.datesReads + 1 };
}

function applyNewsRead(state: DashboardState, data: NewsData): DashboardState {
  return { ...state, news: data, newsReads: state.newsReads + 1 };
}

/** How many command errors the state keeps: a Refresh only looks at its own recent job. */
export const MAX_COMMAND_ERRORS = 20;

/** Remembers the error of a command, and forgets the oldest ones beyond the limit. */
function rememberError(
  errors: DashboardState["commandErrors"],
  commandId: string,
  message: string,
): DashboardState["commandErrors"] {
  const kept = Object.entries(errors).filter(([id]) => id !== commandId);
  return Object.fromEntries([...kept, [commandId, message]].slice(-MAX_COMMAND_ERRORS));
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
      const queued =
        event.payload.state === "queued" && event.command_id !== null
          ? { commandId: event.command_id, position: event.payload.position }
          : null;
      // A status never clears the answer: a background job (Refresh, triage) must not erase it.
      return {
        ...state,
        status: event.payload,
        queued,
        error: event.payload.state === "queued" ? null : state.error,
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
      const commandErrors =
        event.command_id === null
          ? state.commandErrors
          : rememberError(state.commandErrors, event.command_id, event.payload.message);
      if (event.payload.kind === "action_rejected") {
        return { ...state, queued, commandErrors, actionError: event.payload.message };
      }
      return { ...state, queued, commandErrors, error: event.payload.message };
    }
    case "action": {
      // The reason is the one of the last change: a change without one forgets the old reason.
      const others = Object.entries(state.actionReasons).filter(
        ([id]) => Number(id) !== event.payload.action_id,
      );
      const reasons: Record<number, string> = Object.fromEntries(others.map(([id, r]) => [Number(id), r]));
      if (event.payload.reason !== null) {
        reasons[event.payload.action_id] = event.payload.reason;
      }
      return {
        ...state,
        actionsVersion: state.actionsVersion + 1,
        actionReasons: reasons,
        actionError: null,
      };
    }
    case "done":
      return { ...state, queued: clearIfSame(state.queued, event.command_id) };
    case "panel":
      if (event.payload.panel === "todos") {
        return applyTodosRead(state, parseTodosData(event.payload.data));
      }
      if (event.payload.panel === "dates") {
        return applyDatesRead(state, parseDatesData(event.payload.data));
      }
      if (event.payload.panel === "news") {
        return applyNewsRead(state, parseNewsData(event.payload.data));
      }
      if (event.payload.panel === "mail") {
        return { ...state, mail: parseMailSummary(event.payload.data) };
      }
      if (event.payload.panel === "mail_cleanup") {
        return { ...state, mailCleanup: parseCleanupData(event.payload.data) };
      }
      if (event.payload.panel === "summary") {
        return applySummaryPanel(state, parseSummaryData(event.payload.data));
      }
      return state;
    case "tool":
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
    case "todos-loaded":
      return applyTodosRead(state, action.data);
    case "todo-status":
      return changeTodoStatus(state, action.todoId, action.status);
    case "todos-blocked":
      return { ...state, todosBlocked: action.reason };
    case "dates-loaded":
      return applyDatesRead(state, action.data);
    case "news-loaded":
      return applyNewsRead(state, action.data);
    case "mail-loaded":
      return { ...state, mail: action.data };
    case "cleanup-loaded":
      return { ...state, mailCleanup: action.data };
    case "summary-loaded":
      return { ...state, summary: action.data };
    case "order-sent":
      return {
        ...state,
        reply: "",
        replyCommandId: null,
        error: null,
        spokenOrder: action.spoken,
        ordersSent: state.ordersSent + 1,
      };
    case "summary-starting":
      return {
        ...dashboardReducer(state, { type: "order-sent", spoken: null }),
        summaryStarting: true,
      };
    case "summary-start-failed":
      return { ...state, summaryStarting: false };
  }
}
