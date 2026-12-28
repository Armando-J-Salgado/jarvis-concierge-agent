import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type ApiClient } from "../api/client";
import type { DashboardEvent } from "../events/schema";
import { parseNewsData, type NewsData } from "../news/model";
import { fakeApi } from "../test/fakeApi";
import { Harness } from "../test/harness";
import { probe } from "../test/probe";
import { sendCommandError } from "../test/events";
import { NewsPanel } from "./NewsPanel";

const NOW = new Date("2026-12-22T15:00:00Z");
const clock = () => NOW;

function news(overrides: Record<string, unknown> = {}): NewsData {
  return parseNewsData({
    updated_at: "2026-12-22T14:55:00Z",
    topics: [
      {
        name: "Tennis",
        error: null,
        headlines: [
          { title: "Placeholder headline one", url: "https://www.example.com/tennis/one", source: "example.com" },
          { title: "Placeholder headline two", url: "https://news.example.org/tennis/two", source: "news.example.org" },
        ],
      },
      { name: "Video games", error: "read_failed", headlines: [] },
    ],
    ...overrides,
  });
}

function renderPanel(api: ApiClient) {
  render(
    <Harness api={api}>
      <NewsPanel clock={clock} />
    </Harness>,
  );
  return api;
}

function panelEvent(data: NewsData) {
  const event = {
    v: 1,
    type: "panel",
    command_id: null,
    ts: "2026-12-22T15:00:00Z",
    payload: { panel: "news", data },
  } as unknown as DashboardEvent;
  act(() => {
    probe.dispatch?.({ type: "event", event });
  });
}

describe("NewsPanel: reading and Refresh (D-071)", () => {
  it("says the news were not read yet, before the first Refresh", async () => {
    renderPanel(fakeApi({ getNews: vi.fn(async () => parseNewsData({})) }));

    expect(await screen.findByText("News not read yet. Press Refresh.")).toBeTruthy();
    expect(screen.getByText("Not read yet")).toBeTruthy();
  });

  it("asks the backend to read, shows that it is reading, and shows the topics when the result arrives", async () => {
    const api = renderPanel(fakeApi({ getNews: vi.fn(async () => news()) }));
    await screen.findByText("Updated 5 min ago");

    fireEvent.click(screen.getByRole("button", { name: "Refresh news" }));

    expect(api.refreshNews).toHaveBeenCalledTimes(1);
    expect(await screen.findByText("Reading…")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Refresh news" }).getAttribute("aria-busy")).toBe("true");

    panelEvent(news());

    expect(screen.queryByText("Reading…")).toBeNull();
    expect(screen.getByRole("button", { name: "Refresh news" }).getAttribute("aria-busy")).toBe("false");
  });

  it("shows a refused Refresh in this panel only", async () => {
    renderPanel(
      fakeApi({
        refreshNews: vi.fn(async () => {
          throw new ApiError(503, "The news search is not reachable right now.");
        }),
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Refresh news" }));

    expect(await screen.findByText("The news search is not reachable right now.")).toBeTruthy();
    expect(screen.queryByText("Reading…")).toBeNull();
  });
});

describe("NewsPanel: topics and headlines", () => {
  it("shows each topic in the order received, with its headlines as links", async () => {
    renderPanel(fakeApi({ getNews: vi.fn(async () => news()) }));

    const tennis = await screen.findByRole("region", { name: "Tennis" });
    const games = screen.getByRole("region", { name: "Video games" });

    expect(within(tennis).getByRole("link", { name: "Placeholder headline one" }).getAttribute("href")).toBe(
      "https://www.example.com/tennis/one",
    );
    expect(within(tennis).getByText("news.example.org")).toBeTruthy();
    expect(within(games).getByText("Could not read this topic")).toBeTruthy();
  });

  it("opens each headline in a new tab with noopener noreferrer", async () => {
    renderPanel(fakeApi({ getNews: vi.fn(async () => news()) }));

    const link = await screen.findByRole("link", { name: "Placeholder headline two" });

    expect(link.getAttribute("target")).toBe("_blank");
    expect(link.getAttribute("rel")).toBe("noopener noreferrer");
  });

  it("keeps the other topics when one topic has an error", async () => {
    renderPanel(fakeApi({ getNews: vi.fn(async () => news()) }));

    expect(await screen.findByRole("region", { name: "Video games" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Placeholder headline one" })).toBeTruthy();
  });

  it("says there are no headlines when the read gave none", async () => {
    renderPanel(
      fakeApi({
        getNews: vi.fn(async () => news({ topics: [{ name: "Cine", error: null, headlines: [] }] })),
      }),
    );

    const cine = await screen.findByRole("region", { name: "Cine" });

    expect(within(cine).getByText("No headlines for this topic")).toBeTruthy();
  });

  it("says there are no topics when the interests file has none", async () => {
    renderPanel(fakeApi({ getNews: vi.fn(async () => news({ topics: [] })) }));

    expect(await screen.findByText("No headlines yet.")).toBeTruthy();
  });
});

describe("NewsPanel: links and text (D-069)", () => {
  it("shows a headline with a javascript: address as text, with no link", async () => {
    renderPanel(
      fakeApi({
        getNews: vi.fn(async () =>
          news({
            topics: [
              {
                name: "Tennis",
                error: null,
                headlines: [{ title: "Titular malo", url: "javascript:alert(1)", source: "example.com" }],
              },
            ],
          }),
        ),
      }),
    );

    expect(await screen.findByText("Titular malo")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Titular malo" })).toBeNull();
  });

  it("shows a headline with a data: address as text, with no link", async () => {
    renderPanel(
      fakeApi({
        getNews: vi.fn(async () =>
          news({
            topics: [
              {
                name: "Tennis",
                error: null,
                headlines: [{ title: "Titular data", url: "data:text/html,<b>x</b>", source: "example.com" }],
              },
            ],
          }),
        ),
      }),
    );

    expect(await screen.findByText("Titular data")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Titular data" })).toBeNull();
  });

  it("shows a title with markup as plain text, never as HTML", async () => {
    const title = '<img src="x" onerror="alert(1)">Titular';
    const { container } = render(
      <Harness
        api={fakeApi({
          getNews: vi.fn(async () =>
            news({
              topics: [
                { name: "Tennis", error: null, headlines: [{ title, url: "https://example.com/x", source: "example.com" }] },
              ],
            }),
          ),
        })}
      >
        <NewsPanel clock={clock} />
      </Harness>,
    );

    expect(await screen.findByRole("link", { name: title })).toBeTruthy();
    expect(container.querySelector("img")).toBeNull();
  });
});

describe("NewsPanel: a Refresh whose job fails", () => {
  it("stops reading and shows the fixed sentence when its own command fails", async () => {
    renderPanel(fakeApi());
    fireEvent.click(screen.getByRole("button", { name: "Refresh news" }));
    expect(await screen.findByText("Reading…")).toBeTruthy();

    act(() => sendCommandError("c8", "search failed (backend text)"));

    expect(await screen.findByText("The refresh failed. Try again.")).toBeTruthy();
    expect(screen.queryByText("Reading…")).toBeNull();
    expect(screen.queryByText(/backend text/)).toBeNull();
  });
});
