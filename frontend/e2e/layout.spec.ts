// End-to-end scenarios of the dashboard layout (plan phase 6, § 5, D-106), against the FakeBrain and
// the seeded data of tests/seed_e2e.py. At 1536×674 the News and Dates panels show whole items, the
// footer stays compact, nothing overflows sideways, and the accent follows the orb colour.
import { resolve } from "node:path";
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

// The panels share their column by their content (plan phase 6, D-116, § 5). The seeded data is read
// first, so the lists have their cards; the Actions list may hold a few cards from the scenarios before.
const ARTIFACTS = resolve(process.cwd(), "..", "tools", "qa-analysis", "artifacts");
const PANELS = ["Actions", "News", "TO-DOs", "Dates"] as const;

function panelRegion(page: Page, name: (typeof PANELS)[number]): Locator {
  return page.getByRole("region", { name, exact: true });
}

async function readSeededPanels(page: Page): Promise<void> {
  await openDashboard(page);
  await newsPanel(page).getByRole("button", { name: "Refresh news" }).click();
  await datesPanel(page).getByRole("button", { name: "Refresh dates" }).click();
  await panelRegion(page, "TO-DOs").getByRole("button", { name: "Refresh", exact: true }).click();
  await expect(newsPanel(page).getByRole("link").first()).toBeVisible({ timeout: READ_TIMEOUT });
  await expect(datesPanel(page).getByRole("link", { name: /^Meet:/ }).first()).toBeVisible({ timeout: READ_TIMEOUT });
  // The TO-DOs cards arrive last: until they are in, their column has not reached its final split.
  await expect(panelRegion(page, "TO-DOs").locator("li").first()).toBeVisible({ timeout: READ_TIMEOUT });
  // The layout is settled when two samples in a row give the same heights.
  let previous = "";
  await expect
    .poll(
      async () => {
        const now = JSON.stringify((await panelGeometry(page)).panels);
        const settled = now === previous;
        previous = now;
        return settled;
      },
      { timeout: READ_TIMEOUT },
    )
    .toBe(true);
}

/** The heights of the four panels, their columns' bottoms and the page's scroll, for one moment. */
async function panelGeometry(page: Page): Promise<{
  page: { scrollOverflow: number };
  panels: Record<string, { top: number; bottom: number; columnBottom: number; listOverflow: number }>;
}> {
  return page.evaluate((names) => {
    const panels: Record<string, { top: number; bottom: number; columnBottom: number; listOverflow: number }> = {};
    for (const name of names) {
      const section = document.querySelector(`section[aria-labelledby] h2[title="${name}"]`)?.closest("section");
      if (!section) {
        throw new Error(`the ${name} panel is not on the page`);
      }
      const list = section.querySelector(".jv-list");
      const box = section.getBoundingClientRect();
      panels[name] = {
        top: box.top,
        bottom: box.bottom,
        columnBottom: section.parentElement?.getBoundingClientRect().bottom ?? box.bottom,
        listOverflow: list === null ? 0 : list.scrollHeight - list.clientHeight,
      };
    }
    return {
      page: { scrollOverflow: document.documentElement.scrollHeight - document.documentElement.clientHeight },
      panels,
    };
  }, [...PANELS]);
}

/** Scrolls each list to its end and tells whether its last card lies inside the visible box. */
async function lastCardsReachable(page: Page): Promise<Record<string, boolean | null>> {
  return page.evaluate((names) => {
    const result: Record<string, boolean | null> = {};
    for (const name of names) {
      const section = document.querySelector(`section[aria-labelledby] h2[title="${name}"]`)?.closest("section");
      const list = section?.querySelector<HTMLElement>(".jv-list") ?? null;
      const cards = list === null ? [] : Array.from(list.querySelectorAll("li"));
      const last = cards[cards.length - 1];
      if (list === null || last === undefined) {
        result[name] = null;
        continue;
      }
      list.scrollTop = list.scrollHeight;
      const frame = list.getBoundingClientRect();
      const card = last.getBoundingClientRect();
      result[name] = card.bottom <= frame.bottom + 0.5 && card.top >= frame.top - 0.5;
    }
    return result;
  }, [...PANELS]);
}

test.describe("the panels fill their columns by their content (D-116)", () => {
  test.use({ viewport: { width: 1536, height: 864 } });

  test("at 1536×864 the seeded panels fit: no list scrolls, and each column is full", async ({ page }) => {
    await readSeededPanels(page);

    const geometry = await panelGeometry(page);
    expect(geometry.page.scrollOverflow).toBeLessThanOrEqual(0);
    for (const name of ["News", "Dates", "TO-DOs"]) {
      expect(geometry.panels[name]?.listOverflow ?? 0, `${name} list`).toBeLessThanOrEqual(0);
    }
    for (const name of PANELS) {
      const panel = geometry.panels[name];
      expect(panel !== undefined && panel.bottom <= panel.columnBottom + 0.5, `${name} inside its column`).toBe(true);
    }
    await page.screenshot({ path: resolve(ARTIFACTS, "p6-panels-1536x864.png") });
  });
});

test.describe("the panels at the other heights (D-116)", () => {
  test("at 1536×674, 1366×600 and 1920×1080, with the bar closed and open: no page scroll, panels inside their columns, last cards reachable", async ({
    page,
  }) => {
    await readSeededPanels(page);
    const sizes = [
      { width: 1536, height: 674 },
      { width: 1366, height: 600 },
      { width: 1920, height: 1080 },
    ];

    for (const size of sizes) {
      await page.setViewportSize(size);
      for (const open of [false, true]) {
        if (open) {
          await openOrderBar(page);
        } else if (await page.getByLabel("Order for Jarvis").isVisible()) {
          await page.getByRole("button", { name: "Hide", exact: true }).click();
        }
        await expect(page.getByRole("button", { name: open ? "Hide" : "Type an order", exact: true })).toBeVisible();
        const label = `${size.width}×${size.height} bar ${open ? "open" : "closed"}`;

        const geometry = await panelGeometry(page);
        expect(geometry.page.scrollOverflow, `${label}: page scroll`).toBeLessThanOrEqual(0);
        for (const name of PANELS) {
          const panel = geometry.panels[name];
          expect(panel !== undefined && panel.bottom <= panel.columnBottom + 0.5, `${label}: ${name} in its column`).toBe(
            true,
          );
        }
        if (size.width === 1536 && size.height === 674 && !open) {
          // Before the lists scroll to their ends: the capture shows the layout as it is at rest.
          await page.screenshot({ path: resolve(ARTIFACTS, "p6-panels-1536x674.png") });
        }
        const reachable = await lastCardsReachable(page);
        for (const [name, ok] of Object.entries(reachable)) {
          expect(ok, `${label}: last card of ${name}`).not.toBe(false);
        }
      }
    }
  });

  test("opening and closing the bar gives back the same panel sizes", async ({ page }) => {
    await page.setViewportSize({ width: 1536, height: 674 });
    await readSeededPanels(page);
    const before = await panelGeometry(page);

    await openOrderBar(page);
    await page.getByRole("button", { name: "Hide", exact: true }).click();
    await expect(page.getByRole("button", { name: "Type an order", exact: true })).toBeVisible();

    const after = await panelGeometry(page);
    for (const name of PANELS) {
      expect(Math.abs((after.panels[name]?.bottom ?? 0) - (before.panels[name]?.bottom ?? 0)), name).toBeLessThanOrEqual(1);
      expect(Math.abs((after.panels[name]?.top ?? 0) - (before.panels[name]?.top ?? 0)), name).toBeLessThanOrEqual(1);
    }
  });

  test("without WebGL (the 2D sphere) the panels keep the same fit at 1536×674", async ({ page }) => {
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
    await page.setViewportSize({ width: 1536, height: 674 });
    await readSeededPanels(page);
    await expect(page.locator("[data-renderer]")).toHaveAttribute("data-renderer", "2d");

    const geometry = await panelGeometry(page);
    expect(geometry.page.scrollOverflow).toBeLessThanOrEqual(0);
    for (const name of PANELS) {
      const panel = geometry.panels[name];
      expect(panel !== undefined && panel.bottom <= panel.columnBottom + 0.5, `${name} inside its column`).toBe(true);
    }
  });
});
