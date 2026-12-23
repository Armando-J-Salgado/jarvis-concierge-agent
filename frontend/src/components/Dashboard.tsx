import { useState } from "react";
import { reloadPage } from "../config/page";
import { useDashboard } from "../state/contexts";
import type { ConnectionState } from "../state/reducer";
import { ActionsPanel } from "./ActionsPanel";
import { CleanupView } from "./CleanupView";
import { CommandBar } from "./CommandBar";
import { DatesPanel } from "./DatesPanel";
import { NewsPanel } from "./NewsPanel";
import { QuotaBar } from "./QuotaBar";
import { Sphere } from "./Sphere";
import { TodosPanel } from "./TodosPanel";

const CONNECTION_TEXT: Record<ConnectionState, string | null> = {
  connecting: "Connecting…",
  open: null,
  reconnecting: "Reconnecting…",
  unauthorized: "Session expired — reload the page",
  "no-token": "No session token in this page. Open the dashboard from the Jarvis server.",
};

const THINKING_STATES = new Set(["queued", "thinking", "acting"]);

export function Dashboard() {
  const { state } = useDashboard();
  const connectionText = CONNECTION_TEXT[state.connection];
  const thinking = THINKING_STATES.has(state.status.state);
  // The inbox cleanup is a view of its own, not one of the four panels (plan phase 4, § 7).
  const [cleanupOpen, setCleanupOpen] = useState(false);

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
          <button
            type="button"
            disabled
            aria-describedby="summary-hint"
            title="Available in a later phase"
            className="rounded-lg border border-white/20 px-3 py-1 text-sm text-slate-300 disabled:opacity-50"
          >
            Daily summary
          </button>
          <span id="summary-hint" className="sr-only">
            Available in a later phase
          </span>
        </div>
      </header>

      <main className="grid min-h-0 flex-1 gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)_minmax(0,1fr)]">
        {/* Wireframe (docs/Wireframe/Dashboard.drawio.png): the tall panels on top, the short ones below. */}
        <div className="flex min-h-0 flex-col gap-4">
          <ActionsPanel className="flex-[3]" />
          <NewsPanel className="flex-[1]" />
        </div>

        <section aria-label="Jarvis" className="flex flex-col items-center justify-center gap-6">
          <Sphere thinking={thinking} />
          <div className="min-h-16 max-w-xl text-center">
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
    </div>
  );
}
