import type { ReactNode } from "react";

/**
 * The colours carry meaning, so they do not follow the sphere's palette (D-106):
 * info = cyan, success = emerald, warning = amber, danger = rose, neutral = white at 10 %.
 */
export type TagTone = "neutral" | "info" | "success" | "warning" | "danger";

const TONE: Record<TagTone, string> = {
  neutral: "bg-white/10 text-slate-100",
  info: "bg-cyan-500/20 text-cyan-200",
  success: "bg-emerald-500/20 text-emerald-200",
  warning: "bg-amber-500/20 text-amber-200",
  danger: "bg-rose-500/20 text-rose-200",
};

/** A short label (a state, a kind of action). Several can sit side by side in one row. */
export function Tag({ tone = "neutral", children }: { tone?: TagTone; children: ReactNode }) {
  return (
    <span className={`inline-block w-fit rounded px-1.5 py-0.5 text-xs font-medium ${TONE[tone]}`}>
      {children}
    </span>
  );
}
