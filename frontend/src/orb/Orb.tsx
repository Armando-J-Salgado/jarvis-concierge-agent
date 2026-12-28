/**
 * The orb on the dashboard: the 3D scene when WebGL works, the 2D sphere otherwise. The 3D scene
 * is loaded lazily; while it loads, and when it fails, the 2D sphere is shown (plan § 5).
 */
import { Component, lazy, Suspense, useCallback, useMemo, useRef, useState, type PointerEvent, type ReactNode } from "react";
import { useReducedMotion } from "framer-motion";
import { Sphere } from "../components/Sphere";
import type { OrbPalette } from "./palette";
import type { PointerInput } from "./simulation";
import type { OrbState } from "./states";

const OrbScene = lazy(() => import("./OrbScene"));

export interface OrbProps {
  state: OrbState;
  palette: OrbPalette;
  /** The microphone or audio level, 0 to 1. Read on every frame, never rendered by React. */
  getLevel?: () => number;
  /** Centred over the core: the slot of the microphone button (feature 3). */
  center?: ReactNode;
  className?: string;
  /** Forces reduced motion (the development preview; the page follows the system setting). */
  forceReduced?: boolean;
  /** Forces the 2D sphere (the development preview). */
  forceFallback?: boolean;
}

/** True when the page can create a WebGL context. jsdom has none, so the tests get the 2D sphere. */
function webglAvailable(): boolean {
  if (!("WebGLRenderingContext" in window) && !("WebGL2RenderingContext" in window)) {
    return false;
  }
  try {
    const canvas = document.createElement("canvas");
    return canvas.getContext("webgl2") !== null || canvas.getContext("webgl") !== null;
  } catch {
    return false;
  }
}

/** Shows the 2D sphere if the 3D scene throws while it renders. */
class SceneBoundary extends Component<{ fallback: ReactNode; onFailure: () => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true };
  }

  componentDidCatch(): void {
    this.props.onFailure();
  }

  render(): ReactNode {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

export function Orb({ state, palette, getLevel, center, className, forceReduced, forceFallback }: OrbProps) {
  const systemReduced = useReducedMotion();
  const reduced = forceReduced ?? systemReduced ?? false;
  const webgl = useMemo(() => webglAvailable(), []);
  const [lost, setLost] = useState(false);
  const onFailure = useCallback(() => setLost(true), []);
  const use3d = webgl && !lost && forceFallback !== true;
  const renderer = use3d ? "3d" : "2d";
  const pointer = useRef<PointerInput>({ x: 0, y: 0, inside: false });

  function track(event: PointerEvent<HTMLDivElement>): void {
    const rect = event.currentTarget.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) {
      return;
    }
    pointer.current = {
      x: ((event.clientX - rect.left) / rect.width) * 2 - 1,
      y: -(((event.clientY - rect.top) / rect.height) * 2 - 1),
      inside: true,
    };
  }

  const flatSphere = <Sphere state={state} palette={palette} reduced={reduced} />;

  return (
    <div
      className={`relative flex min-h-64 w-full items-center justify-center overflow-hidden ${className ?? ""}`}
      data-state={state}
      data-renderer={renderer}
      onPointerEnter={track}
      onPointerMove={track}
      onPointerLeave={() => {
        pointer.current = { ...pointer.current, inside: false };
      }}
    >
      {use3d ? (
        <SceneBoundary fallback={flatSphere} onFailure={onFailure}>
          <Suspense fallback={flatSphere}>
            <div aria-hidden="true" className="absolute inset-0">
              <OrbScene
                state={state}
                palette={palette}
                getLevel={getLevel}
                reduced={reduced}
                pointer={pointer}
                onContextLost={onFailure}
              />
            </div>
          </Suspense>
        </SceneBoundary>
      ) : (
        flatSphere
      )}
      <p className="sr-only" aria-live="polite">
        {`Jarvis is ${state}`}
      </p>
      {center !== undefined && (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
          <div className="pointer-events-auto">{center}</div>
        </div>
      )}
    </div>
  );
}
