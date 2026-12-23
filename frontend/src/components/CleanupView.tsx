import { useEffect, useState, type ReactNode } from "react";
import { describeError } from "../api/client";
import {
  CATEGORY_NAMES,
  CLEANUP_CATEGORIES,
  type ActionCounts,
  type CleanupAction,
  type CleanupCategory,
  type CleanupData,
  type CleanupMessage,
  type CleanupPage,
  type CleanupRun,
} from "../mail/model";
import { useApi, useDashboard } from "../state/contexts";

const PAGE_SIZE = 50;

const BUTTON =
  "rounded-lg border border-white/20 px-3 py-1 text-sm text-slate-100 hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-sky-300 focus-visible:outline-none disabled:opacity-50";

const FILTERS: readonly { action: CleanupAction; label: string }[] = [
  { action: "trash", label: "Trash" },
  { action: "read", label: "Read" },
  { action: "label", label: "Label" },
];

/** The text of a pause or a failure, as the backend gives its code (plan § 7, D-088). */
const PAUSE_TEXT: Record<string, string> = {
  quota: "Paused: usage is above 90 %. Resume when the quota recovers.",
  page_error: "Paused: Gmail did not return a page. Resume to retry.",
  restart: "Paused: Jarvis restarted during the run. Resume to continue.",
  error: "Failed: the run stopped on an error. Resume to retry.",
};

const EMPTY_COUNTS: ActionCounts = { trash: 0, read: 0, label: 0, none: 0 };

function emptyRun(category: CleanupCategory): CleanupRun {
  return {
    category,
    status: "none",
    phase: null,
    pause_reason: null,
    counts: EMPTY_COUNTS,
    excluded: 0,
    approved: null,
    results: { done: 0, gone: 0, failed: 0 },
    batches: [],
  };
}

function totalOf(counts: ActionCounts): number {
  return counts.trash + counts.read + counts.label + counts.none;
}

function countsText(counts: ActionCounts): string {
  return `${counts.trash} to trash, ${counts.read} to read, ${counts.label} to label, ${counts.none} kept`;
}

/** Where a run is and what its buttons do, by the status the backend reports. */
function statusText(run: CleanupRun): string | null {
  switch (run.status) {
    case "none":
      return "Not simulated yet.";
    case "simulating":
      return `Simulating: ${totalOf(run.counts)} messages decided so far.`;
    case "simulated":
      return `Simulated: ${countsText(run.counts)}.`;
    case "paused":
    case "failed":
      return PAUSE_TEXT[run.pause_reason ?? "error"] ?? PAUSE_TEXT["error"] ?? null;
    case "approved":
      return run.approved === null ? "Approved." : `Approved: ${countsText(run.approved)}.`;
    case "executing":
      return `Executing: ${run.results.done} done, ${run.results.gone} gone, ${run.results.failed} failed so far.`;
    case "executed":
      return `Executed: ${run.results.done} done, ${run.results.gone} gone, ${run.results.failed} failed.`;
  }
}

interface RowProps {
  run: CleanupRun;
  busy: boolean;
  error: string | null;
  reviewing: boolean;
  onAction: (operation: "simulate" | "resume" | "approve" | "execute" | "undo", batchId?: string) => void;
  onReview: () => void;
  children: ReactNode;
}

function CategoryRow({ run, busy, error, reviewing, onAction, onReview, children }: RowProps) {
  const name = CATEGORY_NAMES[run.category];
  const headingId = `cleanup-${run.category}`;
  const undoable = run.batches.filter((batch) => batch.status === "executed");
  const hasMessages = totalOf(run.counts) > 0;
  const text = statusText(run);
  return (
    <section aria-labelledby={headingId} className="flex flex-col gap-2 rounded-xl border border-white/10 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id={headingId} className="text-sm font-semibold text-slate-100">
          {name}
        </h3>
        <div className="flex flex-wrap gap-2">
          {run.status === "none" && (
            <button type="button" className={BUTTON} disabled={busy} onClick={() => onAction("simulate")}>
              Simulate
            </button>
          )}
          {(run.status === "paused" || run.status === "failed") && (
            <button
              type="button"
              className={BUTTON}
              disabled={busy}
              onClick={() => onAction("resume")}
            >
              Resume
            </button>
          )}
          {run.status === "simulated" && (
            <button type="button" className={BUTTON} disabled={busy} onClick={() => onAction("approve")}>
              Approve
            </button>
          )}
          {run.status === "approved" && (
            <button type="button" className={BUTTON} disabled={busy} onClick={() => onAction("execute")}>
              Execute
            </button>
          )}
          {hasMessages && (
            <button type="button" className={BUTTON} aria-expanded={reviewing} onClick={onReview}>
              Review
            </button>
          )}
          {undoable.map((batch) => (
            <button
              key={batch.batch_id}
              type="button"
              className={BUTTON}
              disabled={busy}
              onClick={() => onAction("undo", batch.batch_id)}
            >
              Undo batch
            </button>
          ))}
        </div>
      </div>
      {text !== null && <p className="text-sm text-slate-300">{text}</p>}
      {run.excluded > 0 && <p className="text-xs text-slate-400">Excluded: {run.excluded}</p>}
      {error !== null && (
        <p role="alert" className="text-sm text-rose-300">
          {error}
        </p>
      )}
      {reviewing && children}
    </section>
  );
}

interface MessagesProps {
  category: CleanupCategory;
  editable: boolean;
  /** Changes when the run's counts or exclusions change, so the page reloads. */
  refreshKey: string;
  onChanged: () => Promise<void>;
}

/** The paginated list of one category's messages, with the exclusion checkboxes (plan § 7). */
function CategoryMessages({ category, editable, refreshKey, onChanged }: MessagesProps) {
  const api = useApi();
  const [action, setAction] = useState<CleanupAction>("trash");
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<CleanupPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    api
      .getCleanupMessages(category, { action, offset, limit: PAGE_SIZE })
      .then((data) => {
        if (active) {
          setPage(data);
          setError(null);
        }
      })
      .catch((failure: unknown) => {
        if (active) {
          setError(describeError(failure));
        }
      });
    return () => {
      active = false;
    };
  }, [api, category, action, offset, refreshKey]);

  async function change(ids: string[], excluded: boolean) {
    setBusy(true);
    setError(null);
    try {
      await api.excludeCleanupMessages(category, ids, excluded);
      await onChanged();
    } catch (failure) {
      setError(describeError(failure));
    } finally {
      setBusy(false);
    }
  }

  const items: CleanupMessage[] = page?.items ?? [];
  const total = page?.total ?? 0;
  const last = Math.min(offset + PAGE_SIZE, total);
  const notExcluded = items.filter((item) => !item.excluded).map((item) => item.id);

  return (
    <div className="flex flex-col gap-2">
      <div role="group" aria-label="Filter the messages" className="flex flex-wrap gap-2">
        {FILTERS.map((filter) => (
          <button
            key={filter.action}
            type="button"
            aria-pressed={action === filter.action}
            className={BUTTON}
            onClick={() => {
              setAction(filter.action);
              setOffset(0);
            }}
          >
            {filter.label}
          </button>
        ))}
        {editable && (
          <button
            type="button"
            className={BUTTON}
            disabled={busy || notExcluded.length === 0}
            onClick={() => void change(notExcluded, true)}
          >
            Exclude all on page
          </button>
        )}
      </div>
      {error !== null && (
        <p role="alert" className="text-sm text-rose-300">
          {error}
        </p>
      )}
      {page !== null && items.length === 0 && <p className="text-sm text-slate-400">No messages in this group.</p>}
      <ul className="flex max-h-72 flex-col gap-1 overflow-y-auto">
        {items.map((item) => (
          <li key={item.id} className="flex items-start gap-2 text-sm">
            <input
              type="checkbox"
              className="mt-1"
              checked={item.excluded}
              disabled={!editable || busy}
              aria-label={`Exclude: ${item.subject || "(no subject)"} from ${item.sender || "(unknown sender)"}`}
              onChange={() => void change([item.id], !item.excluded)}
            />
            {/* Sender and subject are plain text: React escapes them, nothing is parsed as HTML. */}
            <span className="flex min-w-0 flex-col">
              <span className="break-all text-slate-200">{item.sender || "(unknown sender)"}</span>
              <span className="break-all text-slate-400">{item.subject || "(no subject)"}</span>
            </span>
          </li>
        ))}
      </ul>
      {total > 0 && (
        <nav aria-label="Pages" className="flex items-center justify-between gap-2 text-xs text-slate-400">
          <button type="button" className={BUTTON} disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
            Previous
          </button>
          <span>
            {offset + 1}–{last} of {total}
          </span>
          <button
            type="button"
            className={BUTTON}
            disabled={offset + PAGE_SIZE >= total}
            onClick={() => setOffset(offset + PAGE_SIZE)}
          >
            Next
          </button>
        </nav>
      )}
    </div>
  );
}

interface CleanupViewProps {
  onClose: () => void;
}

/**
 * The inbox cleanup (plan phase 4, § 7, D-088, D-089): a dialog outside the four panels, opened
 * from the dashboard. It shows each category's run, reviews what would happen, and runs the
 * simulation, approval, execution and batch undo. The progress arrives as `panel` events
 * (`mail_cleanup`); the view reads GET /mail/cleanup when it opens, so a reload restores it.
 */
export function CleanupView({ onClose }: CleanupViewProps) {
  const api = useApi();
  const { state, dispatch } = useDashboard();
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busy, setBusy] = useState<CleanupCategory | null>(null);
  const [errors, setErrors] = useState<Partial<Record<CleanupCategory, string>>>({});
  const [reviewing, setReviewing] = useState<CleanupCategory | null>(null);
  const data: CleanupData | null = state.mailCleanup;
  const mail = state.mail;

  useEffect(() => {
    // Focus goes to the dialog when it opens and back to the button that opened it when it closes.
    const opener = document.activeElement;
    document.getElementById("cleanup-title")?.focus();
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

  useEffect(() => {
    let active = true;
    Promise.all([api.getMailCleanup(), api.getMail()])
      .then(([cleanup, summary]) => {
        if (active) {
          dispatch({ type: "cleanup-loaded", data: cleanup });
          dispatch({ type: "mail-loaded", data: summary });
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

  async function reload(): Promise<void> {
    dispatch({ type: "cleanup-loaded", data: await api.getMailCleanup() });
  }

  async function attempt(category: CleanupCategory, operation: () => Promise<unknown>): Promise<void> {
    setBusy(category);
    setErrors((current) => ({ ...current, [category]: undefined }));
    try {
      await operation();
      await reload();
    } catch (failure) {
      // A refusal (403 or 409) shows its reason in the row; the view keeps working.
      setErrors((current) => ({ ...current, [category]: describeError(failure) }));
    } finally {
      setBusy(null);
    }
  }

  function onAction(
    category: CleanupCategory,
    operation: "simulate" | "resume" | "approve" | "execute" | "undo",
    batchId?: string,
  ) {
    const run = data?.runs.find((item) => item.category === category) ?? emptyRun(category);
    const resumeExecute = run.phase === "execute";
    const actions: Record<typeof operation, () => Promise<unknown>> = {
      simulate: () => api.simulateCleanup(category),
      resume: () => (resumeExecute ? api.executeCleanup(category) : api.simulateCleanup(category)),
      approve: async () => {
        dispatch({ type: "cleanup-loaded", data: await api.approveCleanup(category) });
      },
      execute: () => api.executeCleanup(category),
      undo: () => api.undoCleanupBatch(batchId ?? ""),
    };
    void attempt(category, actions[operation]);
  }

  const progressLines = CLEANUP_CATEGORIES.map((category) => data?.runs.find((run) => run.category === category))
    .filter((run): run is CleanupRun => run !== undefined && (run.status === "simulating" || run.status === "executing"))
    .map((run) => `${CATEGORY_NAMES[run.category]}: ${statusText(run) ?? ""}`);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="cleanup-title"
      className="fixed inset-0 z-50 flex flex-col gap-4 overflow-y-auto bg-slate-950/95 p-6 text-slate-100 backdrop-blur-md"
    >
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="cleanup-title" tabIndex={-1} className="text-xl font-semibold tracking-tight focus:outline-none">
          Inbox cleanup
        </h2>
        <button type="button" className={BUTTON} onClick={onClose}>
          Close
        </button>
      </header>

      <p className="text-sm text-slate-300">
        {mail === null || mail.status === "none"
          ? "No triage pass yet."
          : mail.status === "failed"
            ? "The last triage pass failed."
            : `Last triage: ${mail.counts.read} marked read, ${mail.counts.trashed} moved to trash, ${mail.counts.labeled} labeled, ${mail.counts.doubtful} doubtful.${mail.more ? " More unread mail is waiting for the next triage." : ""}`}
      </p>
      {data !== null && !data.writes_allowed && (
        <p className="text-sm text-amber-200">
          Production: mail is not released yet. You can simulate, but executions are refused (D-028).
        </p>
      )}
      <div aria-live="polite" className="text-sm text-sky-200">
        {progressLines.map((line) => (
          <p key={line}>{line}</p>
        ))}
      </div>
      {loadError !== null && (
        <p role="alert" className="text-sm text-rose-300">
          {loadError}
        </p>
      )}
      {data === null && loadError === null && <p className="text-sm text-slate-400">Loading…</p>}

      {data !== null &&
        CLEANUP_CATEGORIES.map((category) => {
          const run = data.runs.find((item) => item.category === category) ?? emptyRun(category);
          return (
            <CategoryRow
              key={category}
              run={run}
              busy={busy !== null}
              error={errors[category] ?? null}
              reviewing={reviewing === category}
              onAction={(operation, batchId) => onAction(category, operation, batchId)}
              onReview={() => setReviewing(reviewing === category ? null : category)}
            >
              <CategoryMessages
                category={category}
                editable={run.status === "simulated"}
                refreshKey={`${run.status}|${run.excluded}|${JSON.stringify(run.counts)}`}
                onChanged={reload}
              />
            </CategoryRow>
          );
        })}
    </div>
  );
}
