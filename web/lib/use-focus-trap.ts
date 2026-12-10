"use client";

import { useEffect, useRef } from "react";

export const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

function focusables(el: HTMLElement): HTMLElement[] {
  return Array.from(el.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((n) => !n.closest("[hidden], [inert]"));
}

/**
 * Modal focus management for a dialog panel.
 *
 * While `active`: moves focus into the panel (first focusable, else the panel itself),
 * keeps Tab / Shift+Tab inside it, and calls `onEscape` on Escape. When `active` turns
 * false, or the panel unmounts, focus returns to the element that had it before.
 *
 * Attach the returned ref to the element with role="dialog". Give the panel tabIndex={-1}
 * so it can take focus when it has no focusable children.
 */
export function useFocusTrap<T extends HTMLElement = HTMLDivElement>(active: boolean, onEscape?: () => void) {
  const ref = useRef<T>(null);
  const escRef = useRef(onEscape);
  useEffect(() => { escRef.current = onEscape; });

  useEffect(() => {
    if (!active) return;
    const el = ref.current;
    const opener = document.activeElement as HTMLElement | null;
    const first = el ? focusables(el)[0] : undefined;
    (first ?? el)?.focus();

    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (!escRef.current) return;
        e.stopPropagation();
        escRef.current();
        return;
      }
      if (e.key !== "Tab" || !el) return;
      const items = focusables(el);
      if (!items.length) { e.preventDefault(); return; }
      const head = items[0], tail = items[items.length - 1];
      const cur = document.activeElement;
      const outside = !el.contains(cur);
      if (e.shiftKey) {
        if (outside || cur === head) { e.preventDefault(); tail.focus(); }
      } else if (outside || cur === tail) {
        e.preventDefault(); head.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      opener?.focus?.();
    };
  }, [active]);

  return ref;
}
