import { useEffect, useState } from "react";
import { describeError, type ActionOut } from "../api/client";
import { useApi, useDashboard } from "../state/contexts";
import { Button } from "../ui/Button";
import { ActionCard } from "./ActionCard";
import { isKeepable, orderActions } from "./describeAction";
import { Panel } from "./Panel";

const MAX_SHOWN = 20;
// The busy marker of "Keep all", which is not an action id.
const KEEP_ALL_BUSY = -1;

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
          setActions(orderActions(list).slice(0, MAX_SHOWN));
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

  function run(id: number, request: () => Promise<unknown>): void {
    setBusyId(id);
    setRequestError(null);
    request()
      .catch((error: unknown) => {
        setRequestError(describeError(error));
      })
      .finally(() => {
        setBusyId(null);
      });
  }

  const message = state.actionError ?? requestError;
  const keepable = actions.filter(isKeepable);

  return (
    <Panel
      id="actions-title"
      title="Actions"
      className={className}
      actions={
        keepable.length > 0 ? (
          <Button
            variant="ghost"
            aria-label={`Keep all: ${keepable.length} ${keepable.length === 1 ? "action" : "actions"} shown`}
            disabled={busyId === KEEP_ALL_BUSY}
            onClick={() => run(KEEP_ALL_BUSY, () => api.keepAllActions())}
          >
            Keep all
          </Button>
        ) : null
      }
    >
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
      <ul className="jv-list flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto pr-1">
        {actions.map((action) => (
          <ActionCard
            key={action.id}
            action={action}
            reason={state.actionReasons[action.id] ?? action.reason}
            busy={busyId === action.id}
            onUndo={() => run(action.id, () => api.undoAction(action.id))}
            onKeep={() => run(action.id, () => api.keepAction(action.id))}
            onAccept={() => run(action.id, () => api.acceptAction(action.id))}
            onReject={() => run(action.id, () => api.rejectAction(action.id))}
            onAnswer={(answer) => run(action.id, () => api.answerAction(action.id, answer))}
          />
        ))}
      </ul>
    </Panel>
  );
}
