import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { ApiContext, DashboardContext } from "../state/contexts";
import { initialState } from "../state/reducer";
import { fakeApi } from "../test/fakeApi";
import { CommandBar } from "./CommandBar";

function renderBar(api = fakeApi()) {
  return render(
    <ApiContext.Provider value={api}>
      <DashboardContext.Provider value={{ state: initialState("open"), dispatch: vi.fn() }}>
        <CommandBar />
      </DashboardContext.Provider>
    </ApiContext.Provider>,
  );
}

describe("CommandBar", () => {
  it("sends the trimmed order to POST /command and shows the queue position", async () => {
    const api = fakeApi({
      postCommand: vi.fn(async () => ({ command_id: "c9", position: 2 })),
    });
    renderBar(api);

    fireEvent.change(screen.getByLabelText("Order for Jarvis"), { target: { value: "  hola  " } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(api.postCommand).toHaveBeenCalledWith("hola");
    await waitFor(() => {
      expect(screen.getByRole("status").textContent).toBe("Queued at position 2");
    });
  });

  it("stays disabled while the text is empty or only spaces", () => {
    renderBar();
    const button = screen.getByRole("button", { name: "Send" });

    expect(button.hasAttribute("disabled")).toBe(true);
    fireEvent.change(screen.getByLabelText("Order for Jarvis"), { target: { value: "   " } });
    expect(button.hasAttribute("disabled")).toBe(true);
    fireEvent.change(screen.getByLabelText("Order for Jarvis"), { target: { value: "a" } });
    expect(button.hasAttribute("disabled")).toBe(false);
  });

  it("shows the refusal sentence when the queue is full", async () => {
    const api = fakeApi({
      postCommand: vi.fn(async () => {
        throw new ApiError(429, "the command queue is full");
      }),
    });
    renderBar(api);

    fireEvent.change(screen.getByLabelText("Order for Jarvis"), { target: { value: "hola" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() => {
      expect(screen.getByRole("status").textContent).toBe("the command queue is full");
    });
  });
});
