import { useState, type FormEvent } from "react";
import { describeError } from "../api/client";
import { useApi, useDashboard } from "../state/contexts";

const MAX_LENGTH = 4000;

/** The order bar (D-021): sends the text to POST /command. The answer comes on the WebSocket. */
export function CommandBar() {
  const api = useApi();
  const { state } = useDashboard();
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
    <form onSubmit={onSubmit} className="flex flex-col gap-2" aria-label="Order Jarvis">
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
          className="min-w-0 flex-1 rounded-xl border border-white/15 bg-slate-900/70 px-4 py-2 text-slate-100 placeholder:text-slate-400 focus-visible:ring-2 focus-visible:ring-sky-300 focus-visible:outline-none"
        />
        <button
          type="submit"
          disabled={!canSend}
          className="rounded-xl bg-sky-500 px-4 py-2 font-medium text-slate-950 focus-visible:ring-2 focus-visible:ring-sky-300 focus-visible:outline-none disabled:cursor-not-allowed disabled:bg-slate-600 disabled:text-slate-300"
        >
          Send
        </button>
      </div>
      <p role="status" className="min-h-5 text-sm text-slate-300">
        {feedback}
      </p>
    </form>
  );
}
