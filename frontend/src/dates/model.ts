// The Dates panel data as the backend sends it (`dates/service.py`: `panel_data`; the same shape
// comes from GET /dates and from the `panel` event with panel "dates"). Malformed events and
// calendars are dropped one by one, so one bad row never breaks the panel (D-067).
//
// Days are civil dates ("YYYY-MM-DD") in the zone of the contract (`timezone`), never in the zone
// of the browser. The all-day `end` is exclusive, as the connector sends it.

export interface DateCalendar {
  id: string;
  name: string;
  primary: boolean;
  /** A fixed code (e.g. "read_failed") when this calendar could not be read; null otherwise. */
  error: string | null;
}

export interface DateEvent {
  id: string;
  calendar_id: string;
  calendar_name: string;
  title: string;
  /** An ISO instant for timed events; "YYYY-MM-DD" for all-day events. */
  start: string;
  end: string;
  all_day: boolean;
  meet_url: string | null;
  html_link: string | null;
  location: string | null;
  status: string;
  recurring_event_id: string | null;
}

export interface DateWindow {
  start: string;
  end: string;
}

export interface DatesData {
  /** ISO timestamp of the last Refresh that worked, or null before the first one. */
  updated_at: string | null;
  /** The zone of the principal calendar; every day and time is shown in it. */
  timezone: string;
  /** Null when the contract window is missing or unreadable. */
  window: DateWindow | null;
  calendars: DateCalendar[];
  events: DateEvent[];
}

/** One event as it shows under one of the days it covers. */
export interface DayEntry {
  event: DateEvent;
  /** A timed event of today that has already ended: shown dimmed. */
  past: boolean;
  /** "HH:MM–HH:MM" in the zone of the contract, or "All day". */
  timeText: string;
  /** True when the event is not in the principal calendar. */
  showCalendar: boolean;
}

export interface DayGroup {
  /** The civil day, "YYYY-MM-DD" in the zone of the contract. */
  key: string;
  /** "Today", "Tomorrow" or the weekday with the date, in English (D-051). */
  label: string;
  entries: DayEntry[];
}

const DAYS_SHOWN = 7;
const CIVIL_DATE = /^\d{4}-\d{2}-\d{2}$/;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isValidInstant(value: unknown): value is string {
  return typeof value === "string" && !Number.isNaN(Date.parse(value));
}

function isValidZone(zone: unknown): zone is string {
  if (typeof zone !== "string" || zone === "") {
    return false;
  }
  try {
    new Intl.DateTimeFormat("en-US", { timeZone: zone });
    return true;
  } catch {
    return false;
  }
}

function isDateCalendar(value: unknown): value is DateCalendar {
  return (
    isRecord(value) &&
    typeof value["id"] === "string" &&
    typeof value["name"] === "string" &&
    typeof value["primary"] === "boolean" &&
    (value["error"] === null || typeof value["error"] === "string")
  );
}

function isDateEvent(value: unknown): value is DateEvent {
  if (
    !isRecord(value) ||
    typeof value["id"] !== "string" ||
    typeof value["calendar_id"] !== "string" ||
    typeof value["calendar_name"] !== "string" ||
    typeof value["title"] !== "string" ||
    typeof value["all_day"] !== "boolean"
  ) {
    return false;
  }
  const start = value["start"];
  const end = value["end"];
  if (value["all_day"]) {
    return typeof start === "string" && typeof end === "string" && CIVIL_DATE.test(start) && CIVIL_DATE.test(end);
  }
  return isValidInstant(start) && isValidInstant(end);
}

function optionalText(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function toEvent(value: DateEvent): DateEvent {
  return {
    id: value.id,
    calendar_id: value.calendar_id,
    calendar_name: value.calendar_name,
    title: value.title,
    start: value.start,
    end: value.end,
    all_day: value.all_day,
    meet_url: optionalText(value.meet_url),
    html_link: optionalText(value.html_link),
    location: optionalText(value.location),
    status: typeof value.status === "string" ? value.status : "confirmed",
    recurring_event_id: optionalText(value.recurring_event_id),
  };
}

function readWindow(value: unknown): DateWindow | null {
  if (!isRecord(value) || !isValidInstant(value["start"]) || !isValidInstant(value["end"])) {
    return null;
  }
  return { start: value["start"], end: value["end"] };
}

/** Reads a panel payload. Anything that is not an object reads as an empty panel. */
export function parseDatesData(raw: unknown): DatesData {
  const data = isRecord(raw) ? raw : {};
  const updated = data["updated_at"];
  const calendars = Array.isArray(data["calendars"]) ? data["calendars"] : [];
  const events = Array.isArray(data["events"]) ? data["events"] : [];
  const zone = data["timezone"];
  return {
    updated_at: typeof updated === "string" ? updated : null,
    timezone: isValidZone(zone) ? zone : "UTC",
    window: readWindow(data["window"]),
    calendars: calendars.filter(isDateCalendar),
    events: events.filter(isDateEvent).map(toEvent),
  };
}

/** "YYYY-MM-DD" of an instant, as it reads in the zone. */
export function dayKeyOf(instant: Date, timeZone: string): string {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(instant);
  const pick = (type: string): string => parts.find((part) => part.type === type)?.value ?? "";
  return `${pick("year")}-${pick("month")}-${pick("day")}`;
}

/** "HH:MM" of an instant, as it reads in the zone. */
function clockOf(instant: Date, timeZone: string): string {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(instant);
  const pick = (type: string): string => parts.find((part) => part.type === type)?.value ?? "00";
  return `${pick("hour")}:${pick("minute")}`;
}

/** The civil day `days` after `key`. Pure calendar arithmetic, so no zone is involved. */
export function addDays(key: string, days: number): string {
  const [year = 1970, month = 1, day = 1] = key.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day + days)).toISOString().slice(0, 10);
}

/** The seven civil days shown, from the day of the window start (or today when there is none). */
export function windowDays(data: DatesData, now: Date): string[] {
  const first =
    data.window === null
      ? dayKeyOf(now, data.timezone)
      : dayKeyOf(new Date(data.window.start), data.timezone);
  return Array.from({ length: DAYS_SHOWN }, (_, index) => addDays(first, index));
}

/** The days an event covers, in the zone of the contract (all-day: `end` is exclusive). */
function eventDays(event: DateEvent, zone: string): string[] {
  if (event.all_day) {
    const days: string[] = [];
    for (let key = event.start; key < event.end && days.length < 400; key = addDays(key, 1)) {
      days.push(key);
    }
    return days.length > 0 ? days : [event.start];
  }
  const startMs = Date.parse(event.start);
  const endMs = Date.parse(event.end);
  const lastMs = endMs > startMs ? endMs - 1 : startMs;
  const last = dayKeyOf(new Date(lastMs), zone);
  const days: string[] = [];
  for (let key = dayKeyOf(new Date(startMs), zone); key <= last && days.length < 400; key = addDays(key, 1)) {
    days.push(key);
  }
  return days;
}

function startOf(event: DateEvent): number {
  return event.all_day ? Date.parse(`${event.start}T00:00:00Z`) : Date.parse(event.start);
}

function timeTextOf(event: DateEvent, zone: string): string {
  if (event.all_day) {
    return "All day";
  }
  return `${clockOf(new Date(event.start), zone)}–${clockOf(new Date(event.end), zone)}`;
}

function labelOf(key: string, todayKey: string): string {
  if (key === todayKey) {
    return "Today";
  }
  if (key === addDays(todayKey, 1)) {
    return "Tomorrow";
  }
  const [year = 1970, month = 1, day = 1] = key.split("-").map(Number);
  // A civil date has no zone: UTC formats it as written.
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "UTC",
    weekday: "long",
    month: "short",
    day: "numeric",
  }).format(new Date(Date.UTC(year, month - 1, day)));
}

/**
 * The events of the seven days, grouped by day (plan § 7, D-067). Days without events are left
 * out. All-day events come first in their day, then the timed ones by start.
 */
export function groupByDay(data: DatesData, now: Date): DayGroup[] {
  const zone = data.timezone;
  const days = windowDays(data, now);
  const todayKey = dayKeyOf(now, zone);
  const principal = new Set(data.calendars.filter((c) => c.primary).map((c) => c.id));
  const byDay = new Map<string, DayEntry[]>(days.map((key) => [key, []]));

  for (const event of data.events) {
    for (const key of eventDays(event, zone)) {
      const entries = byDay.get(key);
      if (entries === undefined) {
        continue;
      }
      const past = !event.all_day && key === todayKey && Date.parse(event.end) <= now.getTime();
      entries.push({
        event,
        past,
        timeText: timeTextOf(event, zone),
        showCalendar: !principal.has(event.calendar_id),
      });
    }
  }

  return days.flatMap((key) => {
    const entries = byDay.get(key) ?? [];
    if (entries.length === 0) {
      return [];
    }
    entries.sort((a, b) => {
      if (a.event.all_day !== b.event.all_day) {
        return a.event.all_day ? -1 : 1;
      }
      return startOf(a.event) - startOf(b.event);
    });
    return [{ key, label: labelOf(key, todayKey), entries }];
  });
}

/** The calendars the backend could not read: the panel shows a notice for each (D-065). */
export function calendarsWithError(data: DatesData): DateCalendar[] {
  return data.calendars.filter((calendar) => calendar.error !== null);
}
