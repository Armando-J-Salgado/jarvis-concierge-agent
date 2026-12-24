import type { QuotaPayload } from "../events/schema";
import { formatPercent, formatResetTime, hasQuotaData, worstLevel, type QuotaLevel } from "./quota";

const TEXT_CLASS: Record<QuotaLevel, string> = {
  unknown: "text-slate-400",
  normal: "text-emerald-300",
  warning: "text-amber-300",
  critical: "text-rose-300",
};

const BAR_CLASS: Record<QuotaLevel, string> = {
  unknown: "bg-slate-500",
  normal: "bg-emerald-400",
  warning: "bg-amber-400",
  critical: "bg-rose-400",
};

function clampPercent(pct: number | null): number {
  return pct === null ? 0 : Math.min(100, Math.max(0, pct));
}

export function QuotaBar({ quota }: { quota: QuotaPayload | null }) {
  if (!hasQuotaData(quota)) {
    return <p className="text-xs text-slate-400">Plan usage appears after the first order</p>;
  }
  const level = worstLevel(quota.five_hour_pct, quota.seven_day_pct);
  const reset = formatResetTime(quota.five_hour_resets_at);
  // One compact row: the text on the left, the 4 px bar on the right.
  return (
    <div
      role="status"
      aria-label="Plan quota"
      data-level={level}
      className={`flex items-center gap-3 text-xs ${TEXT_CLASS[level]}`}
    >
      <p className="min-w-0 flex-1 tabular-nums">
        {`5h ${formatPercent(quota.five_hour_pct)} · weekly ${formatPercent(quota.seven_day_pct)}`}
        {reset !== null ? ` · resets ${reset}` : ""}
      </p>
      <div className="h-1 w-32 shrink-0 overflow-hidden rounded-full bg-white/10" aria-hidden="true">
        <div
          className={`h-full ${BAR_CLASS[level]}`}
          style={{ width: `${clampPercent(quota.five_hour_pct)}%` }}
        />
      </div>
    </div>
  );
}
