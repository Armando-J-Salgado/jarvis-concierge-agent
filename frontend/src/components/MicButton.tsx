import { useEffect, useRef } from "react";
import { availabilityMessage, type UseVoice } from "../voice/useVoice";
import { CloseIcon, MicIcon, SendIcon } from "../ui/icons";
import { MicWaves } from "./MicWaves";

/**
 * The microphone at the centre of the orb (D-103, D-115). It is always the same button, so it keeps the
 * focus: a click talks, sends while recording, and cuts the voice while it speaks. It is only the icon,
 * with a dark shadow to stay readable over the particles; the waves leave it while it records. ⓧ sits
 * beside it, in absolute position, and cancels the recording or stops the voice.
 */
export function MicButton({ voice }: { voice: UseVoice }) {
  const micRef = useRef<HTMLButtonElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  // Whether ⓧ had the focus: when it goes away with the focus, the focus goes to the microphone.
  const closeHadFocus = useRef(false);
  const { phase, speech, available } = voice;
  const recording = phase === "listening";
  const busy = phase === "starting" || phase === "transcribing";
  const unavailable = available.status !== "ready";
  const message = availabilityMessage(available);
  // ⓧ also shows while the voice prepares the answer: it stops that too (D-117).
  const speaking = speech.phase !== "idle" && phase === "idle";
  // A listening for "Hey Jarvis" or its follow-up has the same ⓧ: it closes that listening (plan 6B).
  const closeLabel =
    phase === "listening" || phase === "starting" ? "Cancel recording" : voice.wakeOpen ? "Stop listening" : speaking ? "Stop speaking" : null;

  useEffect(() => {
    if (closeLabel === null && closeHadFocus.current) {
      closeHadFocus.current = false;
      micRef.current?.focus();
    }
  }, [closeLabel]);

  let label = "Talk to Jarvis";
  if (recording) {
    label = "Send order";
  } else if (phase === "starting") {
    label = "Starting the microphone";
  } else if (phase === "transcribing") {
    label = "Transcribing";
  }

  const disabled = busy || unavailable;
  // The icon alone: no border, fill or blur (D-115). It stays light while recording: the glow of the
  // orb behind it already has the accent colour.
  const colour = recording ? "text-white" : "text-slate-100 hover:text-accent";

  function onClick(): void {
    // aria-disabled, not disabled: a disabled button loses the focus, and the focus must stay here.
    if (disabled) {
      return;
    }
    if (recording) {
      void voice.send();
    } else if (phase === "idle") {
      void voice.start();
    }
  }

  return (
    <div className="relative flex items-center justify-center">
      {recording && <MicWaves getLevel={voice.getLevel} />}
      <button
        ref={micRef}
        type="button"
        data-voice-mic=""
        aria-label={label}
        aria-busy={busy || undefined}
        title={unavailable ? (message ?? undefined) : undefined}
        aria-disabled={disabled || undefined}
        onClick={onClick}
        className={`relative flex h-14 w-14 items-center justify-center rounded-full transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950 focus-visible:outline-none aria-disabled:cursor-not-allowed aria-disabled:opacity-[0.45] aria-disabled:hover:text-slate-100 motion-reduce:transition-none ${colour}`}
      >
        <span
          data-mic-icon=""
          className={`flex drop-shadow-[0_1px_3px_rgb(2_6_23/0.9)] ${busy ? "animate-pulse motion-reduce:animate-none" : ""}`}
        >
          {recording ? <SendIcon size={30} /> : <MicIcon size={30} />}
        </span>
      </button>
      {closeLabel !== null && (
        <button
          ref={closeRef}
          type="button"
          aria-label={closeLabel}
          onFocus={() => {
            closeHadFocus.current = true;
          }}
          onBlur={() => {
            closeHadFocus.current = false;
          }}
          onClick={() => {
            // ⓧ leaves with this click: if it had the focus, the focus goes to the microphone now, not in
            // the effect (the effect would find the flag already cleared).
            if (closeHadFocus.current) {
              micRef.current?.focus();
            }
            closeHadFocus.current = false;
            if (speaking) {
              voice.stopSpeaking();
            } else {
              voice.cancel();
            }
          }}
          className="absolute left-full top-1/2 ml-2 flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-full text-slate-100 transition-colors duration-150 hover:text-accent focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none"
        >
          <span data-mic-icon="" className="flex drop-shadow-[0_1px_3px_rgb(2_6_23/0.9)]">
            <CloseIcon size={20} />
          </span>
        </button>
      )}
    </div>
  );
}
