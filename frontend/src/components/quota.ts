import type { QuotaPayload } from "../events/schema";

/** The colour rules of D-010: below 70 normal, 70 to 90 a warning, above 90 critical. */
export type QuotaLevel = "normal" | "warning" | "critical" | "unknown";

const RANK: Record<QuotaLevel, number> = { unknown: 0, normal: 1, warning: 2, critical: 3 };

export function quotaLevel(pct: number | null): QuotaLevel {
  if (pct === null) {
    return "unknown";
  }
  if (pct > 90) {
    return "critical";
  }
  if (pct >= 70) {
    return "warning";
  }
  return "normal";
}

/** The worst level of the windows that have data. */
export function worstLevel(...values: (number | null)[]): QuotaLevel {
  return values
    .map(quotaLevel)
    .reduce<QuotaLevel>((worst, level) => (RANK[level] > RANK[worst] ? level : worst), "unknown");
}

export function formatPercent(pct: number | null): string {
  if (pct === null) {
    return "—";
  }
  return `${Number(pct.toFixed(1))}%`;
}

/** The local time of a reset (the backend sends Unix seconds). */
export function formatResetTime(epochSeconds: number | null): string | null {
  if (epochSeconds === null) {
    return null;
  }
  return new Date(epochSeconds * 1000).toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function hasQuotaData(quota: QuotaPayload | null): quota is QuotaPayload {
  return quota !== null && (quota.five_hour_pct !== null || quota.seven_day_pct !== null);
}
