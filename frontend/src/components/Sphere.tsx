import { motion, useReducedMotion } from "framer-motion";

/** The provisional sphere (2D). `thinking` covers queued, thinking and acting. */
export function Sphere({ thinking }: { thinking: boolean }) {
  const reduceMotion = useReducedMotion();
  const animate = reduceMotion
    ? undefined
    : thinking
      ? { rotate: 360, scale: [1, 1.06, 1] }
      : { scale: [1, 1.02, 1] };
  const transition = thinking
    ? { duration: 2.4, repeat: Infinity, ease: "linear" as const }
    : { duration: 4, repeat: Infinity, ease: "easeInOut" as const };

  return (
    <motion.div
      role="img"
      aria-label={thinking ? "Jarvis is thinking" : "Jarvis is idle"}
      data-state={thinking ? "thinking" : "idle"}
      animate={animate}
      transition={transition}
      className="relative h-56 w-56 rounded-full bg-gradient-to-br from-sky-400/70 via-indigo-500/60 to-fuchsia-500/50 shadow-[0_0_60px_rgba(56,189,248,0.35)] sm:h-64 sm:w-64"
    >
      <div className="absolute inset-6 rounded-full border border-white/25" />
      <div className="absolute inset-12 rounded-full border border-white/15" />
    </motion.div>
  );
}
