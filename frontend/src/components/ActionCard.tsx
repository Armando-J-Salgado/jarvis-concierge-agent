import { type QuestionAnswer, type ActionOut } from "../api/client";
import { Button } from "../ui/Button";
import { CARD } from "../ui/classes";
import { Tag } from "../ui/Tag";
import { actionTag, actionTitle, describeAction, isKeepable, statusLabel } from "./describeAction";

/** The callbacks of a card's buttons. The panel sends each request and shows its error. */
export interface ActionHandlers {
  onUndo: () => void;
  onKeep: () => void;
  onAccept: () => void;
  onReject: () => void;
  onAnswer: (answer: QuestionAnswer) => void;
}

// The answers of a doubtful mail, in the order the buttons show them (D-082).
const ANSWERS: readonly { answer: QuestionAnswer; text: string }[] = [
  { answer: "important", text: "Important" },
  { answer: "informational", text: "Informational" },
  { answer: "junk", text: "Junk" },
];

/**
 * One action of the panel (D-111). Every card has the same anatomy, top to bottom: one label, the
 * title, the sender, the snippet of a question, the reason of the mail, the answer or reason of
 * the decision, and a footer. Everything is plain text: the mail's content is data (D-082).
 */
export function ActionCard({
  action,
  reason,
  busy,
  onUndo,
  onKeep,
  onAccept,
  onReject,
  onAnswer,
}: ActionHandlers & { action: ActionOut; reason: string | null; busy: boolean }) {
  const tag = actionTag(action);
  const title = actionTitle(action);
  const sender = action.sender ?? "";
  const isQuestion = action.type === "question";
  const pending = action.status === "pending";
  const described = describeAction(action);

  return (
    <li className={`flex min-w-0 flex-col gap-1.5 ${CARD}`}>
      <Tag tone={tag.tone}>{tag.text}</Tag>
      <p className="break-words text-slate-100">{title}</p>
      {sender !== "" && (
        <p title={sender} className="break-all text-sm text-slate-400">
          {sender}
        </p>
      )}
      {isQuestion && action.snippet && (
        <p className="line-clamp-2 break-words text-sm text-slate-400">{action.snippet}</p>
      )}
      {action.mail_reason && <p className="break-words text-xs text-slate-400">{`Why: ${action.mail_reason}`}</p>}
      {action.answer && <p className="text-xs text-slate-300">{`Answer: ${action.answer}`}</p>}
      {reason !== null && <p className="break-words text-xs text-amber-200">{`Reason: ${reason}`}</p>}

      {pending && isQuestion && (
        <>
          <p className="text-xs text-slate-300">{statusLabel(action.status)}</p>
          <div className="grid grid-cols-[1fr_auto_1fr] gap-2">
            {ANSWERS.map(({ answer, text }) => (
              <Button
                key={answer}
                className="min-w-0 px-1!"
                aria-label={`${text}: ${action.subject ?? action.description}`}
                disabled={busy}
                onClick={() => onAnswer(answer)}
              >
                {text}
              </Button>
            ))}
          </div>
        </>
      )}

      {pending && !isQuestion && (
        <>
          <p className="text-xs text-slate-300">{statusLabel(action.status)}</p>
          <div className="grid grid-cols-2 gap-2">
            <Button
              variant="primary"
              className="min-w-0"
              aria-label={`Accept: ${action.description}`}
              disabled={busy}
              onClick={onAccept}
            >
              Accept
            </Button>
            <Button
              className="min-w-0"
              aria-label={`Reject: ${action.description}`}
              disabled={busy}
              onClick={onReject}
            >
              Reject
            </Button>
          </div>
        </>
      )}

      {!pending && (
        <div className="flex flex-wrap items-center gap-2">
          <p className="mr-auto text-xs text-slate-300">{statusLabel(action.status)}</p>
          {action.undoable && (
            <Button aria-label={`Undo: ${described}`} disabled={busy} onClick={onUndo}>
              Undo
            </Button>
          )}
          {isKeepable(action) && (
            <Button aria-label={`Keep: ${described}`} disabled={busy} onClick={onKeep}>
              Keep
            </Button>
          )}
        </div>
      )}
    </li>
  );
}
