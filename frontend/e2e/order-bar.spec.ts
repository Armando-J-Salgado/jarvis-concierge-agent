// End-to-end scenarios of the order bar (plan fase 6, D-112), against the FakeBrain. The bar starts
// hidden at every load; the "Type an order" button and the `/` key show it, Escape or "Hide" hide
// it, and the draft stays while it is hidden.
import { expect, test, type Locator, type Page } from "@playwright/test";

const READ_TIMEOUT = 15_000;

test.use({ viewport: { width: 1536, height: 674 } });
test.describe.configure({ mode: "serial" });

function field(page: Page): Locator {
  return page.getByLabel("Order for Jarvis");
}

function toggle(page: Page): Locator {
  return page.getByRole("button", { name: /^(Type an order|Hide)$/ });
}

async function openDashboard(page: Page): Promise<void> {
  await page.goto("/");
  await expect(page.getByRole("region", { name: "TO-DOs" })).toBeVisible({ timeout: READ_TIMEOUT });
  // The page starts with the focus on the body, so `/` reaches the window.
  await expect(field(page)).toBeHidden();
}

test("the bar starts hidden, and the button says so with aria-expanded false", async ({ page }) => {
  await openDashboard(page);

  await expect(toggle(page)).toHaveText("Type an order");
  await expect(toggle(page)).toHaveAttribute("aria-expanded", "false");
  await expect(toggle(page)).toHaveAttribute("aria-controls", "command-bar");
});

test("the button opens the bar with the focus in the field, and then says Hide", async ({ page }) => {
  await openDashboard(page);

  await toggle(page).click();

  await expect(field(page)).toBeVisible();
  await expect(field(page)).toBeFocused();
  await expect(toggle(page)).toHaveText("Hide");
  await expect(toggle(page)).toHaveAttribute("aria-expanded", "true");
});

test("/ opens the bar and focuses the field without typing the slash", async ({ page }) => {
  await openDashboard(page);

  await page.keyboard.press("/");

  await expect(field(page)).toBeFocused();
  await expect(field(page)).toHaveValue("");
});

test("Escape hides the bar, gives the focus back to its button, and keeps the draft", async ({ page }) => {
  await openDashboard(page);
  await page.keyboard.press("/");
  await field(page).fill("borrador");

  await page.keyboard.press("Escape");

  await expect(field(page)).toBeHidden();
  await expect(toggle(page)).toBeFocused();
  await toggle(page).click();
  await expect(field(page)).toHaveValue("borrador");
});

test("an order keeps the bar open with the focus in the field", async ({ page }) => {
  await openDashboard(page);
  await page.keyboard.press("/");

  await field(page).fill("hola");
  await page.keyboard.press("Enter");

  await expect(page.getByText("Hola, te escucho.", { exact: true })).toBeVisible({ timeout: READ_TIMEOUT });
  await expect(field(page)).toBeVisible();
  await expect(field(page)).toBeFocused();
});
