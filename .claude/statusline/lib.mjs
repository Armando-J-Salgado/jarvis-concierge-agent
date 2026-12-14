// Pure helpers for the quota statusline and the SessionStart hook.
// No I/O here: quota.mjs and session-start.mjs do the reading and writing.

const STALE_MS = 15 * 60 * 1000;
const WEEKLY_WARNING_PCT = 80;
const SIN_TRABAJO = "Sin trabajo pendiente.";
const HANDOFF_NOTICE = "HANDOFF.md tiene trabajo pendiente: léelo antes de continuar.";

/** @typedef {{ usedPct: number, resetsAt: number | null }} Window */
/** @typedef {{ fiveHour: Window | null, sevenDay: Window | null, updatedAt: string }} Quota */

function isObject(value) {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/**
 * Reads the usage percentage of one window. This is the only place that knows
 * the payload shape: `used_percentage` (0-100) or the SDK's `utilization` (0-1, D-032).
 * @returns {number | null}
 */
function readUsedPct(win) {
  if (typeof win.used_percentage === "number" && Number.isFinite(win.used_percentage)) {
    return win.used_percentage;
  }
  if (typeof win.utilization === "number" && Number.isFinite(win.utilization)) {
    return Math.round(win.utilization * 10000) / 100;
  }
  return null;
}

/** @returns {number | null} epoch seconds, or null when missing */
function readResetsAt(win) {
  const value = win.resets_at ?? win.resetsAt;
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function readWindow(rateLimits, key) {
  if (!isObject(rateLimits) || !isObject(rateLimits[key])) return null;
  const win = rateLimits[key];
  const usedPct = readUsedPct(win);
  if (usedPct === null) return null;
  return { usedPct, resetsAt: readResetsAt(win) };
}

/**
 * Extracts quota data from the statusline stdin payload. Missing fields become null.
 * @param {unknown} payload parsed stdin JSON
 * @param {Date} [now]
 * @returns {Quota}
 */
export function parseQuota(payload, now = new Date()) {
  const rateLimits = isObject(payload) ? payload.rate_limits : undefined;
  return {
    fiveHour: readWindow(rateLimits, "five_hour"),
    sevenDay: readWindow(rateLimits, "seven_day"),
    updatedAt: now.toISOString(),
  };
}

/**
 * Applies D-010 to the 5 h window: normal < 70, degraded 70-90, critical > 90.
 * @param {{ fiveHour?: Window | null } | null} q
 * @returns {"normal" | "degraded" | "critical" | "unknown"}
 */
export function quotaLevel(q) {
  const pct = q?.fiveHour?.usedPct;
  if (typeof pct !== "number") return "unknown";
  if (pct > 90) return "critical";
  if (pct >= 70) return "degraded";
  return "normal";
}

/** Weekly warning: the 7-day window is above 80 %. */
export function isWeeklyWarning(q) {
  const pct = q?.sevenDay?.usedPct;
  return typeof pct === "number" && pct > WEEKLY_WARNING_PCT;
}

/**
 * Content written to `.claude/state/quota.json`. Without data it is only `{ level: "unknown" }`.
 * @param {Quota} q
 * @returns {object}
 */
export function toStateFile(q) {
  if (!q || (!q.fiveHour && !q.sevenDay)) return { level: "unknown" };
  return {
    fiveHour: q.fiveHour,
    sevenDay: q.sevenDay,
    updatedAt: q.updatedAt,
    level: quotaLevel(q),
    weeklyWarning: isWeeklyWarning(q),
  };
}

function bar(pct) {
  const filled = Math.min(5, Math.max(0, Math.ceil(pct / 20)));
  return "▓".repeat(filled) + "░".repeat(5 - filled);
}

function localHHMM(epochSeconds) {
  const d = new Date(epochSeconds * 1000);
  const hh = String(d.getHours()).padStart(2, "0");
  const mm = String(d.getMinutes()).padStart(2, "0");
  return `${hh}:${mm}`;
}

/**
 * One-line text: "5h ▓▓▓░░ 42% (reinicia 18:30) · sem ▓░░░░ 18%".
 * Accepts both the parseQuota shape and the quota.json shape (they are the same).
 * @param {{ fiveHour?: Window | null, sevenDay?: Window | null } | null} q
 * @param {Date} [now] reserved for relative times; the line itself does not use it yet
 * @returns {string}
 */
export function formatLine(q, now = new Date()) {
  const parts = [];
  const five = q?.fiveHour;
  if (five && typeof five.usedPct === "number") {
    const reset = typeof five.resetsAt === "number" ? ` (reinicia ${localHHMM(five.resetsAt)})` : "";
    parts.push(`5h ${bar(five.usedPct)} ${Math.round(five.usedPct)}%${reset}`);
  }
  const week = q?.sevenDay;
  if (week && typeof week.usedPct === "number") {
    parts.push(`sem ${bar(week.usedPct)} ${Math.round(week.usedPct)}%`);
  }
  return parts.length > 0 ? parts.join(" · ") : "cuota: sin datos";
}

/**
 * True when HANDOFF.md has pending work: it is not empty (HTML comments do not count)
 * and it does not say "Sin trabajo pendiente." outside those comments.
 * @param {string | null | undefined} text
 */
export function hasPendingHandoff(text) {
  if (typeof text !== "string") return false;
  const visible = text.replace(/<!--[\s\S]*?-->/g, "").trim();
  if (visible.length === 0) return false;
  return !visible.includes(SIN_TRABAJO);
}

/**
 * Text for the SessionStart hook: quota summary (marked stale when older than 15 min)
 * plus the handoff notice when HANDOFF.md has pending work.
 * @param {object | null} q quota.json content (or parseQuota output)
 * @param {string | null | undefined} handoffText
 * @param {Date} now
 * @returns {string}
 */
export function sessionSummary(q, handoffText, now) {
  const lines = [];
  const hasData = Boolean(q && (q.fiveHour || q.sevenDay));
  if (!hasData) {
    lines.push("cuota: sin datos");
  } else {
    let line = formatLine(q, now);
    const updated = Date.parse(q.updatedAt);
    if (Number.isNaN(updated) || now.getTime() - updated > STALE_MS) {
      line += " (datos viejos, más de 15 min)";
    }
    lines.push(line);
    if (isWeeklyWarning(q)) {
      lines.push(`aviso: cuota semanal por encima de ${WEEKLY_WARNING_PCT} %`);
    }
  }
  if (hasPendingHandoff(handoffText)) lines.push(HANDOFF_NOTICE);
  return lines.join("\n");
}
