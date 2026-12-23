/**
 * The orb's colours: two colours chosen by the user (D-102), the derived shades the scene needs,
 * the presets, and the save and load in localStorage. Corrupt or missing data never throws: the
 * default palette is used instead.
 */
import { useCallback, useEffect, useState } from "react";

export interface OrbPalette {
  /** Top of the orb and the rings, as `#rrggbb`. */
  primary: string;
  /** Bottom of the orb and the outer filaments, as `#rrggbb`. */
  secondary: string;
}

export interface DerivedPalette {
  /** The bright centre: the primary mixed 80 % with white. */
  core: string;
  primary: string;
  secondary: string;
  /** The primary, lightened until it reads on the page background (WCAG 4.5:1). */
  accent: string;
}

export interface OrbPreset extends OrbPalette {
  name: string;
}

export const PALETTE_STORAGE_KEY = "jarvis.orb.palette";
/** The page background the accent must read on (the dashboard's dark blue). */
const PAGE_BACKGROUND = "#0b1220";
const MIN_CONTRAST = 4.5;
const CORE_WHITE_SHARE = 0.8;
const ACCENT_STEPS = 20;
const HEX = /^#[0-9a-fA-F]{6}$/;

export const PRESETS: readonly OrbPreset[] = [
  { name: "Neon green + aqua", primary: "#39ff88", secondary: "#22e6ff" },
  { name: "Cyan", primary: "#38f4ff", secondary: "#2f8cff" },
  { name: "Violet", primary: "#b36bff", secondary: "#ff6bd6" },
  { name: "Amber", primary: "#ffb52e", secondary: "#ff6a3d" },
];

export const DEFAULT_PALETTE: OrbPalette = { primary: PRESETS[0]?.primary ?? "#39ff88", secondary: PRESETS[0]?.secondary ?? "#22e6ff" };

export function isHexColor(value: unknown): value is string {
  return typeof value === "string" && HEX.test(value);
}

function channels(hex: string): [number, number, number] {
  return [parseInt(hex.slice(1, 3), 16), parseInt(hex.slice(3, 5), 16), parseInt(hex.slice(5, 7), 16)];
}

function toHex(values: readonly number[]): string {
  return `#${values.map((value) => Math.round(value).toString(16).padStart(2, "0")).join("")}`;
}

/** Mixes `hex` with `other`: `share` 0 gives `hex`, 1 gives `other`. */
export function mixHex(hex: string, other: string, share: number): string {
  const a = channels(hex);
  const b = channels(other);
  return toHex(a.map((value, i) => value + ((b[i] ?? 0) - value) * share));
}

function luminance(hex: string): number {
  const linear = channels(hex).map((value) => {
    const c = value / 255;
    return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * (linear[0] ?? 0) + 0.7152 * (linear[1] ?? 0) + 0.0722 * (linear[2] ?? 0);
}

/** The WCAG contrast ratio between two colours (1 to 21). */
export function contrastRatio(a: string, b: string): number {
  const la = luminance(a);
  const lb = luminance(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

/** The accent: the primary, lightened towards white in steps until it reads on the background. */
function accentFor(primary: string): string {
  for (let step = 0; step <= ACCENT_STEPS; step++) {
    const candidate = mixHex(primary, "#ffffff", step / ACCENT_STEPS);
    if (contrastRatio(candidate, PAGE_BACKGROUND) >= MIN_CONTRAST) {
      return candidate;
    }
  }
  return "#ffffff";
}

/** The shades the scene and the page need, derived from the two colours the user picks. */
export function derivePalette(palette: OrbPalette): DerivedPalette {
  return {
    core: mixHex(palette.primary, "#ffffff", CORE_WHITE_SHARE),
    primary: palette.primary,
    secondary: palette.secondary,
    accent: accentFor(palette.primary),
  };
}

/** Reads the saved palette; anything that is not two hex colours gives the default. */
export function loadPalette(): OrbPalette {
  try {
    const raw = window.localStorage.getItem(PALETTE_STORAGE_KEY);
    if (raw === null) {
      return { ...DEFAULT_PALETTE };
    }
    const data: unknown = JSON.parse(raw);
    if (typeof data !== "object" || data === null) {
      return { ...DEFAULT_PALETTE };
    }
    const { primary, secondary } = data as Record<string, unknown>;
    if (isHexColor(primary) && isHexColor(secondary)) {
      return { primary: primary.toLowerCase(), secondary: secondary.toLowerCase() };
    }
  } catch {
    // localStorage can throw (privacy settings) and the JSON can be corrupt: both mean the default.
  }
  return { ...DEFAULT_PALETTE };
}

/** Saves the palette. If localStorage refuses, the colours still apply for this session. */
export function savePalette(palette: OrbPalette): void {
  try {
    window.localStorage.setItem(PALETTE_STORAGE_KEY, JSON.stringify({ primary: palette.primary, secondary: palette.secondary }));
  } catch {
    // Not saved: the palette still applies until the page is reloaded.
  }
}

/** Puts the palette in the CSS variables of the page (the CSP forbids a <style> element). */
export function applyPaletteVars(palette: OrbPalette): void {
  const derived = derivePalette(palette);
  const style = document.documentElement.style;
  style.setProperty("--jv-primary", derived.primary);
  style.setProperty("--jv-secondary", derived.secondary);
  style.setProperty("--jv-accent", derived.accent);
}

/** The palette of the page: loaded at start, applied to the CSS variables and saved on each change. */
export function usePalette(): { palette: OrbPalette; setPalette: (next: OrbPalette) => void } {
  const [palette, setState] = useState<OrbPalette>(loadPalette);

  useEffect(() => {
    applyPaletteVars(palette);
  }, [palette]);

  const setPalette = useCallback((next: OrbPalette) => {
    const clean = { primary: next.primary.toLowerCase(), secondary: next.secondary.toLowerCase() };
    savePalette(clean);
    setState(clean);
  }, []);

  return { palette, setPalette };
}
