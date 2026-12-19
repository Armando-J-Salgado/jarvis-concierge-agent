import { useState } from "react";
import { describeError } from "../api/client";
import { useApi, useDashboard } from "../state/contexts";
import { Panel } from "./Panel";

/** The TO-DOs frame. Its content comes in the next feature; this is the Refresh button (D-057). */
export function TodosPanel() {
  const api = useApi();
  const { state } = useDashboard();
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const busy = sending || state.status.state !== "idle";

  function refresh(): void {
    setSending(true);
    setError(null);
    api
      .refreshTodos()
      .catch((failure: unknown) => {
        setError(describeError(failure));
      })
      .finally(() => {
        setSending(false);
      });
  }

  return (
    <Panel id="todos-title" title="TO-DOs">
      <div className="flex justify-end">
        <button
          type="button"
          onClick={refresh}
          disabled={busy}
          className="rounded-lg border border-white/20 px-3 py-1 text-sm text-slate-100 hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-sky-300 focus-visible:outline-none disabled:opacity-50"
        >
          Refresh
        </button>
      </div>
      {error !== null && (
        <p role="alert" className="text-sm text-rose-300">
          {error}
        </p>
      )}
      <p className="text-sm text-slate-400">No TO-DOs loaded yet</p>
    </Panel>
  );
}
