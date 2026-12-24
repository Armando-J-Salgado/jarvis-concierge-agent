/**
 * Entry of the development preview of the orb (plan § 5, § 8): served by `npm run dev` at
 * /orb-preview.html and not part of the build. The query is read in this file; the view is in
 * PreviewView.tsx.
 */
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { PreviewView, type PreviewQuery } from "./PreviewView";
import { PRESETS } from "./palette";
import { ORB_STATES, type OrbState } from "./states";
import "../index.css";

function readQuery(): PreviewQuery {
  const params = new URLSearchParams(window.location.search);
  const requested = params.get("state");
  const state: OrbState = ORB_STATES.find((candidate) => candidate === requested) ?? "idle";
  const rawLevel = params.get("level");
  const level = rawLevel === null || rawLevel.trim() === "" ? Number.NaN : Number(rawLevel);
  const preset = Number(params.get("preset") ?? "0");
  return {
    state,
    level: Number.isNaN(level) ? null : Math.min(1, Math.max(0, level)),
    preset: Number.isInteger(preset) && preset >= 0 && preset < PRESETS.length ? preset : 0,
    reduced: params.get("motion") === "reduced",
    fallback: params.get("fallback") === "1",
  };
}

const root = document.getElementById("root");
if (root === null) {
  throw new Error("the preview page has no #root element");
}

createRoot(root).render(
  <StrictMode>
    <PreviewView query={readQuery()} />
  </StrictMode>,
);
