import { useEffect, useState } from "react";
import { describeError, type AcceptedOut, type ActionOut } from "../api/client";
import { useApi, useDashboard } from "../state/contexts";
import { Panel } from "./Panel";
import { statusLabel } from "./describeAction";

const MAX_SHOWN = 20;

type Operation = "undo" | "accept" | "reject";

export function ActionsPanel({ className = "" }: { className?: string }) {
  const api = useApi();
  const { state } = useDashboard();
  const [actions, setActions] = useState<ActionOut[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [requestError, setRequestError] = useState<string | null>(null);

  // Reloads the list after every action event, so undo and the other flags stay right.
  useEffect(() => {
    let active = true;
    api
      .getActions()
      .then((list) => {
        if (active) {
          setActions(list.slice(0, MAX_SHOWN));
          setLoadError(null);
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setLoadError(describeError(error));
        }
      });
    return () => {
      active = false;
    };
  }, [api, state.actionsVersion]);

  const operations: Record<Operation, (id: number) => Promise<AcceptedOut>> = {
    undo: (id) => api.undoAction(id),
    accept: (id) => api.acceptAction(id),
    reject: (id) => api.rejectAction(id),
  };

  function run(id: number, operation: Operation): void {
    setBusyId(id);
    setRequestError(null);
    operations[operation](id)
      .catch((error: unknown) => {
        setRequestError(describeError(error));
      })
      .finally(() => {
        setBusyId(null);
      });
  }

  const message = state.actionError ?? requestError;

  return (
    <Panel id="actions-title" title="Actions" className={className}>
      {loadError !== null && (
        <p role="alert" className="text-sm text-rose-300">
          {loadError}
        </p>
      )}
      {message !== null && (
        <p role="alert" className="text-sm text-rose-300">
          {message}
        </p>
      )}
      {actions.length === 0 && loadError === null && (
        <p className="text-sm text-slate-400">No actions yet</p>
      )}
      <ul className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto pr-1">
        {actions.map((action) => {
          const reason = state.actionReasons[action.id] ?? action.reason;
          const busy = busyId === action.id;
          return (
            <li key={action.id} className="rounded-xl border border-white/10 bg-white/5 p-3">
              <p className="text-slate-100">{action.description}</p>
              <p className="text-sm text-slate-300">
                {action.type === "proposed" ? "Proposal · " : ""}
                {statusLabel(action.status)}
              </p>
              {reason !== null && <p className="text-sm text-amber-200">{`Reason: ${reason}`}</p>}
              <div className="mt-2 flex flex-wrap gap-2">
                {action.undoable && (
                  <ActionButton
                    label={`Undo: ${action.description}`}
                    text="Undo"
                    disabled={busy}
                    onClick={() => run(action.id, "undo")}
                  />
                )}
                {action.status === "pending" && (
                  <>
                    <ActionButton
                      label={`Accept: ${action.description}`}
                      text="Accept"
                      disabled={busy}
                      onClick={() => run(action.id, "accept")}
                    />
                    <ActionButton
                      label={`Reject: ${action.description}`}
                      text="Reject"
                      disabled={busy}
                      onClick={() => run(action.id, "reject")}
                    />
                  </>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}

function ActionButton(props: {
  label: string;
  text: string;
  disabled: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      aria-label={props.label}
      disabled={props.disabled}
      onClick={props.onClick}
      className="rounded-lg border border-white/20 px-3 py-1 text-sm text-slate-100 hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-sky-300 focus-visible:outline-none disabled:opacity-50"
    >
      {props.text}
    </button>
  );
}
