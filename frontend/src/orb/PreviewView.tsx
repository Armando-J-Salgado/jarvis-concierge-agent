import { useState } from "react";
import { Orb } from "./Orb";
import { PRESETS } from "./palette";
import { ORB_STATES, type OrbState } from "./states";

/** The query of the preview page (see preview.tsx). */
export interface PreviewQuery {
  state: OrbState;
  /** A fixed level from the query, or null to simulate one. */
  level: number | null;
  preset: number;
  reduced: boolean;
  fallback: boolean;
}

/** A simulated level: two sines, so that the speaking and listening states move. */
function simulatedLevel(seconds: number): number {
  return Math.min(1, Math.max(0, 0.5 + 0.35 * Math.sin(seconds * 2.1) + 0.15 * Math.sin(seconds * 7.3)));
}

export function PreviewView({ query }: { query: PreviewQuery }) {
  const [state, setState] = useState<OrbState>(query.state);
  const [started] = useState(() => performance.now());
  const preset = PRESETS[query.preset] ?? PRESETS[0];

  return (
    <main className="flex min-h-dvh flex-col gap-4 bg-slate-950 p-4 text-slate-100">
      <nav aria-label="States" className="flex flex-wrap items-center gap-2">
        {ORB_STATES.map((candidate) => (
          <button
            key={candidate}
            type="button"
            aria-pressed={state === candidate}
            onClick={() => setState(candidate)}
            className="rounded-lg border border-white/20 px-3 py-1 text-sm hover:bg-white/10"
          >
            {candidate}
          </button>
        ))}
        <span className="text-sm text-slate-400">
          {`preset: ${preset?.name ?? ""}`}
          {query.level === null ? " · simulated level" : ` · level ${query.level}`}
          {query.reduced ? " · reduced motion" : ""}
          {query.fallback ? " · 2D fallback" : ""}
        </span>
      </nav>
      <div className="flex h-[calc(100dvh-6rem)] min-h-64 flex-col">
        <Orb
          className="h-full"
          state={state}
          palette={{ primary: preset?.primary ?? "#39ff88", secondary: preset?.secondary ?? "#22e6ff" }}
          getLevel={() => query.level ?? simulatedLevel((performance.now() - started) / 1000)}
          forceReduced={query.reduced}
          forceFallback={query.fallback}
        />
      </div>
    </main>
  );
}
