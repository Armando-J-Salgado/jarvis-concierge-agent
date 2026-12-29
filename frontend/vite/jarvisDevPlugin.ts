import { readFile } from "node:fs/promises";
import path from "node:path";
import type { Plugin, ProxyOptions } from "vite";

/** The file the backend writes its session token to (D-046, `token_path` in `api/security.py`). */
export const SESSION_FILE_NAME = "session.token";

/** The placeholder in `index.html`; the backend (or this plugin in dev) puts the token in it. */
export const TOKEN_SLOT = "__JARVIS_SLOT__";

const API_ROUTES = [
  "/command",
  "/actions",
  "/quota",
  "/todos",
  "/dates",
  "/news",
  "/mail",
  "/summary",
  "/session",
  "/health",
  "/voice",
];
const WEBSOCKET_ROUTES = ["/ws", "/voice/listen"];

/** Same rule as `backend/src/jarvis/settings.py`: `JARVIS_DATA_DIR`, else `<repo>/data`. */
export function dataDirFromEnv(env: NodeJS.ProcessEnv, repoRoot: string): string {
  const override = env["JARVIS_DATA_DIR"];
  return override ? path.resolve(override) : path.join(repoRoot, "data");
}

export function sessionTokenPath(dataDir: string): string {
  return path.join(dataDir, SESSION_FILE_NAME);
}

/** The token of the running backend, or null if the file is missing (backend not started). */
export async function readSessionToken(file: string): Promise<string | null> {
  try {
    const token = (await readFile(file, "utf8")).trim();
    return token === "" ? null : token;
  } catch {
    return null;
  }
}

export function escapeAttribute(value: string): string {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#x27;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

export function buildProxy(backendUrl: string): Record<string, ProxyOptions> {
  const proxy: Record<string, ProxyOptions> = {};
  // The WebSocket routes come first: the proxy takes the first prefix that matches, and "/voice/listen"
  // starts with "/voice" (the API route, which is not a socket).
  for (const route of WEBSOCKET_ROUTES) {
    proxy[route] = { target: backendUrl, changeOrigin: true, ws: true };
  }
  for (const route of API_ROUTES) {
    proxy[route] = { target: backendUrl, changeOrigin: true };
  }
  return proxy;
}

export interface JarvisDevOptions {
  /** The backend, e.g. `http://127.0.0.1:8765`. */
  backendUrl: string;
  /** The backend data folder (where `session.token` lives). */
  dataDir: string;
}

/**
 * Dev only (D-058): proxies the API and `/ws` to the backend and fills the token slot from the
 * backend's token file, read on every page load so a restarted backend is picked up.
 * `apply: "serve"` keeps the token out of `dist/`.
 */
export function jarvisDevPlugin(options: JarvisDevOptions): Plugin {
  const tokenFile = sessionTokenPath(options.dataDir);
  return {
    name: "jarvis-dev",
    apply: "serve",
    config() {
      return { server: { proxy: buildProxy(options.backendUrl) } };
    },
    async transformIndexHtml(html: string): Promise<string> {
      const token = await readSessionToken(tokenFile);
      if (token === null) {
        console.warn("Jarvis session token not found: start the backend first (uv run python -m jarvis).");
      }
      return html.replace(TOKEN_SLOT, escapeAttribute(token ?? ""));
    },
  };
}
