import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";
import { dataDirFromEnv, jarvisDevPlugin } from "./vite/jarvisDevPlugin.ts";

// The backend listens on 127.0.0.1:8765 (D-046). `npm run dev` proxies the API and /ws to it
// and fills the token from its token file (D-058). `npm run build` writes `dist/`, which the
// backend serves; the build never contains a token, the backend puts it in.
const BACKEND_URL = "http://127.0.0.1:8765";
const REPO_ROOT = fileURLToPath(new URL("..", import.meta.url));

export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    jarvisDevPlugin({
      backendUrl: BACKEND_URL,
      dataDir: dataDirFromEnv(process.env, REPO_ROOT),
    }),
  ],
  server: {
    host: "localhost",
    port: 5173,
    strictPort: true,
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
    // Fonts are never inlined as data: URIs: the CSP is default-src 'self' (D-109).
    assetsInlineLimit: 0,
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}", "vite/**/*.test.ts"],
  },
});
