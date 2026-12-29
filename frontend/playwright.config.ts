import { defineConfig, devices } from "@playwright/test";
import { WAKE_WAV_PATH } from "./e2e/wakeWav";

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
  // The daily summary reads the TO-DOs and the mail again, so it runs last: after every other
  // scenario, so its reads cannot fill the TO-DOs cache before todos.spec.ts (phase 5, D-092).
  projects: [
    {
      name: "main",
      testIgnore: ["**/summary.spec.ts", "**/voice.spec.ts", "**/wake*.spec.ts"],
      use: { ...devices["Desktop Chrome"] },
    },
    {
      name: "summary",
      testMatch: "**/summary.spec.ts",
      dependencies: ["main"],
      use: { ...devices["Desktop Chrome"] },
    },
    {
      // The voice (plan phase 6): a fake microphone that is always granted, so the recording
      // runs without a prompt. It runs last: its answers are read aloud by the page it opens.
      name: "voice",
      testMatch: "**/voice*.spec.ts",
      dependencies: ["summary"],
      use: {
        ...devices["Desktop Chrome"],
        permissions: ["microphone"],
        launchOptions: {
          args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
        },
      },
    },
    {
      // "Hey Jarvis" (plan 6B): the microphone is the WAV that wakeWav.ts writes before the browser
      // starts. The sound plays without a click, so the listening starts at once.
      name: "wake",
      testMatch: "**/wake*.spec.ts",
      dependencies: ["voice"],
      use: {
        ...devices["Desktop Chrome"],
        permissions: ["microphone"],
        launchOptions: {
          args: [
            "--use-fake-ui-for-media-stream",
            // The file option only applies with the fake device: without it Chromium uses the real microphone.
            "--use-fake-device-for-media-stream",
            `--use-file-for-fake-audio-capture=${WAKE_WAV_PATH}`,
            "--autoplay-policy=no-user-gesture-required",
          ],
        },
      },
    },
  ],
});
