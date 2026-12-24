import { useEffect, useRef, useState, type ReactNode } from "react";
import type { VoicePhase } from "../voice/useVoice";
import type { SpeechState, ShownPiece } from "../voice/speaker";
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
  /** The voice: the pieces on screen, the one that sounds, and the flags (D-120). */
  speech: SpeechState;
  /** A notice of the voice (amber), or null. Notices pass: they fade with the answer. */
  notice: string | null;
  /** Why the voice is off or loading, shown when there is no answer to show; null when ready. */
  unavailable: string | null;
  /** The whole answer as it has arrived (the caption shows it whole when the voice does not speak it). */
  reply: string;
  /** The order the user spoke, shown above the answer in a small grey line. */
  spokenOrder: string | null;
  /** An error of the last order (rose). Errors do not fade. */
  error: string | null;
  /** Whether the order bar is shown: then "Type instead" is not offered (D-112). */
  barOpen?: boolean;
  /** Opens the order bar. Without it, no "Type instead" button is shown. */
  onTypeInstead?: () => void;
  /** Shows the whole answer at once while the voice goes on (D-120). */
  onShowText?: () => void;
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

/** The pieces grouped by paragraph, each with its index in the whole list (the paragraph ends on its last piece). */
function paragraphsOf(pieces: readonly ShownPiece[]): { index: number; piece: ShownPiece }[][] {
  const groups: { index: number; piece: ShownPiece }[][] = [];
  let group: { index: number; piece: ShownPiece }[] = [];
  pieces.forEach((piece, index) => {
    group.push({ index, piece });
    if (piece.paragraphEnd) {
      groups.push(group);
      group = [];
    }
  });
  if (group.length > 0) {
    groups.push(group);
  }
  return groups;
}

/**
 * The caption under the orb (D-107, D-119, D-120). Its height is fixed, so the orb never moves for
 * an answer: a long text scrolls inside it. The answer comes like the lyrics of a song: each piece
 * appears when its voice starts; the one that sounds is bright, the ones before it are grey, and the
 * text follows the sound. Without voice, on a failure, on a stop, or when the user asks, the whole
 * answer shows at once. The answer fades 20 s after the voice ends (or, without voice, after a time
 * that depends on its length); the time does not run while the pointer or the focus is on it, or
 * while the voice works. Errors and the voice's own notice of being off never fade.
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
  onShowText,
}: ReplyCaptionProps) {
  const recording = phase === "listening" || phase === "starting" || phase === "transcribing";
  const speaking = speech.phase === "speaking";
  const busy = recording || speech.phase !== "idle";
  const showSpokenOrder = spokenOrder !== null && !recording;
  // The pieces belong to the latest answer: they are shown only once this order's text has come.
  const pieces = reply !== "" && !speech.full ? speech.pieces : [];
  // Waiting for the voice: the answer has text, but no piece has started and the text is not shown whole.
  const held = reply !== "" && !speech.full && speech.pieces.length === 0 && !recording;
  const fallback = !recording && reply === "" ? unavailable : null;
  const offerTyping =
    onTypeInstead !== undefined && !barOpen && (asksToType(notice) || asksToType(fallback));
  const long = reply.length > SHORT_REPLY;

  // The fade: the time it has run, and whether the answer has faded. Both are reset by a remount,
  // which the dashboard does for each answer (its key is the command).
  const [faded, setFaded] = useState(false);
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [spoke, setSpoke] = useState(false);
  const elapsed = useRef(0);
  const scrollRef = useRef<HTMLDivElement>(null);
  const currentRef = useRef<HTMLSpanElement>(null);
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

  // The text follows the sound: the piece that sounds is kept in view, unless the user moved the
  // text, or has the pointer or the focus on it. Reduced motion jumps instead of animating.
  const current = speech.current;
  const pieceCount = speech.pieces.length;
  useEffect(() => {
    const element = scrollRef.current;
    const piece = currentRef.current;
    if (element === null || piece === null || userScrolled.current || pointerOn || typeof element.scrollTo !== "function") {
      return;
    }
    const offset = piece.getBoundingClientRect().top - element.getBoundingClientRect().top;
    const top = Math.max(0, element.scrollTop + offset - (element.clientHeight - piece.offsetHeight) / 2);
    element.scrollTo({ top, behavior: prefersReducedMotion() ? "auto" : "smooth" });
  }, [current, pieceCount, pointerOn]);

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
    body = (
      speech.offerFull && onShowText !== undefined ? (
        <div className="flex justify-center">
          <Button variant="ghost" onClick={onShowText}>
            Show the text
          </Button>
        </div>
      ) : null
    );
  } else if (fallback !== null) {
    body = <p className="font-sans text-lg text-amber-200">{fallback}</p>;
  } else if (pieces.length > 0) {
    body = (
      <div className="flex w-full flex-col gap-3 text-left">
        {paragraphsOf(pieces).map((group) => (
          <p key={group[0]?.index} className="font-display text-base leading-relaxed">
            {group.map(({ index, piece }) => {
              const sounding = index === current;
              const tone =
                current === -1 ? "text-slate-300" : sounding ? "text-slate-100" : index < current ? "text-slate-400" : "text-slate-300";
              return (
                <span
                  key={index}
                  ref={sounding ? currentRef : undefined}
                  className={`${tone} transition-colors duration-500 motion-reduce:transition-none`}
                >
                  {`${piece.text} `}
                </span>
              );
            })}
          </p>
        ))}
        {speech.lagging && (
          <p className="text-slate-400">
            <span aria-hidden="true">…</span>
            <span className="sr-only">Still preparing</span>
          </p>
        )}
      </div>
    );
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
