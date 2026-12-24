import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { OrbColors } from "./OrbColors";
import type { OrbPalette } from "./palette";

/** The selector with the palette in state, as the dashboard holds it. */
function Harness({ onChange }: { onChange: (palette: OrbPalette) => void }) {
  const [palette, setPalette] = useState<OrbPalette>({ primary: "#39ff88", secondary: "#22e6ff" });
  return (
    <>
      <button type="button">Outside</button>
      <OrbColors
        palette={palette}
        onChange={(next) => {
          setPalette(next);
          onChange(next);
        }}
      />
    </>
  );
}

function openPanel(): HTMLElement {
  fireEvent.click(screen.getByRole("button", { name: "Orb colors" }));
  return screen.getByRole("dialog", { name: "Orb colors" });
}

describe("OrbColors", () => {
  it("opens a small dialog from its button", () => {
    render(<Harness onChange={vi.fn()} />);
    expect(screen.queryByRole("dialog", { name: "Orb colors" })).toBeNull();
    const dialog = openPanel();
    expect(dialog).toBeTruthy();
    expect(screen.getByRole("button", { name: "Orb colors" }).getAttribute("aria-expanded")).toBe("true");
  });

  it("offers the two colour inputs with their names", () => {
    render(<Harness onChange={vi.fn()} />);
    openPanel();
    expect((screen.getByLabelText("Primary color") as HTMLInputElement).value).toBe("#39ff88");
    expect((screen.getByLabelText("Secondary color") as HTMLInputElement).value).toBe("#22e6ff");
  });

  it("changes the primary colour from the colour input", () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    openPanel();
    fireEvent.change(screen.getByLabelText("Primary color"), { target: { value: "#ff0000" } });
    expect(onChange).toHaveBeenLastCalledWith({ primary: "#ff0000", secondary: "#22e6ff" });
  });

  it("applies a preset with its colours and marks it as pressed", () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    openPanel();
    const violet = screen.getByRole("button", { name: "Violet" });
    expect(violet.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(violet);
    expect(onChange).toHaveBeenLastCalledWith({ primary: "#b36bff", secondary: "#ff6bd6" });
    expect(screen.getByRole("button", { name: "Violet" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("button", { name: "Neon green + aqua" }).getAttribute("aria-pressed")).toBe("false");
  });

  it("closes with Escape and gives the focus back to its button", () => {
    render(<Harness onChange={vi.fn()} />);
    openPanel();
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
    expect(screen.queryByRole("dialog", { name: "Orb colors" })).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Orb colors" }));
  });

  it("closes when clicking outside, and stays open for clicks inside", () => {
    render(<Harness onChange={vi.fn()} />);
    openPanel();
    fireEvent.pointerDown(screen.getByRole("button", { name: "Violet" }));
    expect(screen.getByRole("dialog", { name: "Orb colors" })).toBeTruthy();
    fireEvent.pointerDown(screen.getByRole("button", { name: "Outside" }));
    expect(screen.queryByRole("dialog", { name: "Orb colors" })).toBeNull();
  });
});
