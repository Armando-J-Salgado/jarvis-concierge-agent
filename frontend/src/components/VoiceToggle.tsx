import { SpeakerIcon } from "../ui/icons";
import { Button } from "../ui/Button";

export interface VoiceToggleProps {
  muted: boolean;
  onToggle: () => void;
  className?: string;
}

/** Mutes or unmutes the voice. The choice is remembered (localStorage, in the voice hook). */
export function VoiceToggle({ muted, onToggle, className = "absolute left-0 top-0 z-10" }: VoiceToggleProps) {
  return (
    <div className={className}>
      <Button variant="ghost" icon={<SpeakerIcon muted={muted} />} aria-pressed={muted} aria-label={muted ? "Unmute voice" : "Mute voice"} onClick={onToggle}>
        {muted ? "Unmute" : "Mute"}
      </Button>
    </div>
  );
}
