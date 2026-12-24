import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { describeError } from "../api/client";
import { useApi, useDashboard } from "../state/contexts";
import { Button } from "../ui/Button";

const MAX_LENGTH = 4000;

/** The id of the bar: the "Type an order" button controls it (aria-controls). */
export const COMMAND_BAR_ID = "command-bar";

export interface CommandBarProps {
  /** Shown or hidden (D-112). Hidden, it keeps its draft and its focus is not taken. */
  open: boolean;
  /** Changes each time the field must take the focus again, e.g. `/` while the bar is open. */
  focusToken: number;
  /** Escape in the field: hide the bar; the dashboard gives the focus back to its button. */
  onHide: () => void;
}

/**
 * The order bar (D-021, D-112): sends the text to POST /command. The answer comes on the WebSocket.
 * It stays mounted while hidden, so the draft survives a hide. The queue notice is not here: the
 * footer shows it, also when the order was spoken (D-112).
 */
export function CommandBar({ open, focusToken, onHide }: CommandBarProps) {
  const api = useApi();
  const { dispatch } = useDashboard();
  const inputRef = useRef<HTMLInputElement>(null);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);
  const order = text.trim();
  const canSend = order.length > 0 && !sending;

  useEffect(() => {
    if (open) {
      inputRef.current?.focus();
    }
  }, [open, focusToken]);

  function onSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    if (!canSend) {
      return;
    }
    // The field keeps the focus after a send: the focus moves here before the button is disabled.
    inputRef.current?.focus();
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

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>): void {
    if (event.key === "Escape") {
      event.preventDefault();
      onHide();
    }
  }

  return (
    <form
      id={COMMAND_BAR_ID}
      hidden={!open}
      onSubmit={onSubmit}
      className={`${open ? "flex" : "hidden"} flex-col gap-1.5`}
      aria-label="Order Jarvis"
    >
      <div className="flex gap-2">
        <label htmlFor="command-input" className="sr-only">
          Order for Jarvis
        </label>
        <input
          ref={inputRef}
          id="command-input"
          type="text"
          value={text}
          maxLength={MAX_LENGTH}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Type an order for Jarvis"
          autoComplete="off"
          className="font-sans min-w-0 flex-1 rounded-xl border border-white/15 bg-slate-900/70 px-4 py-2 text-slate-100 placeholder:text-slate-400 focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none"
        />
        <Button type="submit" variant="primary" size="md" disabled={!canSend}>
          Send
        </Button>
      </div>
      {/* Empty, the line takes no room; the role stays in the page for the messages. */}
      <p role="status" className="text-sm text-slate-300 empty:hidden">
        {sendError}
      </p>
    </form>
  );
}
