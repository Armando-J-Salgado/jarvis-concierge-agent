// End-to-end scenarios of the mail (plan § 7, phase 4), against the FakeBrain and the seeded
// Gmail answer of tests/seed_e2e.py (fictitious messages, the staging label jarvis-test). The
// scenarios run in order: the triage creates the questions and the trash that the next ones answer
// and undo, and the cleanup of Promotions runs last.
import { expect, test, type Locator, type Page } from "@playwright/test";
import { openOrderBar } from "./helpers";

const READ_TIMEOUT = 15_000;
const TRIAGE_ORDER = "revisa mi correo";
const TRIAGE_REPLY = "Listo, revisé tu correo.";

test.describe.configure({ mode: "serial" });

function actions(page: Page): Locator {
  return page.getByRole("region", { name: "Actions", exact: true });
}

function cleanup(page: Page): Locator {
  return page.getByRole("dialog", { name: "Inbox cleanup", exact: true });
}

function promotions(page: Page): Locator {
  return cleanup(page).getByRole("region", { name: "Promotions", exact: true });
}

async function openDashboard(page: Page): Promise<void> {
  await page.goto("/");
  await expect(actions(page)).toBeVisible();
}

async function openCleanup(page: Page): Promise<void> {
  await page.getByRole("button", { name: "Inbox cleanup", exact: true }).click();
  await expect(cleanup(page)).toBeVisible();
}

test("the triage order of the seeded mail shows its counts in the cleanup view", async ({ page }) => {
  await openDashboard(page);

  await openOrderBar(page);
  await page.getByLabel("Order for Jarvis").fill(TRIAGE_ORDER);
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText(TRIAGE_REPLY)).toBeVisible({ timeout: READ_TIMEOUT });

  await openCleanup(page);
  await expect(
    cleanup(page).getByText("Last triage: 1 marked read, 2 moved to trash, 1 labeled, 2 doubtful."),
  ).toBeVisible({ timeout: READ_TIMEOUT });
});

test("the three answers of a doubtful mail share one row, at 1536 and at 390 px (D-111)", async ({ page }) => {
  await openDashboard(page);
  const junk = actions(page).getByRole("button", { name: /^Junk: / }).first();
  await expect(junk).toBeVisible({ timeout: READ_TIMEOUT });
  const card = junk.locator("xpath=ancestor::li[1]");

  for (const viewport of [
    { width: 1536, height: 674 },
    { width: 390, height: 844 },
  ]) {
    await page.setViewportSize(viewport);
    const answers = ["Important", "Informational", "Junk"].map((text) =>
      card.getByRole("button", { name: new RegExp(`^${text}: `) }),
    );
    for (const answer of answers) {
      await expect(answer).toBeVisible();
    }
    const tops = await Promise.all(answers.map(async (answer) => (await answer.boundingBox())?.y ?? NaN));
    expect(Math.max(...tops) - Math.min(...tops)).toBeLessThan(1);
    // No label is cut: each answer's text fits its button.
    for (const answer of answers) {
      expect(await answer.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
    }
  }
});

test("a doubtful mail answered as Junk makes a rule that Actions shows as accepted", async ({ page }) => {
  await openDashboard(page);
  await expect(actions(page).getByRole("button", { name: "Junk: Una consulta rapida", exact: true })).toBeVisible({
    timeout: READ_TIMEOUT,
  });

  await actions(page).getByRole("button", { name: "Junk: Una consulta rapida", exact: true }).click();

  const accept = actions(page).getByRole("button", { name: /^Accept: Add to junk/ });
  await expect(accept).toBeVisible({ timeout: READ_TIMEOUT });
  await accept.click();
  const proposal = actions(page).getByRole("listitem").filter({ hasText: "Add to junk" });
  await expect(proposal.getByText("Accepted", { exact: true })).toBeVisible({
    timeout: READ_TIMEOUT,
  });
});

test("the undo of a trash from the triage in Actions gives the mail back", async ({ page }) => {
  await openDashboard(page);
  const undo = actions(page).getByRole("button", { name: /^Undo: Moved to trash/ }).first();
  await expect(undo).toBeVisible({ timeout: READ_TIMEOUT });

  await undo.click();

  await expect(actions(page).getByText("Undone", { exact: true }).first()).toBeVisible({ timeout: READ_TIMEOUT });
});

test("Promotions: simulate, exclude one, approve, execute and undo the batch", async ({ page }) => {
  await openDashboard(page);
  await openCleanup(page);
  const section = promotions(page);

  await section.getByRole("button", { name: "Simulate", exact: true }).click();
  // The counts come from the seeded answer, so the scenario reads them instead of fixing them.
  const simulated = section.getByText(/^Simulated: \d+ to trash/);
  await expect(simulated).toBeVisible({ timeout: READ_TIMEOUT });
  const trash = Number(/^Simulated: (\d+) to trash/.exec((await simulated.textContent()) ?? "")?.[1]);
  expect(trash).toBeGreaterThan(1);
  const left = trash - 1;

  await section.getByRole("button", { name: "Review", exact: true }).click();
  await section.getByRole("checkbox").first().click();
  await expect(section.getByText("Excluded: 1", { exact: true })).toBeVisible({ timeout: READ_TIMEOUT });
  await expect(section.getByText(new RegExp(`^Simulated: ${left} to trash`))).toBeVisible({ timeout: READ_TIMEOUT });

  await section.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(section.getByText(new RegExp(`^Approved: ${left} to trash`))).toBeVisible({ timeout: READ_TIMEOUT });

  await section.getByRole("button", { name: "Execute", exact: true }).click();
  await expect(section.getByText(/^Executed: \d+ done/)).toBeVisible({ timeout: READ_TIMEOUT });

  const undo = section.getByRole("button", { name: "Undo batch", exact: true });
  await expect(undo).toBeVisible({ timeout: READ_TIMEOUT });
  await undo.click();

  // The batch is undone: its button goes and the run keeps its result.
  await expect(section.getByRole("button", { name: "Undo batch", exact: true })).toHaveCount(0, {
    timeout: READ_TIMEOUT,
  });
  await expect(section.getByText(/^Executed: \d+ done/)).toBeVisible();
});
