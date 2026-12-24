// Helpers shared by the e2e specs (plan fase 6, D-112). The order bar is hidden until it is asked
// for, so a spec that writes an order opens it first.
import { expect, type Page } from "@playwright/test";

/** Opens the order bar with its button ("Type an order") unless it is already open. */
export async function openOrderBar(page: Page): Promise<void> {
  const field = page.getByLabel("Order for Jarvis");
  if (!(await field.isVisible())) {
    await page.getByRole("button", { name: "Type an order", exact: true }).click();
  }
  await expect(field).toBeVisible();
}

/** Opens the bar, types the order and sends it. */
export async function sendOrder(page: Page, order: string): Promise<void> {
  await openOrderBar(page);
  await page.getByLabel("Order for Jarvis").fill(order);
  await page.getByRole("button", { name: "Send", exact: true }).click();
}
