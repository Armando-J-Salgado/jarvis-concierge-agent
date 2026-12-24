// End-to-end scenarios of the TO-DOs panel (plan § 9, D-110), against the FakeBrain and the
// fictitious data that tests/seed_e2e.py writes. The scenarios run in order: each one builds on the
// last. A TO-DO has no checkbox: Start or Pause, and Finish or Reopen, are buttons, and a drag to
// the right finishes it, a drag to the left starts it.
import { expect, test, type Locator, type Page } from "@playwright/test";
import { openOrderBar } from "./helpers";

const READ_TIMEOUT = 15_000;
// A drag longer than the threshold (120 px at most) applies the action; a short one does nothing.
const LONG_DRAG = 200;
const SHORT_DRAG = 40;

test.describe.configure({ mode: "serial" });

function todosPanel(page: Page): Locator {
  return page.getByRole("region", { name: "TO-DOs" });
}

function list(page: Page, title: "Today" | "Tomorrow"): Locator {
  return todosPanel(page).getByRole("region", { name: title });
}

function card(page: Page, name: string): Locator {
  return todosPanel(page).getByRole("listitem").filter({ hasText: name });
}

function button(page: Page, action: "Start" | "Pause" | "Finish" | "Reopen", name: string): Locator {
  return todosPanel(page).getByRole("button", { name: `${action} ${name}`, exact: true });
}

async function openDashboard(page: Page): Promise<void> {
  await page.goto("/");
  await expect(todosPanel(page)).toBeVisible();
}

/** A mouse drag that starts on the card's padding, not on a button. Returns once the mouse is up. */
async function drag(page: Page, target: Locator, distance: number): Promise<void> {
  // The lists scroll: the card must be in view, or the press lands outside the panel.
  await target.scrollIntoViewIfNeeded();
  const box = await target.boundingBox();
  if (box === null) {
    throw new Error("the TO-DO card has no box to drag");
  }
  const y = box.y + box.height / 2;
  const x = box.x + 6;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + distance, y, { steps: 12 });
  await page.mouse.up();
}

test("Refresh shows the TO-DOs of Today and Tomorrow and the time of the read", async ({ page }) => {
  await openDashboard(page);
  await expect(todosPanel(page).getByText("Not read yet")).toBeVisible();

  await todosPanel(page).getByRole("button", { name: "Refresh" }).click();

  await expect(button(page, "Finish", "Pagar la luz")).toBeVisible({ timeout: READ_TIMEOUT });
  await expect(list(page, "Today").getByText("Overdue")).toBeVisible();
  await expect(button(page, "Start", "Preparar el informe")).toBeVisible();
  await expect(todosPanel(page).getByText(/^Updated (just now|\d+ min ago)$/)).toBeVisible();
  await expect(todosPanel(page).getByRole("checkbox")).toHaveCount(0);
});

test("a finished TO-DO survives a reload, is counted, and leaves the panel once synced", async ({
  page,
}) => {
  await openDashboard(page);
  await button(page, "Finish", "Pagar la luz").click();
  await expect(todosPanel(page).getByText("1 change to sync")).toBeVisible();
  await expect(button(page, "Reopen", "Pagar la luz")).toBeVisible();

  await page.reload();
  await expect(button(page, "Reopen", "Pagar la luz")).toBeVisible({ timeout: READ_TIMEOUT });
  await expect(todosPanel(page).getByText("1 change to sync")).toBeVisible();

  await todosPanel(page).getByRole("button", { name: "Sync" }).click();

  await expect(todosPanel(page).getByText("0 changes to sync")).toBeVisible({ timeout: READ_TIMEOUT });
  await expect(card(page, "Pagar la luz")).toHaveCount(0);
  const actions = page.getByRole("region", { name: "Actions" });
  await expect(actions.getByRole("button", { name: /^Undo: / }).first()).toBeVisible({
    timeout: READ_TIMEOUT,
  });
});

test("reopening from the keyboard cancels the change and keeps the focus on the button", async ({ page }) => {
  await openDashboard(page);
  const finish = button(page, "Finish", "Llamar al proveedor");
  await expect(finish).toBeVisible({ timeout: READ_TIMEOUT });

  await finish.focus();
  await expect(finish).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(todosPanel(page).getByText("1 change to sync")).toBeVisible();
  const reopen = button(page, "Reopen", "Llamar al proveedor");
  await expect(reopen).toBeFocused();

  await page.keyboard.press("Enter");

  await expect(todosPanel(page).getByText("0 changes to sync")).toBeVisible();
  await expect(button(page, "Pause", "Llamar al proveedor")).toBeVisible();
});

test("a finished TO-DO can be reopened after a reload, and the change is cancelled", async ({
  page,
}) => {
  await openDashboard(page);
  await button(page, "Finish", "Llamar al proveedor").click();
  await expect(todosPanel(page).getByText("1 change to sync")).toBeVisible();

  await page.reload();
  await button(page, "Reopen", "Llamar al proveedor").click({ timeout: READ_TIMEOUT });

  await expect(todosPanel(page).getByText("0 changes to sync")).toBeVisible();
  await expect(button(page, "Finish", "Llamar al proveedor")).toBeVisible();
});

test("a drag to the right finishes a TO-DO with the mouse", async ({ page }) => {
  await openDashboard(page);
  const tomorrow = card(page, "Preparar el informe");
  await expect(tomorrow).toBeVisible({ timeout: READ_TIMEOUT });

  await drag(page, tomorrow, LONG_DRAG);

  await expect(todosPanel(page).getByText("1 change to sync")).toBeVisible();
  await expect(button(page, "Reopen", "Preparar el informe")).toBeVisible();
});

test("a drag to the left starts a pending TO-DO with the mouse", async ({ page }) => {
  await openDashboard(page);
  await button(page, "Reopen", "Preparar el informe").click();
  await expect(todosPanel(page).getByText("0 changes to sync")).toBeVisible();
  const tomorrow = card(page, "Preparar el informe");

  await drag(page, tomorrow, -LONG_DRAG);

  await expect(todosPanel(page).getByText("1 change to sync")).toBeVisible();
  await expect(button(page, "Pause", "Preparar el informe")).toBeVisible();
});

test("a short drag changes nothing, and the card goes back to its place", async ({ page }) => {
  await openDashboard(page);
  const started = card(page, "Llamar al proveedor");
  await expect(button(page, "Pause", "Llamar al proveedor")).toBeVisible({ timeout: READ_TIMEOUT });
  // The name moves with the card: its x is where the card rests.
  const name = started.getByText("Llamar al proveedor", { exact: true });
  const before = await name.boundingBox();

  await drag(page, started, SHORT_DRAG);

  await expect(todosPanel(page).getByText("1 change to sync")).toBeVisible();
  await expect(button(page, "Pause", "Llamar al proveedor")).toBeVisible();
  await expect(button(page, "Finish", "Llamar al proveedor")).toBeVisible();
  await expect.poll(async () => (await name.boundingBox())?.x ?? NaN).toBeCloseTo(before?.x ?? 0, 0);
});

// D-110: a drag that starts while the card still goes back to its place must move the card. The
// pauses between the drags cross the time the card takes to settle (50, 150 and 300 ms).
test("15 drags in a row, each started while the card settles, always move the card and change nothing", async ({
  page,
}) => {
  await openDashboard(page);
  const started = card(page, "Llamar al proveedor");
  await expect(button(page, "Pause", "Llamar al proveedor")).toBeVisible({ timeout: READ_TIMEOUT });
  const name = started.getByText("Llamar al proveedor", { exact: true });
  const restX = (await name.boundingBox())?.x ?? NaN;
  const pauses = [50, 150, 300];
  // The counter is what the last test left: the drags must not change it.
  const counter = todosPanel(page).getByText(/^\d+ changes? to sync$/);
  const before = await counter.textContent();

  for (let index = 0; index < 15; index += 1) {
    const distance = index % 2 === 0 ? 145 : -145;
    const box = await started.boundingBox();
    if (box === null) {
      throw new Error("the TO-DO card has no box to drag");
    }
    const y = box.y + box.height / 2;
    const x = box.x + 6;
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x + distance, y, { steps: 12 });
    const peak = Math.abs(((await name.boundingBox())?.x ?? restX) - restX);
    await page.mouse.move(x, y, { steps: 12 });
    await page.mouse.up();
    expect(peak, `drag ${index + 1} moved the card`).toBeGreaterThanOrEqual(130);
    await page.waitForTimeout(pauses[index % pauses.length]);
  }

  await expect(counter).toHaveText(before ?? "");
  await expect(button(page, "Pause", "Llamar al proveedor")).toBeVisible();
  await expect.poll(async () => (await name.boundingBox())?.x ?? NaN).toBeCloseTo(restX, 0);
});

test("an order from the bar is answered under the sphere", async ({ page }) => {
  await openDashboard(page);

  await openOrderBar(page);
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
