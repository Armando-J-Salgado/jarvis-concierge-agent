import type { ReactNode } from "react";

interface PanelProps {
  id: string;
  title: string;
  children: ReactNode;
  className?: string;
  /** A short line next to the title, e.g. "updated 5 min ago" (slate, small). */
  meta?: ReactNode;
  /** The buttons of the panel (Refresh, Keep all, Sync), on the right of the heading row. */
  actions?: ReactNode;
}

/**
 * A glass panel (D-106): one heading row with the title, the meta and the actions, then the body.
 * The title is text, not uppercase; a long one is cut with an ellipsis and keeps its full name.
 */
export function Panel({ id, title, children, className = "", meta, actions }: PanelProps) {
  return (
    <section
      aria-labelledby={id}
      className={`relative flex min-h-0 flex-col gap-2.5 rounded-2xl border border-white/[0.08] bg-slate-900/50 p-3.5 shadow-lg backdrop-blur-md ${className}`}
    >
      <span
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-4 -top-px h-px bg-[linear-gradient(90deg,transparent,color-mix(in_oklab,var(--jv-accent)_45%,transparent)_30%,transparent)]"
      />
      <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2">
        <h2 id={id} title={title} className="font-display min-w-0 truncate text-sm font-semibold text-slate-200">
          {title}
        </h2>
        {meta !== undefined && meta !== null && (
          <span className="min-w-0 truncate text-xs text-slate-400">{meta}</span>
        )}
        {actions !== undefined && actions !== null && (
          <div className="ml-auto flex shrink-0 flex-wrap items-center justify-end gap-2">{actions}</div>
        )}
      </div>
      {children}
    </section>
  );
}
