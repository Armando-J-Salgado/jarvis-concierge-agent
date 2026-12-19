import type { ReactNode } from "react";

interface PanelProps {
  id: string;
  title: string;
  children: ReactNode;
  className?: string;
}

/** A glass panel with a heading. */
export function Panel({ id, title, children, className = "" }: PanelProps) {
  return (
    <section
      aria-labelledby={id}
      className={`flex min-h-0 flex-col gap-3 rounded-2xl border border-white/10 bg-slate-900/60 p-4 shadow-lg backdrop-blur-md ${className}`}
    >
      <h2 id={id} className="text-sm font-semibold tracking-wide text-slate-200 uppercase">
        {title}
      </h2>
      {children}
    </section>
  );
}
