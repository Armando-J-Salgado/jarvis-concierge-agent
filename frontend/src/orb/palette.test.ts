import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  applyPaletteVars,
  contrastRatio,
  DEFAULT_PALETTE,
  derivePalette,
  loadPalette,
  PALETTE_STORAGE_KEY,
  PRESETS,
  savePalette,
  usePalette,
} from "./palette";

describe("PRESETS", () => {
  it("lists the four presets in order, with the neon green default first", () => {
    expect(PRESETS.map((preset) => preset.name)).toEqual(["Neon green + aqua", "Cyan", "Violet", "Amber"]);
    expect(PRESETS[0]).toMatchObject({ primary: "#39ff88", secondary: "#22e6ff" });
    expect(PRESETS[1]).toMatchObject({ primary: "#38f4ff", secondary: "#2f8cff" });
    expect(PRESETS[2]).toMatchObject({ primary: "#b36bff", secondary: "#ff6bd6" });
    expect(PRESETS[3]).toMatchObject({ primary: "#ffb52e", secondary: "#ff6a3d" });
    expect(DEFAULT_PALETTE).toEqual({ primary: "#39ff88", secondary: "#22e6ff" });
  });
});

describe("derivePalette", () => {
  it("makes core the primary mixed 80 % with white", () => {
    const derived = derivePalette({ primary: "#000000", secondary: "#000000" });
    expect(derived.core).toBe("#cccccc");
    expect(derivePalette(DEFAULT_PALETTE).primary).toBe("#39ff88");
    expect(derivePalette(DEFAULT_PALETTE).secondary).toBe("#22e6ff");
  });

  it("gives an accent that reaches 4.5:1 over the page background", () => {
    for (const preset of PRESETS) {
      const accent = derivePalette(preset).accent;
      expect(contrastRatio(accent, "#0b1220")).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("keeps the accent readable when the primary is black", () => {
    const accent = derivePalette({ primary: "#000000", secondary: "#ffffff" }).accent;
    expect(accent).toMatch(/^#[0-9a-f]{6}$/);
    expect(contrastRatio(accent, "#0b1220")).toBeGreaterThanOrEqual(4.5);
  });

  it("keeps a primary that is already readable as it is", () => {
    expect(derivePalette(DEFAULT_PALETTE).accent).toBe("#39ff88");
  });
});

describe("loadPalette and savePalette", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("returns the default when nothing is saved", () => {
    expect(loadPalette()).toEqual(DEFAULT_PALETTE);
  });

  it("saves under the key jarvis.orb.palette and loads the same colours back", () => {
    savePalette({ primary: "#b36bff", secondary: "#ff6bd6" });
    expect(window.localStorage.getItem(PALETTE_STORAGE_KEY)).toBe(
      JSON.stringify({ primary: "#b36bff", secondary: "#ff6bd6" }),
    );
    expect(loadPalette()).toEqual({ primary: "#b36bff", secondary: "#ff6bd6" });
  });

  it("falls back to the default when the saved JSON is corrupt", () => {
    window.localStorage.setItem(PALETTE_STORAGE_KEY, "{not json");
    expect(loadPalette()).toEqual(DEFAULT_PALETTE);
  });

  it("falls back to the default when a saved colour is not a hex colour", () => {
    window.localStorage.setItem(PALETTE_STORAGE_KEY, JSON.stringify({ primary: "red", secondary: "#22e6ff" }));
    expect(loadPalette()).toEqual(DEFAULT_PALETTE);
    window.localStorage.setItem(PALETTE_STORAGE_KEY, JSON.stringify({ primary: "#12345" }));
    expect(loadPalette()).toEqual(DEFAULT_PALETTE);
    window.localStorage.setItem(PALETTE_STORAGE_KEY, "null");
    expect(loadPalette()).toEqual(DEFAULT_PALETTE);
  });

  it("does not throw when localStorage throws", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("denied");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("full");
    });
    expect(loadPalette()).toEqual(DEFAULT_PALETTE);
    expect(() => savePalette({ primary: "#ff0000", secondary: "#00ff00" })).not.toThrow();
  });
});

describe("applyPaletteVars", () => {
  it("sets the three variables on the root element", () => {
    applyPaletteVars({ primary: "#38f4ff", secondary: "#2f8cff" });
    const style = document.documentElement.style;
    expect(style.getPropertyValue("--jv-primary")).toBe("#38f4ff");
    expect(style.getPropertyValue("--jv-secondary")).toBe("#2f8cff");
    expect(style.getPropertyValue("--jv-accent")).toBe(derivePalette({ primary: "#38f4ff", secondary: "#2f8cff" }).accent);
  });
});

describe("usePalette", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    window.localStorage.clear();
  });

  it("starts from the saved palette, applies it and saves each change", () => {
    savePalette({ primary: "#ffb52e", secondary: "#ff6a3d" });
    const { result } = renderHook(() => usePalette());
    expect(result.current.palette).toEqual({ primary: "#ffb52e", secondary: "#ff6a3d" });
    expect(document.documentElement.style.getPropertyValue("--jv-primary")).toBe("#ffb52e");

    act(() => {
      result.current.setPalette({ primary: "#ff0000", secondary: "#00ff00" });
    });
    expect(result.current.palette).toEqual({ primary: "#ff0000", secondary: "#00ff00" });
    expect(document.documentElement.style.getPropertyValue("--jv-primary")).toBe("#ff0000");
    expect(loadPalette()).toEqual({ primary: "#ff0000", secondary: "#00ff00" });
  });
});
