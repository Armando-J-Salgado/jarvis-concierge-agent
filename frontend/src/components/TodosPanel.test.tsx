import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError, WRITES_BLOCKED_CODE, type AcceptedOut, type ApiClient } from "../api/client";
import { fakeApi } from "../test/fakeApi";
import { Harness } from "../test/harness";
import { probe } from "../test/probe";
import { sendCommandError } from "../test/events";
import type { TodoItem, TodosData } from "../todos/model";
import { TodosPanel } from "./TodosPanel";

function item(overrides: Partial<TodoItem> & { id: string; name: string }): TodoItem {
  return {
    project: null,
    status: "pending",
    end_estimated: "2026-12-17",
    overdue: false,
    url: `https://app.notion.com/p/${overrides.id}`,
    pending_sync: false,
    ...overrides,
  };
}

function data(overrides: Partial<TodosData> = {}): TodosData {
  return {
    today: [],
    tomorrow: [],
    updated_at: "2026-12-17T14:05:00Z",
    pending_sync: 0,
    stale: false,
    sources_configured: true,
    ...overrides,
  };
}

function renderPanel(api: ApiClient, clock?: () => Date) {
  render(
    <Harness api={api}>
      <TodosPanel clock={clock} />
    </Harness>,
  );
  return api;
}

describe("TodosPanel: messages about the last read (F-02)", () => {
  it("says the sources are not configured, without the failed-read text and without a Refresh hint", async () => {
    renderPanel(fakeApi({ getTodos: vi.fn(async () => data({ sources_configured: false })) }));

    expect(await screen.findByText("Notion sources are not configured for this profile")).toBeTruthy();
    expect(screen.queryByText(/The last Refresh failed/)).toBeNull();
    expect(screen.queryByText("Press Refresh to read them from Notion.")).toBeNull();
  });

  it("says the last Refresh failed and keeps the last good read when there was one", async () => {
    renderPanel(
      fakeApi({
        getTodos: vi.fn(async () =>
          data({ stale: true, updated_at: "2026-12-17T14:05:00Z", today: [item({ id: "a", name: "Antes" })] }),
        ),
      }),
    );

    expect(await screen.findByText("The last Refresh failed; showing the last good read.")).toBeTruthy();
    expect(screen.getByText("Antes")).toBeTruthy();
  });

  it("says only that the Refresh failed when there has never been a good read", async () => {
    renderPanel(fakeApi({ getTodos: vi.fn(async () => data({ stale: true, updated_at: null })) }));

    expect(await screen.findByText("The last Refresh failed.")).toBeTruthy();
    expect(screen.queryByText(/last good read/)).toBeNull();
    expect(screen.queryByText("Notion sources are not configured for this profile")).toBeNull();
  });

  it("shows neither message on a healthy panel", async () => {
    renderPanel(fakeApi({ getTodos: vi.fn(async () => data()) }));

    expect(await screen.findByText("Nothing for today")).toBeTruthy();
    expect(screen.queryByText(/not configured/)).toBeNull();
    expect(screen.queryByText(/The last Refresh failed/)).toBeNull();
  });
});

describe("TodosPanel: reads and empty states", () => {
  it("reads the cache on open and never asks Notion for a Refresh by itself", async () => {
    const api = renderPanel(fakeApi());

    await waitFor(() => expect(api.getTodos).toHaveBeenCalledTimes(1));
    expect(api.refreshTodos).not.toHaveBeenCalled();
  });

  it("shows the empty state before any read", () => {
    renderPanel(fakeApi());

    expect(screen.getByText("No TO-DOs loaded yet")).toBeTruthy();
  });

  it("shows empty Today and Tomorrow lists once there is a read", async () => {
    renderPanel(fakeApi({ getTodos: vi.fn(async () => data()) }));

    expect(await screen.findByText("Nothing for today")).toBeTruthy();
    expect(screen.getByText("Nothing for tomorrow")).toBeTruthy();
  });
});

describe("TodosPanel: lists", () => {
  it("shows the name, project and overdue mark of each TO-DO in its day", async () => {
    const todos = data({
      today: [
        item({ id: "a", name: "Pagar luz", project: "Casa", overdue: true }),
        item({ id: "b", name: "Revisar informe", status: "in_progress" }),
      ],
      tomorrow: [item({ id: "c", name: "Llamar al banco" })],
    });
    renderPanel(fakeApi({ getTodos: vi.fn(async () => todos) }));

    const today = await screen.findByRole("region", { name: "Today" });
    expect(within(today).getByText("Pagar luz")).toBeTruthy();
    expect(within(today).getByText("Casa")).toBeTruthy();
    expect(within(today).getByText("Overdue")).toBeTruthy();
    expect(within(today).getByText("In progress")).toBeTruthy();
    const tomorrow = screen.getByRole("region", { name: "Tomorrow" });
    expect(within(tomorrow).getByText("Llamar al banco")).toBeTruthy();
  });

  it("shows names as text, never as HTML", async () => {
    const hostile = "<img src=x onerror=alert(1)> <b>bold</b>";
    renderPanel(
      fakeApi({
        getTodos: vi.fn(async () => data({ today: [item({ id: "x", name: hostile })] })),
      }),
    );

    expect(await screen.findByText(hostile)).toBeTruthy();
    expect(document.querySelector("img")).toBeNull();
  });

  it("names the buttons of each TO-DO after it", async () => {
    renderPanel(
      fakeApi({ getTodos: vi.fn(async () => data({ today: [item({ id: "a", name: "Pagar luz" })] })) }),
    );

    expect(await screen.findByRole("button", { name: "Start Pagar luz" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Finish Pagar luz" })).toBeTruthy();
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("shows how long ago the last read was, as Updated N min ago", async () => {
    const updated = new Date(2026, 11, 17, 9, 0).toISOString();
    const now = new Date(2026, 11, 17, 9, 5);
    renderPanel(fakeApi({ getTodos: vi.fn(async () => data({ updated_at: updated })) }), () => now);

    expect(await screen.findByText("Updated 5 min ago")).toBeTruthy();
  });
});

describe("TodosPanel: changing a status", () => {
  it("checks a TO-DO at once, sends finished and counts one change to sync", async () => {
    const api = renderPanel(
      fakeApi({ getTodos: vi.fn(async () => data({ today: [item({ id: "a", name: "Pagar luz" })] })) }),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Finish Pagar luz" }));

    expect(api.setTodoStatus).toHaveBeenCalledWith("a", "finished");
    expect(screen.getByRole("button", { name: "Reopen Pagar luz" })).toBeTruthy();
    expect(screen.getByText("1 change to sync")).toBeTruthy();
  });

  it("starts a pending TO-DO with its secondary control", async () => {
    const api = renderPanel(
      fakeApi({ getTodos: vi.fn(async () => data({ today: [item({ id: "a", name: "Pagar luz" })] })) }),
    );

    fireEvent.click(await screen.findByRole("button", { name: "Start Pagar luz" }));

    expect(api.setTodoStatus).toHaveBeenCalledWith("a", "in_progress");
    expect(screen.getByText("1 change to sync")).toBeTruthy();
  });

  it("reopening before the sync returns the TO-DO to its original status and cancels the change", async () => {
    const api = renderPanel(
      fakeApi({ getTodos: vi.fn(async () => data({ today: [item({ id: "a", name: "Pagar luz" })] })) }),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Finish Pagar luz" }));

    fireEvent.click(screen.getByRole("button", { name: "Reopen Pagar luz" }));

    expect(api.setTodoStatus).toHaveBeenLastCalledWith("a", "pending");
    expect(screen.queryByText("1 change to sync")).toBeNull();
    expect(screen.getByText("0 changes to sync")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Finish Pagar luz" })).toBeTruthy();
  });

  it("reopening a TO-DO that was in progress returns it to in progress", async () => {
    const api = renderPanel(
      fakeApi({
        getTodos: vi.fn(async () =>
          data({ today: [item({ id: "a", name: "Pagar luz", status: "in_progress" })] }),
        ),
      }),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Finish Pagar luz" }));

    fireEvent.click(screen.getByRole("button", { name: "Reopen Pagar luz" }));

    expect(api.setTodoStatus).toHaveBeenLastCalledWith("a", "in_progress");
  });

  it("pauses an in-progress TO-DO to pending", async () => {
    const api = renderPanel(
      fakeApi({
        getTodos: vi.fn(async () =>
          data({ today: [item({ id: "a", name: "Pagar luz", status: "in_progress" })] }),
        ),
      }),
    );

    fireEvent.click(await screen.findByRole("button", { name: "Pause Pagar luz" }));

    expect(api.setTodoStatus).toHaveBeenCalledWith("a", "pending");
    expect(screen.getByText("1 change to sync")).toBeTruthy();
  });

  it("keeps a checked TO-DO in Today while its change waits to sync (D-062)", async () => {
    renderPanel(
      fakeApi({
        getTodos: vi.fn(async () =>
          data({
            today: [item({ id: "a", name: "Pagar luz", status: "finished", pending_sync: true })],
            pending_sync: 1,
          }),
        ),
      }),
    );

    expect(await screen.findByText("Finished")).toBeTruthy();
    expect(screen.getByText("To sync")).toBeTruthy();
    expect(screen.getByText("1 change to sync")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Finish Pagar luz" })).toBeNull();
  });

  it("unchecking after a reload returns the status the payload carries (D-062)", async () => {
    const api = renderPanel(
      fakeApi({
        getTodos: vi.fn(async () =>
          data({
            today: [
              item({
                id: "a",
                name: "Pagar luz",
                status: "finished",
                pending_sync: true,
                original_status: "in_progress",
              }),
            ],
            pending_sync: 1,
          }),
        ),
      }),
    );
    const reopen = (await screen.findByRole("button", { name: "Reopen Pagar luz" })) as HTMLButtonElement;
    expect(reopen.disabled).toBe(false);

    fireEvent.click(reopen);

    expect(api.setTodoStatus).toHaveBeenCalledWith("a", "in_progress");
    expect(screen.getByText("0 changes to sync")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Reopen Pagar luz" })).toBeNull();
  });

  it("waits for the original status when the payload does not carry it", async () => {
    renderPanel(
      fakeApi({
        getTodos: vi.fn(async () =>
          data({
            today: [item({ id: "a", name: "Pagar luz", status: "finished", pending_sync: true })],
            pending_sync: 1,
          }),
        ),
      }),
    );

    const reopen = (await screen.findByRole("button", { name: "Reopen Pagar luz" })) as HTMLButtonElement;
    expect(reopen.disabled).toBe(true);
  });

  it("corrects the optimistic change when the request fails, from the cache", async () => {
    const api = fakeApi({
      getTodos: vi.fn(async () => data({ today: [item({ id: "a", name: "Pagar luz" })] })),
      setTodoStatus: vi.fn(async () => {
        throw new ApiError(500, "the cache is busy");
      }),
    });
    renderPanel(api);
    fireEvent.click(await screen.findByRole("button", { name: "Finish Pagar luz" }));

    expect(await screen.findByRole("alert")).toBeTruthy();
    await waitFor(() => expect(screen.getByRole("button", { name: "Finish Pagar luz" })).toBeTruthy());
    expect(screen.getByText("0 changes to sync")).toBeTruthy();
  });
});

describe("TodosPanel: Sync", () => {
  it("is disabled with no changes to send", async () => {
    renderPanel(fakeApi({ getTodos: vi.fn(async () => data()) }));

    const sync = (await screen.findByRole("button", { name: "Sync" })) as HTMLButtonElement;
    expect(sync.disabled).toBe(true);
  });

  it("sends the changes and is disabled while they run", async () => {
    let finish: () => void = () => undefined;
    const api = renderPanel(
      fakeApi({
        getTodos: vi.fn(async () => data({ today: [item({ id: "a", name: "Pagar luz" })] })),
        syncTodos: vi.fn(
          () =>
            new Promise<AcceptedOut>((resolve) => {
              finish = () => resolve({ command_id: "c6", position: 1 });
            }),
        ),
      }),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Finish Pagar luz" }));

    fireEvent.click(screen.getByRole("button", { name: "Sync" }));

    expect(api.syncTodos).toHaveBeenCalledTimes(1);
    expect((screen.getByRole("button", { name: "Sync" }) as HTMLButtonElement).disabled).toBe(true);
    await act(async () => {
      finish();
    });
  });

  it("announces the counter politely", async () => {
    renderPanel(fakeApi({ getTodos: vi.fn(async () => data({ pending_sync: 2 })) }));

    const counter = await screen.findByText("2 changes to sync");
    expect(counter.getAttribute("aria-live")).toBe("polite");
  });
});

describe("TodosPanel: production without writes (D-028)", () => {
  it("shows the reason and removes the buttons and Sync when a write is refused", async () => {
    const refused = new ApiError(403, "todos_notion is not released for production (D-028)", WRITES_BLOCKED_CODE);
    const api = renderPanel(
      fakeApi({
        getTodos: vi.fn(async () => data({ today: [item({ id: "a", name: "Pagar luz" })] })),
        setTodoStatus: vi.fn(async () => {
          throw refused;
        }),
      }),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Finish Pagar luz" }));

    expect(await screen.findByText("todos_notion is not released for production (D-028)")).toBeTruthy();
    expect(api.setTodoStatus).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("button", { name: "Finish Pagar luz" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Start Pagar luz" })).toBeNull();
    expect((screen.getByRole("button", { name: "Sync" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("TodosPanel: Refresh", () => {
  it("asks for a Notion read only when Refresh is clicked", async () => {
    const api = renderPanel(fakeApi());

    fireEvent.click(await screen.findByRole("button", { name: "Refresh" }));

    expect(api.refreshTodos).toHaveBeenCalledTimes(1);
  });
});

describe("TodosPanel: Sync waits for its result", () => {
  it("stays disabled after the request is accepted, until a read arrives", async () => {
    const api = renderPanel(
      fakeApi({
        getTodos: vi.fn(async () => data({ pending_sync: 1 })),
      }),
    );
    const sync = (await screen.findByRole("button", { name: "Sync" })) as HTMLButtonElement;
    expect(sync.disabled).toBe(false);

    fireEvent.click(sync);
    await waitFor(() => expect(api.syncTodos).toHaveBeenCalledTimes(1));

    expect((screen.getByRole("button", { name: "Sync" }) as HTMLButtonElement).disabled).toBe(true);
    await act(async () => {
      probe.dispatch?.({ type: "todos-loaded", data: data({ pending_sync: 1 }) });
    });
    expect((screen.getByRole("button", { name: "Sync" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("is disabled while the queue is not idle, as Refresh is", async () => {
    renderPanel(fakeApi({ getTodos: vi.fn(async () => data({ pending_sync: 2 })) }));
    await screen.findByText("2 changes to sync");

    await act(async () => {
      probe.dispatch?.({
        type: "event",
        event: {
          v: 1,
          type: "status",
          command_id: "c9",
          ts: "2026-12-17T14:05:00Z",
          payload: { state: "acting", position: null },
        },
      });
    });

    expect((screen.getByRole("button", { name: "Sync" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("is enabled again when a refused request ends the wait", async () => {
    renderPanel(
      fakeApi({
        getTodos: vi.fn(async () => data({ pending_sync: 1 })),
        syncTodos: vi.fn(async () => {
          throw new ApiError(429, "the command queue is full");
        }),
      }),
    );

    // The button exists before the read arrives, disabled: wait for the change to click it.
    await screen.findByText("1 change to sync");
    fireEvent.click(screen.getByRole("button", { name: "Sync" }));

    expect(await screen.findByText("the command queue is full")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Sync" }) as HTMLButtonElement).disabled).toBe(false);
  });
});

describe("TodosPanel: a Refresh whose job fails", () => {
  it("shows the fixed sentence when the job of its Refresh fails, and not for another command", async () => {
    renderPanel(fakeApi());
    fireEvent.click(await screen.findByRole("button", { name: "Refresh" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Refresh" }).hasAttribute("disabled")).toBe(false));

    act(() => sendCommandError("another-command"));
    expect(screen.queryByText("The refresh failed. Try again.")).toBeNull();

    act(() => sendCommandError("c5", "notion is down (backend text)"));

    expect(await screen.findByText("The refresh failed. Try again.")).toBeTruthy();
    expect(screen.queryByText(/backend text/)).toBeNull();
  });
});
