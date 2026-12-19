import { defineConfig, devices } from "@playwright/test";

// The e2e runs against the backend that tools/qa-analysis/run-e2e.ps1 starts (FakeBrain, a
// throwaway data folder, a free port). The script passes its URL; there is no fixed port here.
const baseURL = process.env["JARVIS_E2E_BASE_URL"];
if (baseURL === undefined || baseURL === "") {
  throw new Error("JARVIS_E2E_BASE_URL is not set: run the e2e through tools/qa-analysis/run-e2e.ps1");
}

export default defineConfig({
  testDir: "./e2e",
  // Only the console list is printed. No HTML report and no traces: a trace records the request
  // headers, and the token is in them (D-046). Screenshots are kept only for failures.
  outputDir: "./test-results",
  reporter: [["list"]],
  fullyParallel: false,
  workers: 1,
  retries: 0,
  use: {
    baseURL,
    trace: "off",
    video: "off",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
