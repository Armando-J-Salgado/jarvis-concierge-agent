import { useCallback, useEffect, useRef, useState } from "react";
import type { VoiceAudio } from "../voice/audio";
import { availabilityMessage, useVoice } from "../voice/useVoice";
import { ApiError, describeError } from "../api/client";
import { reloadPage } from "../config/page";
import { useApi, useDashboard } from "../state/contexts";
import type { ConnectionState } from "../state/reducer";
import { Button } from "../ui/Button";
import { KeyboardIcon } from "../ui/icons";
import { ActionsPanel } from "./ActionsPanel";
import { CleanupView } from "./CleanupView";
import { COMMAND_BAR_ID, CommandBar } from "./CommandBar";
import { DatesPanel } from "./DatesPanel";
import { Orb } from "../orb/Orb";
import { OrbColors } from "../orb/OrbColors";
import { usePalette } from "../orb/palette";
import { orbStateFromStatus } from "../orb/states";
import { MicButton } from "./MicButton";
import { NewsPanel } from "./NewsPanel";
import { ActivityLabel } from "./ActivityLabel";
import { ReplyCaption } from "./ReplyCaption";
import { VoiceToggle } from "./VoiceToggle";
import { WakeToggle } from "./WakeToggle";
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

/** The line about the queue, shown in the footer (D-112): also for an order that was spoken. */
function queueText(queued: { position: number | null } | null): string | null {
  if (queued === null) {
    return null;
  }
  return queued.position === null ? "Queued" : `Queued at position ${queued.position}`;
}

/** Keys of a text field: a `/` typed there is text, not a shortcut (D-112). */
function isTextTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) {
    return false;
  }
  return target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}

export interface DashboardProps {
  /** Tests inject a fake sound; the page uses the browser's audio. */
  audio?: VoiceAudio;
}

export function Dashboard({ audio }: DashboardProps = {}) {
  const api = useApi();
  const { state, dispatch } = useDashboard();
  const connectionText = CONNECTION_TEXT[state.connection];
  const voice = useVoice({ audio });
  // The orb follows the microphone and the voice first, then the order status (D-107).
  // "Hey Jarvis" listening (the phrase, the order or the follow-up) shows as listening too (plan 6B).
  const orbState =
    voice.phase === "listening" || voice.wakeOpen
      ? "listening"
      : voice.phase === "transcribing"
        ? "thinking"
        : voice.speech.phase === "preparing"
          ? "thinking"
          : voice.speech.phase === "speaking"
            ? "speaking"
            : orbStateFromStatus(state.status.state);
  const { palette, setPalette } = usePalette();
  // The inbox cleanup is a view of its own, not one of the four panels (plan phase 4, § 7).
  const [cleanupOpen, setCleanupOpen] = useState(false);
  const [summaryOpen, setSummaryOpen] = useState(false);
  const [summaryError, setSummaryError] = useState<string | null>(null);
  // A second click before the first one renders must not send a second POST /summary.
  const startingRef = useRef(false);
  const summaryRunning = state.summaryStarting || state.summary?.status === "running";
  // The order bar starts hidden at every load and is not remembered (D-112).
  const [barOpen, setBarOpen] = useState(false);
  const [focusToken, setFocusToken] = useState(0);
  const barButtonRef = useRef<HTMLButtonElement>(null);
  const showBar = useCallback(() => {
    setBarOpen(true);
    setFocusToken((token) => token + 1);
  }, []);
  const hideBar = useCallback(() => {
    // The button stays on the page, so the focus goes there before the bar hides.
    barButtonRef.current?.focus();
    setBarOpen(false);
  }, []);
  const voicePhase = voice.phase;

  useEffect(() => {
    // `/` opens the bar and focuses the field. Ignored in a dialog, in a text field, with a
    // modifier, and while the microphone records (D-112).
    const onKey = (event: KeyboardEvent): void => {
      if (event.key !== "/" || event.ctrlKey || event.altKey || event.metaKey) {
        return;
      }
      if (document.querySelector('[role="dialog"]') !== null || isTextTarget(event.target)) {
        return;
      }
      if (voicePhase === "listening" || voicePhase === "starting") {
        return;
      }
      event.preventDefault();
      showBar();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [showBar, voicePhase]);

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
    <div className="flex min-h-dvh flex-col gap-3.5 bg-slate-950 bg-[radial-gradient(ellipse_at_top,_#1e293b,_#020617_70%)] p-4 text-slate-100 lg:h-dvh lg:overflow-hidden">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="font-display text-2xl font-semibold tracking-tight">Jarvis</h1>
        <div className="flex min-w-0 flex-wrap items-center gap-3">
          {connectionText !== null && (
            <p role="status" className="text-sm text-amber-200">
              {connectionText}
            </p>
          )}
          {state.connection === "unauthorized" && (
            <button
              type="button"
              onClick={reloadPage}
              className="rounded-lg bg-amber-300 px-3 py-1 text-sm font-medium text-slate-950 focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none"
            >
              Reload
            </button>
          )}
          <Button
            aria-haspopup="dialog"
            aria-expanded={cleanupOpen}
            onClick={() => setCleanupOpen(true)}
          >
            Inbox cleanup
          </Button>
          <div aria-live="polite" className="flex items-center gap-2">
            <Button onClick={() => void startSummary()} disabled={summaryRunning} aria-busy={summaryRunning}>
              {summaryRunning ? "Preparing…" : "Daily summary"}
            </Button>
            {state.summary?.status === "done" && (
              <Button
                variant="ghost"
                aria-haspopup="dialog"
                aria-expanded={summaryOpen}
                onClick={() => setSummaryOpen(true)}
              >
                View summary
              </Button>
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

      {/* Narrow screens: the orb first (it has the microphone), then the panels (D-108). From lg on the
          columns keep their places: the panels left and right, the orb in the middle. */}
      <main className="grid min-h-0 flex-1 gap-3.5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)_minmax(0,1fr)]">
        <section aria-label="Jarvis" className="relative flex min-h-0 min-w-0 flex-col gap-3.5 lg:col-start-2 lg:row-start-1">
          {/* A very faint accent glow behind the orb (D-106, at most 6 %). */}
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_center,color-mix(in_oklab,var(--jv-accent)_6%,transparent),transparent_60%)]"
          />
          <Orb
            state={orbState}
            palette={palette}
            getLevel={voice.getLevel}
            center={<MicButton voice={voice} />}
            className="flex-1"
          />
          {/* Mute and "Hey Jarvis", together at the top left (plan 6B). */}
          <div className="absolute left-0 top-0 z-10 flex items-start gap-2">
            <VoiceToggle muted={voice.muted} onToggle={voice.toggleMuted} className="" />
            <WakeToggle
              on={voice.wakeOn}
              status={voice.wakeStatus}
              indicator={voice.wakeIndicator}
              onToggle={voice.toggleWake}
              onResume={voice.wakeResume}
            />
          </div>
          <OrbColors palette={palette} onChange={setPalette} />
          <ActivityLabel label={voice.label} />
          {/* One caption per answer: its fade starts again with each command (D-119). */}
          <ReplyCaption
            key={state.replyCommandId ?? "no-answer"}
            phase={voice.phase}
            seconds={voice.seconds}
            speech={voice.speech}
            notice={voice.notice}
            unavailable={availabilityMessage(voice.available)}
            reply={state.reply}
            spokenOrder={state.spokenOrder}
            error={state.error}
            barOpen={barOpen}
            onTypeInstead={showBar}
            onShowText={voice.showAllText}
          />
        </section>

        {/* Wireframe (docs/Wireframe/Dashboard.drawio.png): the tall panels on top, the short ones below (3:2, D-106). */}
        <div className="flex min-h-0 flex-col gap-3.5 lg:col-start-1 lg:row-start-1">
          <ActionsPanel className="jv-panel-top" />
          <NewsPanel className="jv-panel-bottom" />
        </div>


        <div className="flex min-h-0 flex-col gap-3.5 lg:col-start-3 lg:row-start-1">
          <TodosPanel className="jv-panel-top" />
          <DatesPanel className="jv-panel-bottom" />
        </div>
      </main>

      {/* The footer is always one row: the quota, the queue line and the button that shows the bar.
          Narrow screens keep it at the bottom of the view (D-108). */}
      <footer className="sticky bottom-0 z-10 flex flex-col gap-2 rounded-2xl border border-white/[0.08] bg-slate-900/95 px-3.5 py-2.5 shadow-lg backdrop-blur-md">
        <CommandBar open={barOpen} focusToken={focusToken} onHide={hideBar} />
        <div className="flex items-center gap-3">
          <div className="min-w-0 flex-1">
            <QuotaBar quota={state.quota} />
          </div>
          <p role="status" className="shrink-0 text-xs text-slate-300 tabular-nums empty:hidden">
            {queueText(state.queued)}
          </p>
          <Button
            ref={barButtonRef}
            variant="ghost"
            icon={<KeyboardIcon size={14} />}
            aria-expanded={barOpen}
            aria-controls={COMMAND_BAR_ID}
            onClick={() => (barOpen ? hideBar() : showBar())}
          >
            {barOpen ? "Hide" : "Type an order"}
          </Button>
        </div>
      </footer>
      {cleanupOpen && <CleanupView onClose={() => setCleanupOpen(false)} />}
      {summaryOpen && <SummaryView data={state.summary} onClose={() => setSummaryOpen(false)} />}
    </div>
  );
}
