/**
 * What Jarvis does, in simple words, under the orb (D-121): "Thinking…", "Checking your
 * calendar…", "Preparing the answer…". The line has a fixed height and stays mounted, so the orb
 * and the caption never move and the label does not flicker. The dot pulses only when motion is
 * allowed. The screen reader hears each change politely.
 */
export interface ActivityLabelProps {
  /** The label that is on screen, or null when Jarvis does nothing. */
  label: string | null;
}

export function ActivityLabel({ label }: ActivityLabelProps) {
  return (
    <p aria-live="polite" className="font-sans flex h-6 items-center justify-center gap-2 text-sm text-slate-300">
      {label !== null && (
        <>
          <span>{label}</span>
          <span aria-hidden="true" className="inline-block size-1.5 rounded-full bg-slate-300 motion-safe:animate-pulse" />
        </>
      )}
    </p>
  );
}
