// End-to-end scenarios of the Dates and News panels (plan § 7, phase 3), against the FakeBrain and
// the fictitious data that tests/seed_e2e.py writes (events of tomorrow, two topics). The scenarios
// run in order: the order of the bar creates the event that the undo then removes.
import { expect, test, type Locator, type Page } from "@playwright/test";
import { openOrderBar } from "./helpers";

const READ_TIMEOUT = 15_000;
const ORDER = "schedule a meeting tomorrow at 10 with Meet";
const MEETING = "Reunion con Meet";

test.describe.configure({ mode: "serial" });

function datesPanel(page: Page): Locator {
  return page.getByRole("region", { name: "Dates", exact: true });
}

function newsPanel(page: Page): Locator {
  return page.getByRole("region", { name: "News", exact: true });
}

function tomorrow(page: Page): Locator {
  return datesPanel(page).getByRole("region", { name: "Tomorrow", exact: true });
}

async function openDashboard(page: Page): Promise<void> {
  await page.goto("/");
  await expect(datesPanel(page)).toBeVisible();
  await expect(newsPanel(page)).toBeVisible();
}

test("Refresh shows the seeded events of the next seven days, with their Meet link", async ({ page }) => {
  await openDashboard(page);
  await expect(datesPanel(page).getByText("Not read yet")).toBeVisible();

  await datesPanel(page).getByRole("button", { name: "Refresh dates" }).click();

  await expect(tomorrow(page).getByText("Revision de presupuesto")).toBeVisible({ timeout: READ_TIMEOUT });
  await expect(tomorrow(page).getByRole("link", { name: "Meet: Revision de presupuesto" })).toHaveAttribute(
    "href",
    "https://meet.google.com/aaa-bbbb-ccc",
  );
  await expect(tomorrow(page).getByText("Bloque de prueba")).toBeVisible();
  await expect(tomorrow(page).getByText("Jarvis Test")).toBeVisible();
  await expect(datesPanel(page).getByText(/^Updated (just now|\d+ min ago)$/)).toBeVisible();
});

test("Refresh shows the headlines of each topic, as links that open in a new tab", async ({ page }) => {
  await openDashboard(page);
  await expect(newsPanel(page).getByText("News not read yet. Press Refresh.")).toBeVisible();

  await newsPanel(page).getByRole("button", { name: "Refresh news" }).click();

  const tennis = newsPanel(page).getByRole("region", { name: "Tennis", exact: true });
  const headline = tennis.getByRole("link", { name: "Placeholder headline one" });
  await expect(headline).toBeVisible({ timeout: READ_TIMEOUT });
  await expect(headline).toHaveAttribute("target", "_blank");
  await expect(headline).toHaveAttribute("rel", "noopener noreferrer");
  await expect(tennis.getByText("example.com", { exact: true }).first()).toBeVisible();

  const technology = newsPanel(page).getByRole("region", { name: "Technology", exact: true });
  await expect(technology.getByRole("link", { name: "Placeholder tech headline" })).toBeVisible();
});

test("an order from the bar puts its event in Dates at once, without a reload", async ({ page }) => {
  await openDashboard(page);
  await datesPanel(page).getByRole("button", { name: "Refresh dates" }).click();
  await expect(tomorrow(page).getByText("Revision de presupuesto")).toBeVisible({ timeout: READ_TIMEOUT });
  // A marker that a reload would clear: the event must arrive over the WebSocket.
  await page.evaluate(() => {
    (window as unknown as { jarvisNoReload: boolean }).jarvisNoReload = true;
  });

  await openOrderBar(page);
  await page.getByLabel("Order for Jarvis").fill(ORDER);
  await page.getByRole("button", { name: "Send", exact: true }).click();

  await expect(tomorrow(page).getByText(MEETING)).toBeVisible({ timeout: READ_TIMEOUT });
  await expect(tomorrow(page).getByRole("link", { name: `Meet: ${MEETING}` })).toHaveAttribute(
    "href",
    "https://meet.google.com/ddd-eeee-fff",
  );
  const kept = await page.evaluate(
    () => (window as unknown as { jarvisNoReload?: boolean }).jarvisNoReload === true,
  );
  expect(kept).toBe(true);
});

test("the undo of that event in Actions removes it from Dates", async ({ page }) => {
  // No Refresh here: the calendar fake does not know the event, so a read would drop it. The cache
  // of the previous scenario (the write added it) is what the panel shows when it opens.
  await openDashboard(page);
  await expect(tomorrow(page).getByText(MEETING)).toBeVisible({ timeout: READ_TIMEOUT });
  await expect(tomorrow(page).getByText("Revision de presupuesto")).toBeVisible();

  const actions = page.getByRole("region", { name: "Actions" });
  await actions.getByRole("button", { name: "Undo: Created a calendar event" }).click();

  await expect(tomorrow(page).getByText(MEETING)).toHaveCount(0, { timeout: READ_TIMEOUT });
  await expect(tomorrow(page).getByText("Revision de presupuesto")).toBeVisible();
});
