/**
 * Tap zones for the mobile beta reader: the left and right thirds of the screen page
 * backwards and forwards; the middle is left alone so text can be selected.
 */
export type TapZone = "back" | "forward" | "middle";

export function tapZone(x: number, width: number): TapZone {
  if (!(width > 0)) return "middle";
  const r = x / width;
  if (r < 1 / 3) return "back";
  if (r > 2 / 3) return "forward";
  return "middle";
}

export type TapAction =
  | { kind: "scroll"; delta: number }
  | { kind: "chapter"; dir: -1 | 1 }
  | { kind: "none" };

export interface TapState {
  /** Current vertical scroll position in px. */
  scrollY: number;
  /** Visible height of the window in px. */
  viewport: number;
  /** Full document height in px. */
  docHeight: number;
  hasPrev: boolean;
  hasNext: boolean;
}

const EDGE_PX = 4;

/** Scroll one page (85% of the window) until the chapter edge, then move to the neighbouring chapter. */
export function tapAction(zone: TapZone, s: TapState): TapAction {
  if (zone === "middle") return { kind: "none" };
  const page = Math.max(120, Math.round(s.viewport * 0.85));
  if (zone === "back") {
    if (s.scrollY > EDGE_PX) return { kind: "scroll", delta: -page };
    return s.hasPrev ? { kind: "chapter", dir: -1 } : { kind: "none" };
  }
  const remaining = s.docHeight - (s.scrollY + s.viewport);
  if (remaining > EDGE_PX) return { kind: "scroll", delta: page };
  return s.hasNext ? { kind: "chapter", dir: 1 } : { kind: "none" };
}

/** Taps on controls, selections and the note bar are not page turns. */
export const INTERACTIVE_SELECTOR = "a,button,input,textarea,select,label,aside,[data-selbar]";
