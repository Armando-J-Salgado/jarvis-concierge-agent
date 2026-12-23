import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Harness } from "../test/harness";
import { fakeApi } from "../test/fakeApi";
import { Dashboard } from "./Dashboard";

describe("Dashboard: the inbox cleanup", () => {
  it("opens the cleanup view from its button, outside the four panels", async () => {
    const api = fakeApi({ getMailCleanup: vi.fn(async () => ({ updated_at: null, writes_allowed: true, runs: [] })) });
    render(
      <Harness api={api}>
        <Dashboard />
      </Harness>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Inbox cleanup" }));

    expect(await screen.findByRole("dialog", { name: "Inbox cleanup" })).toBeTruthy();
    expect(api.getMailCleanup).toHaveBeenCalled();
  });
});
