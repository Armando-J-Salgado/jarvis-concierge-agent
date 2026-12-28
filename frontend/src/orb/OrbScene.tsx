/**
 * The 3D orb: an r3f canvas that is loaded lazily (its own chunk with three.js). It draws the
 * rig with the simulation of each frame. Its own requestAnimationFrame loop asks for at most 60
 * frames a second (20 while it thinks, 15 in reduced motion, D-117) and stops while the page is
 * hidden (plan § 5, D-105).
 */
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type MutableRefObject } from "react";
import type * as THREE from "three";
import type { OrbPalette } from "./palette";
import { chooseQuality, FrameWatch, frameGapMs, nextFrame, type OrbQuality } from "./quality";
import { OrbRig } from "./rig";
import { clampDt, type OrbState } from "./states";
import { createSim, stepSimulation, type PointerInput, type SimState } from "./simulation";

const FOV_DEGREES = 45;
const CAMERA_Z = 3.75;

export interface OrbSceneProps {
  state: OrbState;
  palette: OrbPalette;
  getLevel?: (() => number) | undefined;
  reduced: boolean;
  pointer: MutableRefObject<PointerInput>;
  onContextLost: () => void;
}

/** The name of the GPU, when the browser tells it (WEBGL_debug_renderer_info). */
function rendererName(gl: THREE.WebGLRenderer): string | undefined {
  const context = gl.getContext();
  const info = context.getExtension("WEBGL_debug_renderer_info");
  if (info === null) {
    return undefined;
  }
  return String(context.getParameter(info.UNMASKED_RENDERER_WEBGL));
}

function OrbContent(props: OrbSceneProps) {
  const { state, palette, getLevel, reduced, pointer, onContextLost } = props;
  const gl = useThree((threeState) => threeState.gl);
  const camera = useThree((threeState) => threeState.camera);
  const size = useThree((threeState) => threeState.size);
  const invalidate = useThree((threeState) => threeState.invalidate);

  const [quality, setQuality] = useState<OrbQuality>(() =>
    chooseQuality({ hardwareConcurrency: navigator.hardwareConcurrency, renderer: rendererName(gl) }),
  );
  // The palette the rig starts with; later changes go through rig.setPalette, not a new rig.
  const [startPalette] = useState(palette);
  const rig = useMemo(
    () => new OrbRig({ quality, palette: startPalette, pixelRatio: gl.getPixelRatio() }),
    [quality, gl, startPalette],
  );
  const sim = useRef<SimState>(createSim());
  const lastFrame = useRef<number | null>(null);
  const watch = useRef(new FrameWatch());
  // The latest props, read by the frame callback (which r3f keeps across renders).
  const latest = useRef({ state, getLevel, reduced, quality });

  useEffect(() => {
    latest.current = { state, getLevel, reduced, quality };
  }, [state, getLevel, reduced, quality]);

  useEffect(() => {
    rig.setPalette(palette);
  }, [rig, palette]);

  useEffect(() => () => rig.dispose(), [rig]);

  useEffect(() => {
    gl.setClearColor(0x000000, 0);
    const canvas = gl.domElement;
    const lost = (event: Event): void => {
      event.preventDefault();
      onContextLost();
    };
    canvas.addEventListener("webglcontextlost", lost);
    return () => canvas.removeEventListener("webglcontextlost", lost);
  }, [gl, onContextLost]);

  // Camera: fov 45 at z 3.75; on a tall view the distance grows so the sphere keeps its width.
  const aspect = size.width > 0 && size.height > 0 ? size.width / size.height : 1;
  const distance = aspect < 1 ? CAMERA_Z / aspect : CAMERA_Z;
  useLayoutEffect(() => {
    camera.position.set(0, 0, distance);
    camera.lookAt(0, 0, 0);
    invalidate();
  }, [camera, distance, invalidate]);

  // One loop of our own: it asks for a frame at most 60 times a second (20 while the orb thinks,
  // 15 in reduced motion), and stops while the page is hidden. The gap is read on every refresh, so
  // a change of state does not restart the loop; the simulation runs on the real time between frames.
  useEffect(() => {
    let frame = 0;
    let lastRequest = Number.NEGATIVE_INFINITY;
    const tick = (now: number): void => {
      frame = requestAnimationFrame(tick);
      const step = nextFrame(lastRequest, now, frameGapMs(latest.current.state, latest.current.reduced));
      lastRequest = step.last;
      if (step.draw) {
        invalidate();
      }
    };
    const start = (): void => {
      if (frame === 0) {
        frame = requestAnimationFrame(tick);
      }
    };
    const stop = (): void => {
      if (frame !== 0) {
        cancelAnimationFrame(frame);
        frame = 0;
      }
    };
    const onVisibility = (): void => {
      if (document.hidden) {
        stop();
      } else {
        lastRequest = Number.NEGATIVE_INFINITY;
        start();
      }
    };
    onVisibility();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      stop();
    };
  }, [invalidate]);

  useFrame(() => {
    const now = performance.now();
    const previous = lastFrame.current;
    lastFrame.current = now;
    const gapMs = previous === null ? 0 : now - previous;
    const current = latest.current;
    const level = current.getLevel?.() ?? 0;
    sim.current = stepSimulation(sim.current, clampDt(gapMs / 1000), {
      state: current.state,
      level,
      pointer: pointer.current,
      reduced: current.reduced,
    });
    const halfHeight = distance * Math.tan((FOV_DEGREES / 2) * (Math.PI / 180));
    rig.update(sim.current, { halfWidth: halfHeight * aspect, halfHeight });
    // Reduced motion runs at 15 frames a second on purpose: it is not measured for a slow machine.
    if (!current.reduced && current.quality === "normal" && previous !== null && watch.current.add(gapMs)) {
      setQuality("low");
    }
  });

  return <primitive object={rig.root} />;
}

/** The canvas: demand frameloop (our loop asks for frames), DPR up to 2, transparent background. */
export default function OrbScene(props: OrbSceneProps) {
  return (
    <Canvas
      frameloop="demand"
      dpr={[1, 2]}
      camera={{ fov: FOV_DEGREES, position: [0, 0, CAMERA_Z], near: 0.1, far: 50 }}
      gl={{ antialias: true, alpha: true, powerPreference: "high-performance" }}
      className="absolute inset-0"
    >
      <OrbContent {...props} />
    </Canvas>
  );
}
