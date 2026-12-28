import { useEffect, useRef } from "react";
import { useReducedMotion } from "framer-motion";
import { RING_COUNT, RING_DIAMETER, START_SCALE, reducedOpacity, ringOpacity, ringProgress, ringScale, smoothLevel } from "./micWaveMath";

export interface MicWavesProps {
  /** The microphone level, 0 to 1. Read on every frame, never rendered by React. */
  getLevel: () => number;
}

/**
 * The waves that leave the microphone while it records (D-115): three rings born on the edge of the
 * icon, growing and fading, in the two colours of the orb. They are decoration only: aria-hidden, no
 * pointer events, and they change only transform and opacity, written straight to the rings each frame.
 * With reduced motion there is one fixed ring whose opacity follows the volume.
 */
export function MicWaves({ getLevel }: MicWavesProps) {
  const reduced = useReducedMotion() ?? false;
  const count = reduced ? 1 : RING_COUNT;
  const rings = useRef<(HTMLSpanElement | null)[]>([]);

  useEffect(() => {
    let frame = 0;
    let level = 0;
    let started: number | null = null;
    let previous: number | null = null;

    const tick = (now: number): void => {
      if (started === null) {
        started = now;
      }
      const seconds = (now - started) / 1000;
      const dt = previous === null ? 0 : (now - previous) / 1000;
      previous = now;
      level = smoothLevel(level, getLevel(), dt);
      for (let index = 0; index < count; index += 1) {
        const ring = rings.current[index];
        if (ring === null || ring === undefined) {
          continue;
        }
        if (reduced) {
          ring.style.opacity = String(reducedOpacity(level));
        } else {
          const progress = ringProgress(seconds, index);
          ring.style.transform = `scale(${ringScale(progress, level)})`;
          ring.style.opacity = String(ringOpacity(progress, level));
        }
      }
      frame = window.requestAnimationFrame(tick);
    };

    frame = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(frame);
  }, [getLevel, reduced, count]);

  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 flex items-center justify-center">
      {Array.from({ length: count }, (_, index) => (
        <span
          key={index}
          ref={(element) => {
            rings.current[index] = element;
          }}
          data-mic-wave=""
          className="absolute rounded-full border-[3px]"
          style={{
            width: RING_DIAMETER,
            height: RING_DIAMETER,
            borderColor: index % 2 === 0 ? "var(--jv-primary)" : "var(--jv-secondary)",
            // The first values are the ones of the first frame: the rings start on the icon, invisible.
            transform: reduced ? "scale(1)" : `scale(${START_SCALE})`,
            opacity: 0,
          }}
        />
      ))}
    </div>
  );
}
