// The answer's voice (plan phase 6, D-120, D-121): the answer is spoken piece by piece, each piece
// appears when its sound starts, the label under the orb says what Jarvis does, and the whole text
// shows at once on request, on Stop speaking, or without voice. The engine is the FakeTTS of the
// backend; the speech requests are delayed here, and the sound is recorded in the page, so that the
// timing can be measured in the browser. The screenshots go to tools/qa-analysis/artifacts.
import { resolve } from "node:path";
import { type Locator, type Page, type Request, expect, test } from "@playwright/test";
import { openOrderBar, sendOrder } from "./helpers";

const READ_TIMEOUT = 30_000;
const SPOKEN_ORDER = "open my mail for today";
const SENTENCES = [
  "Your inbox has two messages from the bank.",
  "One invite is waiting.",
  "Ask me for anything else.",
];
/** The pieces the voice says: a short sentence joins the next one of its paragraph (D-120). */
const PIECES = [SENTENCES[0] ?? "", `${SENTENCES[1]} ${SENTENCES[2]}`];
const FULL_ANSWER = SENTENCES.join(" ");
const PHRASE_TEXTS = [
  "Let me check your calendar.",
  "Let me look at your mail.",
  "Let me look at your to-dos.",
  "Let me look at the news.",
  "One moment.",
  "Let me prepare your summary.",
];
/** What the label under the orb can say (D-121). */
const LABEL = /^(Thinking…|Preparing the answer…|Using tools…|Checking your calendar…|Reading your mail…|Looking at your to-dos…|Looking for the news…|Writing your summary…)$/;
/** The screenshots of the caption go here (they are not committed: tools/qa-analysis/artifacts). */
const ARTIFACTS = resolve(process.cwd(), "..", "tools", "qa-analysis", "artifacts");

/**
 * Records, in the page, when each clip is scheduled to sound (on the page's own clock, in ms), and
 * when each piece of the answer first shows in the text of the page.
 */
function recordSounds(pieces: string[]): void {
  const records = window as unknown as {
    __starts: { scheduledMs: number; duration: number }[];
    __appear: (number | null)[];
  };
  records.__starts = [];
  records.__appear = pieces.map(() => null);
  const original = AudioBufferSourceNode.prototype.start;
  AudioBufferSourceNode.prototype.start = function start(this: AudioBufferSourceNode, when = 0, ...rest: number[]) {
    // The waiting sound loops; the voice never does.
    if (this.loop) {
      return original.call(this, when, ...(rest as []));
    }
    const context = this.context;
    const at = when === 0 ? context.currentTime : when;
    records.__starts.push({
      scheduledMs: performance.now() + (at - context.currentTime) * 1000,
      duration: this.buffer?.duration ?? 0,
    });
    return original.call(this, when, ...(rest as []));
  } as typeof original;
  const check = (): void => {
    const shown = document.body.innerText;
    pieces.forEach((piece, index) => {
      if (records.__appear[index] === null && shown.includes(piece)) {
        records.__appear[index] = performance.now();
      }
    });
  };
  new MutationObserver(check).observe(document, { subtree: true, childList: true, characterData: true });
}

/** The page's sound records, as the init script wrote them. */
async function soundRecords(page: Page): Promise<{ starts: { scheduledMs: number; duration: number }[]; appear: (number | null)[] }> {
  return page.evaluate(() => {
    const records = window as unknown as {
      __starts: { scheduledMs: number; duration: number }[];
      __appear: (number | null)[];
    };
    return { starts: records.__starts, appear: records.__appear };
  });
}

/** The answers the page asked the voice for (the waiting phrases are not answers). */
function recordAnswerSpeech(page: Page): string[] {
  const spoken: string[] = [];
  page.on("request", (request: Request) => {
    if (request.method() === "POST" && request.url().endsWith("/voice/speak")) {
      const text = (request.postDataJSON() as { text: string }).text;
      if (!PHRASE_TEXTS.includes(text)) {
        spoken.push(text);
      }
    }
  });
  return spoken;
}

async function openDashboard(page: Page): Promise<void> {
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Talk to Jarvis", exact: true })).toBeEnabled({ timeout: READ_TIMEOUT });
}

/** Answers the speech requests after `ms`, with the real engine's audio. */
async function delaySpeech(page: Page, ms: number): Promise<void> {
  await page.route("**/voice/speak", async (route) => {
    await new Promise((resolveDelay) => setTimeout(resolveDelay, ms));
    try {
      await route.continue();
    } catch {
      // The page cut the request (Stop speaking, a new order): nothing to answer.
    }
  });
}

function label(page: Page): Locator {
  return page.getByText(LABEL);
}

function textOf(page: Page, text: string): Locator {
  return page.getByText(text, { exact: true });
}

test("the answer is spoken piece by piece: each piece shows as its sound starts, never before", async ({ page }) => {
  await page.setViewportSize({ width: 1536, height: 730 });
  await page.addInitScript(recordSounds, PIECES);
  await delaySpeech(page, 3000);
  await openDashboard(page);

  await sendOrder(page, SPOKEN_ORDER);
  await expect(label(page)).toBeVisible({ timeout: READ_TIMEOUT });
  await page.screenshot({ path: resolve(ARTIFACTS, "p6-lyric-thinking.png") });
  await expect(textOf(page, PIECES[0] ?? "")).toBeVisible({ timeout: READ_TIMEOUT });
  await page.screenshot({ path: resolve(ARTIFACTS, "p6-lyric-speaking.png") });
  await expect(textOf(page, PIECES[1] ?? "")).toBeVisible({ timeout: READ_TIMEOUT });
  await expect(page.getByRole("button", { name: "Stop speaking", exact: true })).toHaveCount(0, { timeout: READ_TIMEOUT });
  await page.screenshot({ path: resolve(ARTIFACTS, "p6-lyric-done.png") });

  const { starts, appear } = await soundRecords(page);
  expect(starts.length).toBeGreaterThanOrEqual(PIECES.length);
  PIECES.forEach((_piece, index) => {
    const shownAt = appear[index];
    const soundAt = starts[index]?.scheduledMs ?? Number.POSITIVE_INFINITY;
    expect(shownAt).not.toBeNull();
    // A few milliseconds of jitter are allowed: a piece shows with its sound, never before it.
    expect(shownAt ?? 0).toBeGreaterThanOrEqual(soundAt - 10);
  });
});

test("the voice asks for one request per piece, and nothing else is asked for", async ({ page }) => {
  const spoken = recordAnswerSpeech(page);
  await openDashboard(page);

  await sendOrder(page, SPOKEN_ORDER);
  await expect(textOf(page, PIECES[1] ?? "")).toBeVisible({ timeout: READ_TIMEOUT });
  await expect.poll(() => spoken.length, { timeout: READ_TIMEOUT }).toBe(PIECES.length);
  expect(spoken).toEqual(PIECES);
});

test("Stop speaking while the answer is prepared shows the whole text, and nothing sounds", async ({ page }) => {
  await page.addInitScript(recordSounds, PIECES);
  await delaySpeech(page, 8000);
  await openDashboard(page);

  await sendOrder(page, SPOKEN_ORDER);
  await expect(label(page)).toBeVisible({ timeout: READ_TIMEOUT });
  await page.getByRole("button", { name: "Stop speaking", exact: true }).click();

  await expect(page.getByText(FULL_ANSWER, { exact: true })).toBeVisible({ timeout: 2000 });
  await page.waitForTimeout(500);
  expect((await soundRecords(page)).starts).toEqual([]);
});

test("after 10 s of preparing, Show the text shows the whole answer and the voice goes on", async ({ page }) => {
  await page.addInitScript(recordSounds, PIECES);
  await delaySpeech(page, 12_000);
  await openDashboard(page);

  await sendOrder(page, SPOKEN_ORDER);
  const offer = page.getByRole("button", { name: "Show the text", exact: true });
  await expect(offer).toBeVisible({ timeout: READ_TIMEOUT });
  await offer.click();

  await expect(page.getByText(FULL_ANSWER, { exact: true })).toBeVisible({ timeout: 2000 });
  await expect(page.getByRole("button", { name: "Stop speaking", exact: true })).toBeVisible({ timeout: READ_TIMEOUT });
});

test("the daily summary keeps a label under the orb while Jarvis works, and clears it at the end", async ({ page }) => {
  await page.setViewportSize({ width: 1536, height: 730 });
  await openDashboard(page);
  await page.getByRole("button", { name: "Daily summary", exact: true }).click();

  await expect(label(page)).toBeVisible({ timeout: READ_TIMEOUT });
  await page.screenshot({ path: resolve(ARTIFACTS, "p6-lyric-tool.png") });
  await expect(page.getByRole("button", { name: "Daily summary", exact: true })).toBeEnabled({ timeout: READ_TIMEOUT });
  await expect(label(page)).toHaveCount(0, { timeout: READ_TIMEOUT });
});

test("with the voice muted, the whole answer shows at once and no waiting sound or phrase plays", async ({ page }) => {
  await page.addInitScript(recordSounds, PIECES);
  const spoken = recordAnswerSpeech(page);
  await openDashboard(page);
  await openOrderBar(page);
  await page.getByRole("button", { name: /^(Mute|Unmute) voice$/ }).click();

  await sendOrder(page, SPOKEN_ORDER);
  await expect(page.getByText(FULL_ANSWER, { exact: true })).toBeVisible({ timeout: READ_TIMEOUT });
  expect(spoken).toEqual([]);
  expect((await soundRecords(page)).starts).toEqual([]);
});
