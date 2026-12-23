import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type ApiClient } from "../api/client";
import type { DashboardEvent } from "../events/schema";
import { parseCleanupData, parseCleanupPage } from "../mail/model";
import { Harness } from "../test/harness";
import { probe } from "../test/probe";
import { fakeApi } from "../test/fakeApi";
import { CleanupView } from "./CleanupView";

function run(overrides: Record<string, unknown> = {}) {
  return {
    category: "promotions",
    status: "simulated",
    phase: null,
    pause_reason: null,
    counts: { trash: 5, read: 0, label: 0, none: 2 },
    excluded: 0,
    approved: null,
    results: { done: 0, gone: 0, failed: 0 },
    batches: [],
    ...overrides,
  };
}

function cleanup(runs: unknown[], writesAllowed = true) {
  return parseCleanupData({ updated_at: null, writes_allowed: writesAllowed, runs });
}

const MESSAGES = {
  total: 2,
  offset: 0,
  limit: 50,
  items: [
    { id: "m1", sender: "shop@example.com", subject: "Sale today", action: "trash", labels: [], excluded: false, result: null },
    {
      id: "m2",
      sender: "ads@example.com",
      subject: "<img src=x onerror=alert(1)>",
      action: "trash",
      labels: [],
      excluded: false,
      result: null,
    },
  ],
};

function renderView(api: ApiClient, onClose = vi.fn()) {
  render(
    <Harness api={api}>
      <CleanupView onClose={onClose} />
    </Harness>,
  );
  return onClose;
}

/** What the backend sends while it works: a `mail_cleanup` panel event (plan § 7). */
function panelEvent(data: ReturnType<typeof cleanup>) {
  const event = {
    v: 1,
    type: "panel",
    command_id: null,
    ts: "2026-12-22T15:00:00Z",
    payload: { panel: "mail_cleanup", data },
  } as unknown as DashboardEvent;
  act(() => {
    probe.dispatch?.({ type: "event", event });
  });
}

async function promotionsSection(): Promise<HTMLElement> {
  return screen.findByRole("region", { name: "Promotions" });
}

describe("CleanupView: a simulated category", () => {
  it("shows the counts of the simulation, by action, without the excluded ones", async () => {
    renderView(fakeApi({ getMailCleanup: vi.fn(async () => cleanup([run({ excluded: 1 })])) }));

    expect(await screen.findByText("Simulated: 5 to trash, 0 to read, 0 to label, 2 kept.")).toBeTruthy();
    const section = await promotionsSection();
    expect(within(section).getByText("Excluded: 1")).toBeTruthy();
    expect(within(section).getByRole("button", { name: "Approve" })).toBeTruthy();
    expect(within(section).queryByRole("button", { name: "Execute" })).toBeNull();
  });

  it("lists the messages to trash as plain text and excludes one of them", async () => {
    const api = fakeApi({
      getMailCleanup: vi.fn(async () => cleanup([run()])),
      getCleanupMessages: vi.fn(async () => parseCleanupPage(MESSAGES)),
    });
    renderView(api);
    await screen.findByText("Simulated: 5 to trash, 0 to read, 0 to label, 2 kept.");

    fireEvent.click(within(await promotionsSection()).getByRole("button", { name: "Review" }));
    const box = await screen.findByRole("checkbox", { name: /Exclude: Sale today from shop@example.com/ });
    fireEvent.click(box);

    expect(api.getCleanupMessages).toHaveBeenCalledWith("promotions", { action: "trash", offset: 0, limit: 50 });
    expect(api.excludeCleanupMessages).toHaveBeenCalledWith("promotions", ["m1"], true);
  });

  it("shows a subject with markup as literal text, never as an element", async () => {
    renderView(
      fakeApi({
        getMailCleanup: vi.fn(async () => cleanup([run()])),
        getCleanupMessages: vi.fn(async () => parseCleanupPage(MESSAGES)),
      }),
    );
    await screen.findByText("Simulated: 5 to trash, 0 to read, 0 to label, 2 kept.");
    fireEvent.click(within(await promotionsSection()).getByRole("button", { name: "Review" }));

    expect(await screen.findByText("<img src=x onerror=alert(1)>")).toBeTruthy();
    expect(document.querySelector("img")).toBeNull();
  });

  it("approves the counts the user sees and then offers Execute", async () => {
    const api = fakeApi({
      getMailCleanup: vi
        .fn()
        .mockResolvedValueOnce(cleanup([run()]))
        .mockResolvedValue(cleanup([run({ status: "approved", approved: { trash: 5, read: 0, label: 0, none: 2 } })])),
      approveCleanup: vi.fn(async () => cleanup([run({ status: "approved", approved: { trash: 5, read: 0, label: 0, none: 2 } })])),
    });
    renderView(api);
    await screen.findByText("Simulated: 5 to trash, 0 to read, 0 to label, 2 kept.");

    fireEvent.click(within(await promotionsSection()).getByRole("button", { name: "Approve" }));

    expect(await within(await promotionsSection()).findByRole("button", { name: "Execute" })).toBeTruthy();
    expect(api.approveCleanup).toHaveBeenCalledWith("promotions");
    expect(screen.getByText("Approved: 5 to trash, 0 to read, 0 to label, 2 kept.")).toBeTruthy();
  });

  it("executes only an approved run, and shows a refusal without breaking the view", async () => {
    const api = fakeApi({
      getMailCleanup: vi.fn(async () =>
        cleanup([run({ status: "approved", approved: { trash: 5, read: 0, label: 0, none: 2 } })], false),
      ),
      executeCleanup: vi.fn(async () => {
        throw new ApiError(409, "mail is not released for this profile", "mail_not_released");
      }),
    });
    renderView(api);
    fireEvent.click(await within(await promotionsSection()).findByRole("button", { name: "Execute" }));

    expect((await screen.findByRole("alert")).textContent).toBe("mail is not released for this profile");
    expect(screen.getByRole("button", { name: "Close" })).toBeTruthy();
    expect(api.executeCleanup).toHaveBeenCalledWith("promotions");
  });
});

describe("CleanupView: progress, undo and the dialog", () => {
  it("shows the progress of a simulation that arrives as a panel event", async () => {
    renderView(fakeApi({ getMailCleanup: vi.fn(async () => cleanup([run({ status: "none", counts: { trash: 0, read: 0, label: 0, none: 0 } })])) }));
    await screen.findAllByText("Not simulated yet.");

    panelEvent(cleanup([run({ status: "simulating", counts: { trash: 30, read: 0, label: 0, none: 10 } })]));

    expect(await screen.findByText("Promotions: Simulating: 40 messages decided so far.")).toBeTruthy();
  });

  it("offers Undo batch for an executed batch and calls its undo route", async () => {
    const api = fakeApi({
      getMailCleanup: vi.fn(async () =>
        cleanup([run({ status: "executed", batches: [{ batch_id: "b1", status: "executed", changes: 5, created_at: "t" }] })]),
      ),
    });
    renderView(api);

    fireEvent.click(await within(await promotionsSection()).findByRole("button", { name: "Undo batch" }));

    expect(api.undoCleanupBatch).toHaveBeenCalledWith("b1");
  });

  it("closes with Escape and gives the focus back to the button that opened it", async () => {
    const opener = document.createElement("button");
    opener.textContent = "Inbox cleanup";
    document.body.appendChild(opener);
    opener.focus();
    const onClose = vi.fn();
    const { unmount } = render(
      <Harness api={fakeApi()}>
        <CleanupView onClose={onClose} />
      </Harness>,
    );
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Inbox cleanup" }));

    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalled();

    unmount();
    expect(document.activeElement).toBe(opener);
    opener.remove();
  });
});
