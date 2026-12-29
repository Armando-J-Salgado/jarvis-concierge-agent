/**
 * The keys of the microphone (plan phase 6, D-107): Space or Enter sends, Escape cancels while
 * recording and silences the voice while it speaks. Pure, so the rules are tested without a page.
 */
import type { VoicePhase } from "./useVoice";

/** Where the focus is: a text field, a link, the microphone button, another button or the page. */
export type KeyTarget = "text" | "link" | "mic" | "button" | "other";

export interface KeyContext {
  key: string;
  repeat: boolean;
  target: KeyTarget;
  dialogOpen: boolean;
  phase: VoicePhase;
  speaking: boolean;
  /** A listening for the phrase or the follow-up is open (plan 6B): Escape closes it. */
  wakeOpen?: boolean;
}

export type KeyAction = "send" | "cancel" | "stop-speaking";

/** What a key press does to the voice, or null when it must reach the page unchanged. */
export function voiceKeyAction(context: KeyContext): KeyAction | null {
  if (context.repeat || context.dialogOpen) {
    return null;
  }
  if (context.key === "Escape") {
    if (context.target === "text" || context.target === "link") {
      return null;
    }
    if (context.phase === "starting" || context.phase === "listening" || context.wakeOpen === true) {
      return "cancel";
    }
    return context.speaking && context.phase === "idle" ? "stop-speaking" : null;
  }
  const isSendKey = context.key === " " || context.key === "Enter";
  if (!isSendKey || context.phase !== "listening") {
    return null;
  }
  return context.target === "text" || context.target === "link" || context.target === "button" ? null : "send";
}
