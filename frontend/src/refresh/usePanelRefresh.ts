import { useRef, useState } from "react";
import { describeError, type AcceptedOut } from "../api/client";

/**
 * The sentence a Refresh shows when its job failed. Fixed English text: the backend's own message
 * is never shown here (D-050).
 */
export const REFRESH_FAILED = "The refresh failed. Try again.";

export interface PanelRefresh {
  /** True from the Refresh until the read it asked for reaches the panel, or its job fails. */
  reading: boolean;
  /** A sentence when the request was refused, or the job failed; null otherwise. */
  error: string | null;
  refresh: () => void;
}

/**
 * The Refresh control of a panel (D-071, D-057). `send` asks the backend to read; `reads` counts
 * the reads the panel has received, so the control knows when the result has arrived. `failures`
 * holds the errors of commands by command_id (reducer `commandErrors`): when the job of this
 * Refresh fails, the wait ends and the panel shows REFRESH_FAILED. Other commands do not matter.
 */
export function usePanelRefresh(
  send: () => Promise<AcceptedOut>,
  reads: number,
  failures: Readonly<Record<string, string>>,
): PanelRefresh {
  const [waiting, setWaiting] = useState<{ from: number; commandId: string | null } | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Each Refresh gets a number: an answer to an older Refresh must not overwrite a newer one.
  const attempt = useRef(0);
  const commandId = waiting?.commandId ?? null;
  const failed = commandId !== null && commandId in failures;
  const reading = waiting !== null && reads === waiting.from && !failed;

  function refresh(): void {
    attempt.current += 1;
    const mine = attempt.current;
    setError(null);
    setWaiting({ from: reads, commandId: null });
    send()
      .then((accepted) => {
        if (attempt.current === mine) {
          setWaiting({ from: reads, commandId: accepted.command_id });
        }
      })
      .catch((failure: unknown) => {
        if (attempt.current === mine) {
          setWaiting(null);
          setError(describeError(failure));
        }
      });
  }

  return { reading, error: error ?? (failed ? REFRESH_FAILED : null), refresh };
}
