import { clsx } from "clsx";
import type { SVGProps } from "react";

/**
 * The studio's arrows. One family on a 16px grid with round ends. The line stays 1.5px at every
 * size, where a library icon scaled to 14px thins to about 1px.
 */
type Direction = "up" | "right" | "down" | "left";
type Props = Omit<SVGProps<SVGSVGElement>, "direction"> & { size?: number };

const TURN: Record<Direction, string> = { right: "", down: "rotate-90", left: "rotate-180", up: "-rotate-90" };

function Glyph({ d, size = 16, className, ...rest }: Props & { d: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" stroke="currentColor"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden className={clsx("shrink-0", className)} {...rest} strokeWidth={1.5}>
      <path d={d} vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

/** Go somewhere: next, previous, continue. */
export function Arrow({ to = "right", className, ...p }: Props & { to?: Direction }) {
  return <Glyph d="M2.5 8h11M9 3.5 13.5 8 9 12.5" className={clsx(TURN[to], className)} {...p} />;
}

/** Step or open. Turns smoothly when `to` changes, so a disclosure needs no second icon. */
export function Chevron({ to = "right", className, ...p }: Props & { to?: Direction }) {
  return <Glyph d="M6 3.5 10.5 8 6 12.5" className={clsx("transition-transform duration-150", TURN[to], className)} {...p} />;
}

/** Leaves this screen: another page, or a site in a new tab. */
export const ArrowOut = (p: Props) => <Glyph d="M4 12 12 4M5.5 4H12v6.5" {...p} />;

/** Back to an earlier state: undo, restore, reopen. */
export const ArrowBack = (p: Props) => <Glyph d="M5.5 2.5 2.5 5.5l3 3M2.5 5.5h7a4 4 0 0 1 0 8H6" {...p} />;

/** Do it again: retry, refresh, run again. */
export const ArrowAgain = (p: Props) => <Glyph d="M13.5 8A5.5 5.5 0 1 1 11.6 3.8L13.5 5.5M13.5 2v3.5H10" {...p} />;

/** One thing for another: find and replace. */
export const ArrowSwap = (p: Props) => <Glyph d="M2.5 5.25h11M10.75 2.5l2.75 2.75L10.75 8M13.5 10.75h-11M5.25 8 2.5 10.75l2.75 2.75" {...p} />;

/** Show or hide a side panel. The arrow points the way the panel will move. */
export const PanelToggle = ({ open, ...p }: Props & { open: boolean }) => (
  <Glyph d={`M2 4.5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2zM5.75 2.5v11${open ? "M11 6 9 8l2 2" : "M9 6l2 2-2 2"}`} {...p} />
);
