import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type ApiClient } from "../api/client";
import type { DashboardEvent } from "../events/schema";
import { parseDatesData, type DatesData } from "../dates/model";
import { Harness } from "../test/harness";
import { probe } from "../test/probe";
import { sendCommandError } from "../test/events";
import { fakeApi } from "../test/fakeApi";
import { DatesPanel } from "./DatesPanel";

const NOW = new Date("2026-12-22T15:00:00Z"); // 09:00 on Tuesday 22 Dec in El Salvador
const clock = () => NOW;

function dates(overrides: Partial<DatesData> = {}): DatesData {
  return parseDatesData({
    updated_at: "2026-12-22T14:55:00Z",
    timezone: "America/El_Salvador",
    window: { start: "2026-12-22T00:00:00-06:00", end: "2026-12-29T00:00:00-06:00" },
    calendars: [
      { id: "p", name: "principal@example.com", primary: true, error: null },
      { id: "jt", name: "Jarvis Test", primary: false, error: null },
    ],
    events: [],
    ...overrides,
  });
}

function timed(id: string, title: string, overrides: Record<string, unknown> = {}) {
  return {
    id,
    calendar_id: "p",
    calendar_name: "principal@example.com",
    title,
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

function renderPanel(api: ApiClient) {
  render(
    <Harness api={api}>
      <DatesPanel clock={clock} />
    </Harness>,
  );
  return api;
}

/** What the backend sends after a write, a undo or a Refresh: a `panel` event. */
function panelEvent(data: DatesData) {
  const event = {
    v: 1,
    type: "panel",
    command_id: null,
    ts: "2026-12-22T15:00:00Z",
    payload: { panel: "dates", data },
  } as unknown as DashboardEvent;
  act(() => {
    probe.dispatch?.({ type: "event", event });
  });
}

describe("DatesPanel: reading and Refresh (D-071)", () => {
  it("says it was not read yet and asks for a Refresh", async () => {
    renderPanel(fakeApi({ getDates: vi.fn(async () => dates({ updated_at: null })) }));

    expect(await screen.findByText("Not read yet")).toBeTruthy();
    expect(screen.getByText("Press Refresh to read the calendars.")).toBeTruthy();
  });

  it("shows how long ago the last read was", async () => {
    renderPanel(fakeApi({ getDates: vi.fn(async () => dates()) }));

    expect(await screen.findByText("updated 5 min ago")).toBeTruthy();
  });

  it("asks the backend to read, shows that it is reading, and stops when the result arrives", async () => {
    const api = renderPanel(fakeApi({ getDates: vi.fn(async () => dates()) }));
    await screen.findByText("updated 5 min ago");

    fireEvent.click(screen.getByRole("button", { name: "Refresh dates" }));

    expect(api.refreshDates).toHaveBeenCalledTimes(1);
    expect(await screen.findByText("Reading…")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Refresh dates" }).getAttribute("aria-busy")).toBe("true");

    panelEvent(dates({ events: [timed("e1", "Reunion")] }));

    expect(screen.getByText("Reunion")).toBeTruthy();
    expect(screen.queryByText("Reading…")).toBeNull();
    expect(screen.getByRole("button", { name: "Refresh dates" }).getAttribute("aria-busy")).toBe("false");
  });

  it("shows a refused Refresh in this panel only, and stops reading", async () => {
    renderPanel(
      fakeApi({
        refreshDates: vi.fn(async () => {
          throw new ApiError(503, "Calendar is not reachable right now.");
        }),
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Refresh dates" }));

    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByText("Calendar is not reachable right now.")).toBeTruthy();
    expect(screen.queryByText("Reading…")).toBeNull();
  });

  it("shows a network failure as a sentence, not as the request", async () => {
    renderPanel(
      fakeApi({
        refreshDates: vi.fn(async () => {
          throw new TypeError("Failed to fetch");
        }),
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Refresh dates" }));

    expect(await screen.findByText("The request could not be sent. Check that Jarvis is running.")).toBeTruthy();
  });
});

describe("DatesPanel: the seven days", () => {
  it("groups the events by day, with Today and Tomorrow, in the zone of the contract", async () => {
    renderPanel(
      fakeApi({
        getDates: vi.fn(async () =>
          dates({
            events: [
              // 04:30 UTC on the 23rd is 22:30 on the 22nd in El Salvador: today, not tomorrow.
              timed("late", "Cierre", { start: "2026-12-23T04:30:00Z", end: "2026-12-23T05:00:00Z" }),
              timed("tom", "Revision", {}),
            ],
          }),
        ),
      }),
    );

    const today = await screen.findByRole("region", { name: "Today" });
    expect(within(today).getByText("Cierre")).toBeTruthy();
    expect(within(today).getByText("22:30–23:00")).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Tomorrow" })).getByText("Revision")).toBeTruthy();
  });

  it("puts all-day events first and labels them All day", async () => {
    renderPanel(
      fakeApi({
        getDates: vi.fn(async () =>
          dates({
            events: [
              timed("t", "Timed", {}),
              timed("d", "Feriado", { all_day: true, start: "2026-12-23", end: "2026-12-24" }),
            ],
          }),
        ),
      }),
    );

    const tomorrow = await screen.findByRole("region", { name: "Tomorrow" });
    const titles = within(tomorrow).getAllByRole("listitem").map((item) => item.textContent ?? "");

    expect(titles[0]).toContain("All day");
    expect(titles[0]).toContain("Feriado");
  });

  it("dims a timed event of today that has ended, and labels it", async () => {
    renderPanel(
      fakeApi({
        getDates: vi.fn(async () =>
          dates({
            events: [timed("over", "Ya paso", { start: "2026-12-22T07:00:00-06:00", end: "2026-12-22T08:00:00-06:00" })],
          }),
        ),
      }),
    );

    const item = (await screen.findByText("Ya paso")).closest("li");

    expect(item?.getAttribute("data-past")).toBe("true");
    expect(item?.className).toContain("opacity-50");
    expect(within(item as HTMLElement).getByText("Ended")).toBeTruthy();
  });

  it("names the calendar only when it is not the principal one", async () => {
    renderPanel(
      fakeApi({
        getDates: vi.fn(async () =>
          dates({
            events: [
              timed("mine", "Mio", {}),
              timed("test", "Bloque", { calendar_id: "jt", calendar_name: "Jarvis Test" }),
            ],
          }),
        ),
      }),
    );

    const tomorrow = await screen.findByRole("region", { name: "Tomorrow" });

    expect(within(tomorrow).getByText("Jarvis Test")).toBeTruthy();
    expect(within(tomorrow).queryByText("principal@example.com")).toBeNull();
  });

  it("says there are no events in the next 7 days when the window is empty", async () => {
    renderPanel(fakeApi({ getDates: vi.fn(async () => dates()) }));

    expect(await screen.findByText("No events in the next 7 days")).toBeTruthy();
  });
});

describe("DatesPanel: links and text (D-069)", () => {
  it("opens Meet and the calendar event in a new tab with noopener noreferrer", async () => {
    renderPanel(
      fakeApi({
        getDates: vi.fn(async () =>
          dates({
            events: [
              timed("m", "Revision", {
                meet_url: "https://meet.google.com/aaa-bbbb-ccc",
                html_link: "https://calendar.google.com/calendar/event?eid=x",
              }),
            ],
          }),
        ),
      }),
    );

    const meet = await screen.findByRole("link", { name: "Meet: Revision" });
    const event = screen.getByRole("link", { name: "Revision" });

    expect(meet.getAttribute("href")).toBe("https://meet.google.com/aaa-bbbb-ccc");
    expect(meet.getAttribute("target")).toBe("_blank");
    expect(meet.getAttribute("rel")).toBe("noopener noreferrer");
    expect(event.getAttribute("rel")).toBe("noopener noreferrer");
  });

  it("shows an unsafe Meet address as text, with no link", async () => {
    renderPanel(
      fakeApi({
        getDates: vi.fn(async () =>
          dates({ events: [timed("m", "Revision", { meet_url: "javascript:alert(1)" })] }),
        ),
      }),
    );

    expect(await screen.findByText("javascript:alert(1)")).toBeTruthy();
    expect(screen.queryByRole("link", { name: /Meet/ })).toBeNull();
  });

  it("shows a data: calendar link as text, with no link", async () => {
    renderPanel(
      fakeApi({
        getDates: vi.fn(async () =>
          dates({ events: [timed("m", "Cosa", { html_link: "data:text/html,<script>alert(1)</script>" })] }),
        ),
      }),
    );

    expect(await screen.findByText("Cosa")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Cosa" })).toBeNull();
  });

  it("shows a title with markup as plain text", async () => {
    const payload = '<img src="x" onerror="alert(1)">Dentista';
    const { container } = render(
      <Harness api={fakeApi({ getDates: vi.fn(async () => dates({ events: [timed("x", payload)] })) })}>
        <DatesPanel clock={clock} />
      </Harness>,
    );

    expect(await screen.findByText(payload)).toBeTruthy();
    expect(container.querySelector("img")).toBeNull();
  });

  it("never logs a title to the console", async () => {
    const log = vi.spyOn(console, "log").mockImplementation(() => undefined);
    const error = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    renderPanel(fakeApi({ getDates: vi.fn(async () => dates({ events: [timed("x", "Titulo secreto")] })) }));

    await screen.findByText("Titulo secreto");
    const logged = [log, error, warn].flatMap((spy) => spy.mock.calls.flat());
    expect(logged.some((part) => String(part).includes("Titulo secreto"))).toBe(false);
    log.mockRestore();
    error.mockRestore();
    warn.mockRestore();
  });
});

describe("DatesPanel: a calendar that cannot be read", () => {
  it("shows a short notice and keeps the other calendars' events", async () => {
    renderPanel(
      fakeApi({
        getDates: vi.fn(async () =>
          dates({
            calendars: [
              { id: "p", name: "principal@example.com", primary: true, error: null },
              { id: "jt", name: "Jarvis Test", primary: false, error: "read_failed" },
            ],
            events: [timed("mine", "Sigue visible", {})],
          }),
        ),
      }),
    );

    expect(await screen.findByText("Could not read the calendar Jarvis Test.")).toBeTruthy();
    expect(screen.getByText("Sigue visible")).toBeTruthy();
  });
});

describe("DatesPanel: a Refresh whose job fails", () => {
  it("stops reading and shows the fixed sentence when its own command fails", async () => {
    renderPanel(fakeApi());
    // Wait for the first read of the panel, so that it does not end the Refresh below.
    await screen.findByText("Not read yet");
    fireEvent.click(screen.getByRole("button", { name: "Refresh dates" }));
    expect(await screen.findByText("Reading…")).toBeTruthy();

    act(() => sendCommandError("c7", "the calendar is down (backend text)"));

    expect(await screen.findByText("The refresh failed. Try again.")).toBeTruthy();
    expect(screen.queryByText("Reading…")).toBeNull();
    expect(screen.queryByText(/backend text/)).toBeNull();
  });

  it("keeps reading when another command fails", async () => {
    renderPanel(fakeApi());
    // Wait for the first read of the panel, so that it does not end the Refresh below.
    await screen.findByText("Not read yet");
    fireEvent.click(screen.getByRole("button", { name: "Refresh dates" }));
    expect(await screen.findByText("Reading…")).toBeTruthy();

    act(() => sendCommandError("another-command"));

    expect(screen.getByText("Reading…")).toBeTruthy();
    expect(screen.queryByText("The refresh failed. Try again.")).toBeNull();
  });
});
