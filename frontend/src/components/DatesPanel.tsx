import { useEffect, useState } from "react";
import { describeError } from "../api/client";
import { calendarsWithError, groupByDay, type DateEvent, type DayEntry, type DayGroup, type DatesData } from "../dates/model";
import { safeHref } from "../links/safeUrl";
import { updatedAgo } from "../refresh/updated";
import { systemClock, useClock } from "../refresh/useClock";
import { usePanelRefresh } from "../refresh/usePanelRefresh";
import { useApi, useDashboard } from "../state/contexts";
import { Panel } from "./Panel";

const BUTTON =
  "rounded-lg border border-white/20 px-3 py-1 text-sm text-slate-100 hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-sky-300 focus-visible:outline-none disabled:opacity-50";
const LINK =
  "text-sm text-sky-200 underline underline-offset-2 break-words hover:text-sky-100 focus-visible:ring-2 focus-visible:ring-sky-300 focus-visible:outline-none";

interface DatesPanelProps {
  className?: string;
  /** Tests fix the time with this; the app uses the PC clock. */
  clock?: () => Date;
}

/**
 * The Dates panel (plan § 7, D-067): the next seven days of the calendars, grouped by day in the
 * zone of the principal calendar. It reads the cache when it opens (GET /dates); Refresh is the
 * only way to read Google Calendar (D-057), and the writes and undos arrive as `panel` events.
 */
export function DatesPanel({ className = "", clock = systemClock }: DatesPanelProps) {
  const api = useApi();
  const { state, dispatch } = useDashboard();
  const [loadError, setLoadError] = useState<string | null>(null);
  const now = useClock(clock);
  const refresh = usePanelRefresh(() => api.refreshDates(), state.datesReads, state.commandErrors);
  const dates = state.dates;
  const busy = refresh.reading || state.status.state !== "idle";

  useEffect(() => {
    let active = true;
    api
      .getDates()
      .then((data) => {
        if (active) {
          dispatch({ type: "dates-loaded", data });
        }
      })
      .catch((failure: unknown) => {
        if (active) {
          setLoadError(describeError(failure));
        }
      });
    return () => {
      active = false;
    };
  }, [api, dispatch]);

  const updated = updatedAgo(dates?.updated_at ?? null, now);
  const message = refresh.error ?? loadError;

  return (
    <Panel id="dates-title" title="Dates" className={className}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-slate-400">{updated ?? "Not read yet"}</p>
        <button
          type="button"
          aria-label="Refresh dates"
          aria-busy={refresh.reading}
          onClick={refresh.refresh}
          disabled={busy}
          className={BUTTON}
        >
          Refresh
        </button>
      </div>
      {refresh.reading && <p className="text-sm text-slate-300">Reading…</p>}
      {message !== null && (
        <p role="alert" className="text-sm text-rose-300">
          {message}
        </p>
      )}
      {dates !== null &&
        calendarsWithError(dates).map((calendar) => (
          <p key={calendar.id} className="text-sm text-amber-200">
            {`Could not read the calendar ${calendar.name}.`}
          </p>
        ))}
      {dates === null || dates.updated_at === null ? (
        <p className="text-sm text-slate-500">Press Refresh to read the calendars.</p>
      ) : (
        <DaysList dates={dates} now={now} />
      )}
    </Panel>
  );
}

function DaysList({ dates, now }: { dates: DatesData; now: Date }) {
  const groups = groupByDay(dates, now);
  if (groups.length === 0) {
    return <p className="text-sm text-slate-400">No events in the next 7 days</p>;
  }
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto pr-1">
      {groups.map((group) => (
        <DayView key={group.key} group={group} />
      ))}
    </div>
  );
}

function DayView({ group }: { group: DayGroup }) {
  return (
    <section aria-label={group.label} className="flex flex-col gap-2">
      <h3 className="text-xs font-semibold tracking-wide text-slate-400 uppercase">{group.label}</h3>
      <ul className="flex flex-col gap-2">
        {group.entries.map((entry) => (
          <EventRow key={`${group.key}-${entry.event.id}`} entry={entry} />
        ))}
      </ul>
    </section>
  );
}

function EventRow({ entry }: { entry: DayEntry }) {
  const { event, past } = entry;
  return (
    <li
      data-past={past ? "true" : "false"}
      className={`flex flex-col gap-1 rounded-xl border border-white/10 bg-white/5 p-2 ${past ? "opacity-50" : ""}`}
    >
      <div className="flex flex-wrap items-baseline gap-2 text-sm">
        <span className="text-slate-400 tabular-nums">{entry.timeText}</span>
        <EventTitle event={event} />
      </div>
      <div className="flex flex-wrap items-center gap-2 pl-1 text-xs">
        {entry.showCalendar && <span className="text-slate-400">{event.calendar_name}</span>}
        {event.location !== null && <span className="text-slate-400">{event.location}</span>}
        {past && <span className="text-slate-500">Ended</span>}
        <MeetLink event={event} />
      </div>
    </li>
  );
}

/** The title is text. It links to the calendar event only when the link is a web address. */
function EventTitle({ event }: { event: DateEvent }) {
  const href = safeHref(event.html_link);
  if (href === null) {
    return <span className="text-slate-100 break-words">{event.title}</span>;
  }
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className={`${LINK} text-slate-100`}>
      {event.title}
    </a>
  );
}

function MeetLink({ event }: { event: DateEvent }) {
  if (event.meet_url === null) {
    return null;
  }
  const href = safeHref(event.meet_url);
  if (href === null) {
    // Not a web address: shown as text, without a link (D-069).
    return <span className="text-amber-200 break-all">{event.meet_url}</span>;
  }
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" aria-label={`Meet: ${event.title}`} className={LINK}>
      Meet
    </a>
  );
}
