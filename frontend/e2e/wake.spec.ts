// End-to-end scenarios of "Hey Jarvis" on the dashboard (plan 6B, § 6): the phrase and the order,
// the answer and the follow-up, and the switch off. The backend runs with JARVIS_VOICE=fake (the fake
// wake detector and the FakeSTT, FakeTTS). The browser's microphone is the WAV of wakeWav.ts, looped:
// its phrase is the loud burst, and the order is the voice after it. The order's text is the
// FakeSTT's transcript; the answer is the cassette of tests/seed_e2e.py, as in voice.spec.ts.
import { expect, test, type Page, type Request } from "@playwright/test";
import { writeWakeWav } from "./wakeWav";

const READ_TIMEOUT = 30_000;
const SPOKEN_ORDER = "open my mail for today";
const SENTENCES = [
  "Your inbox has two messages from the bank.",
  "One invite is waiting.",
  "Ask me for anything else.",
];
/** The pieces the voice asks for (D-120), as in voice.spec.ts. */
const PIECES = [SENTENCES[0], `${SENTENCES[1]} ${SENTENCES[2]}`];
const PHRASE_TEXTS = [
  "Let me check your calendar.",
  "Let me look at your mail.",
  "Let me look at your to-dos.",
  "Let me look at the news.",
  "One moment.",
  "Let me prepare your summary.",
];
const WAKE_ON = "jarvis.voice.wake";

test.beforeAll(() => {
  writeWakeWav();
});

function switchButton(page: Page) {
  return page.getByRole("button", { name: "Hey Jarvis", exact: true });
}

function recordSpeech(page: Page): string[] {
  const spoken: string[] = [];
  page.on("request", (request: Request) => {
    if (request.method() === "POST" && request.url().endsWith("/voice/speak")) {
      const body = request.postDataJSON() as { text: string };
      if (!PHRASE_TEXTS.includes(body.text)) {
        spoken.push(body.text);
      }
    }
  });
  return spoken;
}

async function openWithSwitch(page: Page, on: boolean): Promise<void> {
  await page.addInitScript(
    ([key, value]: [string, string | null]) => {
      if (value === null) {
        window.localStorage.removeItem(key);
      } else {
        window.localStorage.setItem(key, value);
      }
    },
    [WAKE_ON, on ? "1" : null] as [string, string | null],
  );
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Talk to Jarvis", exact: true })).toBeEnabled({ timeout: READ_TIMEOUT });
}

test("“Hey Jarvis” and the order: the order is sent and answered, and the follow-up opens", async ({ page }) => {
  const spoken = recordSpeech(page);
  const posted = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/command"), {
    timeout: READ_TIMEOUT,
  });
  await openWithSwitch(page, true);

  await expect(switchButton(page)).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText("Listening for “Hey Jarvis”")).toBeVisible({ timeout: READ_TIMEOUT });

  const request = await posted;
  expect((request.postDataJSON() as { text: string }).text).toBe(SPOKEN_ORDER);
  await expect(page.getByText(`“${SPOKEN_ORDER}”`)).toBeVisible({ timeout: READ_TIMEOUT });
  await expect.poll(() => spoken.length, { timeout: READ_TIMEOUT }).toBe(PIECES.length);
  expect(spoken).toEqual(PIECES);
  // The voice finished: the server listens again without the phrase (plan 6B, § 1).
  await expect(page.getByText("Listening for your next order")).toBeVisible({ timeout: READ_TIMEOUT });
});

test("with the switch off nothing listens: the microphone is not asked for", async ({ page }) => {
  await page.addInitScript(() => {
    const devices = navigator.mediaDevices;
    const original = devices.getUserMedia.bind(devices);
    (window as unknown as { __microphoneAsks: number }).__microphoneAsks = 0;
    devices.getUserMedia = (constraints: MediaStreamConstraints) => {
      (window as unknown as { __microphoneAsks: number }).__microphoneAsks += 1;
      return original(constraints);
    };
  });
  await openWithSwitch(page, false);

  await expect(switchButton(page)).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByText("Listening for “Hey Jarvis”")).toHaveCount(0);
  const asksOff = await page.evaluate(() => (window as unknown as { __microphoneAsks: number }).__microphoneAsks);
  expect(asksOff).toBe(0);

  await switchButton(page).click();
  await expect(switchButton(page)).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText("Listening for “Hey Jarvis”")).toBeVisible({ timeout: READ_TIMEOUT });
  await switchButton(page).click();
  await expect(switchButton(page)).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByText("Listening for “Hey Jarvis”")).toHaveCount(0);
});

test("with Mute the phrase still takes the order, and the answer is only text", async ({ page }) => {
  await page.addInitScript(() => {
    window.localStorage.setItem("jarvis.voice.muted", "1");
  });
  const spoken = recordSpeech(page);
  const posted = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/command"), {
    timeout: READ_TIMEOUT,
  });
  await openWithSwitch(page, true);

  const request = await posted;
  expect((request.postDataJSON() as { text: string }).text).toBe(SPOKEN_ORDER);
  await expect(page.getByText(SENTENCES.join(" "))).toBeVisible({ timeout: READ_TIMEOUT });
  expect(spoken).toEqual([]);
  await expect(page.getByText("Listening for your next order")).toBeVisible({ timeout: READ_TIMEOUT });
});
