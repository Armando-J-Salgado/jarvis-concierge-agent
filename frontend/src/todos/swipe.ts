// The pure logic of the swipe on a TO-DO card (D-110): which action a drag names, and whether
// releasing now applies it. The card (`components/TodoCard.tsx`) only draws what this says.
import type { TodoStatus } from "./model";

export type SwipeKind = "finish" | "start" | "pause";

export interface SwipeResult {
  /** The action the drag names; null at rest and for a finished TO-DO. */
  action: SwipeKind | null;
  /** True when the drag reached the threshold: releasing applies the action. */
  armed: boolean;
}

/** The distance a drag needs: 35 % of the card width, at most 120 px. */
export function swipeThreshold(width: number): number {
  return Math.min(120, width * 0.35);
}

/**
 * The action of a drag. To the right (offset > 0) finishes; to the left starts a pending TO-DO
 * and pauses an in-progress one. A finished TO-DO has no swipe.
 */
export function swipeAction(offset: number, width: number, status: TodoStatus): SwipeResult {
  if (status === "finished" || offset === 0) {
    return { action: null, armed: false };
  }
  const action: SwipeKind = offset > 0 ? "finish" : status === "pending" ? "start" : "pause";
  return { action, armed: Math.abs(offset) >= swipeThreshold(width) };
}
