/**
 * The shared look of the list items, group headings and links of the panels (D-106). Kept as class
 * strings so that a component reads the same as the others without a wrapper element.
 */

/** A list card: a 4 % white tint, no border, 10 px corners, 7 % on hover. */
export const CARD =
  "rounded-[10px] bg-white/[0.04] p-2.5 transition-colors duration-150 motion-reduce:transition-none hover:bg-white/[0.07]";

/** The heading of a group inside a list (Today, Tomorrow, a topic, a day). Not uppercase. */
export const GROUP_HEADING = "text-xs font-medium text-slate-400";

/** A link: a subtle underline, the accent colour on hover (D-106). */
export const LINK =
  "break-words underline decoration-white/30 underline-offset-2 transition-colors duration-150 motion-reduce:transition-none hover:text-accent hover:decoration-accent focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none";
