import { useEffect, useState } from "react";
import { describeError } from "../api/client";
import { safeHref } from "../links/safeUrl";
import type { Headline, NewsData, Topic } from "../news/model";
import { updatedAgo } from "../refresh/updated";
import { systemClock, useClock } from "../refresh/useClock";
import { usePanelRefresh } from "../refresh/usePanelRefresh";
import { useApi, useDashboard } from "../state/contexts";
import { Panel } from "./Panel";

const BUTTON =
  "rounded-lg border border-white/20 px-3 py-1 text-sm text-slate-100 hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-sky-300 focus-visible:outline-none disabled:opacity-50";
const LINK =
  "break-words text-slate-100 underline underline-offset-2 hover:text-sky-100 focus-visible:ring-2 focus-visible:ring-sky-300 focus-visible:outline-none";

interface NewsPanelProps {
  className?: string;
  /** Tests fix the time with this; the app uses the PC clock. */
  clock?: () => Date;
}

/**
 * The News panel (plan § 6 and § 7, D-066, D-069): the headlines of each interest, read with
 * Refresh only (D-057). The headlines are web text: plain text, and a link only for web addresses.
 */
export function NewsPanel({ className = "", clock = systemClock }: NewsPanelProps) {
  const api = useApi();
  const { state, dispatch } = useDashboard();
  const [loadError, setLoadError] = useState<string | null>(null);
  const now = useClock(clock);
  const refresh = usePanelRefresh(() => api.refreshNews(), state.newsReads, state.commandErrors);
  const news = state.news;
  const busy = refresh.reading || state.status.state !== "idle";

  useEffect(() => {
    let active = true;
    api
      .getNews()
      .then((data) => {
        if (active) {
          dispatch({ type: "news-loaded", data });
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

  const updated = updatedAgo(news?.updated_at ?? null, now);
  const message = refresh.error ?? loadError;

  return (
    <Panel id="news-title" title="News" className={className}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-slate-400">{updated ?? "Not read yet"}</p>
        <button
          type="button"
          aria-label="Refresh news"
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
      {news === null || news.updated_at === null ? (
        <p className="text-sm text-slate-400">News not read yet. Press Refresh.</p>
      ) : (
        <TopicsList news={news} />
      )}
    </Panel>
  );
}

function TopicsList({ news }: { news: NewsData }) {
  if (news.topics.length === 0) {
    return <p className="text-sm text-slate-400">No headlines yet.</p>;
  }
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto pr-1">
      {news.topics.map((topic) => (
        <TopicView key={topic.name} topic={topic} />
      ))}
    </div>
  );
}

function TopicView({ topic }: { topic: Topic }) {
  return (
    <section aria-label={topic.name} className="flex flex-col gap-2">
      <h3 className="text-xs font-semibold tracking-wide text-slate-400 uppercase">{topic.name}</h3>
      {topic.error !== null && <p className="text-sm text-amber-200">Could not read this topic</p>}
      {topic.error === null && topic.headlines.length === 0 && (
        <p className="text-sm text-slate-500">No headlines for this topic</p>
      )}
      <ul className="flex flex-col gap-2">
        {topic.headlines.map((headline) => (
          <HeadlineRow key={`${headline.url}-${headline.title}`} headline={headline} />
        ))}
      </ul>
    </section>
  );
}

function HeadlineRow({ headline }: { headline: Headline }) {
  const href = safeHref(headline.url);
  return (
    <li className="flex flex-col gap-0.5 rounded-xl border border-white/10 bg-white/5 p-2 text-sm">
      {href === null ? (
        <span className="break-words text-slate-100">{headline.title}</span>
      ) : (
        <a href={href} target="_blank" rel="noopener noreferrer" className={LINK}>
          {headline.title}
        </a>
      )}
      <span className="text-xs text-slate-400">{headline.source}</span>
    </li>
  );
}
