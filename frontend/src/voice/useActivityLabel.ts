/**
 * The label under the orb, held for at least 900 ms before it changes (D-121). The rule is in
 * `holdLabel` (activity.ts); this hook only keeps the timer and the state.
 */
import { useEffect, useRef, useState } from "react";
import { holdLabel, type ShownLabel } from "./activity";

export function useActivityLabel(target: string | null): string | null {
  const shown = useRef<ShownLabel>({ text: null, since: Number.NEGATIVE_INFINITY });
  const [text, setText] = useState<string | null>(null);

  useEffect(() => {
    let timer: number | undefined;
    const apply = (): void => {
      const { next, wakeAt } = holdLabel(shown.current, target, Date.now());
      if (next !== shown.current) {
        shown.current = next;
        setText(next.text);
      }
      if (wakeAt !== null) {
        timer = window.setTimeout(apply, Math.max(0, wakeAt - Date.now()));
      }
    };
    apply();
    return () => window.clearTimeout(timer);
  }, [target]);

  return text;
}
