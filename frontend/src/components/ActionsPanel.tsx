import { useEffect, useState } from "react";
import { describeError, type ActionOut, type QuestionAnswer } from "../api/client";
import { useApi, useDashboard } from "../state/contexts";
import { Panel } from "./Panel";
import { describeAction, statusLabel } from "./describeAction";

const MAX_SHOWN = 20;
// The busy marker of "Keep all", which is not an action id.
const KEEP_ALL_BUSY = -1;

/** A done action of the chat or the mail that can be undone: Keep can settle it (D-091). */
function isKeepable(action: ActionOut): boolean {
  return action.type === "executed" && action.status === "done" && action.undoable;
}

// The answers of a doubtful mail, in the order the buttons show them (D-082).
const ANSWERS: readonly { answer: QuestionAnswer; text: string }[] = [
  { answer: "important", text: "Important" },
  { answer: "informational", text: "Informational" },
  { answer: "junk", text: "Junk" },
];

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
      {keepable.length > 0 && (
        <div className="flex justify-end">
          <button
            type="button"
            aria-label={`Keep all: ${keepable.length} ${keepable.length === 1 ? "action" : "actions"} shown`}
            disabled={busyId === KEEP_ALL_BUSY}
            onClick={() => run(KEEP_ALL_BUSY, () => api.keepAllActions())}
            className="rounded-lg border border-white/20 px-3 py-1 text-sm text-slate-100 hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-sky-300 focus-visible:outline-none disabled:opacity-50"
          >
            Keep all
          </button>
        </div>
      )}
      {actions.length === 0 && loadError === null && (
        <p className="text-sm text-slate-400">No actions yet</p>
      )}
      <ul className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto pr-1">
        {actions.map((action) => {
          const reason = state.actionReasons[action.id] ?? action.reason;
          const busy = busyId === action.id;
          const text = action.type === "executed" ? describeAction(action) : action.description;
          return (
            <li key={action.id} className="rounded-xl border border-white/10 bg-white/5 p-3">
              <p className="break-words text-slate-100">{text}</p>
              {action.type === "question" && <QuestionText action={action} />}
              <p className="text-sm text-slate-300">
                {action.type === "proposed" ? "Proposal · " : ""}
                {statusLabel(action.status)}
              </p>
              {action.type === "question" && action.answer && (
                <p className="text-sm text-slate-300">{`Answer: ${action.answer}`}</p>
              )}
              {reason !== null && <p className="text-sm text-amber-200">{`Reason: ${reason}`}</p>}
              <div className="mt-2 flex flex-wrap gap-2">
                {action.undoable && (
                  <ActionButton
                    label={`Undo: ${text}`}
                    text="Undo"
                    disabled={busy}
                    onClick={() => run(action.id, () => api.undoAction(action.id))}
                  />
                )}
                {isKeepable(action) && (
                  <ActionButton
                    label={`Keep: ${text}`}
                    text="Keep"
                    disabled={busy}
                    onClick={() => run(action.id, () => api.keepAction(action.id))}
                  />
                )}
                {action.status === "pending" && action.type === "question" &&
                  ANSWERS.map(({ answer, text }) => (
                    <ActionButton
                      key={answer}
                      label={`${text}: ${action.subject ?? action.description}`}
                      text={text}
                      disabled={busy}
                      onClick={() => run(action.id, () => api.answerAction(action.id, answer))}
                    />
                  ))}
                {action.status === "pending" && action.type !== "question" && (
                  <>
                    <ActionButton
                      label={`Accept: ${action.description}`}
                      text="Accept"
                      disabled={busy}
                      onClick={() => run(action.id, () => api.acceptAction(action.id))}
                    />
                    <ActionButton
                      label={`Reject: ${action.description}`}
                      text="Reject"
                      disabled={busy}
                      onClick={() => run(action.id, () => api.rejectAction(action.id))}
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

/** The sender, subject and snippet of a doubtful mail: data, shown as plain text (D-082). */
function QuestionText({ action }: { action: ActionOut }) {
  return (
    <dl className="mt-1 space-y-1 text-sm text-slate-300">
      <div>
        <dt className="inline text-slate-400">From </dt>
        <dd className="inline break-all">{action.sender}</dd>
      </div>
      <div>
        <dt className="inline text-slate-400">Subject </dt>
        <dd className="inline break-words">{action.subject}</dd>
      </div>
      {action.snippet ? <dd className="break-words text-slate-400">{action.snippet}</dd> : null}
    </dl>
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
