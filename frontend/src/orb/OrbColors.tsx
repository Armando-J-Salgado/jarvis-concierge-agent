/**
 * The colour selector of the orb: a small button in the corner of the centre section that opens a
 * dialog with the two colours and the presets (D-102). Changes apply at once through `onChange`.
 */
import { useEffect, useRef, useState } from "react";
import { PRESETS, type OrbPalette } from "./palette";

export interface OrbColorsProps {
  palette: OrbPalette;
  onChange: (palette: OrbPalette) => void;
  className?: string;
}

const BUTTON_CLASS =
  "rounded-lg border border-white/20 px-2.5 py-1 text-xs text-slate-200 hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-sky-300 focus-visible:outline-none";

export function OrbColors({ palette, onChange, className = "absolute right-0 top-0 z-10" }: OrbColorsProps) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const firstFieldRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    firstFieldRef.current?.focus();
    const onPointerDown = (event: PointerEvent): void => {
      if (rootRef.current !== null && event.target instanceof Node && !rootRef.current.contains(event.target)) {
        setOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key === "Escape") {
        setOpen(false);
        buttonRef.current?.focus();
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  return (
    <div ref={rootRef} className={`${className} flex flex-col items-end`}>
      <button
        ref={buttonRef}
        type="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
        className={BUTTON_CLASS}
      >
        Orb colors
      </button>
      {open && (
        <div
          role="dialog"
          aria-label="Orb colors"
          className="mt-2 w-44 rounded-lg border border-white/15 bg-slate-900/95 p-2 text-xs text-slate-100 shadow-xl backdrop-blur-md"
        >
          <label className="flex items-center justify-between gap-2">
            <span>Primary color</span>
            <input
              ref={firstFieldRef}
              type="color"
              value={palette.primary}
              onChange={(event) => onChange({ primary: event.target.value, secondary: palette.secondary })}
              className="h-6 w-9 cursor-pointer rounded border border-white/20 bg-transparent"
            />
          </label>
          <label className="mt-1.5 flex items-center justify-between gap-2">
            <span>Secondary color</span>
            <input
              type="color"
              value={palette.secondary}
              onChange={(event) => onChange({ primary: palette.primary, secondary: event.target.value })}
              className="h-6 w-9 cursor-pointer rounded border border-white/20 bg-transparent"
            />
          </label>
          <div role="group" aria-label="Presets" className="mt-2 flex flex-col gap-1">
            {PRESETS.map((preset) => {
              const active = preset.primary === palette.primary && preset.secondary === palette.secondary;
              return (
                <button
                  key={preset.name}
                  type="button"
                  aria-pressed={active}
                  onClick={() => onChange({ primary: preset.primary, secondary: preset.secondary })}
                  className={`${BUTTON_CLASS} flex items-center gap-2 text-left ${active ? "border-white/60" : ""}`}
                >
                  <span
                    aria-hidden="true"
                    className="block h-2.5 w-7 shrink-0 rounded"
                    style={{ background: `linear-gradient(90deg, ${preset.primary}, ${preset.secondary})` }}
                  />
                  {preset.name}
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
