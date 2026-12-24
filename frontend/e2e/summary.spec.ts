// End-to-end scenarios of the daily summary (plan phase 5, § 5), against the FakeBrain and the
// seeded wording of tests/seed_e2e.py (fictitious text, the five sections in their fixed order).
// The scenarios run after the mail ones: the Dates and News panels already hold their data, and the
// summary reads them again. Each scenario starts from a dashboard that is not running a summary.
import { expect, test, type Locator, type Page } from "@playwright/test";

const READ_TIMEOUT = 30_000;

// The voice would speak the answers of these scenarios: they start with the mute remembered (D-107).
test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => window.localStorage.setItem("jarvis.voice.muted", "1"));
});
// The first words of the seeded wording: the subtitle shows the text without its markers.
const SUBTITLE_START = "Today you have a standup at ten";
const SECTION_TITLES = ["Today", "Important email", "TO-DOs", "Mail cleanup", "News", "Informational email"];

test.describe.configure({ mode: "serial" });

function summaryButton(page: Page): Locator {
  return page.getByRole("button", { name: "Daily summary", exact: true });
}

function preparingButton(page: Page): Locator {
  return page.getByRole("button", { name: "Preparing…", exact: true });
}

function datesPanel(page: Page): Locator {
  return page.getByRole("region", { name: "Dates", exact: true });
}

function newsPanel(page: Page): Locator {
  return page.getByRole("region", { name: "News", exact: true });
}

function summaryDialog(page: Page): Locator {
  return page.getByRole("dialog", { name: "Summary", exact: true });
}

async function openDashboard(page: Page): Promise<void> {
  await page.goto("/");
  await expect(summaryButton(page)).toBeVisible();
}

test("Daily summary shows Preparing, then the text in the subtitle and the four panels with data", async ({ page }) => {
  let posts = 0;
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname === "/summary") {
      posts += 1;
    }
  });
  await openDashboard(page);

  await summaryButton(page).click();
  await expect(preparingButton(page)).toBeVisible({ timeout: READ_TIMEOUT });
  // A second click while it runs starts nothing: the button is disabled.
  await expect(preparingButton(page)).toBeDisabled();
  await preparingButton(page).click({ force: true });

  await expect(page.getByText(SUBTITLE_START)).toBeVisible({ timeout: READ_TIMEOUT });
  await expect(summaryButton(page)).toBeEnabled({ timeout: READ_TIMEOUT });
  expect(posts).toBe(1);

  // The panels are updated by their own events: Dates and News show what they read.
  await expect(datesPanel(page).getByText(/^Updated (just now|\d+ min ago)$/)).toBeVisible({ timeout: READ_TIMEOUT });
  await expect(newsPanel(page).getByText("example.com", { exact: true }).first()).toBeVisible({
    timeout: READ_TIMEOUT,
  });
});

test("View summary opens the five sections in order", async ({ page }) => {
  await openDashboard(page);

  await page.getByRole("button", { name: "View summary", exact: true }).click();

  const dialog = summaryDialog(page);
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("heading", { level: 3 })).toHaveText(SECTION_TITLES);
  await expect(dialog.getByText("Built from the template: the wording did not fit.")).toHaveCount(0);
  // The news headlines are links to their pages, and only web addresses become links (D-069).
  const headline = dialog.getByRole("region", { name: "News", exact: true }).getByRole("link").first();
  await expect(headline).toHaveAttribute("href", /^https:\/\//);
  await expect(headline).toHaveAttribute("rel", "noopener noreferrer");
});

test("Escape closes the summary and gives the focus back to View summary", async ({ page }) => {
  await openDashboard(page);
  const view = page.getByRole("button", { name: "View summary", exact: true });
  await view.click();
  await expect(summaryDialog(page)).toBeVisible();

  await page.keyboard.press("Escape");

  await expect(summaryDialog(page)).toHaveCount(0);
  await expect(view).toBeFocused();
});
