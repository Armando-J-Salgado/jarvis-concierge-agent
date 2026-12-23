import { useEffect, useRef, useState } from "react";
import { ApiError, describeError } from "../api/client";
import { reloadPage } from "../config/page";
import { useApi, useDashboard } from "../state/contexts";
import type { ConnectionState } from "../state/reducer";
import { ActionsPanel } from "./ActionsPanel";
import { CleanupView } from "./CleanupView";
import { CommandBar } from "./CommandBar";
import { DatesPanel } from "./DatesPanel";
import { Orb } from "../orb/Orb";
import { OrbColors } from "../orb/OrbColors";
import { usePalette } from "../orb/palette";
import { orbStateFromStatus } from "../orb/states";
import { NewsPanel } from "./NewsPanel";
import { QuotaBar } from "./QuotaBar";
import { SummaryView } from "./SummaryView";
import { TodosPanel } from "./TodosPanel";

const CONNECTION_TEXT: Record<ConnectionState, string | null> = {
  connecting: "Connecting…",
  open: null,
  reconnecting: "Reconnecting…",
  unauthorized: "Session expired — reload the page",
  "no-token": "No session token in this page. Open the dashboard from the Jarvis server.",
};

export function Dashboard() {
  const api = useApi();
  const { state, dispatch } = useDashboard();
  const connectionText = CONNECTION_TEXT[state.connection];
  const orbState = orbStateFromStatus(state.status.state);
  const { palette, setPalette } = usePalette();
  // The inbox cleanup is a view of its own, not one of the four panels (plan phase 4, § 7).
  const [cleanupOpen, setCleanupOpen] = useState(false);
  const [summaryOpen, setSummaryOpen] = useState(false);
  const [summaryError, setSummaryError] = useState<string | null>(null);
  // A second click before the first one renders must not send a second POST /summary.
  const startingRef = useRef(false);
  const summaryRunning = state.summaryStarting || state.summary?.status === "running";

  useEffect(() => {
    // The last summary, so "View summary" is there after a reload (plan phase 5, D-097).
    let active = true;
    api
      .getSummary()
      .then((data) => {
        if (active) {
          dispatch({ type: "summary-loaded", data });
        }
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [api, dispatch]);

  async function startSummary() {
    if (startingRef.current || summaryRunning) {
      return;
    }
    startingRef.current = true;
    setSummaryError(null);
    dispatch({ type: "summary-starting" });
    try {
      await api.runSummary();
    } catch (failure) {
      // A 409 means a summary is already running: the button keeps Preparing until it is done.
      if (!(failure instanceof ApiError && failure.status === 409)) {
        dispatch({ type: "summary-start-failed" });
        setSummaryError(describeError(failure));
      }
    } finally {
      startingRef.current = false;
    }
  }

  return (
    <div className="flex min-h-dvh flex-col gap-4 bg-slate-950 bg-[radial-gradient(ellipse_at_top,_#1e293b,_#020617_70%)] p-4 text-slate-100 lg:h-dvh lg:overflow-hidden">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold tracking-tight">Jarvis</h1>
        <div className="flex items-center gap-3">
          {connectionText !== null && (
            <p role="status" className="text-sm text-amber-200">
              {connectionText}
            </p>
          )}
          {state.connection === "unauthorized" && (
            <button
              type="button"
              onClick={reloadPage}
              className="rounded-lg bg-amber-300 px-3 py-1 text-sm font-medium text-slate-950 focus-visible:ring-2 focus-visible:ring-sky-300 focus-visible:outline-none"
            >
              Reload
            </button>
          )}
          <button
            type="button"
            aria-haspopup="dialog"
            aria-expanded={cleanupOpen}
            onClick={() => setCleanupOpen(true)}
            className="rounded-lg border border-white/20 px-3 py-1 text-sm text-slate-100 hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-sky-300 focus-visible:outline-none"
          >
            Inbox cleanup
          </button>
          <div aria-live="polite" className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void startSummary()}
              disabled={summaryRunning}
              aria-busy={summaryRunning}
              className="rounded-lg border border-white/20 px-3 py-1 text-sm text-slate-100 hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-sky-300 focus-visible:outline-none disabled:opacity-50"
            >
              {summaryRunning ? "Preparing…" : "Daily summary"}
            </button>
            {state.summary?.status === "done" && (
              <button
                type="button"
                aria-haspopup="dialog"
                aria-expanded={summaryOpen}
                onClick={() => setSummaryOpen(true)}
                className="text-sm text-sky-200 underline underline-offset-2 hover:text-sky-100 focus-visible:ring-2 focus-visible:ring-sky-300 focus-visible:outline-none"
              >
                View summary
              </button>
            )}
          </div>
        </div>
        {summaryError !== null && (
          <p role="alert" className="basis-full text-right text-sm text-rose-300">
            {summaryError}
          </p>
        )}
        {state.summary?.status === "failed" && !summaryRunning && (
          <p role="status" className="basis-full text-right text-sm text-amber-200">
            The last daily summary failed. Try again.
          </p>
        )}
      </header>

      <main className="grid min-h-0 flex-1 gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)_minmax(0,1fr)]">
        {/* Wireframe (docs/Wireframe/Dashboard.drawio.png): the tall panels on top, the short ones below. */}
        <div className="flex min-h-0 flex-col gap-4">
          <ActionsPanel className="flex-[3]" />
          <NewsPanel className="flex-[1]" />
        </div>

        <section aria-label="Jarvis" className="relative flex min-h-0 min-w-0 flex-col gap-4">
          <Orb state={orbState} palette={palette} className="flex-1" />
          <OrbColors palette={palette} onChange={setPalette} />
          <div className="min-h-16 max-w-xl self-center text-center">
            <p aria-live="polite" className="text-lg text-slate-100">
              {state.reply}
            </p>
            {state.error !== null && (
              <p role="alert" className="text-sm text-rose-300">
                {state.error}
              </p>
            )}
          </div>
        </section>

        <div className="flex min-h-0 flex-col gap-4">
          <TodosPanel className="flex-[3]" />
          <DatesPanel className="flex-[1]" />
        </div>
      </main>

      <footer className="flex flex-col gap-3 rounded-2xl border border-white/10 bg-slate-900/60 p-4 backdrop-blur-md">
        <CommandBar />
        <QuotaBar quota={state.quota} />
      </footer>
      {cleanupOpen && <CleanupView onClose={() => setCleanupOpen(false)} />}
      {summaryOpen && <SummaryView data={state.summary} onClose={() => setSummaryOpen(false)} />}
    </div>
  );
}
