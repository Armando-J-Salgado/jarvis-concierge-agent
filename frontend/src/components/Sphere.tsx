import { motion, useReducedMotion } from "framer-motion";
import { derivePalette, type OrbPalette } from "../orb/palette";
import type { OrbState } from "../orb/states";

/** The 2D sphere: the fallback of the 3D orb (no WebGL, lost context, a failed scene) and its loading view. */
const ANIMATE: Record<OrbState, { animate: Record<string, number | number[]>; transition: Record<string, unknown> }> = {
  idle: { animate: { scale: [1, 1.02, 1] }, transition: { duration: 4, repeat: Infinity, ease: "easeInOut" } },
  listening: { animate: { scale: [1.02, 1.06, 1.02] }, transition: { duration: 1.2, repeat: Infinity, ease: "easeInOut" } },
  thinking: { animate: { rotate: 360 }, transition: { duration: 2.4, repeat: Infinity, ease: "linear" } },
  speaking: { animate: { scale: [1, 1.05, 0.99, 1.04, 1] }, transition: { duration: 0.6, repeat: Infinity, ease: "easeInOut" } },
};

export function Sphere({ state, palette, reduced }: { state: OrbState; palette: OrbPalette; reduced?: boolean }) {
  const systemReduced = useReducedMotion();
  const reduceMotion = reduced ?? systemReduced ?? false;
  const colors = derivePalette(palette);
  const motionFor = ANIMATE[state];

  return (
    <motion.div
      role="img"
      aria-label={`Jarvis is ${state}`}
      data-state={state}
      animate={reduceMotion ? undefined : motionFor.animate}
      transition={motionFor.transition}
      className="aspect-square rounded-full"
      style={{
        width: "min(70%, 20rem)",
        background: `radial-gradient(circle at 38% 32%, ${colors.core}, ${colors.primary} 42%, ${colors.secondary} 72%, transparent 74%)`,
        boxShadow: `0 0 60px ${colors.primary}59`,
      }}
    >
      <div className="absolute inset-[12%] rounded-full border border-white/25" />
      <div className="absolute inset-[24%] rounded-full border border-white/15" />
    </motion.div>
  );
}
