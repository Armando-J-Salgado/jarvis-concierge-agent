import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { parseSummaryData, type SummaryData } from "../summary/model";
import { SummaryView } from "./SummaryView";

function summaryWith(raw: unknown): SummaryData {
  return parseSummaryData(raw);
}

const DONE = {
  id: 2,
  status: "done",
  created_at: new Date(2026, 11, 23, 7, 5).toISOString(),
  text: "Good morning.",
  fallback: false,
  stale_sections: [],
  sections: {
    dates: {
      items: [{ time: "10:00", title: "Standup", meet: true }],
      total: 1,
      stale: false,
      stale_reason: null,
    },
    mail: {
      items: [{ sender: "Bank", subject: "<img src=x onerror=alert(1)>", snippet: "Your statement" }],
      total: 1,
      stale: false,
      stale_reason: null,
    },
    todos: { items: [{ name: "Pay rent", project: "Home", status: "pending" }], total: 1, stale: false, stale_reason: null },
    cleanup: { read: 2, trashed: 1, labeled: 0, doubtful: 3, questions: 1, stale: false, stale_reason: null },
    news: {
      topics: [{ name: "Tennis", error: null, headlines: [{ title: "Final result", source: "example.com" }] }],
      stale: false,
      stale_reason: null,
    },
  },
};

function renderView(data: SummaryData | null, onClose = vi.fn()) {
  render(<SummaryView data={data} onClose={onClose} />);
  return onClose;
}

describe("SummaryView: the sections", () => {
  it("is a dialog named Summary with its five sections in order", () => {
    renderView(summaryWith(DONE));

    expect(screen.getByRole("dialog", { name: "Summary" })).toBeTruthy();
    const headings = screen.getAllByRole("heading", { level: 3 }).map((heading) => heading.textContent);
    expect(headings).toEqual(["Today", "Important email", "TO-DOs", "Mail cleanup", "News"]);
  });

  it("shows the time of the summary as local HH:MM", () => {
    renderView(summaryWith(DONE));

    expect(screen.getByText("Created 07:05")).toBeTruthy();
  });

  it("lists today's events with their time, title and Meet, and the mail as plain text", () => {
    renderView(summaryWith(DONE));

    const today = screen.getByRole("region", { name: "Today" });
    expect(within(today).getByText("10:00")).toBeTruthy();
    expect(within(today).getByText("Standup")).toBeTruthy();
    expect(within(today).getByText("Meet")).toBeTruthy();
  });

  it("shows the subject of a mail as literal text, never as an element", () => {
    const { container } = render(<SummaryView data={summaryWith(DONE)} onClose={vi.fn()} />);

    const mail = screen.getByRole("region", { name: "Important email" });
    expect(within(mail).getByText("<img src=x onerror=alert(1)>")).toBeTruthy();
    expect(within(mail).getByText("Bank")).toBeTruthy();
    expect(container.querySelector("img")).toBeNull();
  });

  it("shows the cleanup counts and the questions waiting", () => {
    renderView(summaryWith(DONE));

    const cleanup = screen.getByRole("region", { name: "Mail cleanup" });
    expect(within(cleanup).getByText(/Read 2, moved to trash 1, labeled 0, doubtful 3/)).toBeTruthy();
    expect(within(cleanup).getByText(/Questions waiting: 1/)).toBeTruthy();
  });

  it("shows the headlines of each topic, and a topic that failed says so", () => {
    renderView(
      summaryWith({
        ...DONE,
        sections: {
          ...DONE.sections,
          news: {
            topics: [
              { name: "Tennis", error: null, headlines: [{ title: "Final result", source: "example.com" }] },
              { name: "Games", error: "read_failed", headlines: [] },
            ],
            stale: false,
            stale_reason: null,
          },
        },
      }),
    );

    const news = screen.getByRole("region", { name: "News" });
    expect(within(news).getByText("Final result")).toBeTruthy();
    expect(within(news).getByText("example.com")).toBeTruthy();
    expect(within(news).getByText("Could not read this topic")).toBeTruthy();
  });
});

describe("SummaryView: the notices", () => {
  it("says the summary was built from the template when the wording did not fit", () => {
    renderView(summaryWith({ ...DONE, fallback: true }));

    expect(screen.getByText("Built from the template: the wording did not fit.")).toBeTruthy();
  });

  it("shows a notice inside Today for a stale dates section", () => {
    renderView(
      summaryWith({
        ...DONE,
        stale_sections: [{ section: "dates", reason: "read_failed" }],
        sections: {
          ...DONE.sections,
          dates: { items: [], total: 0, stale: true, stale_reason: "read_failed" },
        },
      }),
    );

    const today = screen.getByRole("region", { name: "Today" });
    expect(within(today).getByText(/Could not be read \(read failed\)/)).toBeTruthy();
  });

  it("shows an empty note in a section with nothing in it", () => {
    renderView(
      summaryWith({
        ...DONE,
        sections: { ...DONE.sections, dates: { items: [], total: 0, stale: false, stale_reason: null } },
      }),
    );

    expect(within(screen.getByRole("region", { name: "Today" })).getByText("No events today.")).toBeTruthy();
  });

  it("says there is no summary yet when there is none", () => {
    renderView(summaryWith({ status: "none" }));

    expect(screen.getByText("No summary yet.")).toBeTruthy();
  });
});

describe("SummaryView: keyboard and focus", () => {
  it("closes with Escape and with the Close button", () => {
    const onClose = renderView(summaryWith(DONE));

    fireEvent.keyDown(window, { key: "Escape" });
    fireEvent.click(screen.getByRole("button", { name: "Close" }));

    expect(onClose).toHaveBeenCalledTimes(2);
  });

  it("moves the focus to its title when it opens", () => {
    renderView(summaryWith(DONE));

    expect(document.activeElement?.id).toBe("summary-title");
  });
});
