import { describe, expect, it } from "vitest";
import {
  addDays,
  calendarsWithError,
  dayKeyOf,
  groupByDay,
  parseDatesData,
  windowDays,
  type DatesData,
} from "./model";

const ZONE = "America/El_Salvador"; // UTC-6, no daylight saving (D-067, D-073)

function event(overrides: Record<string, unknown> = {}) {
  return {
    id: "e1",
    calendar_id: "principal@example.com",
    calendar_name: "principal@example.com",
    title: "Reunion",
    start: "2026-12-23T10:00:00-06:00",
    end: "2026-12-23T10:30:00-06:00",
    all_day: false,
    meet_url: null,
    html_link: null,
    location: null,
    status: "confirmed",
    recurring_event_id: null,
    ...overrides,
  };
}

function dates(overrides: Partial<DatesData> = {}): DatesData {
  return {
    updated_at: "2026-12-22T15:00:00Z",
    timezone: ZONE,
    window: { start: "2026-12-22T00:00:00-06:00", end: "2026-12-29T00:00:00-06:00" },
    calendars: [
      { id: "principal@example.com", name: "principal@example.com", primary: true, error: null },
      { id: "jarvis-test@group.calendar.google.com", name: "Jarvis Test", primary: false, error: null },
    ],
    events: [],
    ...overrides,
  };
}

// Tuesday 22 Dec 2026, 09:00 in El Salvador.
const NOW = new Date("2026-12-22T15:00:00Z");

describe("parseDatesData", () => {
  it("reads the contract and drops malformed events one by one", () => {
    const data = parseDatesData({
      updated_at: "2026-12-22T15:00:00Z",
      timezone: ZONE,
      window: { start: "2026-12-22T00:00:00-06:00", end: "2026-12-29T00:00:00-06:00" },
      calendars: [{ id: "a", name: "A", primary: true, error: null }, { id: 3 }],
      events: [event(), event({ id: 7 }), event({ start: "not a date" }), event({ all_day: "yes" })],
    });

    expect(data.updated_at).toBe("2026-12-22T15:00:00Z");
    expect(data.calendars.map((c) => c.id)).toEqual(["a"]);
    expect(data.events.map((e) => e.id)).toEqual(["e1"]);
  });

  it("reads anything that is not an object as an empty panel", () => {
    expect(parseDatesData(null)).toMatchObject({ updated_at: null, events: [], calendars: [] });
    expect(parseDatesData("oops")).toMatchObject({ updated_at: null, events: [] });
  });

  it("falls back to UTC when the zone is not an IANA zone, so nothing throws", () => {
    expect(parseDatesData({ timezone: "Mars/Olympus" }).timezone).toBe("UTC");
  });

  it("accepts the all-day dates of the contract (end exclusive)", () => {
    const data = parseDatesData({
      events: [event({ id: "d", all_day: true, start: "2026-12-24", end: "2026-12-26" })],
    });
    expect(data.events).toHaveLength(1);
  });

  it("keeps a window that is not valid as null", () => {
    expect(parseDatesData({ window: { start: "nope", end: "nope" } }).window).toBeNull();
  });
});

describe("the days of the window (D-067)", () => {
  it("are seven days from today in the zone of the contract", () => {
    expect(windowDays(dates(), NOW)).toEqual([
      "2026-12-22",
      "2026-12-23",
      "2026-12-24",
      "2026-12-25",
      "2026-12-26",
      "2026-12-27",
      "2026-12-28",
    ]);
  });

  it("use the zone of the contract, not the zone of the browser", () => {
    // 00:30 UTC on the 23rd is still the 22nd in El Salvador.
    expect(dayKeyOf(new Date("2026-12-23T00:30:00Z"), ZONE)).toBe("2026-12-22");
    expect(dayKeyOf(new Date("2026-12-23T00:30:00Z"), "UTC")).toBe("2026-12-23");
  });

  it("add days on the civil calendar, across months and years", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addDays("2027-02-28", 1)).toBe("2027-03-01");
  });
});

describe("groupByDay", () => {
  it("puts an event near midnight UTC on the day it has in the contract zone", () => {
    // 04:30 UTC on the 23rd is 22:30 on the 22nd in El Salvador: it is today, not tomorrow.
    const data = dates({
      events: [event({ id: "late", start: "2026-12-23T04:30:00Z", end: "2026-12-23T05:00:00Z" })],
    });

    const groups = groupByDay(data, NOW);

    expect(groups.map((g) => [g.key, g.label])).toEqual([["2026-12-22", "Today"]]);
    expect(groups[0]?.entries[0]?.timeText).toBe("22:30–23:00");
  });

  it("labels the next day Tomorrow and the rest with the weekday and the date", () => {
    const data = dates({
      events: [
        event({ id: "t", start: "2026-12-23T16:00:00Z", end: "2026-12-23T16:30:00Z" }),
        event({ id: "f", start: "2026-12-24T16:00:00Z", end: "2026-12-24T16:30:00Z" }),
      ],
    });

    const labels = groupByDay(data, NOW).map((g) => g.label);

    expect(labels).toEqual(["Tomorrow", "Thursday, Dec 24"]);
  });

  it("shows the time in the zone of the contract", () => {
    const data = dates({
      events: [event({ start: "2026-12-23T16:00:00Z", end: "2026-12-23T16:30:00Z" })],
    });

    expect(groupByDay(data, NOW)[0]?.entries[0]?.timeText).toBe("10:00–10:30");
  });

  it("puts all-day events above the timed ones of their day, with no time text", () => {
    const data = dates({
      events: [
        event({ id: "timed", start: "2026-12-23T10:00:00-06:00", end: "2026-12-23T11:00:00-06:00" }),
        event({ id: "allday", all_day: true, start: "2026-12-23", end: "2026-12-24" }),
      ],
    });

    const entries = groupByDay(data, NOW)[0]?.entries ?? [];

    expect(entries.map((e) => e.event.id)).toEqual(["allday", "timed"]);
    expect(entries[0]?.timeText).toBe("All day");
  });

  it("shows an all-day event on each day it covers, and not on the end day (end is exclusive)", () => {
    const data = dates({
      events: [event({ id: "trip", all_day: true, title: "Viaje", start: "2026-12-24", end: "2026-12-26" })],
    });

    const days = groupByDay(data, NOW).map((g) => g.key);

    expect(days).toEqual(["2026-12-24", "2026-12-25"]);
  });

  it("drops events outside the seven days", () => {
    const data = dates({
      events: [
        event({ id: "before", start: "2026-12-21T10:00:00-06:00", end: "2026-12-21T11:00:00-06:00" }),
        event({ id: "after", start: "2026-12-29T10:00:00-06:00", end: "2026-12-29T11:00:00-06:00" }),
      ],
    });

    expect(groupByDay(data, NOW)).toEqual([]);
  });

  it("shows an event of several days in each day it covers inside the window", () => {
    const data = dates({
      events: [
        event({ id: "long", start: "2026-12-22T22:00:00-06:00", end: "2026-12-24T09:00:00-06:00" }),
      ],
    });

    expect(groupByDay(data, NOW).map((g) => g.key)).toEqual([
      "2026-12-22",
      "2026-12-23",
      "2026-12-24",
    ]);
  });

  it("dims a timed event of today that has already ended, and not one still to come", () => {
    const data = dates({
      events: [
        event({ id: "over", start: "2026-12-22T07:00:00-06:00", end: "2026-12-22T08:00:00-06:00" }),
        event({ id: "later", start: "2026-12-22T18:00:00-06:00", end: "2026-12-22T19:00:00-06:00" }),
      ],
    });

    const entries = groupByDay(data, NOW)[0]?.entries ?? [];
    const past = Object.fromEntries(entries.map((e) => [e.event.id, e.past]));

    expect(past).toEqual({ over: true, later: false });
  });

  it("never dims an all-day event", () => {
    const data = dates({
      events: [event({ id: "day", all_day: true, start: "2026-12-22", end: "2026-12-23" })],
    });

    expect(groupByDay(data, NOW)[0]?.entries[0]?.past).toBe(false);
  });

  it("names the calendar only when it is not the principal one", () => {
    const data = dates({
      events: [
        event({ id: "mine" }),
        event({
          id: "test",
          calendar_id: "jarvis-test@group.calendar.google.com",
          calendar_name: "Jarvis Test",
          start: "2026-12-23T14:00:00-06:00",
          end: "2026-12-23T14:30:00-06:00",
        }),
      ],
    });

    const entries = groupByDay(data, NOW)[0]?.entries ?? [];

    expect(entries.map((e) => e.showCalendar)).toEqual([false, true]);
  });

  it("is empty when there are no events", () => {
    expect(groupByDay(dates(), NOW)).toEqual([]);
  });
});

describe("calendarsWithError", () => {
  it("lists the calendars that could not be read, and keeps the others", () => {
    const data = dates({
      calendars: [
        { id: "a", name: "A", primary: true, error: null },
        { id: "b", name: "Jarvis Test", primary: false, error: "read_failed" },
      ],
    });

    expect(calendarsWithError(data).map((c) => c.name)).toEqual(["Jarvis Test"]);
  });
});
