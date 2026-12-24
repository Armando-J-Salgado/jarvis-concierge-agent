// End-to-end scenarios of the voice on the dashboard (plan phase 6, § 6), against the FakeBrain and
// the FakeSTT / FakeTTS of the backend (JARVIS_VOICE=fake). The browser has a fake microphone that
// is always granted, so the recording needs no prompt. The spoken order is the FakeSTT's transcript
// ("open my mail for today"); its answer is the cassette of tests/seed_e2e.py, three sentences.
import { expect, test, type Locator, type Page, type Request } from "@playwright/test";
import { openOrderBar } from "./helpers";

const READ_TIMEOUT = 30_000;
const SPOKEN_ORDER = "open my mail for today";
const SENTENCES = [
  "Your inbox has two messages from the bank.",
  "One invite is waiting.",
  "Ask me for anything else.",
];
const FULL_ANSWER = SENTENCES.join(" ");
const SUMMARY_START = "Today you have a standup at ten";

function mic(page: Page, name: "Talk to Jarvis" | "Send order" | "Transcribing" | "Starting the microphone"): Locator {
  return page.getByRole("button", { name, exact: true });
}

function cancel(page: Page): Locator {
  return page.getByRole("button", { name: "Cancel recording", exact: true });
}

function stopSpeaking(page: Page): Locator {
  return page.getByRole("button", { name: "Stop speaking", exact: true });
}

function muteToggle(page: Page): Locator {
  return page.getByRole("button", { name: /^(Mute|Unmute) voice$/ });
}

function orbSection(page: Page): Locator {
  return page.getByRole("region", { name: "Jarvis", exact: true });
}

/** The page's speech requests, in the order they were made, with the text each one asked for. */
function recordSpeech(page: Page): string[] {
  const spoken: string[] = [];
  page.on("request", (request: Request) => {
    if (request.method() === "POST" && request.url().endsWith("/voice/speak")) {
      const body = request.postDataJSON() as { text: string };
      spoken.push(body.text);
    }
  });
  return spoken;
}

async function openDashboard(page: Page): Promise<void> {
  await page.goto("/");
  // The microphone is off until GET /voice says ready (D-104).
  await expect(mic(page, "Talk to Jarvis")).toBeEnabled({ timeout: READ_TIMEOUT });
}

test("a spoken order is recorded, sent, and its answer is spoken sentence by sentence", async ({ page }) => {
  // Record the orb's states as the page changes them, so the test can see each one pass.
  await page.addInitScript(() => {
    const states: string[] = [];
    (window as unknown as { __orbStates: string[] }).__orbStates = states;
    const record = (): void => {
      const orb = document.querySelector("[data-renderer]");
      const state = orb?.getAttribute("data-state");
      if (state !== null && state !== undefined && states[states.length - 1] !== state) {
        states.push(state);
      }
    };
    new MutationObserver(record).observe(document, {
      subtree: true,
      attributes: true,
      attributeFilter: ["data-state"],
    });
  });
  const spoken = recordSpeech(page);
  await openDashboard(page);

  await mic(page, "Talk to Jarvis").click();
  await expect(mic(page, "Send order")).toBeVisible();
  await page.waitForTimeout(800);
  await mic(page, "Send order").click();

  await expect(page.getByText(`“${SPOKEN_ORDER}”`)).toBeVisible({ timeout: READ_TIMEOUT });
  await expect.poll(() => spoken.length, { timeout: READ_TIMEOUT }).toBe(SENTENCES.length);
  expect(spoken).toEqual(SENTENCES);
  await expect(mic(page, "Talk to Jarvis")).toBeEnabled({ timeout: READ_TIMEOUT });
  const states = await page.evaluate(() => (window as unknown as { __orbStates: string[] }).__orbStates);
  expect(states).toEqual(expect.arrayContaining(["listening", "thinking", "speaking"]));
});

test("Space sends the recording, and the order is answered", async ({ page }) => {
  const spoken = recordSpeech(page);
  await openDashboard(page);

  await mic(page, "Talk to Jarvis").click();
  await expect(mic(page, "Send order")).toBeVisible();
  await page.waitForTimeout(800);
  await page.keyboard.press("Space");

  await expect(page.getByText(`“${SPOKEN_ORDER}”`)).toBeVisible({ timeout: READ_TIMEOUT });
  await expect.poll(() => spoken.length, { timeout: READ_TIMEOUT }).toBe(SENTENCES.length);
});

test("cancel with ⓧ and with Escape sends nothing", async ({ page }) => {
  let transcribes = 0;
  page.on("request", (request: Request) => {
    if (request.method() === "POST" && request.url().endsWith("/voice/transcribe")) {
      transcribes += 1;
    }
  });
  await openDashboard(page);

  await mic(page, "Talk to Jarvis").click();
  await expect(cancel(page)).toBeVisible();
  await cancel(page).click();
  await expect(mic(page, "Talk to Jarvis")).toBeEnabled();

  await mic(page, "Talk to Jarvis").click();
  await expect(mic(page, "Send order")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(mic(page, "Talk to Jarvis")).toBeEnabled();

  await page.waitForTimeout(500);
  expect(transcribes).toBe(0);
});

test("with the voice muted nothing is spoken, the full answer shows, and the mute survives a reload", async ({ page }) => {
  const spoken = recordSpeech(page);
  await openDashboard(page);
  await muteToggle(page).click();
  await expect(page.getByRole("button", { name: "Unmute voice", exact: true })).toBeVisible();

  await openOrderBar(page);
  await page.getByRole("textbox", { name: "Order for Jarvis" }).fill("open my mail for today");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText(FULL_ANSWER)).toBeVisible({ timeout: READ_TIMEOUT });
  expect(spoken).toEqual([]);

  await page.reload();
  await expect(page.getByRole("button", { name: "Unmute voice", exact: true })).toBeVisible({ timeout: READ_TIMEOUT });
});

test("the daily summary is read, and Stop speaking cuts it and shows the whole text", async ({ page }) => {
  const spoken = recordSpeech(page);
  await openDashboard(page);

  await page.getByRole("button", { name: "Daily summary", exact: true }).click();
  await expect(stopSpeaking(page)).toBeVisible({ timeout: READ_TIMEOUT });
  await expect.poll(() => spoken.length, { timeout: READ_TIMEOUT }).toBeGreaterThan(0);
  await stopSpeaking(page).click();

  const after = spoken.length;
  await page.waitForTimeout(1500);
  expect(spoken.length).toBe(after);
  await expect(page.getByText(SUMMARY_START, { exact: false })).toBeVisible({ timeout: READ_TIMEOUT });
});

test("with the summary on the screen, the orb keeps its height and the caption scrolls above the footer", async ({ page }) => {
  await page.setViewportSize({ width: 1536, height: 674 });
  await openDashboard(page);
  await muteToggle(page).click();

  await page.getByRole("button", { name: "Daily summary", exact: true }).click();
  const caption = page.getByText(SUMMARY_START, { exact: false });
  await expect(caption).toBeVisible({ timeout: READ_TIMEOUT });

  const orb = orbSection(page).locator("[data-renderer]");
  const orbBox = await orb.boundingBox();
  expect(orbBox?.height ?? 0).toBeGreaterThanOrEqual(16 * 16);

  const scroller = caption.locator("xpath=ancestor::div[contains(@class,'overflow-y-auto')][1]");
  const scrollBox = await scroller.boundingBox();
  const footerBox = await page.locator("footer").boundingBox();
  expect((scrollBox?.y ?? 0) + (scrollBox?.height ?? 0)).toBeLessThanOrEqual(footerBox?.y ?? 0);
  const scrollable = await scroller.evaluate((element) => element.scrollHeight > element.clientHeight);
  expect(scrollable).toBe(true);
});

test("the voice runs with no Content Security Policy error in the console", async ({ page }) => {
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error" && /Content Security Policy/i.test(message.text())) {
      errors.push(message.text());
    }
  });
  page.on("pageerror", (error) => errors.push(error.message));
  await openDashboard(page);

  await mic(page, "Talk to Jarvis").click();
  await expect(mic(page, "Send order")).toBeVisible();
  await page.waitForTimeout(500);
  await mic(page, "Send order").click();
  await expect(mic(page, "Talk to Jarvis")).toBeEnabled({ timeout: READ_TIMEOUT });

  expect(errors).toEqual([]);
});

test("without WebGL, the 2D sphere follows a spoken order and raises no error", async ({ page }) => {
  // No WebGL: the orb falls back to the 2D sphere, whose state changes are checked for page errors.
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
      configurable: true,
      value: function getContext(this: HTMLCanvasElement, kind: string, options?: unknown) {
        if (kind.startsWith("webgl") || kind === "experimental-webgl") {
          return null;
        }
        return original.call(this, kind, options);
      },
    });
  });
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") {
      problems.push(message.text());
    }
  });
  // The fake engines answer at once: a slow transcription keeps the sphere turning ("thinking") as
  // in a real order, which is what raised the error (reviewer F-02).
  await page.route("**/voice/transcribe", async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 1700));
    await route.continue();
  });
  await openDashboard(page);
  await expect(orbSection(page).locator("[data-renderer]")).toHaveAttribute("data-renderer", "2d");

  await mic(page, "Talk to Jarvis").click();
  await expect(mic(page, "Send order")).toBeVisible();
  await page.waitForTimeout(800);
  await mic(page, "Send order").click();

  await expect(page.getByText(`“${SPOKEN_ORDER}”`)).toBeVisible({ timeout: READ_TIMEOUT });
  await expect(mic(page, "Talk to Jarvis")).toBeEnabled({ timeout: READ_TIMEOUT });
  expect(problems.filter((text) => /KeyframeEffect|duration/.test(text))).toEqual([]);
  expect(problems).toEqual([]);

  // At rest the sphere is upright and stays so: it does not turn back again and again.
  const sphere = page.getByRole("img", { name: "Jarvis is idle" });
  await expect(sphere).toBeVisible({ timeout: READ_TIMEOUT });
  await page.waitForTimeout(700);
  const turns = await sphere.evaluate(async (element) => {
    const seen: number[] = [];
    for (let sample = 0; sample < 20; sample += 1) {
      const matrix = new DOMMatrix(getComputedStyle(element).transform);
      seen.push(Math.abs(Math.round((Math.atan2(matrix.b, matrix.a) * 180) / Math.PI)));
      await new Promise((resolve) => setTimeout(resolve, 60));
    }
    return Math.max(...seen);
  });
  expect(turns).toBe(0);
});

test("ⓧ from the keyboard hands the focus to the microphone; a mouse click leaves no focus ring (reviewer F-01)", async ({
  page,
}) => {
  await openDashboard(page);

  await mic(page, "Talk to Jarvis").click();
  await expect(mic(page, "Send order")).toBeVisible();
  await mic(page, "Send order").focus();
  await page.keyboard.press("Tab");
  await expect(cancel(page)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(mic(page, "Talk to Jarvis")).toBeFocused();
  const ringFromKeyboard = await mic(page, "Talk to Jarvis").evaluate((element) => element.matches(":focus-visible"));
  expect(ringFromKeyboard).toBe(true);

  await mic(page, "Talk to Jarvis").click();
  await expect(mic(page, "Send order")).toBeVisible();
  await cancel(page).click();
  await expect(mic(page, "Talk to Jarvis")).toBeFocused();
  const ringFromMouse = await mic(page, "Talk to Jarvis").evaluate((element) => element.matches(":focus-visible"));
  expect(ringFromMouse).toBe(false);
});
