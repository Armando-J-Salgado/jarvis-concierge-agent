import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";

export type ButtonVariant = "primary" | "secondary" | "ghost";
export type ButtonSize = "sm" | "md";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** primary: the one action of a group (Send, Accept, Approve, Execute). Default: secondary. */
  variant?: ButtonVariant;
  /** sm (28 px high) or md (40 px high). Default: sm. */
  size?: ButtonSize;
  /** A decorative SVG shown before the text. */
  icon?: ReactNode;
}

// Shared by every variant: 8 px corners, 150 ms colour change, a 2 px accent ring with a 2 px gap,
// 45 % opacity when disabled (no hover then), no motion with reduced-motion, 44 px on touch screens.
const BASE =
  "inline-flex min-h-7 items-center justify-center gap-1.5 rounded-lg px-3 py-1 text-sm font-medium whitespace-nowrap transition-colors duration-150 motion-reduce:transition-none [@media(pointer:coarse)]:min-h-11 focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950 focus-visible:outline-none active:brightness-90 disabled:cursor-not-allowed disabled:opacity-[0.45]";

const VARIANT: Record<ButtonVariant, string> = {
  primary: "bg-accent text-[#04120c] enabled:hover:brightness-110",
  secondary:
    "border border-white/[0.14] bg-white/[0.06] text-slate-100 enabled:hover:border-[color-mix(in_oklab,var(--jv-accent)_45%,transparent)] enabled:hover:bg-[color-mix(in_oklab,var(--jv-accent)_12%,transparent)]",
  ghost: "text-slate-300 enabled:hover:bg-white/[0.08]",
};

const SIZE: Record<ButtonSize, string> = {
  sm: "",
  md: "min-h-10 px-4 py-2",
};

/**
 * The button of the dashboard (D-106). Use `primary` for one action per group only, `secondary`
 * for the rest, and `ghost` for quiet controls (Keep all, Orb colors, View summary, paging).
 */
export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "secondary", size = "sm", icon, className = "", type = "button", children, ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      className={`${BASE} ${VARIANT[variant]} ${SIZE[size]} ${className}`.trim()}
      {...rest}
    >
      {icon !== undefined && (
        <span aria-hidden="true" className="inline-flex shrink-0">
          {icon}
        </span>
      )}
      {children}
    </button>
  );
});
