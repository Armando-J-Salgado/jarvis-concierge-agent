// SessionStart hook: prints the quota summary from .claude/state/quota.json and,
// when HANDOFF.md has pending work, a notice to read it. Never throws (exit 0).
import { readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { sessionSummary } from "./lib.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const STATE_FILE = join(HERE, "..", "state", "quota.json");
const HANDOFF_FILE = join(HERE, "..", "..", "HANDOFF.md");

async function readOptional(path) {
  try {
    return await readFile(path, "utf8");
  } catch {
    return null;
  }
}

async function readQuotaState() {
  const raw = await readOptional(STATE_FILE);
  if (raw === null) return null;
  try {
    const data = JSON.parse(raw);
    return typeof data === "object" && data !== null ? data : null;
  } catch {
    return null;
  }
}

async function main() {
  let text;
  try {
    const quota = await readQuotaState();
    const handoff = await readOptional(HANDOFF_FILE);
    text = sessionSummary(quota, handoff, new Date());
  } catch (err) {
    process.stderr.write(`session-start.mjs: ${err instanceof Error ? err.message : String(err)}\n`);
    text = "cuota: sin datos";
  }
  process.stdout.write(text + "\n");
}

main().finally(() => {
  process.exitCode = 0;
});
