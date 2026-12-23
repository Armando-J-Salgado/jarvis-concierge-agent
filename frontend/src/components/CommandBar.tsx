import { useState, type FormEvent } from "react";
import { describeError } from "../api/client";
import { useApi, useDashboard } from "../state/contexts";
import { Button } from "../ui/Button";

const MAX_LENGTH = 4000;

/** The order bar (D-021): sends the text to POST /command. The answer comes on the WebSocket. */
export function CommandBar() {
  const api = useApi();
  const { state, dispatch } = useDashboard();
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);
  // The queue position comes from the WebSocket and goes away when the order leaves the queue.
  const queued = state.queued;
  const queuedText =
    queued === null
      ? null
      : queued.position === null
        ? "Queued"
        : `Queued at position ${queued.position}`;
  const feedback = queuedText ?? sendError;
  const order = text.trim();
  const canSend = order.length > 0 && !sending;

  function onSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    if (!canSend) {
      return;
    }
    setSending(true);
    setSendError(null);
    dispatch({ type: "order-sent", spoken: null });
    api
      .postCommand(order)
      .then(() => {
        setText("");
      })
      .catch((error: unknown) => {
        setSendError(describeError(error));
      })
      .finally(() => {
        setSending(false);
      });
  }

  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-1.5" aria-label="Order Jarvis">
      <div className="flex gap-2">
        <label htmlFor="command-input" className="sr-only">
          Order for Jarvis
        </label>
        <input
          id="command-input"
          type="text"
          value={text}
          maxLength={MAX_LENGTH}
          onChange={(event) => setText(event.target.value)}
          placeholder="Type an order for Jarvis"
          autoComplete="off"
          className="min-w-0 flex-1 rounded-xl border border-white/15 bg-slate-900/70 px-4 py-2 text-slate-100 placeholder:text-slate-400 focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none"
        />
        <Button type="submit" variant="primary" size="md" disabled={!canSend}>
          Send
        </Button>
      </div>
      {/* Empty, the line takes no room; the role stays in the page for the messages. */}
      <p role="status" className="text-sm text-slate-300 empty:hidden">
        {feedback}
      </p>
    </form>
  );
}
