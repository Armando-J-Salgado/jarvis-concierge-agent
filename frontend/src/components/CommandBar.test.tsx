import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ReactElement } from "react";
import { ApiError, type ApiClient } from "../api/client";
import { ApiContext, DashboardContext } from "../state/contexts";
import { initialState, type DashboardState } from "../state/reducer";
import { fakeApi } from "../test/fakeApi";
import { CommandBar } from "./CommandBar";

interface BarProps {
  open?: boolean;
  focusToken?: number;
  onHide?: () => void;
}

function tree(api: ApiClient, bar: BarProps, dispatch = vi.fn(), state: DashboardState = initialState("open")): ReactElement {
  return (
    <ApiContext.Provider value={api}>
      <DashboardContext.Provider value={{ state, dispatch }}>
        <CommandBar open={bar.open ?? true} focusToken={bar.focusToken ?? 0} onHide={bar.onHide ?? vi.fn()} />
      </DashboardContext.Provider>
    </ApiContext.Provider>
  );
}

function renderBar(api: ApiClient = fakeApi(), bar: BarProps = {}) {
  return render(tree(api, bar));
}

const field = () => screen.getByLabelText("Order for Jarvis") as HTMLInputElement;

describe("CommandBar", () => {
  it("tells the dashboard an order is sent before it goes to POST /command", () => {
    const dispatch = vi.fn();
    const api = fakeApi();
    render(tree(api, {}, dispatch));

    fireEvent.change(field(), { target: { value: "hola" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(dispatch).toHaveBeenCalledWith({ type: "order-sent", spoken: null });
    expect(api.postCommand).toHaveBeenCalledWith("hola");
  });

  it("sends the trimmed order to POST /command and empties the field", async () => {
    const api = fakeApi();
    renderBar(api);

    fireEvent.change(field(), { target: { value: "  hola  " } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(api.postCommand).toHaveBeenCalledWith("hola");
    await waitFor(() => {
      expect(field().value).toBe("");
    });
  });

  it("stays open and keeps the focus in the field after a send", async () => {
    const api = fakeApi();
    const onHide = vi.fn();
    renderBar(api, { onHide });

    fireEvent.change(field(), { target: { value: "hola" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(document.activeElement).toBe(field());
    await waitFor(() => expect(field().value).toBe(""));
    expect(onHide).not.toHaveBeenCalled();
    expect(screen.getByRole("form", { name: "Order Jarvis" }).hidden).toBe(false);
  });

  it("is hidden while closed, and takes the focus when it opens", () => {
    const { rerender } = renderBar(fakeApi(), { open: false, focusToken: 0 });
    const form = document.getElementById("command-bar") as HTMLFormElement;
    expect(form.hidden).toBe(true);
    expect(document.activeElement).not.toBe(field());

    rerender(tree(fakeApi(), { open: true, focusToken: 1 }));

    expect(form.hidden).toBe(false);
    expect(document.activeElement).toBe(field());
  });

  it("takes the focus again when the focus token changes while it is open", () => {
    const api = fakeApi();
    const { rerender } = renderBar(api, { open: true, focusToken: 1 });
    screen.getByRole("button", { name: "Send" }).focus();

    rerender(tree(api, { open: true, focusToken: 2 }));

    expect(document.activeElement).toBe(field());
  });

  it("calls onHide on Escape in the field, without clearing the draft", () => {
    const onHide = vi.fn();
    renderBar(fakeApi(), { onHide });
    fireEvent.change(field(), { target: { value: "borrador" } });

    fireEvent.keyDown(field(), { key: "Escape" });

    expect(onHide).toHaveBeenCalledTimes(1);
    expect(field().value).toBe("borrador");
  });

  it("keeps the draft when it is hidden and shown again", () => {
    const api = fakeApi();
    const { rerender } = renderBar(api, { open: true, focusToken: 1 });
    fireEvent.change(field(), { target: { value: "después" } });

    rerender(tree(api, { open: false, focusToken: 1 }));
    rerender(tree(api, { open: true, focusToken: 2 }));

    expect(field().value).toBe("después");
  });

  it("stays disabled while the text is empty or only spaces", () => {
    renderBar();
    const button = screen.getByRole("button", { name: "Send" });

    expect(button.hasAttribute("disabled")).toBe(true);
    fireEvent.change(field(), { target: { value: "   " } });
    expect(button.hasAttribute("disabled")).toBe(true);
    fireEvent.change(field(), { target: { value: "a" } });
    expect(button.hasAttribute("disabled")).toBe(false);
  });

  it("shows the refusal sentence when the queue is full", async () => {
    const api = fakeApi({
      postCommand: vi.fn(async () => {
        throw new ApiError(429, "the command queue is full");
      }),
    });
    renderBar(api);

    fireEvent.change(field(), { target: { value: "hola" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() => {
      expect(screen.getByRole("status").textContent).toBe("the command queue is full");
    });
  });
});
