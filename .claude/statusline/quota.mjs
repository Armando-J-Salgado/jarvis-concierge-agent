// Claude Code statusline: reads the payload from stdin, writes .claude/state/quota.json
// (atomically) and prints the one-line quota summary. Never throws: a broken statusline
// must not break the session, so every failure degrades to "cuota: sin datos" and exit 0.
import { mkdir, rename, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { parseQuota, formatLine, toStateFile } from "./lib.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const STATE_FILE = join(HERE, "..", "state", "quota.json");

async function readStdin() {
  if (process.stdin.isTTY) return "";
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  return Buffer.concat(chunks).toString("utf8");
}

function parsePayload(raw) {
  if (!raw || raw.trim() === "") return null;
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

/** Writes JSON to a temporary file and renames it over the target. */
async function writeJsonAtomic(path, data) {
  await mkdir(dirname(path), { recursive: true });
  const tmp = `${path}.${process.pid}.tmp`;
  await writeFile(tmp, JSON.stringify(data, null, 2) + "\n", "utf8");
  await rename(tmp, path);
}

async function main() {
  const now = new Date();
  let line = "cuota: sin datos";
  try {
    const payload = parsePayload(await readStdin());
    const quota = parseQuota(payload, now);
    line = formatLine(quota, now);
    await writeJsonAtomic(STATE_FILE, toStateFile(quota));
  } catch (err) {
    process.stderr.write(`quota.mjs: ${err instanceof Error ? err.message : String(err)}\n`);
  }
  process.stdout.write(line + "\n");
}

main().finally(() => {
  process.exitCode = 0;
});
