import { useEffect, useRef, useState, type ReactNode } from "react";
import type { VoicePhase } from "../voice/useVoice";
import type { SpeechState } from "../voice/speaker";
import { Button } from "../ui/Button";
import { FADE_TICK_MS, VOICE_FADE_MS, silentFadeMs } from "./captionFade";

/** Answers longer than this are read as a scrollable block, left aligned (D-107). */
export const SHORT_REPLY = 160;
/** The longest recording, as the voice sends it by itself. */
const MAX_SECONDS = 30;

export interface ReplyCaptionProps {
  /** The recording: idle, starting the microphone, listening, or transcribing. */
  phase: VoicePhase;
  seconds: number;
  /** The voice: idle, preparing the answer (its text is held), or speaking it. */
  speech: SpeechState;
  /** A notice of the voice (amber), or null. Notices pass: they fade with the answer. */
  notice: string | null;
  /** Why the voice is off or loading, shown when there is no answer to show; null when ready. */
  unavailable: string | null;
  reply: string;
  /** The order the user spoke, shown above the answer in a small grey line. */
  spokenOrder: string | null;
  /** An error of the last order (rose). Errors do not fade. */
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

function prefersReducedMotion(): boolean {
  return typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/**
 * The caption under the orb (D-107, D-117, D-119). Its height is fixed, so the orb never moves for
 * an answer: a long text scrolls inside it, by itself, in step with the voice. It shows, in this
 * order: what the recording is doing, that the answer is being prepared (its text is held), or the
 * answer. The answer fades 20 s after the voice ends (or, without voice, after a time that depends
 * on its length); the time does not run while the pointer or the focus is on it, or while the voice
 * works. Errors and the voice's own notice of being off never fade.
 */
export function ReplyCaption({
  phase,
  seconds,
  speech,
  notice,
  unavailable,
  reply,
  spokenOrder,
  error,
  barOpen = false,
  onTypeInstead,
}: ReplyCaptionProps) {
  const recording = phase === "listening" || phase === "starting" || phase === "transcribing";
  const held = !speech.textShown && !recording;
  const speaking = speech.phase === "speaking";
  const busy = recording || speech.phase !== "idle";
  const showSpokenOrder = spokenOrder !== null && !recording;
  const fallback = !recording && !held && reply === "" ? unavailable : null;
  const long = reply.length > SHORT_REPLY;
  const offerTyping =
    onTypeInstead !== undefined && !barOpen && (asksToType(notice) || asksToType(fallback));

  // The fade: the time it has run, and whether the answer has faded. Both are reset by a remount,
  // which the dashboard does for each answer (its key is the command).
  const [faded, setFaded] = useState(false);
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [spoke, setSpoke] = useState(false);
  const elapsed = useRef(0);
  const scrollRef = useRef<HTMLDivElement>(null);
  const userScrolled = useRef(false);
  const pointerOn = hovered || focused;
  const paused = busy || pointerOn;
  const pinned = error !== null || fallback !== null;
  const showingAnswer = (reply !== "" && !held) || notice !== null;
  const counting = !pinned && showingAnswer && !faded;
  const limit = spoke ? VOICE_FADE_MS : silentFadeMs(reply.length);

  // Once the voice has spoken this answer, its fade counts from the end of the voice (D-119).
  if (speech.phase !== "idle" && !spoke) {
    setSpoke(true);
  }
  // A new notice is shown again, even after the answer faded.
  const [shownNotice, setShownNotice] = useState(notice);
  if (notice !== shownNotice) {
    setShownNotice(notice);
    if (notice !== null) {
      setFaded(false);
    }
  }
  useEffect(() => {
    if (notice !== null) {
      elapsed.current = 0;
    }
  }, [notice]);

  useEffect(() => {
    if (!counting || paused) {
      return;
    }
    const timer = window.setInterval(() => {
      elapsed.current += FADE_TICK_MS;
      if (elapsed.current >= limit) {
        setFaded(true);
      }
    }, FADE_TICK_MS);
    return () => window.clearInterval(timer);
  }, [counting, paused, limit]);

  // The text follows the voice: the place of the progress, unless the user moved it, or has the
  // pointer or the focus on it. Reduced motion jumps instead of animating.
  const progress = speech.progress;
  useEffect(() => {
    const element = scrollRef.current;
    if (element === null || !spoke || userScrolled.current || pointerOn) {
      return;
    }
    const top = Math.max(0, progress * (element.scrollHeight - element.clientHeight));
    if (typeof element.scrollTo === "function") {
      element.scrollTo({ top, behavior: prefersReducedMotion() ? "auto" : "smooth" });
    } else {
      element.scrollTop = top;
    }
  }, [progress, pointerOn, spoke]);

  const hidden = faded && !busy;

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
  } else if (held) {
    body = <p className="text-lg text-slate-100">Preparing the answer…</p>;
  } else if (fallback !== null) {
    body = <p className="font-sans text-lg text-amber-200">{fallback}</p>;
  } else if (long) {
    body = <p className="font-display w-full text-left text-base text-slate-100">{reply}</p>;
  } else {
    body = <p className="font-display text-lg text-slate-100">{reply}</p>;
  }

  const quiet = recording || speaking;

  return (
    <div
      ref={scrollRef}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onFocus={() => setFocused(true)}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
          setFocused(false);
        }
      }}
      onWheel={() => {
        userScrolled.current = true;
      }}
      onTouchMove={() => {
        userScrolled.current = true;
      }}
      onPointerDown={() => {
        userScrolled.current = true;
      }}
      onKeyDown={(event) => {
        if (["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End", " "].includes(event.key)) {
          userScrolled.current = true;
        }
      }}
      // The margin to the panels: at least 32 px from the text to each side panel (the padding of
      // 18 px plus the 14 px of the grid gap), at every width of the middle column.
      className="flex h-[clamp(4rem,22dvh,15rem)] w-full max-w-xl flex-col overflow-y-auto px-[18px] [justify-content:safe_center] self-center text-center lg:h-[clamp(7rem,22dvh,14rem)]"
    >
      <div
        className={`flex w-full flex-col transition-[opacity,visibility] duration-[600ms] motion-reduce:transition-none ${hidden ? "invisible opacity-0" : "opacity-100"}`}
      >
        {showSpokenOrder && <p className="mb-1 line-clamp-2 text-sm text-slate-400">{`“${spokenOrder}”`}</p>}
        <div aria-live={quiet ? "off" : "polite"} className={long && !quiet && !held ? "w-full" : undefined}>
          {body}
        </div>
        {notice !== null && (
          <p role="status" className="font-sans mt-2 text-sm text-amber-200">
            {notice}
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
      {error !== null && (
        <p role="alert" className="mt-2 text-sm text-rose-300">
          {error}
        </p>
      )}
    </div>
  );
}
