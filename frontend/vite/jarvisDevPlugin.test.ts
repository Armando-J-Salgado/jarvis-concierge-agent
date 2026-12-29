// @vitest-environment node
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import {
  TOKEN_SLOT,
  buildProxy,
  dataDirFromEnv,
  escapeAttribute,
  jarvisDevPlugin,
  readSessionToken,
  sessionTokenPath,
} from "./jarvisDevPlugin";

const INDEX = `<meta name="jarvis-token" content="${TOKEN_SLOT}" />`;

let workDir: string;

beforeEach(async () => {
  workDir = await mkdtemp(path.join(tmpdir(), "jarvis-dev-"));
});

afterEach(async () => {
  await rm(workDir, { recursive: true, force: true });
});

describe("token location", () => {
  it("reads the token from <repo>/data unless JARVIS_DATA_DIR is set, like the backend does", () => {
    const repoRoot = path.join("C:", "repo");

    expect(dataDirFromEnv({}, repoRoot)).toBe(path.join(repoRoot, "data"));
    expect(dataDirFromEnv({ JARVIS_DATA_DIR: path.join("C:", "other") }, repoRoot)).toBe(
      path.resolve(path.join("C:", "other")),
    );
    expect(sessionTokenPath(path.join("C:", "repo", "data"))).toBe(
      path.join("C:", "repo", "data", "session.token"),
    );
  });
});

describe("readSessionToken", () => {
  it("returns the trimmed token from the file", async () => {
    const file = path.join(workDir, "session.token");
    await writeFile(file, "abc-DEF_123\n", "utf8");

    expect(await readSessionToken(file)).toBe("abc-DEF_123");
  });

  it("returns null when the backend has not written the file yet", async () => {
    expect(await readSessionToken(path.join(workDir, "missing.token"))).toBeNull();
  });
});

describe("escapeAttribute", () => {
  it("escapes the characters that would end an HTML attribute", () => {
    expect(escapeAttribute(`a"b'<c>&`)).toBe("a&quot;b&#x27;&lt;c&gt;&amp;");
  });
});

describe("jarvisDevPlugin", () => {
  it("only runs while serving, never in the build (the build must not carry a token)", () => {
    const plugin = jarvisDevPlugin({ backendUrl: "http://127.0.0.1:8765", dataDir: workDir });

    expect(plugin.apply).toBe("serve");
  });

  it("injects the current token into the meta tag on every page load", async () => {
    await writeFile(path.join(workDir, "session.token"), "first-token", "utf8");
    const plugin = jarvisDevPlugin({ backendUrl: "http://127.0.0.1:8765", dataDir: workDir });
    const transform = plugin.transformIndexHtml as (html: string) => Promise<string>;

    expect(await transform(INDEX)).toContain('content="first-token"');

    await writeFile(path.join(workDir, "session.token"), "second-token", "utf8");
    expect(await transform(INDEX)).toContain('content="second-token"');
  });

  it("leaves the meta empty when there is no token file", async () => {
    const plugin = jarvisDevPlugin({ backendUrl: "http://127.0.0.1:8765", dataDir: workDir });
    const transform = plugin.transformIndexHtml as (html: string) => Promise<string>;

    expect(await transform(INDEX)).toBe('<meta name="jarvis-token" content="" />');
  });

  it("proxies the API routes and /ws to the backend, with the Host rewritten", () => {
    const proxy = buildProxy("http://127.0.0.1:8765");

    for (const route of ["/command", "/actions", "/quota", "/todos", "/health", "/voice", "/dates", "/news", "/mail", "/summary"]) {
      expect(proxy[route]).toMatchObject({ target: "http://127.0.0.1:8765", changeOrigin: true });
    }
    expect(proxy["/ws"]).toMatchObject({
      target: "http://127.0.0.1:8765",
      ws: true,
      changeOrigin: true,
    });
    expect(proxy["/voice/listen"]).toMatchObject({ ws: true, changeOrigin: true });
    expect(Object.keys(proxy).indexOf("/voice/listen")).toBeLessThan(Object.keys(proxy).indexOf("/voice"));
  });

  it("is wired with the proxy in the dev server config", () => {
    const plugin = jarvisDevPlugin({ backendUrl: "http://127.0.0.1:8765", dataDir: workDir });
    const config = plugin.config as () => { server: { proxy: Record<string, unknown> } };

    expect(Object.keys(config().server.proxy)).toContain("/ws");
    expect(Object.keys(config().server.proxy)).toContain("/voice/listen");
  });
});
