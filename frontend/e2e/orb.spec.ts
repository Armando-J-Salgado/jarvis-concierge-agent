// End-to-end scenarios of the orb (plan phase 6, § 5), against the FakeBrain. The orb is the
// section "Jarvis" of the dashboard: its renderer (3D or the 2D fallback) is in data-renderer, its
// state in data-state. The colour selector changes the CSS variables at once and survives a reload.
import { expect, test, type Locator, type Page } from "@playwright/test";
import { openOrderBar } from "./helpers";

const READ_TIMEOUT = 30_000;

// The voice would speak the answers of these scenarios: they start with the mute remembered (D-107).
test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => window.localStorage.setItem("jarvis.voice.muted", "1"));
});

function orb(page: Page): Locator {
  return page.getByRole("region", { name: "Jarvis", exact: true }).locator("[data-renderer]");
}

function colorsButton(page: Page): Locator {
  return page.getByRole("button", { name: "Orb colors", exact: true });
}

function colorsDialog(page: Page): Locator {
  return page.getByRole("dialog", { name: "Orb colors", exact: true });
}

async function openDashboard(page: Page): Promise<void> {
  await page.goto("/");
  await expect(orb(page)).toBeVisible({ timeout: READ_TIMEOUT });
}

async function pageVar(page: Page, name: string): Promise<string> {
  return page.evaluate((variable) => document.documentElement.style.getPropertyValue(variable).trim(), name);
}

test("the orb shows on the dashboard, in 3D or in the 2D fallback, and starts idle", async ({ page }) => {
  await openDashboard(page);

  await expect(orb(page)).toHaveAttribute("data-state", "idle");
  await expect(orb(page)).toHaveAttribute("data-renderer", /^(3d|2d)$/);
  await expect(page.getByText("Jarvis is idle", { exact: true })).toHaveCount(1);
});

test("an order from the bar moves the orb to thinking and back to idle", async ({ page }) => {
  // The FakeBrain answers at once, so "thinking" and "idle" can reach the page in the same frame and
  // "thinking" is never drawn. Everything after it is held for a moment, as with a real answer.
  await page.routeWebSocket(/\/ws/, (socket) => {
    const server = socket.connectToServer();
    let hold = Promise.resolve();
    server.onMessage((message) => {
      hold = hold.then(() => socket.send(message));
      if (String(message).includes('"thinking"')) {
        hold = hold.then(() => new Promise<void>((resolve) => setTimeout(resolve, 300)));
      }
    });
  });
  await openDashboard(page);
  await page.evaluate(() => {
    const element = document.querySelector('section[aria-label="Jarvis"] [data-renderer]');
    const seen: string[] = [];
    (window as unknown as { __orbStates: string[] }).__orbStates = seen;
    if (element !== null) {
      seen.push(element.getAttribute("data-state") ?? "");
      new MutationObserver(() => {
        seen.push(element.getAttribute("data-state") ?? "");
      }).observe(element, { attributes: true, attributeFilter: ["data-state"] });
    }
  });

  await openOrderBar(page);
  await page.getByLabel("Order for Jarvis").fill("hola");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText("Hola, te escucho.", { exact: true })).toBeVisible({ timeout: READ_TIMEOUT });

  await expect(orb(page)).toHaveAttribute("data-state", "idle", { timeout: READ_TIMEOUT });
  const seen = await page.evaluate(() => (window as unknown as { __orbStates: string[] }).__orbStates);
  expect(seen).toContain("thinking");
  expect(seen[seen.length - 1]).toBe("idle");
});

test("a colour change shows at once and survives a reload", async ({ page }) => {
  await openDashboard(page);
  await colorsButton(page).click();
  await expect(colorsDialog(page)).toBeVisible();

  await colorsDialog(page).getByLabel("Primary color").fill("#ff0000");
  await expect.poll(() => pageVar(page, "--jv-primary")).toBe("#ff0000");

  await page.reload();
  await expect(orb(page)).toBeVisible({ timeout: READ_TIMEOUT });
  await expect.poll(() => pageVar(page, "--jv-primary")).toBe("#ff0000");
  await colorsButton(page).click();
  await expect(colorsDialog(page).getByLabel("Primary color")).toHaveValue("#ff0000");
});

test("a preset applies its two colours and is pressed", async ({ page }) => {
  await openDashboard(page);
  await colorsButton(page).click();

  await colorsDialog(page).getByRole("button", { name: "Cyan", exact: true }).click();

  await expect.poll(() => pageVar(page, "--jv-primary")).toBe("#38f4ff");
  await expect.poll(() => pageVar(page, "--jv-secondary")).toBe("#2f8cff");
  await expect(colorsDialog(page).getByRole("button", { name: "Cyan", exact: true })).toHaveAttribute("aria-pressed", "true");
});

test("Escape closes the colour selector and gives the focus back to its button", async ({ page }) => {
  await openDashboard(page);
  await colorsButton(page).click();
  await expect(colorsDialog(page)).toBeVisible();

  await page.keyboard.press("Escape");

  await expect(colorsDialog(page)).toHaveCount(0);
  await expect(colorsButton(page)).toBeFocused();
});

test("the colour panel does not cover the centre of the orb at 1536x674", async ({ page }) => {
  await page.setViewportSize({ width: 1536, height: 674 });
  await openDashboard(page);
  await colorsButton(page).click();
  const panel = await colorsDialog(page).boundingBox();
  const orbBox = await orb(page).boundingBox();
  expect(panel).not.toBeNull();
  expect(orbBox).not.toBeNull();
  if (panel === null || orbBox === null) {
    return;
  }
  // The core sits in the middle of the orb box: the central 20 % square must stay clear of the panel.
  const centre = {
    x: orbBox.x + orbBox.width * 0.4,
    y: orbBox.y + orbBox.height * 0.4,
    width: orbBox.width * 0.2,
    height: orbBox.height * 0.2,
  };
  const overlapX = Math.min(panel.x + panel.width, centre.x + centre.width) - Math.max(panel.x, centre.x);
  const overlapY = Math.min(panel.y + panel.height, centre.y + centre.height) - Math.max(panel.y, centre.y);
  expect(overlapX <= 0 || overlapY <= 0).toBe(true);
  // And it is narrow: 11rem at most.
  expect(panel.width).toBeLessThanOrEqual(180);
});

test("the orb keeps at least 16rem of height and nothing overflows at 1536x674 and 400 px", async ({ page }) => {
  await page.setViewportSize({ width: 1536, height: 674 });
  await openDashboard(page);
  const box = await orb(page).boundingBox();
  expect(box?.height ?? 0).toBeGreaterThanOrEqual(256);

  await page.setViewportSize({ width: 400, height: 800 });
  await expect(orb(page)).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});
