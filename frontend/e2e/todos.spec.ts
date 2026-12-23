// End-to-end scenarios of the TO-DOs panel (plan § 9), against the FakeBrain and the fictitious
// data that tests/seed_e2e.py writes. The scenarios run in order: each one builds on the last.
import { expect, test, type Locator, type Page } from "@playwright/test";

const READ_TIMEOUT = 15_000;

test.describe.configure({ mode: "serial" });

function todosPanel(page: Page): Locator {
  return page.getByRole("region", { name: "TO-DOs" });
}

function list(page: Page, title: "Today" | "Tomorrow"): Locator {
  return todosPanel(page).getByRole("region", { name: title });
}

function check(page: Page, name: string): Locator {
  return todosPanel(page).getByRole("checkbox", { name });
}

async function openDashboard(page: Page): Promise<void> {
  await page.goto("/");
  await expect(todosPanel(page)).toBeVisible();
}

test("Refresh shows the TO-DOs of Today and Tomorrow and the time of the read", async ({ page }) => {
  await openDashboard(page);
  await expect(todosPanel(page).getByText("Not read yet")).toBeVisible();

  await todosPanel(page).getByRole("button", { name: "Refresh" }).click();

  await expect(check(page, "Pagar la luz")).toBeVisible({ timeout: READ_TIMEOUT });
  await expect(list(page, "Today").getByText("Overdue")).toBeVisible();
  await expect(list(page, "Tomorrow").getByRole("checkbox", { name: "Preparar el informe" })).toBeVisible();
  await expect(todosPanel(page).getByText(/^Updated \d{2}:\d{2}$/)).toBeVisible();
});

test("a checked TO-DO survives a reload, is counted, and leaves the panel once synced", async ({
  page,
}) => {
  await openDashboard(page);
  await check(page, "Pagar la luz").click();
  await expect(todosPanel(page).getByText("1 change to sync")).toBeVisible();

  await page.reload();
  await expect(check(page, "Pagar la luz")).toBeChecked({ timeout: READ_TIMEOUT });
  await expect(todosPanel(page).getByText("1 change to sync")).toBeVisible();

  await todosPanel(page).getByRole("button", { name: "Sync" }).click();

  await expect(todosPanel(page).getByText("0 changes to sync")).toBeVisible({ timeout: READ_TIMEOUT });
  await expect(check(page, "Pagar la luz")).toHaveCount(0);
  const actions = page.getByRole("region", { name: "Actions" });
  await expect(actions.getByRole("button", { name: /^Undo: / }).first()).toBeVisible({
    timeout: READ_TIMEOUT,
  });
});

test("unchecking before the sync cancels the change, from the keyboard", async ({ page }) => {
  await openDashboard(page);
  const started = check(page, "Llamar al proveedor");
  await expect(started).toBeVisible({ timeout: READ_TIMEOUT });

  await started.focus();
  await expect(started).toBeFocused();
  await page.keyboard.press("Space");
  await expect(todosPanel(page).getByText("1 change to sync")).toBeVisible();

  await page.keyboard.press("Space");

  await expect(started).not.toBeChecked();
  await expect(todosPanel(page).getByText("0 changes to sync")).toBeVisible();
});

test("a checked TO-DO can be unchecked after a reload, and the change is cancelled", async ({
  page,
}) => {
  await openDashboard(page);
  const started = check(page, "Llamar al proveedor");
  await expect(started).toBeVisible({ timeout: READ_TIMEOUT });
  await started.click();
  await expect(todosPanel(page).getByText("1 change to sync")).toBeVisible();

  await page.reload();
  await expect(started).toBeChecked({ timeout: READ_TIMEOUT });
  await started.click();

  await expect(started).not.toBeChecked();
  await expect(todosPanel(page).getByText("0 changes to sync")).toBeVisible();
});

test("an order from the bar is answered under the sphere", async ({ page }) => {
  await openDashboard(page);

  await page.getByLabel("Order for Jarvis").fill("hola");
  await page.getByRole("button", { name: "Send", exact: true }).click();

  await expect(page.getByText("Hola, te escucho.", { exact: true })).toBeVisible({
    timeout: READ_TIMEOUT,
  });
});

test("no WebSocket the page opens carries the session token in its URL (D-063)", async ({ page }) => {
  const socketUrls: string[] = [];
  page.on("websocket", (socket) => socketUrls.push(socket.url()));

  await openDashboard(page);
  await expect.poll(() => socketUrls.length, { timeout: READ_TIMEOUT }).toBeGreaterThan(0);

  const token = await page.locator('meta[name="jarvis-token"]').getAttribute("content");
  expect(token).toBeTruthy();
  for (const url of socketUrls) {
    expect(url).not.toContain(token ?? "");
    expect(url).toContain("ticket=");
  }
});
