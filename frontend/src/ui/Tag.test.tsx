import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Tag, type TagTone } from "./Tag";

const COLORS: Record<TagTone, string> = {
  neutral: "bg-white/10 text-slate-100",
  info: "bg-cyan-500/20 text-cyan-200",
  success: "bg-emerald-500/20 text-emerald-200",
  warning: "bg-amber-500/20 text-amber-200",
  danger: "bg-rose-500/20 text-rose-200",
};

describe("Tag", () => {
  it("renders its text in a span with the shared shape", () => {
    render(<Tag tone="neutral">Proposal</Tag>);

    const tag = screen.getByText("Proposal");
    expect(tag.tagName).toBe("SPAN");
    expect(tag.className).toContain("rounded");
    expect(tag.className).toContain("px-1.5");
    expect(tag.className).toContain("py-0.5");
    expect(tag.className).toContain("text-xs");
    expect(tag.className).toContain("font-medium");
  });

  it.each(Object.keys(COLORS) as TagTone[])("paints the %s tone", (tone) => {
    render(<Tag tone={tone}>Label</Tag>);

    const classes = screen.getByText("Label").className.split(" ");
    for (const part of COLORS[tone].split(" ")) {
      expect(classes).toContain(part);
    }
  });

  it("uses the danger tone of Overdue", () => {
    render(<Tag tone="danger">Overdue</Tag>);

    expect(screen.getByText("Overdue").className).toContain("bg-rose-500/20 text-rose-200");
  });

  it("shows its text as plain text, never as markup", () => {
    render(<Tag tone="info">{"<b>bold</b>"}</Tag>);

    expect(screen.getByText("<b>bold</b>")).toBeTruthy();
    expect(document.querySelector("b")).toBeNull();
  });
});
