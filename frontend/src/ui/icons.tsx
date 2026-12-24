/** Small inline SVG icons (no icon library, D-106). They are decorative: a Button hides them. */
import type { ReactNode } from "react";

/** The reload arrow. It turns while `spinning` (still with reduced motion). */
export function RefreshIcon({ spinning = false }: { spinning?: boolean }) {
  return (
    <svg
      viewBox="0 0 16 16"
      width="14"
      height="14"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={spinning ? "motion-safe:animate-spin" : undefined}
    >
      <path d="M13.5 8a5.5 5.5 0 1 1-1.6-3.9" />
      <path d="M13.5 2.5v3h-3" />
    </svg>
  );
}

/** The shared outline of the icons of the voice: 16 px, stroked, decorative. */
function StrokeIcon({ children, size = 16 }: { children: ReactNode; size?: number }) {
  return (
    <svg
      viewBox="0 0 16 16"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {children}
    </svg>
  );
}

/** A microphone (talk to Jarvis). */
export function MicIcon({ size }: { size?: number }) {
  return (
    <StrokeIcon size={size}>
      <rect x="6" y="1.5" width="4" height="8" rx="2" />
      <path d="M3.5 7.5a4.5 4.5 0 0 0 9 0" />
      <path d="M8 12v2.5" />
    </StrokeIcon>
  );
}

/** An arrow up in a circle: send the order. */
export function SendIcon({ size }: { size?: number }) {
  return (
    <StrokeIcon size={size}>
      <path d="M8 13V3" />
      <path d="M3.8 7.2 8 3l4.2 4.2" />
    </StrokeIcon>
  );
}

/** A cross: cancel the recording or stop the voice. */
export function CloseIcon({ size }: { size?: number }) {
  return (
    <StrokeIcon size={size}>
      <path d="M4 4l8 8" />
      <path d="M12 4l-8 8" />
    </StrokeIcon>
  );
}

/** A speaker; with a slash when the voice is muted. */
export function SpeakerIcon({ muted = false }: { muted?: boolean }) {
  return (
    <StrokeIcon>
      <path d="M2.5 6.2h2.2L8 3.5v9l-3.3-2.7H2.5z" />
      {muted ? <path d="M10.5 6 14 10" /> : <path d="M10.5 5.8a3 3 0 0 1 0 4.4" />}
      {muted && <path d="M14 6l-3.5 4" />}
    </StrokeIcon>
  );
}

/** A check mark: finish a TO-DO (the swipe to the right shows it). */
export function CheckIcon({ size = 14 }: { size?: number }) {
  return (
    <StrokeIcon size={size}>
      <path d="M3 8.5l3 3 7-7" />
    </StrokeIcon>
  );
}

/** A play triangle: start a TO-DO. */
export function PlayIcon({ size = 14 }: { size?: number }) {
  return (
    <StrokeIcon size={size}>
      <path d="M5 3.5v9l7-4.5z" />
    </StrokeIcon>
  );
}

/** Two bars: pause a TO-DO. */
export function PauseIcon({ size = 14 }: { size?: number }) {
  return (
    <StrokeIcon size={size}>
      <path d="M5.5 3.5v9" />
      <path d="M10.5 3.5v9" />
    </StrokeIcon>
  );
}

/** A keyboard: type an order. */
export function KeyboardIcon({ size }: { size?: number }) {
  return (
    <StrokeIcon size={size}>
      <rect x="1.5" y="4" width="13" height="8" rx="1.5" />
      <path d="M4 6.5h.01M6.5 6.5h.01M9 6.5h.01M11.5 6.5h.01M4.5 9.5h7" />
    </StrokeIcon>
  );
}
