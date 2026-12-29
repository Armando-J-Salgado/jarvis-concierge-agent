import type { WakeAvailability } from "../api/client";
import type { WakeIndicator } from "../voice/wake";
import { Button } from "../ui/Button";

export interface WakeToggleProps {
  /** The switch: on or off, remembered in the browser. */
  on: boolean;
  status: WakeAvailability;
  /** What the listening says now (null while switched off and available). */
  indicator: WakeIndicator | null;
  onToggle: () => void;
  /** Takes the listening back from another tab. */
  onResume: () => void;
}

/** The unavailable reason, in words, when the server cannot hear the phrase (plan 6B). */
export const WAKE_UNAVAILABLE = "Hey Jarvis is not available";

/**
 * The "Hey Jarvis" switch, next to Mute (plan 6B). Its text and `aria-pressed` say what it is; the
 * line under it says what the listening does and why it cannot, and is read politely when it changes
 * (only the change, not the whole line again). Nothing depends on the colour alone.
 */
export function WakeToggle({ on, status, indicator, onToggle, onResume }: WakeToggleProps) {
  const unavailable = status === "unavailable";
  const text = unavailable ? WAKE_UNAVAILABLE : (indicator?.text ?? "");
  const resume = !unavailable && indicator?.action === "resume";
  return (
    <div className="flex flex-col items-start gap-1">
      <Button
        variant="ghost"
        aria-pressed={on}
        disabled={unavailable}
        title={unavailable ? WAKE_UNAVAILABLE : undefined}
        onClick={onToggle}
      >
        Hey Jarvis
      </Button>
      <p aria-live="polite" className="font-sans max-w-56 text-xs text-slate-300">
        {text}
        {resume && (
          <>
            {" "}
            <button type="button" onClick={onResume} className="underline underline-offset-2 hover:text-accent focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none">
              Resume here
            </button>
          </>
        )}
      </p>
    </div>
  );
}
