// End-to-end scenarios of the dashboard layout (plan phase 6, § 5, D-106), against the FakeBrain and
// the seeded data of tests/seed_e2e.py. At 1536×674 the News and Dates panels show whole items, the
// footer stays compact, nothing overflows sideways, and the accent follows the orb colour.
import { expect, test, type Locator, type Page } from "@playwright/test";
import { openOrderBar } from "./helpers";

const READ_TIMEOUT = 30_000;

test.use({ viewport: { width: 1536, height: 674 } });
test.describe.configure({ mode: "serial" });

function datesPanel(page: Page): Locator {
  return page.getByRole("region", { name: "Dates", exact: true });
}

function newsPanel(page: Page): Locator {
  return page.getByRole("region", { name: "News", exact: true });
}

function footer(page: Page): Locator {
  return page.locator("footer");
}

async function openDashboard(page: Page): Promise<void> {
  await page.goto("/");
  await expect(datesPanel(page)).toBeVisible();
  await expect(newsPanel(page)).toBeVisible();
}

/** How many of the items lie whole inside the visible box of their scrolling list. */
async function wholeItemsInList(items: Locator, list: Locator): Promise<number> {
  const frame = await list.boundingBox();
  if (frame === null) {
    throw new Error("the list is not rendered");
  }
  let count = 0;
  const total = await items.count();
  for (let index = 0; index < total; index += 1) {
    const box = await items.nth(index).boundingBox();
    if (box !== null && box.y >= frame.y && box.y + box.height <= frame.y + frame.height + 0.5) {
      count += 1;
    }
  }
  return count;
}

async function horizontalOverflow(page: Page): Promise<number> {
  return page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
}

test("Noticias shows a whole headline and Fechas a whole event, with the seeded data", async ({ page }) => {
  // Refresh reads the seeded data of both panels. The Daily summary is not used here: it reads the
  // TO-DOs and the mail again, which would change the state todos.spec.ts starts from (D-092).
  await openDashboard(page);
  await newsPanel(page).getByRole("button", { name: "Refresh news" }).click();
  await datesPanel(page).getByRole("button", { name: "Refresh dates" }).click();

  await expect(newsPanel(page).getByRole("link").first()).toBeVisible({ timeout: READ_TIMEOUT });
  await expect
    .poll(() => wholeItemsInList(newsPanel(page).locator("li"), newsPanel(page).locator(".jv-list")), {
      timeout: READ_TIMEOUT,
    })
    .toBeGreaterThanOrEqual(1);

  await expect(datesPanel(page).getByRole("link", { name: /^Meet:/ }).first()).toBeVisible({
    timeout: READ_TIMEOUT,
  });
  await expect
    .poll(() => wholeItemsInList(datesPanel(page).locator("li"), datesPanel(page).locator(".jv-list")), {
      timeout: READ_TIMEOUT,
    })
    .toBeGreaterThanOrEqual(1);
});

test("the footer is one compact card of at most 100 px", async ({ page }) => {
  await openDashboard(page);

  const box = await footer(page).boundingBox();
  expect(box).not.toBeNull();
  expect(box?.height ?? Number.POSITIVE_INFINITY).toBeLessThanOrEqual(100);
});

test("no horizontal overflow at 1536, 1024 and 400 px", async ({ page }) => {
  await openDashboard(page);
  for (const width of [1536, 1024, 400]) {
    await page.setViewportSize({ width, height: 674 });
    await expect.poll(() => horizontalOverflow(page)).toBeLessThanOrEqual(0);
  }
});

test("the accent follows the orb colour: Send changes with the Violet preset", async ({ page }) => {
  await openDashboard(page);
  await openOrderBar(page);
  const send = page.getByRole("button", { name: "Send", exact: true });
  const background = (): Promise<string> =>
    send.evaluate((element) => getComputedStyle(element).backgroundColor);
  const before = await background();

  await page.getByRole("button", { name: "Orb colors", exact: true }).click();
  await page.getByRole("button", { name: "Violet", exact: true }).click();

  await expect.poll(background).not.toBe(before);
});

// Narrow screens (D-108, D-109): the orb comes first, the footer stays at the bottom, nothing
// overflows sideways, and the two typefaces are loaded from the PC with no CSP error.
test.describe("narrow screens and fonts (390 px)", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("the orb comes before Actions, with no horizontal overflow", async ({ page }) => {
    await page.goto("/");
    const orb = page.getByRole("region", { name: "Jarvis", exact: true });
    const actions = page.getByRole("region", { name: "Actions", exact: true });
    await expect(actions).toBeVisible({ timeout: READ_TIMEOUT });

    const orbBox = await orb.boundingBox();
    const actionsBox = await actions.boundingBox();
    expect(orbBox !== null && actionsBox !== null && orbBox.y < actionsBox.y).toBe(true);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });

  test("the footer stays in view at the bottom without moving the page", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("region", { name: "Actions", exact: true })).toBeVisible({ timeout: READ_TIMEOUT });

    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));

    await expect(page.locator("footer")).toBeInViewport();
    await expect(page.getByRole("button", { name: "Type an order", exact: true })).toBeVisible();
  });

  test("both typefaces are loaded from the PC, and the CSP reports no error", async ({ page }) => {
    const cspErrors: string[] = [];
    page.on("console", (message) => {
      if (message.type() === "error" && /Content.Security.Policy/i.test(message.text())) {
        cspErrors.push(message.text());
      }
    });
    await page.goto("/");
    await expect(page.getByRole("region", { name: "Actions", exact: true })).toBeVisible({ timeout: READ_TIMEOUT });

    const loaded = await page.evaluate(async () => {
      await document.fonts.ready;
      return {
        plex: document.fonts.check('400 16px "IBM Plex Sans"'),
        saira: document.fonts.check('600 16px "Saira"'),
      };
    });

    expect(loaded).toEqual({ plex: true, saira: true });
    expect(cspErrors).toEqual([]);
  });
});
