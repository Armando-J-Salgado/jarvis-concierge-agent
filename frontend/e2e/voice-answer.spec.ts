// The answer's voice (plan phase 6, D-117, D-119): the text is held while the voice is prepared, the
// sound starts with the whole answer, the caption fades, and it keeps its margin to the panels. The
// engine is the FakeTTS of the backend; the speech requests are answered here (delayed, refused, or
// with a WAV of known length) so that the timing can be measured in the browser.
import { resolve } from "node:path";
import { type Page, type Request, expect, test } from "@playwright/test";
import { openOrderBar, sendOrder } from "./helpers";

const READ_TIMEOUT = 30_000;
const SPOKEN_ORDER = "open my mail for today";
const SENTENCES = [
  "Your inbox has two messages from the bank.",
  "One invite is waiting.",
  "Ask me for anything else.",
];
const FULL_ANSWER = SENTENCES.join(" ");
const SUMMARY_START = "Today you have a standup at ten";
const SAMPLE_RATE = 24000;
/** The screenshots of the caption go here (they are not committed: tools/qa-analysis/artifacts). */
const ARTIFACTS = resolve(process.cwd(), "..", "tools", "qa-analysis", "artifacts");

/** A WAV of `seconds` of silence, PCM16 mono at 24 kHz, as the backend sends it. */
function silentWav(seconds: number): Buffer {
  const samples = Math.round(SAMPLE_RATE * seconds);
  const data = Buffer.alloc(samples * 2);
  const header = Buffer.alloc(44);
  header.write("RIFF", 0);
  header.writeUInt32LE(36 + data.length, 4);
  header.write("WAVE", 8);
  header.write("fmt ", 12);
  header.writeUInt32LE(16, 16);
  header.writeUInt16LE(1, 20);
  header.writeUInt16LE(1, 22);
  header.writeUInt32LE(SAMPLE_RATE, 24);
  header.writeUInt32LE(SAMPLE_RATE * 2, 28);
  header.writeUInt16LE(2, 32);
  header.writeUInt16LE(16, 34);
  header.write("data", 36);
  header.writeUInt32LE(data.length, 40);
  return Buffer.concat([header, data]);
}

/**
 * Records, in the page, when each clip is scheduled to sound (on the page's own clock, in ms) and
 * how long it lasts; and when the text of the answer first shows.
 */
function recordSounds(text: string): void {
  const windowWithRecords = window as unknown as {
    __starts: { scheduledMs: number; duration: number }[];
    __textAt: number | null;
  };
  windowWithRecords.__starts = [];
  windowWithRecords.__textAt = null;
  const original = AudioBufferSourceNode.prototype.start;
  AudioBufferSourceNode.prototype.start = function start(this: AudioBufferSourceNode, when = 0, ...rest: number[]) {
    const context = this.context;
    const at = when === 0 ? context.currentTime : when;
    windowWithRecords.__starts.push({
      scheduledMs: performance.now() + (at - context.currentTime) * 1000,
      duration: this.buffer?.duration ?? 0,
    });
    return original.call(this, when, ...(rest as []));
  } as typeof original;
  const check = (): void => {
    if (windowWithRecords.__textAt === null && document.body.innerText.includes(text)) {
      windowWithRecords.__textAt = performance.now();
    }
  };
  new MutationObserver(check).observe(document, { subtree: true, childList: true, characterData: true });
}

/** The page's sound records, as the init script wrote them. */
async function soundRecords(page: Page): Promise<{ starts: { scheduledMs: number; duration: number }[]; textAt: number | null }> {
  return page.evaluate(() => {
    const records = window as unknown as {
      __starts: { scheduledMs: number; duration: number }[];
      __textAt: number | null;
    };
    return { starts: records.__starts, textAt: records.__textAt };
  });
}

async function openDashboard(page: Page): Promise<void> {
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Talk to Jarvis", exact: true })).toBeEnabled({ timeout: READ_TIMEOUT });
}

/** Answers the speech requests after `ms`, with the real engine's audio. */
async function delaySpeech(page: Page, ms: number): Promise<void> {
  await page.route("**/voice/speak", async (route) => {
    await new Promise((resolve) => setTimeout(resolve, ms));
    try {
      await route.continue();
    } catch {
      // The page cut the request (Stop speaking, a new order): nothing to answer.
    }
  });
}

function textOf(page: Page) {
  return page.getByText(FULL_ANSWER, { exact: true });
}

test("the answer is held while it is prepared, and its text appears with its first sound", async ({ page }) => {
  await page.setViewportSize({ width: 1536, height: 730 });
  await page.addInitScript(recordSounds, FULL_ANSWER);
  await delaySpeech(page, 1500);
  await openDashboard(page);

  await sendOrder(page, SPOKEN_ORDER);
  await expect(page.getByText("Preparing the answer…")).toBeVisible({ timeout: READ_TIMEOUT });
  await expect(textOf(page)).toHaveCount(0);
  await page.screenshot({ path: resolve(ARTIFACTS, "p6-caption-preparing.png") });

  await expect(textOf(page)).toBeVisible({ timeout: READ_TIMEOUT });
  await page.screenshot({ path: resolve(ARTIFACTS, "p6-caption-speaking.png") });
  const { starts, textAt } = await soundRecords(page);
  expect(starts.length).toBeGreaterThan(0);
  // The text shows at the moment the sound starts, never before it (a few ms of jitter allowed).
  expect(textAt).not.toBeNull();
  expect(textAt ?? 0).toBeGreaterThanOrEqual((starts[0]?.scheduledMs ?? Number.POSITIVE_INFINITY) - 10);
});

test("the speech is one request for the answer, and nothing else is asked for", async ({ page }) => {
  const spoken: string[] = [];
  page.on("request", (request: Request) => {
    if (request.method() === "POST" && request.url().endsWith("/voice/speak")) {
      spoken.push((request.postDataJSON() as { text: string }).text);
    }
  });
  await openDashboard(page);

  await sendOrder(page, SPOKEN_ORDER);
  await expect(textOf(page)).toBeVisible({ timeout: READ_TIMEOUT });
  expect(spoken).toEqual([FULL_ANSWER]);
});

test("Stop speaking while the answer is prepared shows the text, and nothing sounds", async ({ page }) => {
  await page.addInitScript(recordSounds, FULL_ANSWER);
  await delaySpeech(page, 8000);
  await openDashboard(page);

  await sendOrder(page, SPOKEN_ORDER);
  await expect(page.getByText("Preparing the answer…")).toBeVisible({ timeout: READ_TIMEOUT });
  await page.getByRole("button", { name: "Stop speaking", exact: true }).click();

  await expect(textOf(page)).toBeVisible({ timeout: 2000 });
  await page.waitForTimeout(500);
  expect((await soundRecords(page)).starts).toEqual([]);
});

test("a refused voice shows the text at once, with the notice that Jarvis cannot speak", async ({ page }) => {
  await page.route("**/voice/speak", async (route) => {
    await route.fulfill({
      status: 503,
      contentType: "application/json",
      body: JSON.stringify({ error: { code: "voice_unavailable", message: "The voice is down." } }),
    });
  });
  await openDashboard(page);

  await sendOrder(page, SPOKEN_ORDER);
  await expect(textOf(page)).toBeVisible({ timeout: READ_TIMEOUT });
  await expect(page.getByRole("status").filter({ hasText: "Jarvis cannot speak right now." })).toBeVisible();
});

test("the daily summary starts before all its chunks are made, and its sounds leave no gap", async ({ page }) => {
  await page.addInitScript(recordSounds, SUMMARY_START);
  let answered = 0;
  await page.route("**/voice/speak", async (route) => {
    // Each chunk takes a second to make and lasts five seconds: the voice starts once the rest fits.
    await new Promise((resolve) => setTimeout(resolve, 1000));
    try {
      await route.fulfill({ status: 200, contentType: "audio/wav", body: silentWav(5) });
      answered += 1;
    } catch {
      // The page cut the request.
    }
  });
  await openDashboard(page);

  await page.getByRole("button", { name: "Daily summary", exact: true }).click();
  await expect.poll(() => soundRecords(page).then((records) => records.starts.length), { timeout: READ_TIMEOUT }).toBeGreaterThan(0);
  const answeredAtStart = answered;
  await page.waitForTimeout(8000);
  const { starts } = await soundRecords(page);

  expect(answered).toBeGreaterThan(answeredAtStart);
  for (let index = 1; index < starts.length; index += 1) {
    const previous = starts[index - 1];
    const current = starts[index];
    if (previous === undefined || current === undefined) {
      continue;
    }
    const gap = current.scheduledMs - (previous.scheduledMs + previous.duration * 1000);
    expect(Math.abs(gap)).toBeLessThan(10);
  }
});

test("the answer fades 20 s after the voice ends, and the time does not run with the cursor on it", async ({ page }) => {
  await page.setViewportSize({ width: 1536, height: 730 });
  // Playwright's clock: the page's timers move only when the test runs them, so the 20 s are exact.
  await page.clock.install();
  await openDashboard(page);
  await page.clock.pauseAt(new Date(Date.now() + 60_000));
  await muteAndOrder(page);
  await expect(textOf(page)).toBeVisible({ timeout: READ_TIMEOUT });

  await textOf(page).hover();
  await page.clock.runFor(60_000);
  await expect(textOf(page)).toBeVisible();

  await page.mouse.move(5, 5);
  await page.clock.runFor(19_000);
  await expect(textOf(page)).toBeVisible();
  await page.clock.runFor(1_500);
  await expect(textOf(page)).toBeHidden();
  await page.screenshot({ path: resolve(ARTIFACTS, "p6-caption-faded.png") });
});

/** A silent answer: the mute is on, so the text shows at once and nothing is spoken. */
async function muteAndOrder(page: Page): Promise<void> {
  await page.getByRole("button", { name: /^(Mute|Unmute) voice$/ }).click();
  await page.getByRole("button", { name: "Unmute voice", exact: true }).waitFor({ timeout: READ_TIMEOUT });
  await openOrderBar(page);
  await page.getByLabel("Order for Jarvis").fill(SPOKEN_ORDER);
  await page.getByRole("button", { name: "Send", exact: true }).click();
}

for (const width of [1280, 1536, 1920]) {
  test(`the answer keeps at least 32 px to each side panel at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await openDashboard(page);
    await muteAndOrder(page);
    await expect(textOf(page)).toBeVisible({ timeout: READ_TIMEOUT });

    const text = await textOf(page).boundingBox();
    const left = await page.locator("main > div").nth(0).boundingBox();
    const right = await page.locator("main > div").nth(1).boundingBox();
    expect(text).not.toBeNull();
    expect(left).not.toBeNull();
    expect(right).not.toBeNull();
    const gapLeft = (text?.x ?? 0) - ((left?.x ?? 0) + (left?.width ?? 0));
    const gapRight = (right?.x ?? 0) - ((text?.x ?? 0) + (text?.width ?? 0));
    expect(gapLeft).toBeGreaterThanOrEqual(32);
    expect(gapRight).toBeGreaterThanOrEqual(32);
  });
}
