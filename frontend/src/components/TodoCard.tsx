import {
  animate,
  motion,
  useDragControls,
  useMotionValue,
  useReducedMotion,
  type AnimationPlaybackControls,
} from "framer-motion";
import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { swipeAction, swipeThreshold, type SwipeKind, type SwipeResult } from "../todos/swipe";
import type { TodoItem, TodoStatus } from "../todos/model";
import { Button } from "../ui/Button";
import { CARD } from "../ui/classes";
import { CheckIcon, PauseIcon, PlayIcon } from "../ui/icons";
import { Tag } from "../ui/Tag";

/** How far the card can be dragged; past it the card gives way (it is clipped, never scrolls). */
const DRAG_LIMIT = 160;

const NO_SWIPE: SwipeResult = { action: null, armed: false };

/** The status a swipe or a button applies. Pause returns the TO-DO to pending. */
const TARGET: Record<SwipeKind, TodoStatus> = { finish: "finished", start: "in_progress", pause: "pending" };

/** The colour of the revealed side: deeper when the drag is armed (D-110). */
const BACKDROP: Record<SwipeKind, { rest: string; armed: string; label: string }> = {
  finish: { rest: "bg-emerald-800 text-emerald-50", armed: "bg-emerald-700 text-emerald-50", label: "Finish" },
  start: { rest: "bg-cyan-900 text-cyan-50", armed: "bg-cyan-700 text-cyan-50", label: "Start" },
  pause: { rest: "bg-amber-900 text-amber-50", armed: "bg-amber-700 text-amber-50", label: "Pause" },
};

function BackdropIcon({ kind }: { kind: SwipeKind }) {
  if (kind === "finish") {
    return <CheckIcon />;
  }
  return kind === "start" ? <PlayIcon /> : <PauseIcon />;
}

export interface TodoCardProps {
  todo: TodoItem;
  /** Writes are refused (production without D-028): no buttons and no swipe. */
  blocked: boolean;
  /** The status Notion had before this session's change; undefined when not known. */
  original: TodoStatus | undefined;
  onChange: (todoId: string, status: TodoStatus) => void;
}

/**
 * One TO-DO (D-110): the name, buttons (Start or Pause, and Finish or Reopen) and labels, and a
 * swipe. A drag to the right finishes; to the left starts or pauses. The drag only moves a
 * MotionValue; React renders again only when the named action or its armed state changes.
 */
export function TodoCard({ todo, blocked, original, onChange }: TodoCardProps) {
  const finished = todo.status === "finished";
  const swipeable = !blocked && !finished;
  const controls = useDragControls();
  const reduced = useReducedMotion() === true;
  const cardRef = useRef<HTMLLIElement>(null);
  const offset = useMotionValue(0);
  const intensity = useMotionValue(0);
  const [shown, setShown] = useState<SwipeResult>(NO_SWIPE);
  // The springs that take the card back to its place after a release. A new gesture stops them,
  // so that a spring still running cannot pull the card back over the new drag (D-110).
  const settling = useRef<AnimationPlaybackControls[]>([]);

  function stopSettling(): void {
    for (const control of settling.current) {
      control.stop();
    }
    settling.current = [];
  }

  useEffect(() => stopSettling, []);

  function startDrag(event: ReactPointerEvent<HTMLDivElement>): void {
    stopSettling();
    // A press on a button or a link is a click, not the start of a swipe.
    if (!swipeable || (event.target instanceof Element && event.target.closest("button, a") !== null)) {
      return;
    }
    controls.start(event);
  }

  function widthNow(): number {
    return cardRef.current?.offsetWidth ?? 0;
  }

  function onDrag(): void {
    const x = offset.get();
    const width = widthNow();
    intensity.set(Math.min(1, Math.abs(x) / Math.max(1, swipeThreshold(width))));
    const next = swipeAction(x, width, todo.status);
    if (next.action !== shown.action || next.armed !== shown.armed) {
      setShown(next);
    }
  }

  function onDragEnd(): void {
    const result = swipeAction(offset.get(), widthNow(), todo.status);
    if (result.armed && result.action !== null) {
      onChange(todo.id, TARGET[result.action]);
    }
    setShown((previous) => ({ action: previous.action, armed: false }));
    if (reduced) {
      offset.set(0);
      intensity.set(0);
      return;
    }
    stopSettling();
    settling.current = [
      animate(offset, 0, { type: "spring", stiffness: 500, damping: 40 }),
      animate(intensity, 0, { duration: 0.15 }),
    ];
  }

  const name = todo.name;
  const toggle: { kind: "start" | "pause"; label: string; status: TodoStatus } =
    todo.status === "in_progress"
      ? { kind: "pause", label: "Pause", status: "pending" }
      : { kind: "start", label: "Start", status: "in_progress" };
  const overdue = todo.overdue && !finished;
  const inProgress = todo.status === "in_progress";
  const showLabels = Boolean(todo.project) || overdue || inProgress || finished || todo.pending_sync;
  const backdrop = shown.action !== null ? BACKDROP[shown.action] : null;

  return (
    <li ref={cardRef} className="relative overflow-hidden rounded-[10px]">
      {shown.action !== null && backdrop !== null && (
        <motion.div
          aria-hidden="true"
          style={{ opacity: intensity }}
          className={`pointer-events-none absolute inset-0 flex items-center gap-1.5 px-3 text-sm font-medium ${
            shown.action === "finish" ? "justify-start" : "justify-end"
          } ${shown.armed ? backdrop.armed : backdrop.rest}`}
        >
          <span className={shown.armed && !reduced ? "inline-flex scale-125 transition-transform duration-150" : "inline-flex"}>
            <BackdropIcon kind={shown.action} />
          </span>
          {backdrop.label}
        </motion.div>
      )}
      <motion.div
        drag={swipeable ? "x" : false}
        dragControls={controls}
        dragListener={false}
        dragDirectionLock
        dragConstraints={{ left: -DRAG_LIMIT, right: DRAG_LIMIT }}
        dragElastic={0.2}
        dragMomentum={false}
        onDrag={onDrag}
        onDragEnd={onDragEnd}
        onPointerDown={startDrag}
        style={{ x: offset, touchAction: "pan-y" }}
        className={`relative rounded-[10px] bg-slate-900 ${swipeable ? "cursor-grab select-none active:cursor-grabbing" : ""}`}
      >
        <div className={`flex flex-col gap-1.5 ${CARD}`}>
          <div className="flex items-center gap-2">
            <p
              className={`min-w-0 flex-1 break-words text-slate-100 ${
                finished ? "text-slate-400 line-through" : ""
              }`}
            >
              {name}
            </p>
            {!blocked && (
              <div className="flex shrink-0 gap-1.5">
                {finished ? null : (
                  <Button
                    aria-label={`${toggle.label} ${name}`}
                    onClick={() => onChange(todo.id, toggle.status)}
                  >
                    {toggle.label}
                  </Button>
                )}
                {finished ? (
                  <Button
                    aria-label={`Reopen ${name}`}
                    disabled={original === undefined}
                    onClick={() => original !== undefined && onChange(todo.id, original)}
                  >
                    Reopen
                  </Button>
                ) : (
                  <Button aria-label={`Finish ${name}`} onClick={() => onChange(todo.id, "finished")}>
                    Finish
                  </Button>
                )}
              </div>
            )}
          </div>
          {showLabels && (
            <div className="flex flex-wrap items-center gap-1.5">
              {todo.project && <span className="text-xs text-slate-400">{todo.project}</span>}
              {overdue && <Tag tone="danger">Overdue</Tag>}
              {inProgress && <Tag tone="info">In progress</Tag>}
              {finished && <Tag tone="success">Finished</Tag>}
              {todo.pending_sync && <Tag tone="warning">To sync</Tag>}
            </div>
          )}
        </div>
      </motion.div>
    </li>
  );
}
