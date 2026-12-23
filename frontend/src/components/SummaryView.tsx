import { useEffect, type ReactNode } from "react";
import { safeHref } from "../links/safeUrl";
import {
  formatSummaryTime,
  staleText,
  type SectionFlags,
  type SummaryData,
  type InformationalItem,
  type SummarySections,
} from "../summary/model";

const BUTTON =
  "rounded-lg border border-white/20 px-3 py-1 text-sm text-slate-100 hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-sky-300 focus-visible:outline-none disabled:opacity-50";

const FALLBACK_NOTICE = "Built from the template: the wording did not fit.";

interface SectionProps {
  id: string;
  title: string;
  flags: SectionFlags;
  children: ReactNode;
}

/** One section: its heading, a notice when its read failed (D-092), then its detail. */
function Section({ id, title, flags, children }: SectionProps) {
  return (
    <section aria-labelledby={id} className="flex flex-col gap-2 rounded-xl border border-white/10 p-3">
      <h3 id={id} className="text-sm font-semibold tracking-wide text-slate-200 uppercase">
        {title}
      </h3>
      {flags.stale && <p className="text-sm text-amber-200">{staleText(flags.stale_reason)}</p>}
      {children}
    </section>
  );
}

function Sections({
  sections,
  informational,
}: {
  sections: SummarySections;
  informational: InformationalItem[];
}) {
  const { dates, mail, todos, cleanup, news } = sections;
  const moreOf = (total: number, shown: number) =>
    total > shown ? <p className="text-xs text-slate-400">and {total - shown} more</p> : null;

  return (
    <>
      <Section id="summary-dates" title="Today" flags={dates}>
        {dates.items.length === 0 && <p className="text-sm text-slate-400">No events today.</p>}
        <ul className="flex flex-col gap-1 text-sm">
          {dates.items.map((event, index) => (
            <li key={`${event.time}-${index}`} className="flex flex-wrap gap-2">
              <span className="text-slate-400">{event.time}</span>
              <span className="text-slate-100">{event.title}</span>
              {event.meet && <span className="text-sky-200">Meet</span>}
            </li>
          ))}
        </ul>
        {moreOf(dates.total, dates.items.length)}
      </Section>

      <Section id="summary-mail" title="Important email" flags={mail}>
        {mail.items.length === 0 && (
          <p className="text-sm text-slate-400">No important email in the last 24 hours.</p>
        )}
        <ul className="flex flex-col gap-1 text-sm">
          {mail.items.map((item, index) => (
            <li key={`${item.sender}-${index}`} className="flex flex-col">
              <span className="break-all text-slate-200">{item.sender || "(unknown sender)"}</span>
              <span className="break-all text-slate-400">{item.subject || "(no subject)"}</span>
            </li>
          ))}
        </ul>
        {moreOf(mail.total, mail.items.length)}
      </Section>

      <Section id="summary-todos" title="TO-DOs" flags={todos}>
        {todos.items.length === 0 && <p className="text-sm text-slate-400">No TO-DOs for today.</p>}
        <ul className="flex flex-col gap-1 text-sm">
          {todos.items.map((todo, index) => (
            <li key={`${todo.name}-${index}`} className="flex flex-wrap gap-2">
              <span className="text-slate-100">{todo.name}</span>
              {todo.project !== null && <span className="text-slate-400">{todo.project}</span>}
              <span className="text-slate-400">{todo.status}</span>
            </li>
          ))}
        </ul>
        {moreOf(todos.total, todos.items.length)}
      </Section>

      <Section id="summary-cleanup" title="Mail cleanup" flags={cleanup}>
        <p className="text-sm text-slate-200">
          Read {cleanup.read}, moved to trash {cleanup.trashed}, labeled {cleanup.labeled}, doubtful{" "}
          {cleanup.doubtful}.
        </p>
        <p className="text-sm text-slate-400">Questions waiting: {cleanup.questions}</p>
      </Section>

      <Section id="summary-news" title="News" flags={news}>
        {news.topics.length === 0 && <p className="text-sm text-slate-400">No headlines.</p>}
        {news.topics.map((topic, index) => (
          <div key={`${topic.name}-${index}`} className="flex flex-col gap-1">
            <h4 className="text-xs font-semibold tracking-wide text-slate-400 uppercase">{topic.name}</h4>
            {topic.error !== null && <p className="text-sm text-amber-200">Could not read this topic</p>}
            {topic.error === null && topic.headlines.length === 0 && (
              <p className="text-sm text-slate-500">No headlines for this topic</p>
            )}
            <ul className="flex flex-col gap-1 text-sm">
              {topic.headlines.map((headline, headlineIndex) => (
                <li key={`${headline.title}-${headlineIndex}`} className="flex flex-col">
                  {safeHref(headline.url) !== null ? (
                    <a
                      href={safeHref(headline.url) ?? undefined}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="break-words text-slate-100 underline underline-offset-2 hover:text-sky-100 focus-visible:ring-2 focus-visible:ring-sky-300 focus-visible:outline-none"
                    >
                      {headline.title}
                    </a>
                  ) : (
                    <span className="break-words text-slate-100">{headline.title}</span>
                  )}
                  <span className="text-xs text-slate-400">{headline.source}</span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </Section>

      <Section id="summary-informational" title="Informational email" flags={{ stale: false, stale_reason: null }}>
        {informational.length === 0 && (
          <p className="text-sm text-slate-400">No informational email today.</p>
        )}
        <ul className="flex flex-col gap-1 text-sm">
          {informational.map((item, index) => (
            <li key={`${item.sender}-${index}`} className="flex flex-col">
              <span className="break-all text-slate-200">{item.sender || "(unknown sender)"}</span>
              <span className="break-all text-slate-400">{item.subject || "(no subject)"}</span>
            </li>
          ))}
        </ul>
      </Section>
    </>
  );
}

interface SummaryViewProps {
  /** The last summary (the dashboard's state), or null before the first one. */
  data: SummaryData | null;
  onClose: () => void;
}

/**
 * The "Summary" view (plan phase 5, § 5): the five sections of the last daily summary in their
 * fixed order, with their notices. A dialog like "Inbox cleanup": Escape closes it, the focus
 * goes to its title on open and back to the button that opened it on close. Every text is plain
 * text (D-051, no HTML is ever injected).
 */
export function SummaryView({ data, onClose }: SummaryViewProps) {
  useEffect(() => {
    // Focus goes to the dialog when it opens and back to the button that opened it when it closes.
    const opener = document.activeElement;
    document.getElementById("summary-title")?.focus();
    return () => {
      if (opener instanceof HTMLElement) {
        opener.focus();
      }
    };
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const time = formatSummaryTime(data?.created_at ?? null);
  const sections = data?.sections ?? null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="summary-title"
      className="fixed inset-0 z-50 flex flex-col gap-4 overflow-y-auto bg-slate-950/95 p-6 text-slate-100 backdrop-blur-md"
    >
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="summary-title" tabIndex={-1} className="text-xl font-semibold tracking-tight focus:outline-none">
          Summary
        </h2>
        <button type="button" className={BUTTON} onClick={onClose}>
          Close
        </button>
      </header>

      {data === null || sections === null ? (
        <p className="text-sm text-slate-400">No summary yet.</p>
      ) : (
        <>
          {time !== null && <p className="text-sm text-slate-300">Created {time}</p>}
          {data.fallback === true && <p className="text-sm text-amber-200">{FALLBACK_NOTICE}</p>}
          <div className="flex flex-col gap-3">
            <Sections sections={sections} informational={data.informational} />
          </div>
        </>
      )}
    </div>
  );
}
