import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { TodoItem, TodoStatus } from "../todos/model";
import { TodoCard } from "./TodoCard";

function item(overrides: Partial<TodoItem> = {}): TodoItem {
  return {
    id: "a",
    name: "Pagar luz",
    project: null,
    status: "pending",
    end_estimated: "2026-12-17",
    overdue: false,
    url: "https://app.notion.com/p/a",
    pending_sync: false,
    ...overrides,
  };
}

function renderCard(
  todo: TodoItem,
  options: { blocked?: boolean; original?: TodoStatus | undefined; onChange?: (id: string, status: TodoStatus) => void } = {},
) {
  const onChange = options.onChange ?? vi.fn();
  const view = render(
    <ul>
      <TodoCard
        todo={todo}
        blocked={options.blocked ?? false}
        original={options.original}
        onChange={onChange}
      />
    </ul>,
  );
  return { ...view, onChange };
}

function buttonNames(): string[] {
  return screen.queryAllByRole("button").map((button) => button.getAttribute("aria-label") ?? "");
}

describe("TodoCard buttons (D-110)", () => {
  it("offers Start and Finish on a pending TO-DO", () => {
    renderCard(item());

    expect(buttonNames()).toEqual(["Start Pagar luz", "Finish Pagar luz"]);
  });

  it("offers Pause and Finish on an in-progress TO-DO", () => {
    renderCard(item({ status: "in_progress" }));

    expect(buttonNames()).toEqual(["Pause Pagar luz", "Finish Pagar luz"]);
  });

  it("offers only Reopen on a finished TO-DO", () => {
    renderCard(item({ status: "finished", pending_sync: true }), { original: "in_progress" });

    expect(buttonNames()).toEqual(["Reopen Pagar luz"]);
  });

  it("sends the status of each button once", () => {
    const { onChange } = renderCard(item({ status: "pending" }), { original: "pending" });

    fireEvent.click(screen.getByRole("button", { name: "Start Pagar luz" }));
    expect(onChange).toHaveBeenLastCalledWith("a", "in_progress");
    fireEvent.click(screen.getByRole("button", { name: "Finish Pagar luz" }));
    expect(onChange).toHaveBeenLastCalledWith("a", "finished");
    expect(onChange).toHaveBeenCalledTimes(2);
  });

  it("sends Pause as pending and Finish as finished from an in-progress TO-DO", () => {
    const { onChange } = renderCard(item({ status: "in_progress" }));

    fireEvent.click(screen.getByRole("button", { name: "Pause Pagar luz" }));
    expect(onChange).toHaveBeenLastCalledWith("a", "pending");
    fireEvent.click(screen.getByRole("button", { name: "Finish Pagar luz" }));
    expect(onChange).toHaveBeenLastCalledWith("a", "finished");
  });

  it("reopens a finished TO-DO to the status it had in Notion (D-062)", () => {
    const { onChange } = renderCard(item({ status: "finished", pending_sync: true }), {
      original: "in_progress",
    });

    fireEvent.click(screen.getByRole("button", { name: "Reopen Pagar luz" }));

    expect(onChange).toHaveBeenCalledWith("a", "in_progress");
  });

  it("disables Reopen when the original status is not known", () => {
    renderCard(item({ status: "finished", pending_sync: true }), { original: undefined });

    expect((screen.getByRole("button", { name: "Reopen Pagar luz" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("offers no buttons while writes are blocked", () => {
    renderCard(item({ status: "pending" }), { blocked: true });

    expect(buttonNames()).toEqual([]);
  });

  it("keeps the focus on Start when it becomes Pause, as the same element", () => {
    const { rerender, onChange } = renderCard(item({ status: "pending" }));
    const start = screen.getByRole("button", { name: "Start Pagar luz" });
    start.focus();

    fireEvent.click(start);
    expect(onChange).toHaveBeenCalledWith("a", "in_progress");
    rerender(
      <ul>
        <TodoCard todo={item({ status: "in_progress" })} blocked={false} original="pending" onChange={onChange} />
      </ul>,
    );

    expect(document.activeElement).toBe(start);
    expect(start.getAttribute("aria-label")).toBe("Pause Pagar luz");
  });

  it("moves the focus from Finish to Reopen, and back", () => {
    const { rerender, onChange } = renderCard(item({ status: "in_progress" }), { original: "in_progress" });
    const finish = screen.getByRole("button", { name: "Finish Pagar luz" });
    finish.focus();

    fireEvent.click(finish);
    expect(onChange).toHaveBeenLastCalledWith("a", "finished");
    rerender(
      <ul>
        <TodoCard
          todo={item({ status: "finished", pending_sync: true })}
          blocked={false}
          original="in_progress"
          onChange={onChange}
        />
      </ul>,
    );
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Reopen Pagar luz" }));

    fireEvent.click(screen.getByRole("button", { name: "Reopen Pagar luz" }));
    rerender(
      <ul>
        <TodoCard todo={item({ status: "in_progress" })} blocked={false} original="in_progress" onChange={onChange} />
      </ul>,
    );
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Finish Pagar luz" }));
  });

  it("shows the name of a finished TO-DO struck through and dimmed", () => {
    renderCard(item({ status: "finished", pending_sync: true }), { original: "pending" });

    const name = screen.getByText("Pagar luz");
    expect(name.className).toContain("line-through");
    expect(name.className).toContain("text-slate-400");
  });
});

describe("TodoCard labels (D-110)", () => {
  it("shows no label on a plain pending TO-DO", () => {
    const { container } = renderCard(item());

    expect(container.querySelectorAll("span").length).toBe(0);
  });

  it("shows Overdue, In progress and To sync at once, in that order", () => {
    const { container } = renderCard(
      item({ status: "in_progress", overdue: true, pending_sync: true }),
    );

    const labels = Array.from(container.querySelectorAll("span")).map((span) => span.textContent);
    expect(labels).toEqual(["Overdue", "In progress", "To sync"]);
    expect(screen.getByText("Overdue").className).toContain("bg-rose-500/20");
    expect(screen.getByText("In progress").className).toContain("bg-cyan-500/20");
    expect(screen.getByText("To sync").className).toContain("bg-amber-500/20");
  });

  it("shows Finished and To sync for a finished TO-DO that waits to sync", () => {
    renderCard(item({ status: "finished", pending_sync: true }), { original: "pending" });

    expect(screen.getByText("Finished").className).toContain("bg-emerald-500/20");
    expect(screen.getByText("To sync")).toBeTruthy();
    expect(screen.queryByText("Overdue")).toBeNull();
  });

  it("does not mark a finished TO-DO as overdue", () => {
    renderCard(item({ status: "finished", overdue: true, pending_sync: true }), { original: "pending" });

    expect(screen.queryByText("Overdue")).toBeNull();
  });

  it("shows the project in the second row, with its labels", () => {
    renderCard(item({ project: "Casa", overdue: true }));

    const row = screen.getByText("Casa").parentElement;
    expect(row).not.toBeNull();
    expect(within(row as HTMLElement).getByText("Overdue")).toBeTruthy();
  });

  it("shows names as text, never as HTML", () => {
    const hostile = "<img src=x onerror=alert(1)> <b>bold</b>";
    const { container } = renderCard(item({ name: hostile }));

    expect(screen.getByText(hostile)).toBeTruthy();
    expect(container.querySelector("img")).toBeNull();
  });
});
