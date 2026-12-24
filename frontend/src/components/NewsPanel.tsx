import { useEffect, useState } from "react";
import { describeError } from "../api/client";
import { safeHref } from "../links/safeUrl";
import type { Headline, NewsData, Topic } from "../news/model";
import { updatedAgo } from "../refresh/updated";
import { systemClock, useClock } from "../refresh/useClock";
import { usePanelRefresh } from "../refresh/usePanelRefresh";
import { useApi, useDashboard } from "../state/contexts";
import { Button } from "../ui/Button";
import { CARD, GROUP_HEADING, LINK } from "../ui/classes";
import { RefreshIcon } from "../ui/icons";
import { Panel } from "./Panel";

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
    <Panel
      id="news-title"
      title="News"
      className={className}
      meta={updated ?? "Not read yet"}
      actions={
        <Button
          aria-label="Refresh news"
          aria-busy={refresh.reading}
          onClick={refresh.refresh}
          disabled={busy}
          icon={<RefreshIcon spinning={refresh.reading} />}
        >
          Refresh
        </Button>
      }
    >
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
    <div className="jv-list flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto pr-1">
      {news.topics.map((topic) => (
        <TopicView key={topic.name} topic={topic} />
      ))}
    </div>
  );
}

function TopicView({ topic }: { topic: Topic }) {
  return (
    <section aria-label={topic.name} className="flex flex-col gap-2">
      <h3 className={GROUP_HEADING}>{topic.name}</h3>
      {topic.error !== null && <p className="text-sm text-amber-200">Could not read this topic</p>}
      {topic.error === null && topic.headlines.length === 0 && (
        <p className="text-sm text-slate-400">No headlines for this topic</p>
      )}
      <ul className="flex flex-col gap-1.5">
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
    <li className={`flex flex-col gap-0.5 text-sm ${CARD}`}>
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
