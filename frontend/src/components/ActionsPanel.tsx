import { useEffect, useState } from "react";
import { describeError, type ActionOut, type QuestionAnswer } from "../api/client";
import { useApi, useDashboard } from "../state/contexts";
import { Button, type ButtonVariant } from "../ui/Button";
import { CARD } from "../ui/classes";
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
        {actions.map((action) => {
          const reason = state.actionReasons[action.id] ?? action.reason;
          const busy = busyId === action.id;
          const text = action.type === "executed" ? describeAction(action) : action.description;
          return (
            <li key={action.id} className={`flex flex-col gap-1.5 ${CARD}`}>
              <p className="break-words text-slate-100">{text}</p>
              {action.type === "question" && <QuestionText action={action} />}
              {action.type === "question" && action.answer && (
                <p className="text-xs text-slate-300">{`Answer: ${action.answer}`}</p>
              )}
              {reason !== null && <p className="text-xs text-amber-200">{`Reason: ${reason}`}</p>}
              <div className="flex flex-wrap items-center gap-2">
                <p className="mr-auto text-xs text-slate-300">
                  {action.type === "proposed" ? "Proposal · " : ""}
                  {statusLabel(action.status)}
                </p>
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
                      variant="primary"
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
  /** Only Accept is primary; the rest are secondary (D-106). */
  variant?: ButtonVariant;
}) {
  return (
    <Button
      variant={props.variant}
      aria-label={props.label}
      disabled={props.disabled}
      onClick={props.onClick}
    >
      {props.text}
    </Button>
  );
}
