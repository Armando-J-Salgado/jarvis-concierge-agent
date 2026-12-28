// The WebSocket envelope of the backend (`backend/src/jarvis/events/schema.py`, version 1).
// Every event is {v, type, command_id, ts, payload}. Unknown or malformed events are dropped by
// parseEvent: the dashboard must never break on something it does not understand.

export const PROTOCOL_VERSION = 1;

export type StatusState = "idle" | "queued" | "thinking" | "acting";

export interface StatusPayload {
  state: StatusState;
  position: number | null;
  /**
   * What the order is doing now, in simple terms (D-121): "calendar", "mail", "todos", "news" or
   * "writing". Optional and open: a value the dashboard does not know is kept as it is, and is
   * ignored by the label. Null or absent when there is nothing to say.
   */
  step?: string | null;
}

export interface TextPayload {
  delta: string;
}

export interface ToolPayload {
  name: string;
  allowed: boolean;
  reason: string;
  rule: string;
}

export interface ActionPayload {
  action_id: number;
  action_type: string;
  status: string;
  capability: string;
  description: string;
  reason: string | null;
  /** A mail action's sender, subject and reason of its decision (D-091): plain text, or null. */
  sender?: string | null;
  subject?: string | null;
  mail_reason?: string | null;
}

export interface QuotaPayload {
  five_hour_pct: number | null;
  seven_day_pct: number | null;
  five_hour_resets_at: number | null;
  seven_day_resets_at: number | null;
}

export interface ErrorPayload {
  kind: string;
  message: string;
}

export interface DonePayload {
  session_id: string | null;
}

export interface PanelPayload {
  panel: string;
  data: Record<string, unknown>;
}

interface Envelope<TType extends string, TPayload> {
  v: typeof PROTOCOL_VERSION;
  type: TType;
  command_id: string | null;
  ts: string;
  payload: TPayload;
}

export type DashboardEvent =
  | Envelope<"status", StatusPayload>
  | Envelope<"text", TextPayload>
  | Envelope<"tool", ToolPayload>
  | Envelope<"action", ActionPayload>
  | Envelope<"quota", QuotaPayload>
  | Envelope<"error", ErrorPayload>
  | Envelope<"done", DonePayload>
  | Envelope<"panel", PanelPayload>;

export type EventType = DashboardEvent["type"];

type Guard = (value: unknown) => boolean;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const isString = (value: unknown): value is string => typeof value === "string";
const isNumber = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value);
const isBoolean = (value: unknown): value is boolean => typeof value === "boolean";
const isNullable =
  (guard: Guard): Guard =>
  (value) =>
    value === null || guard(value);

const STATUS_STATES: readonly string[] = ["idle", "queued", "thinking", "acting"];

const PAYLOAD_GUARDS: Record<EventType, Guard> = {
  status: (p) =>
    isRecord(p) && typeof p["state"] === "string" && STATUS_STATES.includes(p["state"]) &&
    isNullable(isNumber)(p["position"]) &&
    (p["step"] === undefined || isNullable(isString)(p["step"])),
  text: (p) => isRecord(p) && isString(p["delta"]),
  tool: (p) =>
    isRecord(p) &&
    isString(p["name"]) &&
    isBoolean(p["allowed"]) &&
    isString(p["reason"]) &&
    isString(p["rule"]),
  action: (p) =>
    isRecord(p) &&
    isNumber(p["action_id"]) &&
    isString(p["action_type"]) &&
    isString(p["status"]) &&
    isString(p["capability"]) &&
    isString(p["description"]) &&
    isNullable(isString)(p["reason"]) &&
    (p["sender"] === undefined || isNullable(isString)(p["sender"])) &&
    (p["subject"] === undefined || isNullable(isString)(p["subject"])) &&
    (p["mail_reason"] === undefined || isNullable(isString)(p["mail_reason"])),
  quota: (p) =>
    isRecord(p) &&
    isNullable(isNumber)(p["five_hour_pct"]) &&
    isNullable(isNumber)(p["seven_day_pct"]) &&
    isNullable(isNumber)(p["five_hour_resets_at"]) &&
    isNullable(isNumber)(p["seven_day_resets_at"]),
  error: (p) => isRecord(p) && isString(p["kind"]) && isString(p["message"]),
  done: (p) => isRecord(p) && isNullable(isString)(p["session_id"]),
  panel: (p) => isRecord(p) && isString(p["panel"]) && isRecord(p["data"]),
};

function isEventType(value: unknown): value is EventType {
  return typeof value === "string" && Object.prototype.hasOwnProperty.call(PAYLOAD_GUARDS, value);
}

/**
 * Parses one WebSocket message. Returns null for anything that is not a version-1 event of a
 * known type with a well-formed payload. Never throws.
 */
export function parseEvent(raw: unknown): DashboardEvent | null {
  if (typeof raw !== "string") {
    return null;
  }
  let data: unknown;
  try {
    data = JSON.parse(raw);
  } catch {
    return null;
  }
  if (!isRecord(data) || data["v"] !== PROTOCOL_VERSION) {
    return null;
  }
  const type = data["type"];
  if (!isEventType(type)) {
    return null;
  }
  const commandId = data["command_id"];
  const ts = data["ts"];
  if (!isNullable(isString)(commandId) || !isString(ts) || Number.isNaN(Date.parse(ts))) {
    return null;
  }
  if (!PAYLOAD_GUARDS[type](data["payload"])) {
    return null;
  }
  return {
    v: PROTOCOL_VERSION,
    type,
    command_id: commandId,
    ts,
    payload: data["payload"],
  } as DashboardEvent;
}
