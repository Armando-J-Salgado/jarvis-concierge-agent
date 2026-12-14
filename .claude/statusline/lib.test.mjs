// Tests for the pure quota helpers. Run with: node --test .claude/statusline/
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  parseQuota,
  quotaLevel,
  isWeeklyWarning,
  formatLine,
  sessionSummary,
  hasPendingHandoff,
  toStateFile,
} from "./lib.mjs";

const NOW = new Date(2026, 11, 13, 18, 0, 0); // local time
const RESET_1830 = Math.floor(new Date(2026, 11, 13, 18, 30, 0).getTime() / 1000);
const RESET_LATER = Math.floor(new Date(2026, 11, 14, 9, 0, 0).getTime() / 1000);

function payload(fiveHour, sevenDay) {
  const rate_limits = {};
  if (fiveHour !== undefined) rate_limits.five_hour = fiveHour;
  if (sevenDay !== undefined) rate_limits.seven_day = sevenDay;
  return { rate_limits };
}

// ---------- parseQuota ----------

test("parseQuota reads a full payload with used_percentage and resets_at", () => {
  const q = parseQuota(
    payload(
      { used_percentage: 42, resets_at: RESET_1830 },
      { used_percentage: 18, resets_at: RESET_LATER },
    ),
    NOW,
  );
  assert.deepEqual(q.fiveHour, { usedPct: 42, resetsAt: RESET_1830 });
  assert.deepEqual(q.sevenDay, { usedPct: 18, resetsAt: RESET_LATER });
  assert.equal(q.updatedAt, NOW.toISOString());
});

test("parseQuota returns null windows when rate_limits is missing", () => {
  const q = parseQuota({}, NOW);
  assert.equal(q.fiveHour, null);
  assert.equal(q.sevenDay, null);
});

test("parseQuota tolerates a payload with only the five_hour window", () => {
  const q = parseQuota(payload({ used_percentage: 55, resets_at: RESET_1830 }), NOW);
  assert.deepEqual(q.fiveHour, { usedPct: 55, resetsAt: RESET_1830 });
  assert.equal(q.sevenDay, null);
});

test("parseQuota tolerates null, non-object and empty payloads", () => {
  for (const p of [null, undefined, "x", 3, []]) {
    const q = parseQuota(p, NOW);
    assert.equal(q.fiveHour, null);
    assert.equal(q.sevenDay, null);
  }
});

test("parseQuota converts SDK utilization (0-1) to percentage", () => {
  const q = parseQuota(
    payload({ utilization: 0.42, resetsAt: RESET_1830 }, { utilization: 0.18, resetsAt: RESET_LATER }),
    NOW,
  );
  assert.equal(q.fiveHour.usedPct, 42);
  assert.equal(q.sevenDay.usedPct, 18);
  assert.equal(q.fiveHour.resetsAt, RESET_1830);
});

test("parseQuota ignores a window without any usage value", () => {
  const q = parseQuota(payload({ resets_at: RESET_1830 }), NOW);
  assert.equal(q.fiveHour, null);
});

// ---------- quotaLevel (D-010 thresholds) ----------

function fiveAt(pct) {
  return { fiveHour: { usedPct: pct, resetsAt: RESET_1830 }, sevenDay: null, updatedAt: NOW.toISOString() };
}

test("quotaLevel uses the exact D-010 thresholds on the 5 h window", () => {
  assert.equal(quotaLevel(fiveAt(69.9)), "normal");
  assert.equal(quotaLevel(fiveAt(70)), "degraded");
  assert.equal(quotaLevel(fiveAt(90)), "degraded");
  assert.equal(quotaLevel(fiveAt(90.1)), "critical");
});

test("quotaLevel is unknown without data", () => {
  assert.equal(quotaLevel(null), "unknown");
  assert.equal(quotaLevel({ fiveHour: null, sevenDay: null }), "unknown");
});

test("isWeeklyWarning is true only when sevenDay is above 80", () => {
  const weekly = (pct) => ({ fiveHour: null, sevenDay: { usedPct: pct, resetsAt: RESET_LATER } });
  assert.equal(isWeeklyWarning(weekly(80)), false);
  assert.equal(isWeeklyWarning(weekly(80.1)), true);
  assert.equal(isWeeklyWarning(null), false);
});

// ---------- formatLine ----------

test("formatLine prints the agreed line with local reset time", () => {
  const q = {
    fiveHour: { usedPct: 42, resetsAt: RESET_1830 },
    sevenDay: { usedPct: 18, resetsAt: RESET_LATER },
  };
  assert.equal(formatLine(q, NOW), "5h ▓▓▓░░ 42% (reinicia 18:30) · sem ▓░░░░ 18%");
});

test("formatLine prints 'cuota: sin datos' without data", () => {
  assert.equal(formatLine(null, NOW), "cuota: sin datos");
  assert.equal(formatLine({ level: "unknown" }, NOW), "cuota: sin datos");
});

test("formatLine tolerates a window without resetsAt", () => {
  const q = { fiveHour: { usedPct: 5, resetsAt: null }, sevenDay: null };
  assert.equal(formatLine(q, NOW), "5h ▓░░░░ 5%");
});

// ---------- toStateFile ----------

test("toStateFile writes only level unknown when there is no data", () => {
  assert.deepEqual(toStateFile({ fiveHour: null, sevenDay: null, updatedAt: NOW.toISOString() }), {
    level: "unknown",
  });
});

test("toStateFile includes fiveHour, sevenDay, updatedAt, level and weeklyWarning", () => {
  const q = {
    fiveHour: { usedPct: 75, resetsAt: RESET_1830 },
    sevenDay: { usedPct: 85, resetsAt: RESET_LATER },
    updatedAt: NOW.toISOString(),
  };
  assert.deepEqual(toStateFile(q), {
    fiveHour: { usedPct: 75, resetsAt: RESET_1830 },
    sevenDay: { usedPct: 85, resetsAt: RESET_LATER },
    updatedAt: NOW.toISOString(),
    level: "degraded",
    weeklyWarning: true,
  });
});

// ---------- handoff and sessionSummary ----------

test("hasPendingHandoff: 'Sin trabajo pendiente.' and an empty template are not pending", () => {
  assert.equal(hasPendingHandoff("Sin trabajo pendiente.\n"), false);
  assert.equal(
    hasPendingHandoff("# Handoff\n\n> Contexto para retomar el trabajo.\n\nSin trabajo pendiente.\n\n<!--\n## Handoff\n-->\n"),
    false,
  );
  assert.equal(hasPendingHandoff("Sin trabajo pendiente.\n\n<!--\n## Handoff\n-->\n"), false);
  assert.equal(hasPendingHandoff("<!--\n## Handoff — <AAAA>\n-->\n"), false);
  assert.equal(hasPendingHandoff(""), false);
  assert.equal(hasPendingHandoff(null), false);
});

test("hasPendingHandoff: real content is pending", () => {
  assert.equal(hasPendingHandoff("## Handoff — 2026-12-13 19:00\n- Hecho: algo\n"), true);
});

test("sessionSummary shows fresh quota and no handoff notice", () => {
  const q = toStateFile(
    parseQuota(payload({ used_percentage: 42, resets_at: RESET_1830 }), NOW),
    NOW,
  );
  const out = sessionSummary(q, "Sin trabajo pendiente.\n", NOW);
  assert.ok(out.includes("5h ▓▓▓░░ 42%"));
  assert.ok(!out.includes("viejo"));
  assert.ok(!out.includes("HANDOFF.md"));
});

test("sessionSummary marks data older than 15 min as stale", () => {
  const old = new Date(NOW.getTime() - 16 * 60 * 1000);
  const q = {
    fiveHour: { usedPct: 42, resetsAt: RESET_1830 },
    sevenDay: null,
    updatedAt: old.toISOString(),
    level: "normal",
    weeklyWarning: false,
  };
  assert.ok(sessionSummary(q, "", NOW).includes("viejo"));
});

test("sessionSummary keeps data at exactly 15 min fresh", () => {
  const edge = new Date(NOW.getTime() - 15 * 60 * 1000);
  const q = {
    fiveHour: { usedPct: 42, resetsAt: RESET_1830 },
    sevenDay: null,
    updatedAt: edge.toISOString(),
    level: "normal",
    weeklyWarning: false,
  };
  assert.ok(!sessionSummary(q, "", NOW).includes("viejo"));
});

test("sessionSummary adds the handoff notice when HANDOFF.md has content", () => {
  const out = sessionSummary({ level: "unknown" }, "## Handoff\n- Hecho: x\n", NOW);
  assert.ok(out.includes("cuota: sin datos"));
  assert.ok(out.includes("HANDOFF.md tiene trabajo pendiente: léelo antes de continuar."));
});

test("sessionSummary tolerates missing quota and missing handoff", () => {
  assert.equal(sessionSummary(null, null, NOW), "cuota: sin datos");
});
