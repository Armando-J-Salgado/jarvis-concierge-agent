import { useState } from "react";
import { describeError } from "../api/client";

export interface PanelRefresh {
  /** True from the Refresh until the read it asked for reaches the panel (a `panel` event). */
  reading: boolean;
  /** A sentence when the request itself was refused or could not be sent (D-050). */
  error: string | null;
  refresh: () => void;
}

/**
 * The Refresh control of a panel (D-071, D-057): `send` asks the backend to read, and `reads`
 * counts the reads the panel has received, so the control knows when the result has arrived.
 * A failed request ends the wait at once and shows its sentence in this panel only.
 */
export function usePanelRefresh(send: () => Promise<unknown>, reads: number): PanelRefresh {
  const [waitingFrom, setWaitingFrom] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const reading = waitingFrom !== null && reads === waitingFrom;

  function refresh(): void {
    setError(null);
    setWaitingFrom(reads);
    send().catch((failure: unknown) => {
      setWaitingFrom(null);
      setError(describeError(failure));
    });
  }

  return { reading, error, refresh };
}
