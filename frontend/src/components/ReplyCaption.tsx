import type { ReactNode } from "react";
import type { VoicePhase } from "../voice/useVoice";
import { Button } from "../ui/Button";

/** Answers longer than this are read as a scrollable block, left aligned (D-107). */
export const SHORT_REPLY = 160;
/** The longest recording, as the voice sends it by itself. */
const MAX_SECONDS = 30;

export interface ReplyCaptionProps {
  phase: VoicePhase;
  seconds: number;
  /** The sentence that sounds now, or null. */
  sentence: string | null;
  /** A notice of the voice (amber), or null. */
  notice: string | null;
  /** Why the voice is off or loading, shown when there is no answer to show; null when ready. */
  unavailable: string | null;
  reply: string;
  /** The order the user spoke, shown above the answer in a small grey line. */
  spokenOrder: string | null;
  /** An error of the last order (rose, as before). */
  error: string | null;
  /** Whether the order bar is shown: then "Type instead" is not offered (D-112). */
  barOpen?: boolean;
  /** Opens the order bar. Without it, no "Type instead" button is shown. */
  onTypeInstead?: () => void;
}

/** The notices that tell the user to type the order (the microphone, the voice). */
function asksToType(text: string | null): boolean {
  return text !== null && /type your order/i.test(text);
}

function clock(totalSeconds: number): string {
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

/**
 * The caption under the orb (D-107). Its height is fixed, so the orb never shrinks for a long
 * answer: a long text scrolls inside it. It shows, in this order: what the recording is doing,
 * the sentence that sounds, or the whole answer.
 */
export function ReplyCaption({
  phase,
  seconds,
  sentence,
  notice,
  unavailable,
  reply,
  spokenOrder,
  error,
  barOpen = false,
  onTypeInstead,
}: ReplyCaptionProps) {
  const recording = phase === "listening" || phase === "starting" || phase === "transcribing";
  const speaking = !recording && sentence !== null;
  const showSpokenOrder = spokenOrder !== null && (speaking || !recording);
  const quiet = recording || speaking;
  const fallback = !recording && !speaking && reply === "" ? unavailable : null;
  const long = reply.length > SHORT_REPLY;
  const offerTyping =
    onTypeInstead !== undefined && !barOpen && (asksToType(notice) || asksToType(fallback));

  let body: ReactNode;
  if (phase === "listening") {
    body = (
      <>
        <p className="font-sans text-lg text-slate-100 tabular-nums">{`Listening… ${clock(seconds)} / ${clock(MAX_SECONDS)}`}</p>
        <p className="text-xs text-slate-400">Space or Enter sends, Esc cancels</p>
      </>
    );
  } else if (phase === "starting") {
    body = <p className="text-lg text-slate-100">Waiting for the microphone…</p>;
  } else if (phase === "transcribing") {
    body = <p className="text-lg text-slate-100">Transcribing…</p>;
  } else if (speaking) {
    body = <p className="font-display text-lg text-slate-100">{sentence}</p>;
  } else if (fallback !== null) {
    body = <p className="font-sans text-lg text-amber-200">{fallback}</p>;
  } else {
    body = long ? (
      <p className="font-display w-full text-left text-base text-slate-100">{reply}</p>
    ) : (
      <p className="font-display text-lg text-slate-100">{reply}</p>
    );
  }

  return (
    <div
      className={`flex h-[clamp(4rem,22dvh,15rem)] w-full max-w-xl flex-col overflow-y-auto lg:h-[clamp(7rem,22dvh,14rem)] [justify-content:safe_center] self-center text-center`}
    >
      {showSpokenOrder && (
        <p className="mb-1 line-clamp-2 text-sm text-slate-400">{`“${spokenOrder}”`}</p>
      )}
      <div aria-live={quiet ? "off" : "polite"} className={long && !quiet ? "w-full" : undefined}>
        {body}
      </div>
      {notice !== null && (
        <p role="status" className="font-sans mt-2 text-sm text-amber-200">
          {notice}
        </p>
      )}
      {error !== null && (
        <p role="alert" className="mt-2 text-sm text-rose-300">
          {error}
        </p>
      )}
      {offerTyping && onTypeInstead !== undefined && (
        <div className="mt-2 flex justify-center">
          <Button variant="ghost" onClick={onTypeInstead}>
            Type instead
          </Button>
        </div>
      )}
    </div>
  );
}
