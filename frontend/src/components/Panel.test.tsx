import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Panel } from "./Panel";

describe("Panel", () => {
  it("is a region named by its title, with the body below the heading", () => {
    render(
      <Panel id="p-title" title="News">
        <p>Body text</p>
      </Panel>,
    );
    const region = screen.getByRole("region", { name: "News" });
    expect(within(region).getByRole("heading", { level: 2, name: "News" })).toBeTruthy();
    expect(within(region).getByText("Body text")).toBeTruthy();
  });

  it("shows the meta next to the title and the actions on the right", () => {
    render(
      <Panel id="p-title" title="TO-DOs" meta={<span>Updated 5 min ago</span>} actions={<button type="button">Refresh</button>}>
        <p>Body</p>
      </Panel>,
    );
    const region = screen.getByRole("region", { name: "TO-DOs" });
    expect(within(region).getByText("Updated 5 min ago")).toBeTruthy();
    expect(within(region).getByRole("button", { name: "Refresh" })).toBeTruthy();
  });

  it("works without meta and without actions", () => {
    render(
      <Panel id="p-title" title="Dates">
        <p>Only body</p>
      </Panel>,
    );
    const region = screen.getByRole("region", { name: "Dates" });
    expect(within(region).queryByRole("button")).toBeNull();
    expect(within(region).getByText("Only body")).toBeTruthy();
  });

  it("keeps a very long title as text, so the name still reads in full", () => {
    const title = "A very long panel title ".repeat(8).trim();
    render(
      <Panel id="p-title" title={title}>
        <p>Body</p>
      </Panel>,
    );
    expect(screen.getByRole("region", { name: title })).toBeTruthy();
  });
});
