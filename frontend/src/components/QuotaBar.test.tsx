import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { QuotaBar } from "./QuotaBar";
import { formatPercent, quotaLevel } from "./quota";

function quotaWith(five: number | null, seven: number | null) {
  return {
    five_hour_pct: five,
    seven_day_pct: seven,
    five_hour_resets_at: 1797221400,
    seven_day_resets_at: null,
  };
}

function levelFor(five: number | null, seven: number | null): string | null {
  const { container } = render(<QuotaBar quota={quotaWith(five, seven)} />);
  return container.querySelector("[data-level]")?.getAttribute("data-level") ?? null;
}

describe("quota thresholds (D-010)", () => {
  it.each([
    [69.9, "normal"],
    [70, "warning"],
    [90, "warning"],
    [90.1, "critical"],
  ])("a 5 h use of %s is %s", (pct, level) => {
    expect(quotaLevel(pct)).toBe(level);
    expect(levelFor(pct, pct)).toBe(level);
  });

  it("uses the worse of the two windows for the colour", () => {
    expect(levelFor(10, 95)).toBe("critical");
  });

  it("is unknown without data", () => {
    expect(quotaLevel(null)).toBe("unknown");
  });
});

describe("QuotaBar", () => {
  it("shows both windows and the local reset time", () => {
    const { container } = render(<QuotaBar quota={quotaWith(16, 4)} />);

    const text = container.textContent ?? "";
    expect(text).toContain("5h 16% · weekly 4%");
    expect(text).toContain("resets ");
  });

  it("says the plan usage appears after the first order when the quota is unknown", () => {
    const { container } = render(<QuotaBar quota={null} />);

    expect(container.textContent).toBe("Plan usage appears after the first order");
  });

  it("shows one decimal so a value at the threshold reads as its colour", () => {
    expect(formatPercent(69.94)).toBe("69.9%");
    expect(formatPercent(16)).toBe("16%");
    expect(formatPercent(null)).toBe("—");
  });
});
