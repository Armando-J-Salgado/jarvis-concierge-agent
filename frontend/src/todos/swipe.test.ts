import { describe, expect, it } from "vitest";
import { swipeAction, swipeThreshold } from "./swipe";

describe("swipeThreshold", () => {
  it("is 35 % of the card width up to 120 px", () => {
    expect(swipeThreshold(200)).toBeCloseTo(70);
    expect(swipeThreshold(300)).toBeCloseTo(105);
  });

  it("stops at 120 px on wide cards", () => {
    expect(swipeThreshold(343)).toBe(120);
    expect(swipeThreshold(1000)).toBe(120);
  });

  it("is zero for a card with no width yet", () => {
    expect(swipeThreshold(0)).toBe(0);
  });
});

describe("swipeAction", () => {
  it("finishes a pending or in-progress TO-DO when dragged to the right", () => {
    expect(swipeAction(150, 300, "pending")).toEqual({ action: "finish", armed: true });
    expect(swipeAction(150, 300, "in_progress")).toEqual({ action: "finish", armed: true });
  });

  it("starts a pending TO-DO and pauses an in-progress one when dragged to the left", () => {
    expect(swipeAction(-150, 300, "pending")).toEqual({ action: "start", armed: true });
    expect(swipeAction(-150, 300, "in_progress")).toEqual({ action: "pause", armed: true });
  });

  it("is armed exactly at the threshold", () => {
    expect(swipeAction(105, 300, "pending")).toEqual({ action: "finish", armed: true });
    expect(swipeAction(-105, 300, "pending")).toEqual({ action: "start", armed: true });
  });

  it("is not armed just below the threshold, but still names the action", () => {
    expect(swipeAction(104.9, 300, "pending")).toEqual({ action: "finish", armed: false });
    expect(swipeAction(-104.9, 300, "in_progress")).toEqual({ action: "pause", armed: false });
  });

  it("names nothing at rest", () => {
    expect(swipeAction(0, 300, "pending")).toEqual({ action: null, armed: false });
  });

  it("works on a narrow card, where the threshold is lower", () => {
    expect(swipeAction(40, 100, "pending")).toEqual({ action: "finish", armed: true });
    expect(swipeAction(30, 100, "pending")).toEqual({ action: "finish", armed: false });
  });

  it("never names an action for a finished TO-DO", () => {
    expect(swipeAction(200, 300, "finished")).toEqual({ action: null, armed: false });
    expect(swipeAction(-200, 300, "finished")).toEqual({ action: null, armed: false });
  });
});
